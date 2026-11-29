package org.example.gleslab.resourceswitch;

import java.io.IOException;
import java.nio.charset.StandardCharsets;

/** Decoder for the finite single-run RGBA fixtures. It has no Android dependency. */
record ResourceAsset(int width, int height, byte[] rgba, int red, int green, int blue, int alpha) {
    static final int MAX_DECODED_BYTES = 4096;

    record Run(int width, int height, int count, int[] colors) {}

    static Run parse(byte[] raw) throws IOException {
        String[] fields = new String(raw, StandardCharsets.US_ASCII).trim().split("\\s+");
        if (fields.length != 7) throw new IOException("invalid RGBA run");
        int width = Integer.parseInt(fields[0]), height = Integer.parseInt(fields[1]);
        int count = Integer.parseInt(fields[2]);
        if (width <= 0 || height <= 0 || (long)width * height != count) throw new IOException("invalid dimensions");
        int[] colors = new int[4];
        for (int i = 0; i < colors.length; i++) {
            colors[i] = Integer.parseInt(fields[i + 3]);
            if (colors[i] < 0 || colors[i] > 255) throw new IOException("invalid color channel");
        }
        return new Run(width, height, count, colors);
    }

    static ResourceAsset decode(Run run) throws IOException {
        if (4L * run.count() > MAX_DECODED_BYTES) throw new IOException("decoded byte budget");
        byte[] rgba = new byte[run.count() * 4];
        int[] colors = run.colors();
        for (int i = 0; i < rgba.length; i++) rgba[i] = (byte)colors[i % 4];
        return new ResourceAsset(run.width(), run.height(), rgba, colors[0], colors[1], colors[2], colors[3]);
    }
}
