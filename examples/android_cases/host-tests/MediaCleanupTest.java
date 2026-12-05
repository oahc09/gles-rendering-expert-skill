package org.example.gleslab.mediadual;

import java.io.IOException;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CountDownLatch;

public final class MediaCleanupTest {
    private static void check(boolean condition, String message) {
        if (!condition) throw new AssertionError(message);
    }

    public static void main(String[] args) {
        List<String> attempted = new ArrayList<>();
        RuntimeException eglPark = new IllegalStateException("EGL_CONTEXT_LOST");
        RuntimeException eglDestroy = new IllegalStateException("EGL_BAD_SURFACE");
        RuntimeException codecRelease = new IllegalStateException("codec release");
        IOException original = new IOException("decoder failed before teardown");

        // Mirror the ownership boundaries of release -> closeRecording ->
        // destroyWindow. A failing park must not prevent destroy, nor can an
        // encoder cleanup failure suppress input Surface / SurfaceTexture release.
        Cleanup.preserving(original, () -> Cleanup.all(
                () -> attempted.add("detach-listener"),
                () -> Cleanup.all(
                        () -> Cleanup.all(
                                () -> { attempted.add("park"); throw eglPark; },
                                () -> { attempted.add("destroy-window"); throw eglDestroy; }),
                        () -> Cleanup.all(
                                () -> { attempted.add("release-codec"); throw codecRelease; },
                                () -> attempted.add("release-encoder-surface"),
                                () -> attempted.add("release-muxer"))),
                () -> attempted.add("release-input-surface"),
                () -> attempted.add("release-input-texture")));

        check(attempted.equals(List.of("detach-listener", "park", "destroy-window", "release-codec",
                "release-encoder-surface", "release-muxer", "release-input-surface", "release-input-texture")),
                "a release step was skipped");
        check(original.getSuppressed().length == 1 && original.getSuppressed()[0] == eglPark,
                "teardown must be secondary to original failure");
        check(List.of(eglPark.getSuppressed()).equals(List.of(eglDestroy, codecRelease)),
                "each secondary fault is retained");

        RuntimeException outputFailure = new IllegalStateException("EGL release");
        CountDownLatch done = new CountDownLatch(1);
        boolean[] quit = {false};
        try {
            Cleanup.all(() -> { throw outputFailure; }, () -> quit[0] = true);
            throw new AssertionError("cleanup failure not reported");
        } catch (RuntimeException reported) {
            check(reported == outputFailure, "first teardown fault changed");
        } finally {
            done.countDown();
        }
        check(quit[0] && done.getCount() == 0, "failed cleanup must still quit and notify");
    }
}
