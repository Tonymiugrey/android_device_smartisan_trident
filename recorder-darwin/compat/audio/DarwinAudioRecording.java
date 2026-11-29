// SPDX-License-Identifier: Apache-2.0
package com.smartisanos.screenrecorder.a15;

import android.content.Context;
import android.media.AudioAttributes;
import android.media.AudioFormat;
import android.media.AudioPlaybackCaptureConfiguration;
import android.media.AudioRecord;
import android.media.MediaCodec;
import android.media.MediaCodecInfo;
import android.media.MediaExtractor;
import android.media.MediaFormat;
import android.media.MediaMuxer;
import android.media.MediaRecorder;
import android.media.projection.MediaProjection;
import android.os.SystemClock;
import android.util.Log;

import java.io.File;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;
import java.util.function.BooleanSupplier;

/** AAC capture for one authorized recording. Video stays on the existing encoder. */
final class DarwinAudioRecording implements AutoCloseable {
    private static final String TAG = "DarwinAudioRecording";
    private static final int SAMPLE_RATE = 44100;
    private static final int PCM_ENCODING = AudioFormat.ENCODING_PCM_16BIT;
    private static final int CHUNK_BYTES = 4096;
    private static final long CODEC_WAIT_US = 10_000;
    private static final int MAX_VIDEO_SAMPLE = 16 * 1024 * 1024;

    private final File file;
    private final AudioRecord input;
    private final MediaCodec encoder;
    private final Thread worker;
    private final long startUs;
    private volatile boolean stopping;
    private volatile boolean discarded;
    private boolean finished;
    private int audioTrack = -1;
    private int packets;
    private long frames;

    static DarwinAudioRecording start(Context context, MediaProjection projection, boolean mic)
            throws IOException {
        File file = File.createTempFile("darwin-audio-", ".m4a", context.getCacheDir());
        AudioRecord input = null;
        MediaCodec encoder = null;
        try {
            final int min = AudioRecord.getMinBufferSize(SAMPLE_RATE,
                    AudioFormat.CHANNEL_IN_MONO, PCM_ENCODING);
            if (min <= 0) {
                throw new IOException("The recorder does not have a mono PCM input");
            }
            AudioRecord.Builder builder = new AudioRecord.Builder()
                    .setAudioFormat(new AudioFormat.Builder().setEncoding(PCM_ENCODING)
                            .setSampleRate(SAMPLE_RATE)
                            .setChannelMask(mic ? AudioFormat.CHANNEL_IN_MONO
                                    : AudioFormat.CHANNEL_OUT_MONO).build())
                    .setBufferSizeInBytes(Math.max(2 * min, CHUNK_BYTES));
            if (mic) {
                builder.setAudioSource(MediaRecorder.AudioSource.MIC);
            } else {
                builder.setAudioPlaybackCaptureConfig(
                        new AudioPlaybackCaptureConfiguration.Builder(projection)
                                .addMatchingUsage(AudioAttributes.USAGE_MEDIA)
                                .addMatchingUsage(AudioAttributes.USAGE_GAME)
                                .addMatchingUsage(AudioAttributes.USAGE_UNKNOWN).build());
            }
            input = builder.build();
            encoder = MediaCodec.createEncoderByType(MediaFormat.MIMETYPE_AUDIO_AAC);
            MediaFormat format = MediaFormat.createAudioFormat(
                    MediaFormat.MIMETYPE_AUDIO_AAC, SAMPLE_RATE, 1);
            format.setInteger(MediaFormat.KEY_AAC_PROFILE,
                    MediaCodecInfo.CodecProfileLevel.AACObjectLC);
            format.setInteger(MediaFormat.KEY_BIT_RATE, 128_000);
            encoder.configure(format, null, null, MediaCodec.CONFIGURE_FLAG_ENCODE);
            encoder.start();
            input.startRecording();
            if (input.getRecordingState() != AudioRecord.RECORDSTATE_RECORDING) {
                throw new IOException("AudioRecord did not start");
            }
            DarwinAudioRecording session = new DarwinAudioRecording(file, input, encoder);
            session.worker.start();
            return session;
        } catch (IOException | RuntimeException e) {
            if (input != null) {
                input.release();
            }
            if (encoder != null) {
                encoder.release();
            }
            file.delete();
            throw e;
        }
    }

    private DarwinAudioRecording(File file, AudioRecord input, MediaCodec encoder) {
        this.file = file;
        this.input = input;
        this.encoder = encoder;
        startUs = System.nanoTime() / 1000;
        worker = new Thread(this::capture, "Darwin recorder audio");
    }

    private void capture() {
        MediaMuxer muxer = null;
        try {
            muxer = new MediaMuxer(file.getPath(), MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4);
            final MediaCodec.BufferInfo output = new MediaCodec.BufferInfo();
            boolean inputEnded = false;
            long deadline = Long.MAX_VALUE;
            while (!discarded) {
                if (stopping && deadline == Long.MAX_VALUE) {
                    deadline = SystemClock.elapsedRealtime() + 2_000;
                }
                if (SystemClock.elapsedRealtime() >= deadline) {
                    throw new IOException("Audio encoder did not finish");
                }
                if (!inputEnded) {
                    final int index = encoder.dequeueInputBuffer(CODEC_WAIT_US);
                    if (index >= 0) {
                        final ByteBuffer data = encoder.getInputBuffer(index);
                        if (data == null) {
                            throw new IOException("Missing encoder input buffer");
                        }
                        data.clear();
                        final int size = stopping ? 0 : input.read(data,
                                Math.min(CHUNK_BYTES, data.capacity()), AudioRecord.READ_BLOCKING);
                        if (size < 0 && !stopping) {
                            throw new IOException("AudioRecord read failed: " + size);
                        }
                        final int bytes = Math.max(size, 0);
                        inputEnded = stopping && bytes == 0;
                        encoder.queueInputBuffer(index, 0, bytes, frames * 1_000_000 / SAMPLE_RATE,
                                inputEnded ? MediaCodec.BUFFER_FLAG_END_OF_STREAM : 0);
                        frames += bytes / 2;
                    }
                }
                final int index = encoder.dequeueOutputBuffer(output, CODEC_WAIT_US);
                if (index == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED) {
                    audioTrack = muxer.addTrack(encoder.getOutputFormat());
                    muxer.start();
                } else if (index >= 0) {
                    if (output.size > 0 && (output.flags & MediaCodec.BUFFER_FLAG_CODEC_CONFIG) == 0) {
                        muxer.writeSampleData(audioTrack, encoder.getOutputBuffer(index), output);
                        packets++;
                    }
                    encoder.releaseOutputBuffer(index, false);
                    if ((output.flags & MediaCodec.BUFFER_FLAG_END_OF_STREAM) != 0) {
                        muxer.stop();
                        finished = packets > 0;
                        return;
                    }
                }
            }
        } catch (IOException | RuntimeException e) {
            Log.w(TAG, "Audio capture failed", e);
        } finally {
            try {
                input.release();
            } finally {
                try {
                    encoder.release();
                } finally {
                    if (muxer != null) {
                        muxer.release();
                    }
                    if (!finished || discarded) {
                        file.delete();
                    }
                }
            }
        }
    }

    void stopInput() {
        stopping = true;
        try {
            input.stop();
        } catch (IllegalStateException finishedAlready) {
            // The worker also releases the input on a terminal capture error.
        }
    }

    void finishInto(File video, long firstVideoUs, BooleanSupplier stillOwned) throws IOException {
        stopInput();
        try {
            worker.join(3_000);
        } catch (InterruptedException interrupted) {
            Thread.currentThread().interrupt();
            throw new IOException("Interrupted while completing record audio", interrupted);
        }
        if (worker.isAlive() || !finished || !stillOwned.getAsBoolean()) {
            throw new IOException("The selected audio track did not finish");
        }
        final File joined = File.createTempFile("darwin-audio-video-", ".mp4", video.getParentFile());
        final MediaExtractor videoTrack = new MediaExtractor();
        final MediaExtractor audio = new MediaExtractor();
        try {
            videoTrack.setDataSource(video.getPath());
            audio.setDataSource(file.getPath());
            final int videoIndex = pickTrack(videoTrack, "video/");
            final int audioIndex = pickTrack(audio, "audio/");
            final MediaMuxer muxer = new MediaMuxer(joined.getPath(),
                    MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4);
            try {
                int videoOutput = muxer.addTrack(videoTrack.getTrackFormat(videoIndex));
                int audioOutput = muxer.addTrack(audio.getTrackFormat(audioIndex));
                muxer.start();
                copyTrack(videoTrack, muxer, videoOutput, 0, Long.MAX_VALUE, stillOwned);
                final long videoDuration = videoTrack.getTrackFormat(videoIndex)
                        .getLong(MediaFormat.KEY_DURATION);
                // Surface presentation timestamps and the audio start share a monotonic clock.
                copyTrack(audio, muxer, audioOutput, startUs - firstVideoUs, videoDuration, stillOwned);
                muxer.stop();
            } finally {
                muxer.release();
            }
            if (!stillOwned.getAsBoolean()) {
                throw new IOException("Recording no longer owns its output");
            }
            Files.move(joined.toPath(), video.toPath(), StandardCopyOption.ATOMIC_MOVE,
                    StandardCopyOption.REPLACE_EXISTING);
        } finally {
            videoTrack.release();
            audio.release();
            joined.delete();
        }
    }

    private static int pickTrack(MediaExtractor extractor, String prefix) throws IOException {
        for (int i = 0; i < extractor.getTrackCount(); i++) {
            final String mime = extractor.getTrackFormat(i).getString(MediaFormat.KEY_MIME);
            if (mime != null && mime.startsWith(prefix)) {
                extractor.selectTrack(i);
                return i;
            }
        }
        throw new IOException("Missing " + prefix + " track");
    }

    private static void copyTrack(MediaExtractor extractor, MediaMuxer muxer, int outputTrack,
            long offsetUs, long endUs, BooleanSupplier stillOwned) throws IOException {
        final long firstTime = extractor.getSampleTime();
        final MediaCodec.BufferInfo info = new MediaCodec.BufferInfo();
        ByteBuffer data = ByteBuffer.allocateDirect(CHUNK_BYTES);
        int written = 0;
        while (extractor.getSampleSize() > 0) {
            if (!stillOwned.getAsBoolean()) {
                throw new IOException("The capture was canceled during finalization");
            }
            final long timestamp = extractor.getSampleTime() - firstTime + offsetUs;
            if (timestamp >= endUs) {
                break;
            }
            if (timestamp >= 0) {
                final long size = extractor.getSampleSize();
                if (size > MAX_VIDEO_SAMPLE) {
                    throw new IOException("Invalid recorded sample size: " + size);
                }
                if (size > data.capacity()) {
                    data = ByteBuffer.allocateDirect((int) size);
                }
                data.clear();
                final int read = extractor.readSampleData(data, 0);
                if (read != size) {
                    throw new IOException("Unable to read the complete recorded sample");
                }
                int flags = (extractor.getSampleFlags() & MediaExtractor.SAMPLE_FLAG_SYNC) != 0
                        ? MediaCodec.BUFFER_FLAG_KEY_FRAME : 0;
                info.set(0, read, timestamp, flags);
                muxer.writeSampleData(outputTrack, data, info);
                written++;
            }
            extractor.advance();
        }
        if (written == 0) {
            throw new IOException("No recorded samples for track " + outputTrack);
        }
    }

    @Override
    public void close() {
        discarded = true;
        stopInput();
        file.delete();
    }
}
