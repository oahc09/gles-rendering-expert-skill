package org.example.gleslab.mediadual;

import android.Manifest;
import android.app.Activity;
import android.content.pm.PackageManager;
import android.os.Bundle;
import android.view.SurfaceHolder;
import android.view.SurfaceView;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;

public final class MediaDualActivity extends Activity implements SurfaceHolder.Callback {
    private DualPipeline pipeline;
    private TextView status;
    private boolean preview = true;

    @Override protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        LinearLayout layout = new LinearLayout(this);
        layout.setOrientation(LinearLayout.VERTICAL);
        layout.setFitsSystemWindows(true);
        status = new TextView(this);
        status.setText("Waiting for preview surface");
        layout.addView(status);
        SurfaceView view = new SurfaceView(this);
        view.getHolder().addCallback(this);
        layout.addView(view, new LinearLayout.LayoutParams(-1, 0, 1));
        row(layout, "Camera", this::openCamera, "Video", () -> start("video"));
        row(layout, "Read camera", () -> start("read-camera"), "Read video", () -> start("read-video"));
        row(layout, "Seek video", () -> start("seek"), "Preview toggle", () -> {
            preview = !preview;
            if (pipeline != null) pipeline.setPreview(preview);
        });
        row(layout, "Stop recording", () -> {
            if (pipeline != null) pipeline.stopRecording();
        }, "Stop input", () -> {
            if (pipeline != null) pipeline.stop();
        });
        button(layout, "Test backpressure", () -> start("pressure"));
        setContentView(layout);
    }

    private void row(LinearLayout root, String left, Runnable first, String right, Runnable second) {
        LinearLayout row = new LinearLayout(this);
        button(row, left, first);
        button(row, right, second);
        root.addView(row);
    }

    private void button(LinearLayout row, String label, Runnable action) {
        Button button = new Button(this);
        button.setText(label);
        button.setOnClickListener(ignored -> action.run());
        row.addView(button, row.getOrientation() == LinearLayout.VERTICAL
                ? new LinearLayout.LayoutParams(-1, -2)
                : new LinearLayout.LayoutParams(0, -2, 1));
    }

    private void start(String name) {
        if (pipeline != null) pipeline.start(name);
    }

    private void openCamera() {
        if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
            start("camera");
        } else {
            requestPermissions(new String[]{Manifest.permission.CAMERA}, 5);
        }
    }

    @Override public void onRequestPermissionsResult(int code, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(code, permissions, results);
        if (code == 5 && results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED) start("camera");
    }

    @Override public void surfaceCreated(SurfaceHolder holder) {}

    @Override public void surfaceChanged(SurfaceHolder holder, int format, int width, int height) {
        if (width <= 0 || height <= 0) return;
        if (pipeline == null) {
            pipeline = new DualPipeline(this, holder.getSurface(), width, height,
                    message -> runOnUiThread(() -> status.setText(message)));
            pipeline.setPreview(preview);
        } else {
            pipeline.resize(width, height);
        }
    }

    @Override public void surfaceDestroyed(SurfaceHolder holder) {
        if (pipeline != null) {
            pipeline.close();
            pipeline = null;
        }
    }

    @Override protected void onPause() {
        if (pipeline != null) pipeline.stop();
        super.onPause();
    }
}
