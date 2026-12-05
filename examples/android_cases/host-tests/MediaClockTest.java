package org.example.gleslab.mediadual;

public final class MediaClockTest {
    public static void main(String[] args) {
        MediaClock camera = new MediaClock();
        expect(-1, camera.offer(-1));
        expect(0, camera.offer(5_000_000_000L));
        expect(-1, camera.offer(5_000_000_500L));
        expect(33_333, camera.offer(5_033_333_333L));
        expect(-1, camera.offer(5_033_333_333L));
        expect(-1, camera.offer(4_999_999_000L));
        expect(100_000, camera.offer(5_100_000_000L));
        MediaClock seek = new MediaClock();
        expect(0, seek.offer(1_000_000_000L));
        expect(41_666, seek.offer(1_041_666_000L));
    }

    private static void expect(long expected, long actual) {
        if (expected != actual) throw new AssertionError("expected=" + expected + " actual=" + actual);
    }
}
