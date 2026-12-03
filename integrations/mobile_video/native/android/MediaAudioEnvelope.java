package io.github.ispaure.commonutils;

import android.media.AudioFormat;
import android.media.MediaCodec;
import android.media.MediaExtractor;
import android.media.MediaFormat;
import android.os.SystemClock;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.Arrays;

/** Bounded, silent PCM analysis. No audio is sent to a playback device. */
public final class MediaAudioEnvelope {
    private final float[] energy;
    private final int[] counts;
    private final int rate;
    private int length;

    private MediaAudioEnvelope(int rate, int limit) {
        this.rate = rate;
        energy = new float[rate * limit];
        counts = new int[energy.length];
    }

    private void append(ByteBuffer source, int offset, int bytes, long timestamp, MediaFormat format) {
        int sampleRate = format.getInteger(MediaFormat.KEY_SAMPLE_RATE);
        int channels = format.getInteger(MediaFormat.KEY_CHANNEL_COUNT);
        int encoding = format.containsKey(MediaFormat.KEY_PCM_ENCODING)
            ? format.getInteger(MediaFormat.KEY_PCM_ENCODING) : AudioFormat.ENCODING_PCM_16BIT;
        int width;
        switch (encoding) {
            case AudioFormat.ENCODING_PCM_8BIT: width = 1; break;
            case AudioFormat.ENCODING_PCM_16BIT: width = 2; break;
            case AudioFormat.ENCODING_PCM_FLOAT: width = 4; break;
            default: return;
        }
        if (channels <= 0 || sampleRate <= 0) return;
        ByteBuffer data = source.duplicate().order(ByteOrder.nativeOrder());
        int frameBytes = channels * width;
        double origin = timestamp * (rate / 1000000.);
        double step = (double) rate / sampleRate;
        for (int frame = 0; frame < bytes / frameBytes; frame += 4) {
            int bin = (int) Math.floor(origin + frame * step);
            if (bin < 0 || bin >= energy.length) continue;
            for (int channel = 0; channel < channels; channel++) {
                int index = offset + frame * frameBytes + channel * width;
                float sample;
                if (width == 2) sample = data.getShort(index) / 32768f;
                else if (width == 1) sample = ((data.get(index) & 255) - 128) / 128f;
                else sample = data.getFloat(index);
                energy[bin] += sample * sample;
                counts[bin]++;
            }
            length = Math.max(length, bin + 1);
        }
    }

    private float[] levels() {
        for (int i = 0; i < length; i++)
            energy[i] = counts[i] == 0 ? 0 : (float) Math.sqrt(energy[i] / counts[i]);
        return Arrays.copyOf(energy, length);
    }

    public static float[] read(String path, int rate, int limit) throws IOException {
        MediaExtractor extractor = new MediaExtractor();
        MediaCodec decoder = null;
        try {
            extractor.setDataSource(path);
            MediaFormat format = null;
            String mime = null;
            for (int i = 0; i < extractor.getTrackCount(); i++) {
                MediaFormat track = extractor.getTrackFormat(i);
                String type = track.getString(MediaFormat.KEY_MIME);
                if (type != null && type.startsWith("audio/")) {
                    extractor.selectTrack(i);
                    format = track;
                    mime = type;
                    break;
                }
            }
            if (format == null) return new float[0];
            MediaAudioEnvelope result = new MediaAudioEnvelope(rate, limit);
            long end = limit * 1000000L;
            long deadline = SystemClock.elapsedRealtime() + 18000;
            if ("audio/raw".equals(mime)) {
                ByteBuffer data = ByteBuffer.allocateDirect(262144);
                while (extractor.getSampleTrackIndex() >= 0 && extractor.getSampleTime() < end
                        && SystemClock.elapsedRealtime() < deadline) {
                    data.clear();
                    int count = extractor.readSampleData(data, 0);
                    if (count < 0) break;
                    result.append(data, 0, count, extractor.getSampleTime(), format);
                    extractor.advance();
                }
                return result.levels();
            }
            decoder = MediaCodec.createDecoderByType(mime);
            decoder.configure(format, null, null, 0);
            decoder.start();
            MediaCodec.BufferInfo info = new MediaCodec.BufferInfo();
            boolean inputsDone = false;
            MediaFormat outputFormat = null;
            while (SystemClock.elapsedRealtime() < deadline) {
                int input = inputsDone ? -1 : decoder.dequeueInputBuffer(4000);
                if (input >= 0) {
                    long time = extractor.getSampleTime();
                    if ((extractor.getSampleFlags() & MediaExtractor.SAMPLE_FLAG_ENCRYPTED) != 0
                            && extractor.getSampleTrackIndex() >= 0) return new float[0];
                    int size = extractor.getSampleTrackIndex() < 0 || time >= end ? -1
                        : extractor.readSampleData(decoder.getInputBuffer(input), 0);
                    if (size >= 0) {
                        decoder.queueInputBuffer(input, 0, size, time, 0);
                        extractor.advance();
                    } else {
                        decoder.queueInputBuffer(input, 0, 0, 0, MediaCodec.BUFFER_FLAG_END_OF_STREAM);
                        inputsDone = true;
                    }
                }
                int index = decoder.dequeueOutputBuffer(info, 4000);
                if (index == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) outputFormat = decoder.getOutputFormat();
                if (index >= 0) {
                    try {
                        if (info.size > 0 && (info.flags & MediaCodec.BUFFER_FLAG_CODEC_CONFIG) == 0) {
                            if (outputFormat == null) outputFormat = decoder.getOutputFormat(index);
                            result.append(decoder.getOutputBuffer(index), info.offset, info.size,
                                          info.presentationTimeUs, outputFormat);
                        }
                    } finally {
                        decoder.releaseOutputBuffer(index, false);
                    }
                    if ((info.flags & MediaCodec.BUFFER_FLAG_END_OF_STREAM) != 0) break;
                }
            }
            return result.levels();
        } finally {
            try {
                if (decoder != null) decoder.release();
            } finally {
                extractor.release();
            }
        }
    }
}
