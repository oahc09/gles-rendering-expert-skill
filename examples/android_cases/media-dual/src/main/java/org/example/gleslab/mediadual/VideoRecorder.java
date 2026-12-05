package org.example.gleslab.mediadual;

import android.media.MediaCodec;
import android.media.MediaCodecInfo;
import android.media.MediaFormat;
import android.media.MediaMuxer;
import android.os.SystemClock;
import android.view.Surface;

import java.io.File;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;

final class VideoRecorder implements AutoCloseable {
    static final int WIDTH = 320;
    static final int HEIGHT = 240;
    private static final int MAX_PENDING = 8;
    private final MediaCodec.BufferInfo info = new MediaCodec.BufferInfo();
    private final File target;
    private final File temporary;
    private MediaCodec codec;
    private Surface surface;
    private MediaMuxer muxer;
    private int track = -1;
    private int submitted;
    private int written;
    private long previousUs = -1;
    private boolean eos;

    VideoRecorder(File target) throws IOException {
        this.target = target;
        temporary = File.createTempFile(target.getName(), ".partial", target.getParentFile());
        try {
            MediaFormat format = MediaFormat.createVideoFormat(MediaFormat.MIMETYPE_VIDEO_AVC, WIDTH, HEIGHT);
            format.setInteger(MediaFormat.KEY_COLOR_FORMAT, MediaCodecInfo.CodecCapabilities.COLOR_FormatSurface);
            format.setInteger(MediaFormat.KEY_FRAME_RATE, 30);
            format.setInteger(MediaFormat.KEY_BIT_RATE, 1_000_000);
            format.setInteger(MediaFormat.KEY_I_FRAME_INTERVAL, 1);
            format.setInteger(MediaFormat.KEY_COLOR_STANDARD, MediaFormat.COLOR_STANDARD_BT709);
            format.setInteger(MediaFormat.KEY_COLOR_RANGE, MediaFormat.COLOR_RANGE_LIMITED);
            format.setInteger(MediaFormat.KEY_COLOR_TRANSFER, MediaFormat.COLOR_TRANSFER_SDR_VIDEO);
            codec = MediaCodec.createEncoderByType(MediaFormat.MIMETYPE_VIDEO_AVC);
            codec.configure(format, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE);
            surface = codec.createInputSurface();
            codec.start();
            muxer = new MediaMuxer(temporary.getAbsolutePath(), MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4);
        } catch (IOException | RuntimeException error) {
            Cleanup.preserving(error, this::close);
            throw error;
        }
    }

    Surface surface() { return surface; }
    int submitted() { return submitted; }
    int written() { return written; }
    void submittedFrame() { submitted++; }

    boolean canSubmit(boolean holdDrain) {
        // The replay can hold one real pending frame while it exercises the preview-only path.
        if (!holdDrain) drain(0);
        int limit = holdDrain ? 1 : MAX_PENDING;
        return submitted - written < limit;
    }

    boolean finish() throws IOException {
        codec.signalEndOfInputStream();
        long end = SystemClock.elapsedRealtime() + 3500;
        while (!eos && SystemClock.elapsedRealtime() < end) drain(10_000);
        if (!eos || track < 0 || written == 0 || written != submitted) {
            throw new IllegalStateException("incomplete encoder EOS submitted=" + submitted + " written=" + written);
        }
        muxer.stop();
        MediaMuxer finished = muxer;
        muxer = null;
        finished.release();
        Files.move(temporary.toPath(), target.toPath(), StandardCopyOption.REPLACE_EXISTING);
        return eos;
    }

    private void drain(long timeoutUs) {
        while (!eos) {
            int index = codec.dequeueOutputBuffer(info, timeoutUs);
            if (index == MediaCodec.INFO_TRY_AGAIN_LATER) return;
            if (index == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) {
                if (track >= 0) throw new IllegalStateException("encoder format changed twice");
                track = muxer.addTrack(codec.getOutputFormat());
                muxer.start();
            } else if (index >= 0) {
                try {
                    if (info.size > 0 && (info.flags & MediaCodec.BUFFER_FLAG_CODEC_CONFIG) == 0) {
                        if (track < 0 || info.presentationTimeUs <= previousUs) {
                            throw new IllegalStateException("invalid encoded sample order");
                        }
                        ByteBuffer bytes = codec.getOutputBuffer(index);
                        bytes.position(info.offset);
                        bytes.limit(info.offset + info.size);
                        muxer.writeSampleData(track, bytes, info);
                        previousUs = info.presentationTimeUs;
                        written++;
                    }
                    eos = (info.flags & MediaCodec.BUFFER_FLAG_END_OF_STREAM) != 0;
                } finally {
                    codec.releaseOutputBuffer(index, false);
                }
            }
            timeoutUs = 0;
        }
    }

    @Override public void close() {
        MediaCodec oldCodec = codec;
        Surface oldSurface = surface;
        MediaMuxer oldMuxer = muxer;
        codec = null;
        surface = null;
        muxer = null;
        Cleanup.all(
                () -> { if (oldCodec != null) oldCodec.release(); },
                () -> { if (oldSurface != null) oldSurface.release(); },
                () -> { if (oldMuxer != null) oldMuxer.release(); },
                () -> temporary.delete()); // Only this recorder's private partial file.
    }
}
