package org.example.gleslab.mediadual;

import android.content.res.AssetFileDescriptor;
import android.media.MediaCodec;
import android.media.MediaExtractor;
import android.media.MediaFormat;
import android.os.Handler;
import android.view.Surface;

import java.io.File;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.util.function.Consumer;

/** Feed one decoded image at a time. The GL consumer acknowledges it before pumping again. */
final class DecoderInput implements AutoCloseable {
    private final Handler owner;
    private final Runnable end;
    private final Consumer<RuntimeException> error;
    private final MediaExtractor extractor = new MediaExtractor();
    private final MediaCodec.BufferInfo info = new MediaCodec.BufferInfo();
    private final Runnable pump = this::pump;
    private MediaCodec codec;
    private MediaFormat format;
    private boolean inputEos;
    private boolean outputEos;
    private boolean closed;
    private long selectedUs;

    DecoderInput(Handler owner, AssetFileDescriptor asset, File file, long seekUs, Surface surface,
                 Runnable end, Consumer<RuntimeException> error) throws IOException {
        this.owner = owner;
        this.end = end;
        this.error = error;
        try {
            if (asset != null) extractor.setDataSource(asset.getFileDescriptor(), asset.getStartOffset(), asset.getLength());
            else extractor.setDataSource(file.getAbsolutePath());
            for (int i = 0; i < extractor.getTrackCount(); i++) {
                MediaFormat candidate = extractor.getTrackFormat(i);
                String mime = candidate.getString(MediaFormat.KEY_MIME);
                if (mime != null && mime.startsWith("video/")) {
                    format = candidate;
                    extractor.selectTrack(i);
                    break;
                }
            }
            if (format == null) throw new IOException("no video track");
            if (seekUs > 0) extractor.seekTo(seekUs, MediaExtractor.SEEK_TO_NEXT_SYNC);
            selectedUs = extractor.getSampleTime();
            codec = MediaCodec.createDecoderByType(format.getString(MediaFormat.KEY_MIME));
            codec.configure(format, surface, null, 0);
            codec.start();
        } catch (IOException | RuntimeException failure) {
            Cleanup.preserving(failure, this::close);
            throw failure;
        }
    }

    MediaFormat format() { return format; }
    long selectedUs() { return selectedUs; }
    void start() { owner.post(pump); }

    void frameConsumed() {
        if (outputEos) owner.post(end);
        else owner.postDelayed(pump, 30);
    }

    private void pump() {
        if (closed) return;
        try {
            if (!inputEos) {
                int index = codec.dequeueInputBuffer(0);
                if (index >= 0) {
                    ByteBuffer buffer = codec.getInputBuffer(index);
                    buffer.clear();
                    int size = extractor.readSampleData(buffer, 0);
                    if (size < 0) {
                        codec.queueInputBuffer(index, 0, 0, 0, MediaCodec.BUFFER_FLAG_END_OF_STREAM);
                        inputEos = true;
                    } else {
                        codec.queueInputBuffer(index, 0, size, extractor.getSampleTime(), 0);
                        extractor.advance();
                    }
                }
            }
            int index = codec.dequeueOutputBuffer(info, 0);
            if (index >= 0) {
                boolean render = info.size > 0;
                outputEos = (info.flags & MediaCodec.BUFFER_FLAG_END_OF_STREAM) != 0;
                codec.releaseOutputBuffer(index, render);
                if (render) return; // SurfaceTexture callback resumes the pump.
                if (outputEos) {
                    end.run();
                    return;
                }
            }
            owner.postDelayed(pump, 3);
        } catch (RuntimeException failure) {
            error.accept(failure);
        }
    }

    @Override public void close() {
        if (closed) return;
        closed = true;
        MediaCodec oldCodec = codec;
        codec = null;
        Cleanup.all(() -> owner.removeCallbacks(pump),
                () -> { if (oldCodec != null) oldCodec.release(); },
                extractor::release);
    }
}
