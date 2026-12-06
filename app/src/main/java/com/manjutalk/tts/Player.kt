package com.manjutalk.tts

import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioTrack
import android.os.Handler
import android.os.Looper

/** AudioTrack による PCM 再生。 */
object Player {

    @Volatile
    private var track: AudioTrack? = null

    @Volatile
    private var playing = false

    val isPlaying: Boolean get() = playing

    fun play(wave: FloatArray, sampleRate: Int, onDone: (() -> Unit)? = null) {
        stop()

        val pcm = YukkuriTts.toPcm16(wave)
        val minBuf = AudioTrack.getMinBufferSize(
            sampleRate,
            AudioFormat.CHANNEL_OUT_MONO,
            AudioFormat.ENCODING_PCM_16BIT,
        ).coerceAtLeast(pcm.size * 2)

        val t = AudioTrack.Builder()
            .setAudioAttributes(
                AudioAttributes.Builder()
                    .setUsage(AudioAttributes.USAGE_MEDIA)
                    .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                    .build()
            )
            .setAudioFormat(
                AudioFormat.Builder()
                    .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                    .setSampleRate(sampleRate)
                    .setChannelMask(AudioFormat.CHANNEL_OUT_MONO)
                    .build()
            )
            .setBufferSizeInBytes(minBuf)
            .setTransferMode(AudioTrack.MODE_STREAM)
            .build()

        track = t
        playing = true
        t.play()

        Thread({
            try {
                var offset = 0
                val chunk = 2048
                while (offset < pcm.size && playing) {
                    val len = minOf(chunk, pcm.size - offset)
                    t.write(pcm, offset, len)
                    offset += len
                }
            } catch (_: Throwable) {
                // 停止やデバイスエラーは無視
            } finally {
                playing = false
                try { t.stop() } catch (_: Throwable) {}
                try { t.release() } catch (_: Throwable) {}
                if (track === t) track = null
                if (onDone != null) Handler(Looper.getMainLooper()).post { onDone() }
            }
        }, "yukkuri-playback").start()
    }

    fun stop() {
        playing = false
        val t = track
        track = null
        if (t != null) {
            try { t.pause() } catch (_: Throwable) {}
            try { t.flush() } catch (_: Throwable) {}
            try { t.stop() } catch (_: Throwable) {}
            try { t.release() } catch (_: Throwable) {}
        }
    }
}
