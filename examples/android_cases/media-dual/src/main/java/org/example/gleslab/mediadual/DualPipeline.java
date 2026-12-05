package org.example.gleslab.mediadual;

import android.annotation.SuppressLint;
import android.content.Context;
import android.content.res.AssetFileDescriptor;
import android.graphics.SurfaceTexture;
import android.hardware.camera2.CameraAccessException;
import android.hardware.camera2.CameraCaptureSession;
import android.hardware.camera2.CameraCharacteristics;
import android.hardware.camera2.CameraDevice;
import android.hardware.camera2.CameraManager;
import android.hardware.camera2.CaptureRequest;
import android.opengl.EGLSurface;
import android.os.Build;
import android.os.Handler;
import android.os.HandlerThread;
import android.util.Log;
import android.util.Size;
import android.view.Surface;

import java.io.File;
import java.io.IOException;
import java.util.Arrays;
import java.util.Comparator;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.Consumer;

import static android.opengl.GLES30.GL_RENDERER;
import static android.opengl.GLES30.GL_VERSION;
import static android.opengl.GLES30.glGetString;

/** Fixed G05 replay. SurfaceTexture, both EGL windows and codecs have one owner. */
final class DualPipeline {
    private static final String TAG = "G05Media";
    private static final int CAMERA_RECORDING_FRAMES = 36;
    private final Context context;
    private final Consumer<String> status;
    private final HandlerThread thread = new HandlerThread("g05-media-owner");
    private final Handler owner;
    private final AtomicBoolean closing = new AtomicBoolean();
    private int width;
    private int height;
    private boolean preview = true;
    private FrameOutputs output;
    private Session current;
    private long generation;

    private static final class Session {
        final long generation;
        final String mode;
        final SurfaceTexture texture;
        final int textureName;
        final Surface input;
        final float[] transform = new float[16];
        final MediaClock clock = new MediaClock();
        CameraDevice camera;
        CameraCaptureSession cameraSession;
        DecoderInput decoder;
        VideoRecorder recorder;
        EGLSurface encoderWindow;
        int sourceFrames;
        int previewFrames;
        int dropped;
        int rejectedTimestamps;

        Session(long generation, String mode, int textureName) {
            this.generation = generation;
            this.mode = mode;
            this.textureName = textureName;
            texture = new SurfaceTexture(textureName);
            input = new Surface(texture);
        }

        boolean readback() { return mode.startsWith("read-"); }
    }

    DualPipeline(Context context, Surface window, int width, int height, Consumer<String> status) {
        this.context = context.getApplicationContext();
        this.status = status;
        this.width = width;
        this.height = height;
        thread.start();
        owner = new Handler(thread.getLooper());
        owner.post(() -> {
            try {
                output = new FrameOutputs(window);
                Log.i(TAG, "event=renderer api=" + glGetString(GL_VERSION) + " renderer=" + glGetString(GL_RENDERER));
                status.accept("Ready");
            } catch (RuntimeException error) {
                Log.e(TAG, "event=surface_failed", error);
                status.accept("Preview unavailable");
            }
        });
    }

    void start(String mode) { owner.post(() -> begin(mode)); }
    void stop() { owner.post(() -> end("stop_input")); }
    void stopRecording() { owner.post(() -> {
        Session session = current;
        if (session != null && session.recorder != null) {
            try {
                finishRecording(session, "requested");
            } catch (IOException | RuntimeException error) {
                fail(session, error);
            }
        }
    }); }

    void resize(int width, int height) {
        owner.post(() -> { this.width = width; this.height = height; });
    }

    void setPreview(boolean enable) {
        owner.post(() -> {
            preview = enable;
            emit(current, "preview_switch", "enabled=" + enable);
        });
    }

    private void begin(String mode) {
        if (closing.get()) return;
        end("switch");
        if (output == null) return;
        try {
            Session session = new Session(++generation, mode, output.externalTexture());
            current = session;
            session.texture.setOnFrameAvailableListener(ignored -> frame(session), owner);
            if (!session.readback()) {
                session.recorder = new VideoRecorder(recording(mode));
                session.encoderWindow = output.window(session.recorder.surface());
            }
            if (mode.equals("camera")) openCamera(session);
            else openVideo(session);
            owner.postDelayed(() -> {
                if (current == session) {
                    if (session.sourceFrames == 0 || session.recorder != null || session.decoder != null) {
                        fail(session, new IllegalStateException("input or recording timeout"));
                    } else end("camera_preview_limit");
                }
            }, 15_000);
        } catch (IOException | CameraAccessException | RuntimeException error) {
            fail(current, error);
        }
    }

    @SuppressLint("MissingPermission") // Activity checks runtime permission before asking for camera.
    private void openCamera(Session session) throws CameraAccessException {
        CameraManager cameras = context.getSystemService(CameraManager.class);
        String[] ids = cameras.getCameraIdList();
        if (ids.length == 0) throw new IllegalStateException("no Camera2 input");
        String id = ids[0];
        for (String candidate : ids) {
            Integer facing = cameras.getCameraCharacteristics(candidate).get(CameraCharacteristics.LENS_FACING);
            if (facing != null && facing == CameraCharacteristics.LENS_FACING_BACK) {
                id = candidate;
                break;
            }
        }
        CameraCharacteristics characteristics = cameras.getCameraCharacteristics(id);
        android.hardware.camera2.params.StreamConfigurationMap map =
                characteristics.get(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP);
        if (map == null) throw new IllegalStateException("camera has no stream configuration");
        Size[] sizes = map.getOutputSizes(SurfaceTexture.class);
        if (sizes == null) throw new IllegalStateException("camera has no SurfaceTexture output");
        Size size = Arrays.stream(sizes).min(Comparator.comparingInt(value ->
                Math.abs(value.getWidth() - 320) + Math.abs(value.getHeight() - 240))).orElseThrow();
        session.texture.setDefaultBufferSize(size.getWidth(), size.getHeight());
        emit(session, "camera_input", "id=" + id + " size=" + size
                + " orientation=" + characteristics.get(CameraCharacteristics.SENSOR_ORIENTATION)
                + " timestamp_source=" + characteristics.get(CameraCharacteristics.SENSOR_INFO_TIMESTAMP_SOURCE));
        cameras.openCamera(id, new CameraDevice.StateCallback() {
            @Override public void onOpened(CameraDevice camera) {
                if (current != session) { camera.close(); return; }
                session.camera = camera;
                try {
                    camera.createCaptureSession(List.of(session.input), new CameraCaptureSession.StateCallback() {
                        @Override public void onConfigured(CameraCaptureSession capture) {
                            if (current != session) { capture.close(); return; }
                            session.cameraSession = capture;
                            try {
                                CaptureRequest.Builder request = camera.createCaptureRequest(CameraDevice.TEMPLATE_PREVIEW);
                                request.addTarget(session.input);
                                capture.setRepeatingRequest(request.build(), null, owner);
                            } catch (CameraAccessException | RuntimeException error) { fail(session, error); }
                        }

                        @Override public void onConfigureFailed(CameraCaptureSession capture) {
                            capture.close();
                            if (current == session) fail(session, new IllegalStateException("camera configuration failed"));
                        }
                    }, owner);
                } catch (CameraAccessException | RuntimeException error) { fail(session, error); }
            }

            @Override public void onDisconnected(CameraDevice camera) { onError(camera, -1); }

            @Override public void onError(CameraDevice camera, int code) {
                camera.close();
                if (current == session) fail(session, new IllegalStateException("camera error " + code));
            }
        }, owner);
    }

    private void openVideo(Session session) throws IOException {
        File file = session.readback() ? recording(session.mode.substring(5)) : null;
        try (AssetFileDescriptor asset = file == null ? context.getAssets().openFd("fixture.mp4") : null) {
            session.decoder = new DecoderInput(owner, asset, file, session.mode.equals("seek") ? 1_000_000 : 0,
                    session.input, () -> {
                        if (current == session) {
                            emit(session, "decoder_eos", "frames=" + session.sourceFrames);
                            end("decoder_eos");
                        }
                    }, error -> fail(session, error));
        }
        emit(session, "decoder_input", "selected_us=" + session.decoder.selectedUs()
                + " format=" + session.decoder.format());
        session.decoder.start();
    }

    private void frame(Session session) {
        if (current != session) return;
        try {
            output.park();
            session.texture.updateTexImage();
            session.texture.getTransformMatrix(session.transform);
            long ns = session.texture.getTimestamp();
            session.sourceFrames++;
            if (session.sourceFrames == 1) {
                int dataSpace = Build.VERSION.SDK_INT >= 33 ? session.texture.getDataSpace() : 0;
                emit(session, "source_frame", "t_ns=" + ns + " dataspace=" + dataSpace
                        + " transform=" + Arrays.toString(session.transform));
            }
            int marker = session.readback() ? -1
                    : session.recorder == null ? session.sourceFrames : session.recorder.submitted();
            if (preview) {
                boolean sample = session.previewFrames == 0;
                String color = output.preview(session.textureName, session.transform, marker, width, height,
                        sample, session.readback());
                session.previewFrames++;
                if (sample) emit(session, "preview_sample", "rgba=" + color);
            }
            if (session.recorder != null) {
                long ptsUs = session.clock.offer(ns);
                if (ptsUs < 0) {
                    session.rejectedTimestamps++;
                    emit(session, "timestamp_rejected", "source_ns=" + ns);
                } else if (session.recorder.canSubmit(session.mode.equals("pressure") && session.sourceFrames <= 4)) {
                    output.encode(session.encoderWindow, session.textureName, session.transform, marker,
                            VideoRecorder.WIDTH, VideoRecorder.HEIGHT, ptsUs);
                    session.recorder.submittedFrame();
                    emit(session, "frame_encoded", "marker=" + marker + " pts_us=" + ptsUs + " source_ns=" + ns
                            + " preview=" + preview);
                } else {
                    session.dropped++;
                    emit(session, "backpressure_drop", "source_ns=" + ns);
                }
                if (session.mode.equals("camera") && session.recorder.submitted() >= CAMERA_RECORDING_FRAMES) {
                    finishRecording(session, "camera_limit");
                }
            }
            if (session.decoder != null) session.decoder.frameConsumed();
        } catch (IOException | RuntimeException error) {
            fail(session, error);
        }
    }

    private File recording(String mode) { return new File(context.getFilesDir(), mode + ".mp4"); }

    private void finishRecording(Session session, String reason) throws IOException {
        VideoRecorder recorder = session.recorder;
        boolean eos = recorder.finish();
        emit(session, "recording_finalized", "file=" + recording(session.mode).getName()
                + " reason=" + reason + " frames=" + recorder.written() + " encoder_eos=" + eos
                + " dropped=" + session.dropped + " rejected_timestamps=" + session.rejectedTimestamps);
        closeRecording(session);
        status.accept("Saved " + session.mode);
    }

    private void closeRecording(Session session) {
        EGLSurface window = session.encoderWindow;
        VideoRecorder recorder = session.recorder;
        session.encoderWindow = null;
        session.recorder = null;
        Cleanup.all(
                () -> { if (window != null) output.destroyWindow(window); },
                () -> { if (recorder != null) recorder.close(); });
    }

    private void end(String reason) {
        Session session = current;
        if (session == null) return;
        Exception failure = null;
        if (session.recorder != null) {
            try {
                finishRecording(session, reason);
            } catch (IOException | RuntimeException error) {
                failure = error;
            }
        }
        if (failure != null) {
            Cleanup.preserving(failure, () -> release(session, reason));
            Log.e(TAG, "event=recording_failed mode=" + session.mode, failure);
            status.accept("Recording failed");
            return;
        }
        try {
            release(session, reason);
        } catch (RuntimeException error) {
            Log.e(TAG, "event=pipeline_cleanup_failed mode=" + session.mode, error);
            status.accept("Input cleanup failed");
            return;
        }
        if (session.readback() && reason.equals("decoder_eos")) status.accept("Readback complete " + session.mode);
    }

    private void fail(Session session, Exception error) {
        if (session != current) return;
        if (session != null) Cleanup.preserving(error, () -> release(session, "failure"));
        Log.e(TAG, "event=pipeline_failed mode=" + (session == null ? "-" : session.mode), error);
        status.accept("Failed " + (session == null ? "pipeline" : session.mode));
    }

    private void release(Session session, String reason) {
        current = null;
        CameraCaptureSession capture = session.cameraSession;
        CameraDevice camera = session.camera;
        DecoderInput decoder = session.decoder;
        session.cameraSession = null;
        session.camera = null;
        session.decoder = null;
        Cleanup.all(
                () -> session.texture.setOnFrameAvailableListener(null),
                () -> { if (capture != null) capture.close(); },
                () -> { if (camera != null) camera.close(); },
                () -> { if (decoder != null) decoder.close(); },
                () -> closeRecording(session),
                session.input::release,
                () -> output.releaseInput(session.texture, session.textureName),
                () -> emit(session, "input_stopped", "reason=" + reason + " source_frames=" + session.sourceFrames
                        + " preview_frames=" + session.previewFrames));
    }

    void close() {
        if (!closing.compareAndSet(false, true)) return;
        CountDownLatch done = new CountDownLatch(1);
        if (!owner.post(() -> {
            try {
                Cleanup.all(
                        () -> end("surface_destroyed"),
                        () -> {
                            FrameOutputs frames = output;
                            output = null;
                            if (frames != null) frames.close();
                        },
                        thread::quitSafely);
            } catch (RuntimeException error) {
                Log.e(TAG, "event=surface_cleanup_failed", error);
            } finally {
                done.countDown();
            }
        })) {
            Log.e(TAG, "event=surface_cleanup_failed owner already stopped");
            thread.quitSafely();
            return;
        }
        try {
            if (!done.await(5, TimeUnit.SECONDS)) Log.e(TAG, "event=surface_release_timeout");
        } catch (InterruptedException error) {
            Thread.currentThread().interrupt();
        }
    }

    private static void emit(Session session, String event, String details) {
        String key = session == null ? "" : " mode=" + session.mode + " generation=" + session.generation;
        Log.i(TAG, "event=" + event + key + " " + details);
    }
}
