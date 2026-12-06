package com.manjutalk.tts

import java.text.Normalizer

/**
 * AquesTalk 風のテキスト記法パーサ（Python 実装 tts/yukkuri/text.py の移植）。
 *
 * 基本: 「こんにちは。」句読点・空白で間（ポーズ）
 * 長さ: あー / あ〜   促音: っ   撥音: ん
 * 音程: あ'（半音+1）/ あ`（半音-1）/ あ↑（+12）/ あ↓（-12）※直前のモーラに付く
 * 指令: [速さ+30] [音程+2] [音量-10] [声=まりさ] [f0=1.1]
 * 感情: [喜] [怒] [哀] [楽] [照] [困] [驚] [囁] / [喜:0.8] / [喜/] で終了
 */
object TextParser {

    private const val KATA_TO_HIRA = 0x30A1 - 0x3041

    fun toHiragana(text: String): String {
        val nfkc = Normalizer.normalize(text, Normalizer.Form.NFKC)
        val sb = StringBuilder(nfkc.length)
        for (ch in nfkc) {
            val code = ch.code
            sb.append(if (code in 0x30A1..0x30F6) (code - KATA_TO_HIRA).toChar() else ch)
        }
        return sb.toString()
    }

    private val SKIP = " …‥・「」『』（）()［］[]【】〈〉《》\"'*#@&%$+=<>\\/|^_~".toSet()

    private val PAUSE_PUNCT: Map<Char, Float> = mapOf(
        '、' to 0.12f, ',' to 0.12f, '，' to 0.12f,
        '。' to 0.30f, '.' to 0.30f, '．' to 0.30f,
        '?' to 0.30f, '？' to 0.30f, '!' to 0.30f, '！' to 0.30f,
        '；' to 0.20f, ';' to 0.20f, '：' to 0.12f, ':' to 0.12f,
        ' ' to 0.06f, '\u3000' to 0.06f, '\n' to 0.20f, '\t' to 0.06f,
    )

    private val ACCENT_UP = "'’‘´".toSet()
    private val ACCENT_DOWN = "`".toSet()

    private val PUNCT_ONLY = "、。,.．?？!！;；:： 　\n\t「」『』（）()［］[]【】〈〉《》…‥・".toSet()

    val EMOTIONS: Map<String, String> = mapOf(
        "普" to "normal", "通常" to "normal", "normal" to "normal",
        "喜" to "joy", "嬉" to "joy", "joy" to "joy",
        "楽" to "fun", "fun" to "fun",
        "怒" to "angry", "angry" to "angry",
        "哀" to "sad", "悲" to "sad", "sad" to "sad",
        "照" to "shy", "恥" to "shy", "shy" to "shy",
        "困" to "troubled", "troubled" to "troubled",
        "驚" to "surprised", "surprised" to "surprised",
        "囁" to "whisper", "ささやき" to "whisper", "whisper" to "whisper",
    )

    private val YOON = "ゃゅょぁぃぅぇぉゎャュョァィゥェォヮ".toSet()

    private val CONSONANTS: Map<Char, String> = buildMap {
        for (c in "かきくけこ") put(c, "k")
        for (c in "がぎぐげご") put(c, "g")
        for (c in "さしすせそ") put(c, "s")
        put('じ', "j")
        for (c in "ざずぜぞ") put(c, "z")
        for (c in "たちつてと") put(c, "t")
        put('ち', "c")
        put('ぢ', "j")
        for (c in "だづでど") put(c, "d")
        for (c in "なにぬねの") put(c, "n")
        for (c in "はひへほ") put(c, "h")
        put('ふ', "f")
        for (c in "ばびぶべぼ") put(c, "b")
        for (c in "ぱぴぷぺぽ") put(c, "p")
        for (c in "まみむめも") put(c, "m")
        for (c in "やゆよ") put(c, "y")
        for (c in "らりるれろ") put(c, "r")
        for (c in "わゐゑ") put(c, "w")
        put('を', "o")
        put('ゔ', "v")
    }

    private val VOICELESS = "ksthpcf".toSet()

    private val SMALL_VOWEL: Map<Char, String> = mapOf(
        'ぁ' to "a", 'ぃ' to "i", 'ぅ' to "u", 'ぇ' to "e", 'ぉ' to "o",
        'ゃ' to "a", 'ゅ' to "u", 'ょ' to "o", 'ゎ' to "a",
    )

    private val GYO: List<Pair<String, String>> = listOf(
        "a" to "あかさたなはまやらわがざだばぱ",
        "i" to "いきしちにひみりぎじぢびぴ",
        "u" to "うくすつぬふむゆるぐずづぶぷゔ",
        "e" to "えけせてねへめれげぜでべぺ",
        "o" to "おこそとのほもよろをごぞどぼぽを",
    )

    private fun vowelOf(ch: Char): String {
        for ((v, chars) in GYO) if (chars.contains(ch)) return v
        return "a"
    }

    // ------------------------------------------------------------------ タグ
    private class State(
        var speed: Float = 1f,
        var pitchShift: Float = 0f,
        var volumeDb: Float = 0f,
        var voice: String = "reimu",
        var f0Scale: Float = 1f,
        var emotion: String = "normal",
        var strength: Float = 0f,
    )

    private val REL_PITCH = Regex("^(音程|pitch|p)\\s*([+-]\\d+(\\.\\d+)?)$")
    private val REL_SPEED = Regex("^(速さ|speed|tempo|t)\\s*([+-]\\d+(\\.\\d+)?)$")
    private val REL_VOL = Regex("^(音量|volume|vol|v)\\s*([+-]\\d+(\\.\\d+)?)$")

    private fun applyTag(raw: String, st: State) {
        val t = raw.trim()
        if (t.isEmpty()) return

        // 感情の終了 [喜/]
        if (t.endsWith("/")) {
            st.emotion = "normal"; st.strength = 0f
            return
        }

        // key=value
        if (t.contains("=")) {
            val key = t.substringBefore("=").trim().lowercase()
            val value = t.substringAfter("=").trim()
            when (key) {
                "音程", "pitch", "p" -> value.toFloatOrNull()?.let { st.pitchShift = it; return }
                "速さ", "speed", "tempo", "t" -> value.toFloatOrNull()?.let {
                    st.speed = 1f / (1f + it / 100f); return
                }
                "音量", "volume", "vol", "v" -> value.toFloatOrNull()?.let { st.volumeDb = it; return }
                "声", "voice" -> { st.voice = value; return }
                "f0", "pitchscale" -> value.toFloatOrNull()?.let { st.f0Scale = it; return }
                "強さ", "emotion_strength", "strength", "s" -> value.toFloatOrNull()?.let {
                    st.strength = it.coerceIn(0f, 1f); return
                }
            }
            return
        }

        // 感情 + 強さ [喜:0.8]
        if (t.contains(":")) {
            val name = t.substringBefore(":").trim()
            val emo = EMOTIONS[name] ?: return
            st.emotion = emo
            st.strength = t.substringAfter(":").trim().toFloatOrNull()?.coerceIn(0f, 1f) ?: 0.7f
            return
        }

        REL_PITCH.find(t)?.let { st.pitchShift += it.groupValues[2].toFloat(); return }
        REL_SPEED.find(t)?.let { st.speed = 1f / (1f + it.groupValues[2].toFloat() / 100f); return }
        REL_VOL.find(t)?.let { st.volumeDb += it.groupValues[2].toFloat(); return }
        EMOTIONS[t]?.let { st.emotion = it; st.strength = 0.7f; return }
        // 未知のタグは読み上げない
    }

    // ------------------------------------------------------------------ モーラ
    private fun splitMora(kana: String): MutableList<Mora> {
        val moras = mutableListOf<Mora>()
        var i = 0
        val n = kana.length
        while (i < n) {
            val ch = kana[i]
            val next = if (i + 1 < n) kana[i + 1] else '\u0000'

            if (ch == 'ー' || ch == '〜') {
                if (moras.isNotEmpty()) {
                    val m = moras.last()
                    m.length += 1f
                    m.text += ch
                }
                i++
                continue
            }
            if (ch == 'っ') {
                moras.add(Mora(special = "sokuon", text = "っ", length = 1f))
                i++
                continue
            }
            if (ch == 'ん') {
                moras.add(Mora(consonant = "N", special = "hatsuon", text = "ん"))
                i++
                continue
            }
            // 拗音
            if (next != '\u0000' && YOON.contains(next)) {
                var vowel = SMALL_VOWEL[next] ?: ""
                var cons = CONSONANTS[ch] ?: ""
                if (ch == 'し' && next == 'ぇ') { cons = "s"; vowel = "e" }
                if (ch == 'ち' && next == 'ぇ') { cons = "c"; vowel = "e" }
                if (ch == 'じ' && next == 'ぇ') { cons = "j"; vowel = "e" }
                moras.add(Mora(consonant = cons, vowel = vowel,
                    voiced = !VOICELESS.contains(cons.firstOrNull() ?: ' '),
                    text = "$ch$next"))
                i += 2
                continue
            }
            if ("あいうえお".contains(ch)) {
                moras.add(Mora(consonant = "", vowel = vowelOf(ch), text = ch.toString()))
                i++
                continue
            }
            val cons = CONSONANTS[ch]
            if (cons != null) {
                moras.add(Mora(consonant = cons, vowel = vowelOf(ch),
                    voiced = !VOICELESS.contains(cons.firstOrNull() ?: ' '),
                    text = ch.toString()))
                i++
                continue
            }
            i++
        }
        return moras
    }

    private fun flush(chunk: String, utt: Utterance, st: State) {
        val moras = splitMora(toHiragana(chunk))
        for (m in moras) {
            m.emotion = st.emotion
            m.strength = st.strength
            utt.moras.add(m)
        }
    }

    // ------------------------------------------------------------------ parse
    fun parse(
        text: String,
        voice: String = "reimu",
        speed: Float = 1f,
        pitchShift: Float = 0f,
        volumeDb: Float = 0f,
        emotion: String = "normal",
        strength: Float = 0f,
    ): Utterance {
        val st = State(
            speed = 1f / maxOf(0.05f, speed),
            pitchShift = pitchShift,
            volumeDb = volumeDb,
            voice = voice,
            emotion = emotion,
            strength = strength,
        )
        val utt = Utterance()
        var pendingAccent = 0

        // タグと本文を交互に処理
        var pos = 0
        val parts = mutableListOf<Pair<Boolean, String>>()  // (isTag, text)
        for (m in Regex("\\[([^\\[\\]]*)]").findAll(text)) {
            if (m.range.first > pos) parts.add(false to text.substring(pos, m.range.first))
            parts.add(true to m.groupValues[1])
            pos = m.range.last + 1
        }
        if (pos < text.length) parts.add(false to text.substring(pos))

        for ((isTag, value) in parts) {
            if (isTag) { applyTag(value, st); continue }

            var chunk = StringBuilder()
            for (ch in value) {
                if (ACCENT_UP.contains(ch) || ACCENT_DOWN.contains(ch) || ch == '↑' || ch == '↓') {
                    val step = when {
                        ACCENT_UP.contains(ch) -> 1
                        ACCENT_DOWN.contains(ch) -> -1
                        ch == '↑' -> 12
                        else -> -12
                    }
                    if (chunk.isNotEmpty()) {
                        flush(chunk.toString(), utt, st)
                        chunk = StringBuilder()
                        val target = utt.moras.lastOrNull { !it.isPause }
                        if (target != null) target.accent += step
                    } else {
                        pendingAccent += step
                    }
                    continue
                }
                if (PAUSE_PUNCT.containsKey(ch)) {
                    if (chunk.isNotEmpty()) {
                        flush(chunk.toString(), utt, st)
                        chunk = StringBuilder()
                        pendingAccent = 0
                    }
                    utt.moras.add(Mora(isPause = true, pauseSec = PAUSE_PUNCT.getValue(ch), text = ch.toString()))
                    continue
                }
                if (SKIP.contains(ch) || PUNCT_ONLY.contains(ch)) continue
                if (!(ch in '\u3041'..'\u3096') && ch != 'ー' && ch != 'っ' && ch != 'ん') continue
                chunk.append(ch)
            }
            if (chunk.isNotEmpty()) {
                flush(chunk.toString(), utt, st)
                pendingAccent = 0
            }
        }

        utt.speed = st.speed
        utt.pitchShift = st.pitchShift
        utt.volumeDb = st.volumeDb
        utt.voice = st.voice
        utt.f0Scale = st.f0Scale
        return utt
    }

    /**
     * 漢字かな交じり文を読み（かな）にする。
     * Android には辞書を同梱しないため、ここでは NFKC 正規化とかな変換だけを行う。
     * 漢字はアプリ側で「読み」を入力するか、漢字を含まない文を使う。
     */
    fun readText(text: String): String = toHiragana(text)

    fun hasKanji(text: String): Boolean = text.any { it in '\u4e00'..'\u9fff' || it == '々' || it == '〇' }
}
