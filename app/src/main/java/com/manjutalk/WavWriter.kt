package com.manjutalk

import com.manjutalk.tts.YukkuriTts
import java.io.File
import java.io.FileOutputStream

/** 16bit モノラル WAV を書き出す。 */
object WavWriter {

    fun write(file: File, wave: FloatArray, sampleRate: Int) {
        val pcm = YukkuriTts.toPcm16(wave)
        val dataSize = pcm.size * 2
        val out = FileOutputStream(file)
        try {
            out.write(wavHeader(dataSize, sampleRate))
            val buf = ByteArray(dataSize)
            for (i in pcm.indices) {
                val v = pcm[i].toInt()
                buf[i * 2] = (v and 0xFF).toByte()
                buf[i * 2 + 1] = ((v shr 8) and 0xFF).toByte()
            }
            out.write(buf)
        } finally {
            out.close()
        }
    }

    private fun wavHeader(dataSize: Int, sampleRate: Int): ByteArray {
        val channels = 1
        val bits = 16
        val byteRate = sampleRate * channels * bits / 8
        val blockAlign = channels * bits / 8
        val totalSize = 36 + dataSize

        val h = ByteArray(44)
        fun putAscii(offset: Int, s: String) {
            for (i in s.indices) h[offset + i] = s[i].code.toByte()
        }
        fun putIntLE(offset: Int, v: Int) {
            h[offset] = (v and 0xFF).toByte()
            h[offset + 1] = ((v shr 8) and 0xFF).toByte()
            h[offset + 2] = ((v shr 16) and 0xFF).toByte()
            h[offset + 3] = ((v shr 24) and 0xFF).toByte()
        }
        fun putShortLE(offset: Int, v: Int) {
            h[offset] = (v and 0xFF).toByte()
            h[offset + 1] = ((v shr 8) and 0xFF).toByte()
        }

        putAscii(0, "RIFF")
        putIntLE(4, totalSize)
        putAscii(8, "WAVE")
        putAscii(12, "fmt ")
        putIntLE(16, 16)
        putShortLE(20, 1)          // PCM
        putShortLE(22, channels)
        putIntLE(24, sampleRate)
        putIntLE(28, byteRate)
        putShortLE(32, blockAlign)
        putShortLE(34, bits)
        putAscii(36, "data")
        putIntLE(40, dataSize)
        return h
    }
}
