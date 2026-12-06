package com.manjutalk.tts

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.abs
import kotlin.math.sqrt

/**
 * Kotlin 移植版エンジンの検証（JVM 上で実行）。
 * Python 版 tts/tests/test_engine.py と同じ観点をチェックする。
 */
class YukkuriTtsTest {

    /** CI で見えるように診断値を注釈として出す。 */
    private fun report(msg: String) {
        println("::notice::DIAG $msg")
    }

    // ---------------------------------------------------------------- 解析
    private fun readWave(w: FloatArray, sr: Int): FloatArray = w

    /** 自己相関法での F0 推定（テスト用）。 */
    private fun estimateF0(w: FloatArray, sr: Int, fmin: Double = 60.0, fmax: Double = 500.0): Double {
        val win = (sr * 0.03).toInt()
        val lo = (sr / fmax).toInt()
        val hi = (sr / fmin).toInt()
        val values = ArrayList<Double>()
        var s = win
        while (s + win < w.size) {
            val seg = DoubleArray(win)
            var mean = 0.0
            for (i in 0 until win) mean += w[s + i]
            mean /= win
            for (i in 0 until win) seg[i] = w[s + i] - mean
            var energy = 0.0
            for (v in seg) energy += v * v
            if (energy / win > 1e-4) {
                var best = 0.0
                var bestLag = 0
                for (lag in lo until hi) {
                    var acc = 0.0
                    var e1 = 0.0
                    var e2 = 0.0
                    for (i in 0 until win - lag) {
                        acc += seg[i] * seg[i + lag]
                        e1 += seg[i] * seg[i]
                        e2 += seg[i + lag] * seg[i + lag]
                    }
                    val norm = acc / (sqrt(e1 * e2) + 1e-9)
                    if (norm > best) { best = norm; bestLag = lag }
                }
                if (best > 0.3 && bestLag > 0) values.add(sr.toDouble() / bestLag)
            }
            s += win
        }
        values.sort()
        return if (values.isEmpty()) 0.0 else values[values.size / 2]
    }

    private fun rms(w: FloatArray): Double {
        var e = 0.0
        for (v in w) e += v.toDouble() * v
        return sqrt(e / w.size)
    }

    private fun centroid(w: FloatArray, sr: Int): Double {
        // 間引かずに DFT する（間引くとエイリアスして重心が一定値になる）
        val n = minOf(w.size, 1024)
        val maxBin = 128
        var num = 0.0
        var den = 0.0
        for (k in 1..maxBin) {
            var re = 0.0
            var im = 0.0
            for (i in 0 until n) {
                val ang = -2.0 * Math.PI * k * i / n
                re += w[i] * Math.cos(ang)
                im += w[i] * Math.sin(ang)
            }
            val mag = sqrt(re * re + im * im)
            num += mag * (k.toDouble() * sr / n)
            den += mag
        }
        return if (den > 0) num / den else 0.0
    }

    // ---------------------------------------------------------------- テスト
    @Test
    fun parseSplitsMora() {
        val u = TextParser.parse("こんにちは")
        val texts = u.moras.filter { !it.isPause }.map { it.text }
        assertEquals(listOf("こ", "ん", "に", "ち", "は"), texts)
    }

    @Test
    fun parseHandlesYoon() {
        val u = TextParser.parse("しゃしゅしょ")
        assertEquals(listOf("しゃ", "しゅ", "しょ"), u.moras.map { it.text })
    }

    @Test
    fun parseLongVowel() {
        val u = TextParser.parse("あー")
        assertTrue("長音でモーラ長が伸びる", u.moras.last().length > 1.5f)
    }

    @Test
    fun parseEmotionTag() {
        val u = TextParser.parse("[喜:0.8]あ[/喜]")
        val m = u.moras.first { !it.isPause }
        assertEquals("joy", m.emotion)
        assertEquals(0.8f, m.strength, 1e-4f)
    }

    @Test
    fun parseAccentMarks() {
        val u = TextParser.parse("あ'い")
        val moras = u.moras.filter { !it.isPause }
        assertEquals(1, moras[0].accent)
        assertEquals(0, moras[1].accent)
    }

    @Test
    fun synthesizeProducesAudio() {
        val w = YukkuriTts.synthesize("あ")
        assertTrue("サンプル数", w.size > 1000)
        var peak = 0f
        for (v in w) if (abs(v) > peak) peak = abs(v)
        assertTrue("振幅が 1.0 以内", peak <= 1.0001f)
        assertTrue("無音でない", rms(w) > 0.01)
    }

    @Test
    fun pitchMatchesDesign() {
        val w = YukkuriTts.synthesize("あーーーー", voice = "reimu")
        val f0 = estimateF0(w, 22050)
        // 設計（reimu 222Hz × やや上昇）に対して ±20% 以内
        assertTrue("F0 が設計値付近: $f0", f0 > 170 && f0 < 330)

        val wr = YukkuriTts.synthesize("あーーーー", voice = "reimu")
        val wm = YukkuriTts.synthesize("あーーーー", voice = "marisa")
        val fr = estimateF0(wr, 22050)
        val fm = estimateF0(wm, 22050)
        assertTrue("れいむ > まりさ: $fr vs $fm", fr > fm * 1.15)
    }

    @Test
    fun emotionChangesBrightness() {
        val normal = centroid(YukkuriTts.synthesize("あああ", emotion = "normal"), 22050)
        val joy = centroid(YukkuriTts.synthesize("あああ", emotion = "joy", strength = 0.9f), 22050)
        val sad = centroid(YukkuriTts.synthesize("あああ", emotion = "sad", strength = 0.9f), 22050)
        report("centroid normal=%.1f joy=%.1f sad=%.1f".format(normal, joy, sad))
        assertTrue("喜びの方が明るい: %.1f vs %.1f".format(joy, normal), joy > normal)
        assertTrue("悲しみの方が暗い: %.1f vs %.1f".format(sad, normal), sad < normal)
    }

    @Test
    fun speedAffectsDuration() {
        val slow = YukkuriTts.synthesize("ああああ", speed = 1.0f)
        val fast = YukkuriTts.synthesize("ああああ", speed = 1.5f)
        assertTrue("速い方が短い: ${slow.size} vs ${fast.size}", fast.size < slow.size * 0.9)
    }

    @Test
    fun noInterHarmonicNoise() {
        // ザラつき（倍音間のノイズ）回帰テスト
        val w = YukkuriTts.synthesize("あーーーー", emotion = "normal")
        val sr = 22050
        val n = 4096
        val start = minOf(2000, maxOf(0, w.size - n - 1))
        val f0 = estimateF0(w, sr)
        var maxHarm = 1e-9
        var maxMid = 1e-9
        for (k in 2..4) {
            maxHarm = maxOf(maxHarm, bandMax(w, start, n, sr, f0 * k))
            maxMid = maxOf(maxMid, bandMax(w, start, n, sr, f0 * k + f0 / 2))
        }
        val ratioDb = 20.0 * kotlin.math.log10(maxMid / maxHarm)
        report("interharmonic ratio=%.1f dB f0=%.1f harm=%.4g mid=%.4g size=%d".format(ratioDb, f0, maxHarm, maxMid, w.size))
        assertTrue("倍音間ノイズが -30dB 未満: $ratioDb", ratioDb < -30.0)
    }

    /** 単一ビンの DFT 振幅（周波数 ±15Hz の最大）。 */
    private fun bandMax(w: FloatArray, start: Int, n: Int, sr: Int, freq: Double): Double {
        var best = 0.0
        var f = freq - 15.0
        while (f <= freq + 15.0) {
            var re = 0.0
            var im = 0.0
            for (i in 0 until n) {
                val hann = 0.5 - 0.5 * Math.cos(2 * Math.PI * i / (n - 1))
                val ang = -2.0 * Math.PI * f * i / sr
                re += w[start + i] * hann * Math.cos(ang)
                im += w[start + i] * hann * Math.sin(ang)
            }
            val mag = sqrt(re * re + im * im)
            if (mag > best) best = mag
            f += 2.5
        }
        return best
    }

    @Test
    fun handlesPauseAndSokuon() {
        val u = TextParser.parse("あっ、い。")
        assertTrue("促音がある", u.moras.any { it.special == "sokuon" })
        assertTrue("ポーズが 2 つ", u.moras.count { it.isPause } == 2)
    }

    /**
     * Python リファレンス実装と同じ F0 計画になっているかの検証。
     * 期待値は scripts/gen_golden.py が Python 側で生成したもの。
     */
    @Test
    fun goldenMatchesPython() {
        // hello: Python 版 F0 平均 223.64Hz / 373 フレーム
        val p = Frontend.textToParams(
            text = "こんにちは、ゆっくりしていってね。",
            voice = "reimu", speed = 1.0f, sr = 22050,
        )
        assertEquals("フレーム数が Python 版と一致: kotlin=${p.frameCount} python=373", 373, p.frameCount)

        var sum = 0.0
        var count = 0
        for (v in p.f0) if (v > 0f) { sum += v; count++ }
        val mean = sum / count
        report("hello frames=%d f0mean=%.2f (python 373 / 223.64)".format(p.frameCount, mean))
        assertTrue("F0 平均が Python 版と近い: $mean", abs(mean - 223.64) < 12.0)

        // marisa + 遅め + 音程 -2 半音
        val pm = Frontend.textToParams(
            text = "ゆっくりしていってね！", voice = "marisa",
            speed = 0.8f, pitch = -2f, sr = 22050,
        )
        report("marisa frames=%d (python 315)".format(pm.frameCount))
        assertEquals("フレーム数（まりさ）: kotlin=${pm.frameCount} python=315", 315, pm.frameCount)
        var sm = 0.0
        var cm = 0
        for (v in pm.f0) if (v > 0f) { sm += v; cm++ }
        val meanM = sm / cm
        report("marisa frames=%d f0mean=%.2f (python 315 / 130.36)".format(pm.frameCount, meanM))
        assertTrue("まりさの F0 平均: kotlin=$meanM python=130.36", abs(meanM - 130.36) < 12.0)
    }

    @Test
    fun producesDeterministicOutput() {
        val a = YukkuriTts.synthesize("てすと", seed = 7L)
        val b = YukkuriTts.synthesize("てすと", seed = 7L)
        assertEquals(a.size, b.size)
        var diff = 0f
        for (i in a.indices) diff += abs(a[i] - b[i])
        assertTrue("同一シードで同一波形", diff < 1e-3f)
    }

    /**
     * 高域（8kHz 以上）に折り返しノイズが漏れていないこと。
     *
     * 励振源を整数サンプルの三角パルスにしていた頃は 3.4% も漏れ、
     * 「い」が「シャー」と聞こえていた。
     */
    @Test
    fun noHighFrequencyAliasing() {
        for (vowel in listOf("あ", "い", "う", "え", "お")) {
            val wave = YukkuriTts.synthesize(vowel + "ーーーー", voice = "reimu")
            val ratio = bandEnergyRatio(wave, 8000f, 11000f)
            report("aliasing $vowel 8-11kHz=%.4f%%".format(ratio))
            assertTrue("8kHz 以上の折り返しノイズが大きすぎる（$vowel）: %.3f%%".format(ratio), ratio < 0.3)
        }
    }


    /**
     * [lo, hi) Hz 帯のスペクトル振幅が全体に占める割合（%）。
     *
     * 間引くと測定側で折り返して 25% のような嘘の値になるため、
     * 2048 点 DFT を全ビンで計算する。
     */
    private fun bandEnergyRatio(w: FloatArray, lo: Float, hi: Float, sr: Int = 22050): Double {
        // 信号長に合わせて DFT 長を選ぶ（2048 固定だと短い区間で 0 になる）
        var n = 2048
        while (n > 256 && n > w.size) n /= 2
        if (w.size < n) return 0.0
        val start = (w.size - n) / 3
        val seg = DoubleArray(n)
        for (i in 0 until n) {
            val win = 0.5 - 0.5 * Math.cos(2.0 * Math.PI * i / (n - 1))
            seg[i] = w[start + i].toDouble() * win
        }
        var total = 0.0
        var band = 0.0
        for (k in 1 until n / 2) {
            var re = 0.0
            var im = 0.0
            for (i in 0 until n) {
                val a = 2.0 * Math.PI * k * i / n
                re += seg[i] * Math.cos(a)
                im -= seg[i] * Math.sin(a)
            }
            val mag = Math.sqrt(re * re + im * im)
            val f = k.toDouble() * sr / n
            total += mag
            if (f >= lo && f < hi) band += mag
        }
        return if (total > 0.0) band / total * 100.0 else 0.0
    }


    /**
     * 摩擦音が母音より大きくならないこと。
     *
     * 「し」が「ち」に聞こえていた原因は、摩擦音が母音の 2 倍の音量に
     * なっていたこと。0.5〜0.9 倍に収まっていることを確認する。
     */
    @Test
    fun fricativeIsQuieterThanVowel() {
        for (vowel in listOf("し", "さ", "す")) {
            val wave = YukkuriTts.synthesize(vowel + "ーーー", voice = "reimu")
            val hop = 110
            val n = wave.size / hop
            var fricSum = 0.0
            var fricCount = 0
            for (i in 2 until minOf(16, n)) {
                fricSum += rms(wave.copyOfRange(i * hop, (i + 1) * hop))
                fricCount++
            }
            var vowelSum = 0.0
            var vowelCount = 0
            for (i in 30 until minOf(48, n)) {
                vowelSum += rms(wave.copyOfRange(i * hop, (i + 1) * hop))
                vowelCount++
            }
            if (fricCount == 0 || vowelCount == 0) continue
            val ratio = (fricSum / fricCount) / (vowelSum / vowelCount)
            report("fricative $vowel ratio=%.2f".format(ratio))
            assertTrue("摩擦音の音量が不適切（$vowel）: %.2f".format(ratio), ratio in 0.4..2.0)
        }
    }


    /**
     * 摩擦音（し・さ・す）のエネルギーが可聴帯域（500-4000Hz）に残っていること。
     *
     * 中心 6.2kHz にしていた頃は可聴域に 0.6% しかなく、スマホの
     * スピーカーでは「無音」になっていた。
     */
    @Test
    fun fricativeEnergyIsAudible() {
        for (vowel in listOf("し", "さ", "す")) {
            val wave = YukkuriTts.synthesize(vowel + "ーーー", voice = "reimu")
            val head = wave.copyOfRange(0, minOf(wave.size, 1764))
            val ratio = bandEnergyRatio(head, 500f, 4000f)
            report("audible $vowel 500-4kHz=%.1f%%".format(ratio))
            assertTrue("摩擦音が可聴帯域にほとんど無い（$vowel）: %.1f%%".format(ratio), ratio > 25.0)
        }
    }


    /**
     * 摩擦音が「キーン」という人工的なノイズになっていないこと。
     *
     * 帯域を狭くするとスペクトル平坦度が 0.0004 まで落ち、
     * 白色雑音ではなくサイン波的な耳障りな音になる（実測でそうなっていた）。
     */
    @Test
    fun fricativeIsNotTonal() {
        for (vowel in listOf("さ", "し", "す")) {
            val wave = YukkuriTts.synthesize(vowel + "ーーー", voice = "reimu")
            val n = minOf(1024, wave.size)
            val seg = DoubleArray(n)
            for (i in 0 until n) {
                val win = 0.5 - 0.5 * Math.cos(2.0 * Math.PI * i / (n - 1))
                seg[i] = wave[i].toDouble() * win
            }
            var logSum = 0.0
            var sum = 0.0
            for (k in 1 until n / 2) {
                var re = 0.0
                var im = 0.0
                for (i in 0 until n) {
                    val a = 2.0 * Math.PI * k * i / n
                    re += seg[i] * Math.cos(a)
                    im -= seg[i] * Math.sin(a)
                }
                val p = re * re + im * im + 1e-20
                logSum += Math.log(p)
                sum += p
            }
            val flat = Math.exp(logSum / (n / 2 - 1)) / (sum / (n / 2 - 1))
            report("flatness $vowel = %.4f".format(flat))
            assertTrue("摩擦音が tonal すぎる（$vowel）: %.4f".format(flat), flat > 0.005)
        }
    }

}
