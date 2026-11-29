package org.example.gleslab.resourceswitch;

import android.app.Activity;
import android.opengl.GLSurfaceView;
import android.os.Bundle;
import android.os.SystemClock;
import android.util.Log;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.util.Map;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;

public final class ResourceSwitchActivity extends Activity {
    static final String TAG = "G04Resource";
    private final ThreadPoolExecutor workers =
            new ThreadPoolExecutor(2, 2, 0, TimeUnit.MILLISECONDS, new ArrayBlockingQueue<>(2));
    private final Map<String, ResourceAsset> cache = new ConcurrentHashMap<>();
    private GLSurfaceView view;
    private ResourceRenderer renderer;
    private TextView status;
    private volatile long session;
    private volatile boolean active;
    private CountDownLatch held;

    record Request(long session, long context, long drawable, long sequence, String scene,
                   String file, boolean staleShader, CountDownLatch hold) {}

    static void trace(String event, Request request, String details) {
        String key = request == null ? "" : " req=" + request.sequence() + " scene=" + request.scene()
                + " session=" + request.session() + " context=" + request.context()
                + " drawable=" + request.drawable();
        Log.i(TAG, "t_ns=" + SystemClock.elapsedRealtimeNanos() + " event=" + event + key + " " + details);
    }

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setFitsSystemWindows(true);
        status = new TextView(this);
        status.setText("Waiting for GLES");
        root.addView(status);
        view = new GLSurfaceView(this);
        view.setEGLContextClientVersion(3);
        view.setEGLConfigChooser(8, 8, 8, 8, 0, 0);
        renderer = new ResourceRenderer(this);
        view.setRenderer(renderer);
        view.setRenderMode(GLSurfaceView.RENDERMODE_WHEN_DIRTY);
        root.addView(view, new LinearLayout.LayoutParams(-1, 0, 1));
        row(root, "Race A / B", () -> heldScenario("race", hold -> issue("B", "blue", false, null)),
                "Warm B", () -> start("B", "blue", false));
        row(root, "Shared B", () -> start("shared-B", "blue", false),
                "Stale shader", () -> start("stale-shader", "blue", true));
        row(root, "Bad asset", () -> start("bad", "bad", false),
                "Over budget", () -> start("large", "large", false));
        row(root, "Cancel A", () -> heldScenario("cancel", hold -> {
                    enqueue(() -> renderer.cancel("user-cancel"));
                    hold.countDown();
                }),
                "Exit loading", () -> heldScenario("exit", hold -> finish()));
        setContentView(root);
    }

    private void row(LinearLayout root, String left, Runnable leftAction, String right, Runnable rightAction) {
        LinearLayout row = new LinearLayout(this);
        for (int i = 0; i < 2; i++) {
            Button button = new Button(this);
            button.setText(i == 0 ? left : right);
            Runnable action = i == 0 ? leftAction : rightAction;
            button.setOnClickListener(ignored -> action.run());
            row.addView(button, new LinearLayout.LayoutParams(0, -2, 1));
        }
        root.addView(row);
    }

    private interface HeldAction { void run(CountDownLatch hold); }

    private void heldScenario(String kind, HeldAction action) {
        releaseHold();
        CountDownLatch gate = new CountDownLatch(1);
        held = gate;
        issue("A-" + kind, "amber", false, new HeldLoad(gate, action));
    }

    private record HeldLoad(CountDownLatch gate, HeldAction whenHeld) {}

    private void releaseHold() {
        if (held != null) {
            held.countDown();
            held = null;
        }
    }

    private void start(String scene, String file, boolean stale) {
        releaseHold();
        issue(scene, file, stale, null);
    }

    private void issue(String scene, String file, boolean stale, HeldLoad hold) {
        long current = session;
        CountDownLatch requestGate = hold != null ? hold.gate() : (scene.equals("B") ? held : null);
        enqueue(() -> renderer.request(current, scene, file, stale, requestGate,
                request -> load(request, hold)));
    }

    void startCold(long requestSession) {
        runOnUiThread(() -> {
            if (isActive(requestSession)) start("cold-A", "amber", false);
        });
    }

    private void load(Request request, HeldLoad hold) {
        try {
            workers.execute(() -> {
                ResourceAsset decoded;
                try {
                    decoded = decode(request);
                    if (hold != null) {
                        trace("held", request, "");
                        runOnUiThread(() -> {
                            if (isActive(request.session()) && held == hold.gate()) {
                                hold.whenHeld().run(hold.gate());
                            }
                        });
                        if (!hold.gate().await(8, TimeUnit.SECONDS)) throw new IOException("fixture hold timeout");
                    }
                } catch (IOException | IllegalArgumentException error) {
                    finishLoad(request, null, error.getMessage());
                    return;
                } catch (InterruptedException interrupted) {
                    Thread.currentThread().interrupt();
                    trace("worker_interrupted", request, "");
                    return;
                }
                finishLoad(request, decoded, null);
            });
        } catch (RejectedExecutionException rejected) {
            finishLoad(request, null, "CPU queue budget");
        }
    }

    private void finishLoad(Request request, ResourceAsset decoded, String problem) {
        if (!isActive(request.session())) {
            trace("discard_session", request, "current_session=" + session);
            return;
        }
        enqueue(() -> renderer.completed(request, decoded, problem));
    }

    private ResourceAsset decode(Request request) throws IOException {
        ResourceAsset hit = cache.get(request.file());
        if (hit != null) {
            trace("decoded_cache_hit", request, "asset=" + request.file());
            return hit;
        }
        long start = SystemClock.elapsedRealtimeNanos();
        byte[] raw;
        try (InputStream input = getAssets().open(request.file() + ".rgba");
             ByteArrayOutputStream bytes = new ByteArrayOutputStream()) {
            byte[] block = new byte[64];
            for (int size; (size = input.read(block)) != -1;) {
                if (bytes.size() + size > 128) throw new IOException("encoded asset budget");
                bytes.write(block, 0, size);
            }
            raw = bytes.toByteArray();
        }
        trace("read", request, "bytes=" + raw.length + " ns=" + (SystemClock.elapsedRealtimeNanos()-start));
        start = SystemClock.elapsedRealtimeNanos();
        ResourceAsset.Run run = ResourceAsset.parse(raw);
        trace("parse", request, "width=" + run.width() + " height=" + run.height()
                + " ns=" + (SystemClock.elapsedRealtimeNanos()-start));
        start = SystemClock.elapsedRealtimeNanos();
        ResourceAsset value = ResourceAsset.decode(run);
        ResourceAsset existing = cache.putIfAbsent(request.file(), value);
        trace("decode", request, "bytes=" + value.rgba().length + " ns=" + (SystemClock.elapsedRealtimeNanos()-start));
        return existing == null ? value : existing;
    }

    void enqueue(Runnable action) {
        view.queueEvent(action);
        view.requestRender();
    }

    void scheduleRetirement() { view.requestRender(); }
    long session() { return session; }
    boolean isActive(long candidate) { return active && session == candidate; }

    void presented(Request request, String message, boolean success) {
        runOnUiThread(() -> {
            if (!isActive(request.session())) return;
            status.setText(message);
            if (request.scene().equals("B") && success && held == request.hold()) releaseHold();
        });
    }

    @Override protected void onResume() {
        super.onResume();
        session++;
        active = true;
        view.onResume();
    }

    @Override protected void onPause() {
        active = false;
        session++;
        trace("invalidate_session", null, "session=" + session);
        releaseHold();
        view.onPause();
        super.onPause();
    }

    @Override protected void onDestroy() {
        workers.shutdown();
        super.onDestroy();
    }
}
