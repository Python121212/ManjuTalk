package com.manjutalk.tts

/**
 * ゆっくり音声エンジンの公開 API（Python 実装 tts/yukkuri/__init__.py に対応）。
 *
 * 使い方:
 * ```
 * val wav = YukkuriTts.synthesize("こんにちは、ゆっくりしていってね。", voice = "reimu")
 * YukkuriTts.play(wav, sampleRate = 22050) { /* 再生終了 */ }
 * ```
 */
object YukkuriTts {

    const val DEFAULT_SAMPLE_RATE = 22050

    /** 音声（モノラル, -1..1, 22050Hz）を合成する。UI スレッドから呼ばないこと。 */
    fun synthesize(
        text: String,
        voice: String = "reimu",
        speed: Float = 1f,
        pitch: Float = 0f,
        volume: Float = 0f,
        emotion: String = "normal",
        strength: Float = 0.7f,
        sampleRate: Int = DEFAULT_SAMPLE_RATE,
        seed: Long = 42L,
    ): FloatArray {
        val src = if (emotion.isNotEmpty() && emotion != "normal") {
            "[$emotion:$strength]$text[/$emotion]"
        } else {
            text
        }
        val params = Frontend.textToParams(
            text = TextParser.toHiragana(src),
            voice = voice, speed = speed, pitch = pitch, volume = volume,
            emotion = "normal", strength = 0f, sr = sampleRate,
        )
        return Dsp.synthesize(params, seed)
    }

    /** 無声化を抑えつつ 16bit PCM に変換する。 */
    fun toPcm16(wave: FloatArray): ShortArray {
        val out = ShortArray(wave.size)
        for (i in wave.indices) {
            val v = (wave[i].coerceIn(-1f, 1f) * 32767f).toInt()
            out[i] = v.toShort()
        }
        return out
    }

    /** 音声を再生する（WAV 経由 + MediaPlayer）。 */
    fun play(context: android.content.Context, wave: FloatArray, sampleRate: Int = DEFAULT_SAMPLE_RATE, onDone: (() -> Unit)? = null) {
        Player.play(context, wave, sampleRate, onDone)
    }

    fun stop() = Player.stop()

    val isPlaying: Boolean get() = Player.isPlaying
}
