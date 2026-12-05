package com.manjutalk.app;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;

/** Minimal 16-bit PCM mono WAV writer. */
public final class WavEncoder {

    private WavEncoder() {
    }

    public static byte[] encode(float[] samples, int sampleRate) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream(44 + samples.length * 2);
        int dataSize = samples.length * 2;

        writeAscii(out, "RIFF");
        writeLe32(out, 36 + dataSize);
        writeAscii(out, "WAVE");
        writeAscii(out, "fmt ");
        writeLe32(out, 16);
        writeLe16(out, 1);                 // PCM
        writeLe16(out, 1);                 // mono
        writeLe32(out, sampleRate);
        writeLe32(out, sampleRate * 2);    // byte rate
        writeLe16(out, 2);                 // block align
        writeLe16(out, 16);                // bits per sample
        writeAscii(out, "data");
        writeLe32(out, dataSize);

        ByteBuffer buf = ByteBuffer.allocate(dataSize).order(ByteOrder.LITTLE_ENDIAN);
        for (float s : samples) {
            float clamped = Math.max(-1f, Math.min(1f, s));
            buf.putShort((short) Math.round(clamped * 32767f));
        }
        out.write(buf.array());
        return out.toByteArray();
    }

    private static void writeAscii(ByteArrayOutputStream out, String s) throws IOException {
        out.write(s.getBytes("US-ASCII"));
    }

    private static void writeLe32(ByteArrayOutputStream out, int v) {
        out.write(v & 0xff);
        out.write((v >> 8) & 0xff);
        out.write((v >> 16) & 0xff);
        out.write((v >> 24) & 0xff);
    }

    private static void writeLe16(ByteArrayOutputStream out, int v) {
        out.write(v & 0xff);
        out.write((v >> 8) & 0xff);
    }
}
