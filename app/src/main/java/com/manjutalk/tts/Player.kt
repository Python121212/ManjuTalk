package com.manjutalk.tts

import android.content.Context
import android.media.AudioAttributes
import android.media.MediaPlayer
import com.manjutalk.WavWriter
import java.io.File

/**
 * 音声再生。
 *
 * AudioTrack のストリーミングは端末によっては取りこぼす（1 音だけ鳴って
 * 止まる等）ため、WAV に書き出して MediaPlayer で再生する方式にしている。
 * MediaPlayer は端末のサンプルレート変換・音声フォーカスも面倒を見てくれる。
 */
object Player {

    private var player: MediaPlayer? = null

    @Volatile
    private var playing = false

    val isPlaying: Boolean get() = playing

    /** 再生用の一時 WAV ファイル。 */
    fun playbackFile(context: Context): File = File(context.cacheDir, "tts_playback.wav")

    fun play(context: Context, wave: FloatArray, sampleRate: Int, onDone: (() -> Unit)? = null) {
        stop()
        val file = playbackFile(context)
        WavWriter.write(file, wave, sampleRate)
        playFile(context, file, onDone)
    }

    fun playFile(context: Context, file: File, onDone: (() -> Unit)? = null) {
        stop()
        val mp = MediaPlayer()
        mp.setAudioAttributes(
            AudioAttributes.Builder()
                .setUsage(AudioAttributes.USAGE_MEDIA)
                .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                .build()
        )
        mp.setDataSource(file.absolutePath)
        mp.prepare()
        mp.setOnCompletionListener {
            playing = false
            if (player === it) {
                it.release()
                player = null
            }
            onDone?.invoke()
        }
        mp.setOnErrorListener { _, _, _ ->
            playing = false
            if (player === mp) {
                mp.release()
                player = null
            }
            onDone?.invoke()
            true
        }
        player = mp
        playing = true
        mp.start()
    }

    fun stop() {
        playing = false
        val p = player
        player = null
        if (p != null) {
            try { if (p.isPlaying) p.pause() } catch (_: Throwable) {}
            try { p.reset() } catch (_: Throwable) {}
            try { p.release() } catch (_: Throwable) {}
        }
    }
}
