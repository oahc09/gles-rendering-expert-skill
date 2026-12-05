package org.example.gleslab.mediadual;

/** Run independent release steps without losing the original failure. */
final class Cleanup {
    private Cleanup() {}

    static void all(Runnable... steps) {
        RuntimeException first = null;
        for (Runnable step : steps) {
            try {
                step.run();
            } catch (RuntimeException failure) {
                if (first == null) first = failure;
                else if (first != failure) first.addSuppressed(failure);
            }
        }
        if (first != null) throw first;
    }

    static void preserving(Exception primary, Runnable cleanup) {
        try {
            cleanup.run();
        } catch (RuntimeException failure) {
            if (primary != failure) primary.addSuppressed(failure);
        }
    }
}
