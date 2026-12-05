package org.example.gleslab.mediadual;

/** Map a single input clock to the recording timeline, without inventing timestamps. */
final class MediaClock {
    private long originNs = -1;
    private long previousUs = -1;

    long offer(long sourceNs) {
        if (sourceNs < 0) return -1;
        if (originNs < 0) originNs = sourceNs;
        long elapsed = sourceNs - originNs;
        if (elapsed < 0) return -1;
        long ptsUs = elapsed / 1_000;
        if (ptsUs <= previousUs) return -1;
        previousUs = ptsUs;
        return ptsUs;
    }
}
