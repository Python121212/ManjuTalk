package com.manjutalk.tts

import kotlin.math.pow

/**
 * テキスト → 合成パラメータ（Python 実装 tts/yukkuri/frontend.py の移植）。
 *
 * VOICEVOX 的に「F0 カーブ + パワー + フォルマント列」を明示的に作る。
 */
object Frontend {

    data class VoiceProfile(
        val name: String,
        val f0Base: Float,
        val formantScale: Float,
        val tilt: Float,
        val vibratoRate: Float,
        val vibratoDepth: Float,
        val jitter: Float,
    )

    val VOICES: Map<String, VoiceProfile> = mapOf(
        // AquesTalk の「女性1 / 速度100 / 音程100」相当（F1E）。
        // 音程を下げず tilt を上げると高域のざらつきが減り耳当たりが柔らかくなる。
        "reimu" to VoiceProfile("れいむ", 275f, 1.40f, 0.40f, 5.4f, 0.16f, 0.10f),
        // F2E 相当。差は「音程」ではなく「声道長（声質）」でつける。
        // F1 を 937Hz → 785Hz へ下げ、音程は 205Hz で揃える。
        "marisa" to VoiceProfile("まりさ", 265f, 1.00f, 0.60f, 4.8f, 0.12f, 0.13f),
        "low" to VoiceProfile("low", 112f, 0.95f, 0.65f, 4.4f, 0.10f, 0.12f),
    )

    val VOICE_ALIASES: Map<String, String> = mapOf(
        "れいむ" to "reimu", "霊夢" to "reimu", "reimu" to "reimu",
        "まりさ" to "marisa", "魔理沙" to "marisa", "marisa" to "marisa",
        "ゆっくり" to "reimu",
    )

    /** 感情スタイル（normal からの差分を強さでブレンドして使う）。 */
    data class Style(
        val f0: Float = 1f,
        val range: Float = 1f,
        val rate: Float = 1f,
        val bright: Float = 0f,
        val power: Float = 1f,
        val breath: Float = 0f,
        val vib: Float = 1f,
        val rise: Float = 0f,
    )

    val STYLES: Map<String, Style> = mapOf(
        "normal" to Style(),
        "joy" to Style(f0 = 1.08f, range = 1.35f, rate = 0.93f, bright = 0.55f, power = 1.08f, breath = 0.05f, vib = 1.30f, rise = 1.2f),
        "fun" to Style(f0 = 1.05f, range = 1.30f, rate = 0.90f, bright = 0.45f, power = 1.05f, breath = 0.05f, vib = 1.20f, rise = 0.8f),
        "angry" to Style(f0 = 1.04f, range = 1.20f, rate = 0.92f, bright = 0.25f, power = 1.18f, breath = 0.10f, vib = 0.70f, rise = -0.4f),
        "sad" to Style(f0 = 0.92f, range = 0.62f, rate = 1.16f, bright = -0.45f, power = 0.82f, breath = 0.35f, vib = 0.60f, rise = -1.2f),
        "shy" to Style(f0 = 1.03f, range = 0.85f, rate = 1.08f, bright = -0.15f, power = 0.80f, breath = 0.30f, vib = 0.90f, rise = 0.4f),
        "troubled" to Style(f0 = 0.97f, range = 0.78f, rate = 1.05f, bright = -0.25f, power = 0.88f, breath = 0.18f, vib = 0.80f, rise = -0.6f),
        "surprised" to Style(f0 = 1.12f, range = 1.45f, rate = 0.88f, bright = 0.60f, power = 1.10f, breath = 0.12f, vib = 0.60f, rise = 1.6f),
        "whisper" to Style(f0 = 1.00f, range = 0.80f, rate = 1.05f, bright = -0.10f, power = 0.55f, breath = 1.60f, vib = 0.50f, rise = 0.0f),
    )

    private val NORMAL = STYLES.getValue("normal")

    fun blendStyle(name: String, strength: Float): Style {
        val s = STYLES[name] ?: NORMAL
        val k = strength.coerceIn(0f, 1f)
        fun b(a: Float, base: Float) = base + (a - base) * k
        return Style(
            f0 = b(s.f0, NORMAL.f0), range = b(s.range, NORMAL.range),
            rate = b(s.rate, NORMAL.rate), bright = b(s.bright, NORMAL.bright),
            power = b(s.power, NORMAL.power), breath = b(s.breath, NORMAL.breath),
            vib = b(s.vib, NORMAL.vib), rise = b(s.rise, NORMAL.rise),
        )
    }

    const val MORA_SEC = 0.126f

    /** 1 フレーム = 5ms。 */
    private const val FRAME_SEC = 0.005
    private const val ROUND_EPS = 1e-6

    /**
     * 秒 → フレーム数。
     * 「ちょうど .5」になる値は言語・演算順序で ±1ulp 変わり、
     * 銀行家丸めだと 1 フレームずれるため、+0.5 して floor（ε 付き）に統一する。
     */
    private fun framesOf(seconds: Double): Int =
        maxOf(1, Math.floor(seconds / FRAME_SEC + 0.5 + ROUND_EPS).toInt())

    private fun formantScaleForVowel(v: String, base: Float): Float {
        val tweak = when (v) {
            "i" -> 1.03f
            "u" -> 0.97f
            "o" -> 0.98f
            else -> 1.00f
        }
        return base * tweak
    }

    private data class Phrase(
        val start: Int, val end: Int, val accent: Int,
        val question: Boolean, val exclaim: Boolean,
    )

    private fun phrases(moras: List<Mora>): List<Phrase> {
        val out = mutableListOf<Phrase>()
        var start = 0
        for (idx in moras.indices) {
            if (moras[idx].isPause) {
                if (idx > start) out.add(makePhrase(moras, start, idx))
                start = idx + 1
            }
        }
        if (start < moras.size) out.add(makePhrase(moras, start, moras.size))
        return out
    }

    private fun makePhrase(moras: List<Mora>, start: Int, end: Int): Phrase {
        var accent = -1
        for (i in start until end) {
            if (moras[i].accent != 0) { accent = i; break }
        }
        if (accent < 0) accent = guessAccent(moras, start, end)
        val last = moras[end - 1].text
        return Phrase(start, end, accent,
            question = last == "?" || last == "？",
            exclaim = last == "!" || last == "！")
    }

    /** 簡易アクセント推定（平板 / 中高 / 頭高）。 */
    private fun guessAccent(moras: List<Mora>, start: Int, end: Int): Int {
        val n = end - start
        if (n <= 2) return -1
        val first = moras[start]
        return if (first.consonant in listOf("k", "s", "t", "h", "p", "c", "f")) {
            start + maxOf(1, n - 2)
        } else {
            start
        }
    }

    /**
     * 1 モーラの長さ（秒）。
     * Python 実装は float64 で計算し round() するため、
     * Kotlin 側も Double で計算しないと丸め境界で 1 フレームずれる。
     */
    private fun moraDur(m: Mora, speed: Float, styleRate: Float): Double {
        val base = MORA_SEC.toDouble() * speed.toDouble() * styleRate.toDouble()
        return when (m.special) {
            "sokuon" -> base * 0.72
            "hatsuon" -> base * 0.85
            else -> base * m.length.toDouble()
        }
    }

    private fun phraseF0(ph: Phrase, idx: Int, rel: Float, st: Style): Float {
        val rng = st.range
        // 文末の自然な下がり（declination）。-0.9 半音では平坦に聞こえ、
        // 文末が「言い切った」感じにならない。日本語は文末で 3〜5 半音下がる。
        val decl = -3.4f * rel.pow(1.3f)
        var pitch: Float
        if (ph.accent >= 0) {
            if (idx <= ph.accent) {
                // 語頭だけ極端に高くすると「ゆ」だけ跳ねて次で急落する。
                // 語頭から核へなだらかに上げる。
                var base = if (idx == ph.start && ph.accent > ph.start) 1.8f else 2.0f
                if (ph.accent > ph.start) {
                    base += 0.6f * (idx - ph.start).toFloat() / (ph.accent - ph.start).toFloat()
                }
                pitch = base * rng
            } else {
                pitch = -1.6f * rng
            }
        } else {
            // 平板：文末へ向けて自然に下げる
            pitch = (1.1f - 0.9f * rel) * rng
        }
        if (ph.question) {
            if (rel > 0.55f) pitch += (rel - 0.55f) / 0.45f * (3.2f * rng + st.rise)
        } else if (ph.exclaim) {
            if (rel > 0.75f) pitch += (rel - 0.75f) / 0.25f * (1.2f * rng)
        }
        return pitch + decl + 0.5f
    }

    // ------------------------------------------------------------------ 計画
    private class Plan(
        var start: Int,
        val frames: Int,
        val f0: Float,
        val power: Float,
        val voicing: Float,
        val aspiration: Float,
        val frication: Float,
        val fricCenter: Float,
        val fricBw: Float,
        val nasal: Float,
        val tilt: Float,
        val fscale: Float,
        val formants: List<Dsp.Formant>,
        val vowel: String? = null,
    )

    private fun planFrames(moras: List<Mora>, utt: Utterance, vp: VoiceProfile): List<Plan> {
        val plans = mutableListOf<Plan>()

        for (ph in phrases(moras)) {
            val durs = ArrayList<Double>(ph.end - ph.start)
            for (i in ph.start until ph.end) {
                val m = moras[i]
                val st = blendStyle(m.emotion, if (m.strength > 0f) m.strength else 0f)
                durs.add(moraDur(m, utt.speed, st.rate))
            }
            var total = 0.0
            for (d in durs) total += d
            if (total <= 0.0) total = 1.0

            var pos = 0.0
            for ((k, i) in (ph.start until ph.end).withIndex()) {
                val m = moras[i]
                val st = blendStyle(m.emotion, if (m.strength > 0f) m.strength else 0f)
                val dur = durs[k]
                val rel = ((pos + dur / 2.0) / total).toFloat()
                pos += dur

                val baseF0 = vp.f0Base * utt.f0Scale * st.f0
                val pitch = phraseF0(ph, i, rel, st)
                var f0v = baseF0 * 2f.pow(pitch / 12f)
                f0v *= 2f.pow((utt.pitchShift + m.accent) / 12f)
                f0v = f0v.coerceIn(60f, 700f)

                val bright = st.bright
                val tiltV = vp.tilt - 0.55f * bright
                val fsc = formantScaleForVowel(if (m.vowel.isEmpty()) "a" else m.vowel, vp.formantScale) *
                    (1f + 0.05f * bright)
                val pw = st.power

                if (m.isPause) {
                    val n = maxOf(1, framesOf(m.pauseSec.toDouble()))
                    plans.add(Plan(0, n, 0f, 0f, 0f, 0f, 0f, 0f, 0f, 0f, tiltV, fsc,
                        Dsp.VOWEL_FORMANTS.getValue("a")))
                    continue
                }

                if (m.special == "sokuon") {
                    val n = maxOf(1, framesOf(dur))
                    plans.add(Plan(0, n, f0v * 0.98f, 0.05f * pw, 0.05f, 0f, 0f, 0f, 0f, 0f,
                        tiltV, fsc, Dsp.HATSUON_FORMANTS))
                    continue
                }

                if (m.special == "hatsuon") {
                    val n = maxOf(1, framesOf(dur))
                    plans.add(Plan(0, n, f0v, 0.75f * pw, 0.70f, 0.05f, 0f, 0f, 0f, 0.65f,
                        tiltV + 0.15f, fsc, Dsp.HATSUON_FORMANTS))
                    continue
                }

                val cons = m.consonant
                val vow = if (m.vowel.isEmpty()) "a" else m.vowel
                val vowelF = Dsp.VOWEL_FORMANTS.getValue(vow)
                var vdur = dur

                val tgt = Dsp.CONSONANTS[cons]
                if (cons.isNotEmpty() && tgt != null) {
                    val cdur = minOf(tgt.durMs.toDouble() / 1000.0, dur * 0.65)
                    val n = maxOf(1, framesOf(cdur))
                    val cf = blendFormants(tgt.formants, vowelF, 0.35f)
                    // 摩擦音（closure が小さいもの）は「無音＋摩擦」にしない。
                    // 同じ扱いにすると「無音 → 破裂 → 摩擦」という破擦音の
                    // 構造になり、「し」が「ち」に聞こえる。
                    val isFricative = tgt.closure < 0.30f
                    for (k in 0 until n) {
                        val frac = k.toFloat() / maxOf(1, n - 1)
                        val vo: Float
                        val fr: Float
                        val cl: Float
                        if (isFricative) {
                            // 摩擦音は 10〜20ms で立ち上がり、その後は一定。
                            // 長い傾斜はそれ自体が「揺らぎ」として聞こえザラつく。
                            vo = tgt.voicing
                            fr = tgt.frication * (0.75f + 0.25f * minOf(1f, frac / 0.12f))
                            cl = 0f
                        } else if (tgt.frication >= 0.5f) {
                            // 破擦音（ち・つ など）：閉鎖 → バースト → 摩擦。
                            // 摩擦が母音と重なったまま減衰すると「ジャリッ」
                            // というノイズになるので、最後の 15% で切る。
                            val isBurst = frac > 0.55f
                            val fall = minOf(1f, (1f - frac) / 0.15f)
                            vo = tgt.voicing
                            fr = if (isBurst) tgt.frication * fall else 0f
                            cl = if (!isBurst) tgt.closure * (1f - frac) else 0f
                        } else {
                            // 破裂音：閉鎖のあと 2〜5ms の短い衝撃（バースト）。
                            // 20ms かけて徐々に立ち上げると衝撃にならず、
                            // 「打点」が聞こえない。急峻に立ち上げてすぐ落とす。
                            val isBurst = frac > 0.62f
                            vo = tgt.voicing
                            fr = if (isBurst) {
                                val bf = (frac - 0.62f) / 0.38f
                                tgt.frication * maxOf(0f, 1f - bf * 1.6f)
                            } else 0f
                            cl = if (!isBurst) tgt.closure * (1f - frac) else 0f
                        }
                        val asp = tgt.aspiration * (0.4f + 0.6f * frac)
                        val p = (1f - cl) * (if (vo > 0f) vo else 0f) * pw
                        // 摩擦音は独自に音量を揃えているので上げない（上げると「す」が膨らむ）
                        val minPow = if (tgt.frication >= 0.5f) 0.12f else 0.35f
                        plans.add(Plan(0, 1, f0v, maxOf(minPow * pw, p), vo, asp, fr,
                            tgt.fricCenter, maxOf(400f, tgt.fricBw), tgt.nasal, tiltV, fsc, cf))
                    }
                    vdur = maxOf(0.02, dur - cdur)
                }

                val nv = maxOf(1, framesOf(vdur))
                val breath = blendStyle(m.emotion, m.strength).breath
                // 直前の母音からフォルマントを移行させる（固定だと機械的に
                // 聞こえ、母音の切り替わりでフィルタが急変してノイズになる）
                val prevF = lastVowelFormants(plans)
                for (k in 0 until nv) {
                    val frac = k.toFloat() / maxOf(1, nv - 1)
                    // 立ち上がり・減衰は滑らかに（急峻だとクリック＝歯擦音に聞こえる）。
                    // ただし下限を持ち上げないとモーラ間で音量が振れて機械的に聞こえる。
                    var env = minOf(1f, 0.55f + 0.45f * (frac / 0.18f)) *
                        minOf(1f, 0.68f + 0.32f * ((1f - frac) / 0.20f))
                    env = env.coerceIn(0.62f, 1f)
                    val tgtF = if (prevF != null) {
                        blendFormants(prevF, vowelF, minOf(1f, frac / 0.45f))
                    } else vowelF
                    plans.add(Plan(0, 1, f0v, pw * env, 1f, 0.02f + 0.5f * breath, 0f, 0f, 0f, 0f,
                        tiltV, fsc, tgtF, vow))
                }
            }
        }
        var idx = 0
        for (p in plans) { p.start = idx; idx += p.frames }
        return plans
    }

    /** 直近の母音フレームのフォルマント。 */
    private fun lastVowelFormants(plans: List<Plan>): List<Dsp.Formant>? {
        for (i in plans.indices.reversed()) {
            val p = plans[i]
            if (p.vowel != null && p.formants.isNotEmpty()) return p.formants
        }
        return null
    }

    private fun blendFormants(a: List<Dsp.Formant>, b: List<Dsp.Formant>, k: Float): List<Dsp.Formant> {
        val n = minOf(a.size, b.size)
        return (0 until n).map { i ->
            Dsp.Formant(
                a[i].freq * (1 - k) + b[i].freq * k,
                a[i].bw * (1 - k) + b[i].bw * k,
                a[i].amp * (1 - k) + b[i].amp * k,
            )
        }
    }

    /** 3 次移動平均（端は複製）。 */
    private fun smooth(x: FloatArray, n: Int): FloatArray {
        if (n <= 0 || x.size < 3) return x
        var cur = x
        repeat(n) {
            val out = FloatArray(cur.size)
            for (i in cur.indices) {
                val a = cur[(i - 1).coerceAtLeast(0)]
                val b = cur[i]
                val c = cur[(i + 1).coerceAtMost(cur.size - 1)]
                out[i] = (a + b + c) / 3f
            }
            cur = out
        }
        return cur
    }

    /** 有声区間だけを平滑化（ポーズをまたいで 0 に引っ張らない）。 */
    /**
     * ビブラート（4〜6Hz のゆれ）とジッター（微小な不規則ゆれ）。
     *
     * これが無いと F0 が完全に平坦になり機械的な声になる
     * （実測で F0 の標準偏差が 0.00Hz だった）。
     */
    private fun addVibrato(f0: FloatArray, plans: List<Plan>, vp: VoiceProfile): FloatArray {
        val out = f0.copyOf()
        val n = out.size
        if (n == 0) return out
        val frameSec = (Dsp.FRAME_MS / 1000f).toDouble()
        val rng = java.util.Random(1000L)

        // 連続した有声区間を見つける
        var i = 0
        while (i < n) {
            if (out[i] <= 20f) { i++; continue }
            var j = i
            while (j < n && out[j] > 20f) j++
            val len = j - i
            if (len >= 8) {
                val knots = FloatArray(len / 6 + 2) { (rng.nextGaussian() * 0.5).toFloat() }
                // 平滑化
                for (pass in 0 until 2) {
                    val k = knots.copyOf()
                    for (t in knots.indices) {
                        val a = k[(t - 1).coerceAtLeast(0)]
                        val b = k[t]
                        val c = k[(t + 1).coerceAtMost(k.size - 1)]
                        knots[t] = (a + b + c) / 3f
                    }
                }
                for (k in 0 until len) {
                    val idx = i + k
                    val t = idx * frameSec
                    // 語頭はまっすぐ（立ち上げ 15%〜50%）
                    val frac = k.toDouble() / len
                    val ramp = ((frac - 0.15) / 0.35).coerceIn(0.0, 1.0)
                    val vib = vp.vibratoDepth * ramp * Math.sin(2.0 * Math.PI * vp.vibratoRate * t)
                    val jit = knots[(k * (knots.size - 1) / len).coerceIn(0, knots.size - 1)] *
                        0.5 * vp.jitter
                    out[idx] = (out[idx] * Math.pow(2.0, (vib + jit) / 12.0)).toFloat()
                }
            }
            i = j
        }
        return out
    }

    private fun smoothF0(f0: FloatArray): FloatArray {
        val out = f0.copyOf()
        var i = 0
        while (i < f0.size) {
            if (f0[i] <= 20f) { i++; continue }
            var j = i
            while (j < f0.size && f0[j] > 20f) j++
            if (j - i >= 3) {
                val seg = FloatArray(j - i) { f0[i + it] }
                val sm = smooth(seg, 2)
                var a = 0f; var b = 0f
                for (v in seg) a += v
                for (v in sm) b += v
                val offset = (a - b) / seg.size
                for (k in seg.indices) out[i + k] = sm[k] + offset
            }
            i = j
        }
        return out
    }

    // ------------------------------------------------------------------ 出力
    fun buildParams(utt: Utterance, sr: Int = 22050): Dsp.Params {
        val voiceName = VOICE_ALIASES[utt.voice] ?: utt.voice
        val vp = VOICES[voiceName] ?: VOICES.getValue("reimu")

        val plans = planFrames(utt.moras, utt, vp)
        var total = 8
        for (p in plans) total += p.frames

        val f0 = FloatArray(total)
        val power = FloatArray(total)
        val voicing = FloatArray(total)
        val aspiration = FloatArray(total)
        val frication = FloatArray(total)
        val fricCenter = FloatArray(total)
        val fricBw = FloatArray(total)
        val nasal = FloatArray(total)
        val tilt = FloatArray(total) { vp.tilt }
        val fscale = FloatArray(total) { vp.formantScale }
        val formants = ArrayList<List<Dsp.Formant>>(total)
        repeat(total) { formants.add(Dsp.VOWEL_FORMANTS.getValue("a")) }

        for (p in plans) {
            for (k in 0 until p.frames) {
                val idx = p.start + k
                if (idx >= total) break
                f0[idx] = p.f0
                power[idx] = p.power
                voicing[idx] = p.voicing
                aspiration[idx] = p.aspiration
                frication[idx] = p.frication
                fricCenter[idx] = p.fricCenter
                fricBw[idx] = p.fricBw
                nasal[idx] = p.nasal
                tilt[idx] = p.tilt
                fscale[idx] = p.fscale
                formants[idx] = p.formants
            }
        }

        var f0s = smoothF0(f0)
        // ビブラート・ジッターが無いと F0 が完全に平坦で機械的に聞こえる
        f0s = addVibrato(f0s, plans, vp)
        var pw = smooth(power, 2)
        var vc = smooth(voicing, 1)
        var asp = smooth(aspiration, 1)
        var fr = smooth(frication, 2)

        // 末尾の無音
        val tail = 6
        f0s = f0s + FloatArray(tail)
        pw = pw + FloatArray(tail)
        vc = vc + FloatArray(tail)
        asp = asp + FloatArray(tail)
        fr = fr + FloatArray(tail)
        val nas = nasal + FloatArray(tail)
        val fc = fricCenter + FloatArray(tail)
        val fb = fricBw + FloatArray(tail)
        val tl = tilt + FloatArray(tail)
        val fs = fscale + FloatArray(tail)
        repeat(tail) { formants.add(Dsp.VOWEL_FORMANTS.getValue("a")) }

        return Dsp.Params(sr, f0s, pw, formants, vc, asp, fr, fc, fb, nas, tl, fs)
    }

    fun textToParams(
        text: String,
        voice: String = "reimu",
        speed: Float = 1f,
        pitch: Float = 0f,
        volume: Float = 0f,
        emotion: String = "normal",
        strength: Float = 0f,
        sr: Int = 22050,
    ): Dsp.Params {
        val utt = TextParser.parse(text, voice, speed, pitch, volume, emotion, strength)
        return buildParams(utt, sr)
    }
}
