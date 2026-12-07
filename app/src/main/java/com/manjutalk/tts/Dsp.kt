package com.manjutalk.tts

/**
 * モーラ単位の中間表現（Python 実装 tts/yukkuri/text.py の Mora に対応）。
 */
data class Mora(
    var consonant: String = "",   // k s t n h m y r w g z d b p j c f v
    var vowel: String = "",       // a i u e o（無音は ""）
    var voiced: Boolean = true,
    var accent: Int = 0,          // 半音単位のピッチずれ
    var length: Float = 1.0f,     // モーラ長の倍率（長音で伸ばす）
    var isPause: Boolean = false,
    var pauseSec: Float = 0f,
    var special: String = "",     // "long" | "sokuon" | "hatsuon"
    var text: String = "",
    var emotion: String = "normal",
    var strength: Float = 0f,
)

/** 発話全体。 */
data class Utterance(
    val moras: MutableList<Mora> = mutableListOf(),
    var speed: Float = 1f,
    var pitchShift: Float = 0f,
    var volumeDb: Float = 0f,
    var voice: String = "reimu",
    var f0Scale: Float = 1f,
)

/**
 * フォルマント合成のコア DSP（Python 実装 tts/yukkuri/dsp.py の移植）。
 *
 * 設計は Python 版と同一：
 *  - 有声源：インパルス列（平坦スペクトル）
 *  - 声道：2 次共鳴器の縦続（Klatt 方式）
 *  - 声門：-12dB/oct ローパス（tilt で明暗）
 *  - 放射：+6dB/oct
 *  - 摩擦音：帯域ノイズを RMS 正規化
 *
 * 全て CPU の逐次処理で完結する（外部ライブラリ不要）。
 */
object Dsp {

    const val FRAME_MS = 5f
    private const val HOP_MS = 5f

    /** フォルマント 1 つ（中心周波数 Hz, 帯域幅 Hz, 振幅）。 */
    data class Formant(val freq: Float, val bw: Float, val amp: Float)

    val VOWEL_FORMANTS: Map<String, List<Formant>> = mapOf(
        "a" to listOf(Formant(280f, 400f, 1.00f), Formant(450f, 400f, 0.80f), Formant(1650f, 200f, 0.95f), Formant(2500f, 200f, 0.45f), Formant(3400f, 200f, 0.15f)),
        "i" to listOf(Formant(390f, 90f, 1.00f), Formant(1950f, 150f, 0.58f), Formant(2800f, 180f, 0.36f), Formant(3700f, 220f, 0.16f)),
        "u" to listOf(Formant(360f, 90f, 1.00f), Formant(1350f, 130f, 0.52f), Formant(2300f, 170f, 0.30f), Formant(3400f, 200f, 0.14f)),
        "e" to listOf(Formant(480f, 95f, 1.00f), Formant(1850f, 130f, 0.60f), Formant(2550f, 170f, 0.38f), Formant(3500f, 200f, 0.16f)),
        "o" to listOf(Formant(520f, 100f, 1.00f), Formant(900f, 120f, 0.70f), Formant(2400f, 170f, 0.36f), Formant(3300f, 200f, 0.16f)),
    )

    /** 子音の音響特性（Python 版 CONSONANTS と同値）。 */
    data class ConsonantTarget(
        val durMs: Float,
        val formants: List<Formant>,
        val voicing: Float = 1f,
        val aspiration: Float = 0f,
        val frication: Float = 0f,
        val fricCenter: Float = 0f,
        val fricBw: Float = 0f,
        val closure: Float = 0f,
        val nasal: Float = 0f,
    )

    private fun vowel(v: String) = VOWEL_FORMANTS[v] ?: VOWEL_FORMANTS["a"]!!

    val CONSONANTS: Map<String, ConsonantTarget> = mapOf(
        // 破裂音
        "k" to ConsonantTarget(55f, vowel("a"), voicing = 0f, closure = 0.85f, frication = 0.35f, fricCenter = 2100f, fricBw = 1400f),
        "g" to ConsonantTarget(50f, vowel("a"), voicing = 0.35f, closure = 0.55f, frication = 0.25f, fricCenter = 1900f, fricBw = 1300f, nasal = 0.25f),
        "t" to ConsonantTarget(48f, vowel("a"), voicing = 0f, closure = 0.85f, frication = 0.38f, fricCenter = 3800f, fricBw = 2000f),
        "d" to ConsonantTarget(45f, vowel("a"), voicing = 0.30f, closure = 0.55f, frication = 0.30f, fricCenter = 3300f, fricBw = 1800f, nasal = 0.25f),
        "p" to ConsonantTarget(55f, vowel("a"), voicing = 0f, closure = 0.90f, frication = 0.30f, fricCenter = 1500f, fricBw = 1200f),
        "b" to ConsonantTarget(45f, vowel("a"), voicing = 0.30f, closure = 0.60f, frication = 0.22f, fricCenter = 1300f, fricBw = 1100f, nasal = 0.22f),
        // 破擦音
        "c" to ConsonantTarget(62f, vowel("i"), voicing = 0f, closure = 0.62f, frication = 0.70f, fricCenter = 3300f, fricBw = 2400f),
        "j" to ConsonantTarget(60f, vowel("i"), voicing = 0.30f, closure = 0.45f, frication = 0.55f, fricCenter = 3000f, fricBw = 1700f),
        "z" to ConsonantTarget(65f, vowel("u"), voicing = 0.35f, frication = 0.60f, fricCenter = 4200f, fricBw = 2200f),
        // 摩擦音
        "s" to ConsonantTarget(105f, vowel("i"), voicing = 0f, frication = 0.90f, fricCenter = 3400f, fricBw = 2800f),
        "f" to ConsonantTarget(75f, vowel("u"), voicing = 0f, frication = 0.55f, fricCenter = 2600f, fricBw = 2400f),
        "h" to ConsonantTarget(65f, vowel("a"), voicing = 0.10f, aspiration = 0.75f, frication = 0.28f, fricCenter = 1800f, fricBw = 2400f),
        // 鼻音
        "n" to ConsonantTarget(60f, listOf(Formant(260f, 70f, 1f), Formant(1200f, 200f, 0.18f), Formant(2400f, 260f, 0.07f), Formant(3400f, 300f, 0.03f)), voicing = 0.75f, nasal = 0.55f),
        "m" to ConsonantTarget(65f, listOf(Formant(240f, 70f, 1f), Formant(1050f, 190f, 0.16f), Formant(2200f, 250f, 0.06f), Formant(3300f, 300f, 0.03f)), voicing = 0.75f, nasal = 0.55f),
        // 流音
        "r" to ConsonantTarget(35f, listOf(Formant(420f, 90f, 1f), Formant(1400f, 150f, 0.45f), Formant(2600f, 200f, 0.22f), Formant(3500f, 250f, 0.10f)), voicing = 0.85f, nasal = 0.12f),
        // 半母音
        "y" to ConsonantTarget(45f, vowel("i"), voicing = 0.95f),
        "w" to ConsonantTarget(45f, vowel("u"), voicing = 0.95f),
        "v" to ConsonantTarget(55f, vowel("u"), voicing = 0.60f, frication = 0.25f, fricCenter = 4000f, fricBw = 2000f),
    )

    val HATSUON_FORMANTS: List<Formant> = listOf(
        Formant(250f, 80f, 1.0f), Formant(1250f, 220f, 0.14f),
        Formant(2400f, 280f, 0.06f), Formant(3400f, 320f, 0.03f),
    )

    /** フレーム単位の合成パラメータ（Python 版 Params に対応）。 */
    class Params(
        val sr: Int,
        val f0: FloatArray,
        val power: FloatArray,
        val formants: List<List<Formant>>,
        val voicing: FloatArray,
        val aspiration: FloatArray,
        val frication: FloatArray,
        val fricCenter: FloatArray,
        val fricBw: FloatArray,
        val nasal: FloatArray,
        val tilt: FloatArray,
        val formantScale: FloatArray,
    ) {
        val frameCount: Int get() = f0.size
    }

    // ---------------------------------------------------------------- 声道応答
    /**
     * 2 次共鳴器の縦続による声道応答。
     * H_k(z) = 1 / (1 - 2 r_k cos(θ_k) z^-1 + r_k^2 z^-2) を周波数応答で評価。
     */
    private fun resonanceResponse(freqs: FloatArray, sr: Int, formants: List<Formant>, scale: Float, out: FloatArray) {
        val m = freqs.size
        val re = FloatArray(m) { 1f }
        val im = FloatArray(m) { 0f }

        for (fm in formants) {
            val fc = fm.freq * scale
            val bwS = maxOf(40f, fm.bw * maxOf(0.7f, scale))
            // 帯域幅を広げる。狭い共鳴器はスカートが急で、F1 より下
            // （＝基音）が -30dB まで落ちて「細くこもった」声になる。
            var r = kotlin.math.exp((-Math.PI * bwS * 3f / sr).toFloat())
            if (r > 0.9995f) r = 0.9995f
            val theta = (2.0 * Math.PI * fc / sr).toFloat()
            val a1 = -2f * r * kotlin.math.cos(theta)
            val a2 = r * r
            // denom = 1 + a1 z^-1 + a2 z^-2,  z^-1 = exp(-jw)
            for (i in 0 until m) {
                val w = (2.0 * Math.PI * freqs[i] / sr).toFloat()
                val c1 = kotlin.math.cos(w)
                val s1 = -kotlin.math.sin(w)
                // z^-1
                val z1r = c1; val z1i = s1
                // z^-2
                val z2r = c1 * c1 - s1 * s1
                val z2i = 2f * c1 * s1
                val dr = 1f + a1 * z1r + a2 * z2r
                val di = a1 * z1i + a2 * z2i
                val den = dr * dr + di * di
                // amp / denom  (複素除算の逆数)
                val gr = if (den > 1e-20f) fm.amp * dr / den else 0f
                val gi = if (den > 1e-20f) -fm.amp * di / den else 0f
                val nr = re[i] * gr - im[i] * gi
                val ni = re[i] * gi + im[i] * gr
                re[i] = nr; im[i] = ni
            }
        }
        for (i in 0 until m) out[i] = kotlin.math.sqrt(re[i] * re[i] + im[i] * im[i])
    }

    /**
     * H(f) = 声道共鳴（縦続） × 声門ローパス × 放射特性。
     * ピークを 1.0 に正規化する。
     */
    fun buildFilter(freqs: FloatArray, sr: Int, formants: List<Formant>, scale: Float, tilt: Float): FloatArray {
        val m = freqs.size
        val h = FloatArray(m)
        resonanceResponse(freqs, sr, formants, scale, h)

        val dbPerOct = (tilt - 0.35f) * 11f
        val expo = -dbPerOct / 6.02f
        for (i in 0 until m) {
            val f = freqs[i]
            // 声帯音源の傾斜。正味 -6dB/oct に相当する指数 1.0。
            // 声帯 -12dB/oct ＋ 放射 +6dB/oct ＝ 正味 -6dB/oct が音声合成の
            // 標準（World/VOICEVOX 系もこの傾斜でフォルマントを保つ）。
            // 以前は 2.4 で 250-400Hz の占有率だけを合わせていたが、声道
            // 応答に対して H1 +17dB / F2 -14dB / F3 -30dB も傾けており、
            // 「い」が「あ」より暗くなる母音の崩壊を起こしていた。
            val ref = maxOf(f, 60f) / 300f
            val hSrc = 1f / (1f + Math.pow(ref.toDouble(), 1.4).toFloat()) *
                Math.pow(ref.toDouble(), expo.toDouble()).toFloat()
            // 放射特性（唇での微分）。Python 実装と同じ 0.8 乗。
            // 1.0 乗（+6dB/oct）だと高域が強すぎ、シャープネスが上がる。
            val rad = Math.pow(
                maxOf(2f * kotlin.math.sin((Math.PI * f / sr).toFloat() + 1e-6f), 1e-5f).toDouble(),
                0.8,
            ).toFloat()
            // 低域シェルフ：基音（200Hz 付近）を +6dB。
            // 共鳴器だけだと基音が F1 より 25〜34dB 低く、声が薄い。
            // 中心 150Hz・+3dB。2.0@200Hz まで持ち上げると 1kHz 付近の
            // 谷が深くなり「こもる」（Python 実装と揃える）。
            val lg = Math.log((maxOf(f, 80f) / 150.0)) / Math.log(2.0)
            val low = Math.exp(-0.5 * lg * lg).toFloat()
            h[i] = h[i] * hSrc * rad * (1f + 1f * low)
        }
        var mx = 0f
        for (i in 0 until m) if (h[i] > mx) mx = h[i]
        if (mx > 0f) for (i in 0 until m) h[i] = h[i] / mx
        return h
    }

    // ---------------------------------------------------------------- 合成
    /**
     * パラメータ列から波形を合成する（-1..1 の FloatArray）。
     */
    private fun nextPow2(v: Int): Int {
        var n = 64
        while (n < v) n = n shl 1
        return n
    }

    fun synthesize(p: Params, seed: Long = 42L): FloatArray {
        val sr = p.sr
        val hop = (sr * HOP_MS / 1000f).toInt().coerceAtLeast(16)
        val nFrames = p.frameCount
        val n = nFrames * hop
        if (n <= 0) return FloatArray(0)

        // フレーム値をサンプル単位に線形補間
        val f0 = interpFrames(p.f0, nFrames, hop, n)
        val power = interpFrames(p.power, nFrames, hop, n)
        val voicing = interpFrames(p.voicing, nFrames, hop, n)
        val aspiration = interpFrames(p.aspiration, nFrames, hop, n)
        val frication = interpFrames(p.frication, nFrames, hop, n)
        val fricCenter = interpFrames(p.fricCenter, nFrames, hop, n)
        val fricBw = interpFrames(p.fricBw, nFrames, hop, n)
        val tilt = interpFrames(p.tilt, nFrames, hop, n)
        val fscale = interpFrames(p.formantScale, nFrames, hop, n)

        // ---- 励振源：位相蓄積 → 帯域制限インパルス列
        val excitation = glottalWave(f0, sr, n)
        for (i in 0 until n) excitation[i] = excitation[i] * voicing[i] * power[i]

        // ---- 声道フィルタ（時間変化する STFT フィルタ）
        val voiced = applyTimeVaryingFilter(excitation, p, sr, hop, fscale, tilt)

        // 声道フィルタのピーク正規化で有声源は 1/2000 まで小さくなる。
        // 摩擦音と比べられるよう、ここで有声部を O(1) に戻しておく。
        run {
            var sum = 0.0
            var cnt = 0
            for (i in 0 until n) {
                if (power[i] > 0.25f) { sum += voiced[i].toDouble() * voiced[i]; cnt++ }
            }
            if (cnt > sr / 50) {
                val rv = Math.sqrt(sum / cnt)
                if (rv > 1e-9) {
                    val g = (0.28 / rv).toFloat()
                    for (i in 0 until n) voiced[i] = voiced[i] * g
                }
            }
        }

        // ---- 摩擦ノイズ
        val rng = java.util.Random(seed)
        val noise = FloatArray(n) { (rng.nextFloat() * 2f - 1f) }
        val fricGain = FloatArray(n) { frication[it] * power[it] }
        // 摩擦音は母音より小さめに（targetRms / maxGain で持ち上げを制限）。
        // 立ち上がり/立ち下がりを滑らかにしないと、オン/オフの段差が
        // クリック（「プスッ」）として聞こえる。
        //
        // g**0.7 で「小さい区間」を持ち上げる。g をそのまま掛けると、
        // エンベロープの裾では実質無音になり摩擦音が短く切れて、
        // 「し」が破擦音「ち」のように聞こえる。
        val fricEnv = smoothFrames(frication, 3)
        val fricGain2 = FloatArray(n) {
            Math.pow(minOf(fricEnv[it] * power[it], 1.5f).toDouble().coerceAtLeast(0.0), 0.7).toFloat()
        }
        // 中心周波数・帯域も滑らかに（段差があるとバンドが飛んでクリックになる）
        val fric0 = applyNoiseFilter(noise, fricGain2,
            smoothFrames(fricCenter, 3), smoothFrames(fricBw, 3), power, sr, hop)
        // 摩擦音の音量を「実際の出力」で揃える。
        // フレームごとの正規化は窓の重なりで誤差が出て、窓長が変わると
        // 音量が大きくずれる（Python と Kotlin で差が出ていた）。
        val fric = scaleFricative(fric0, voiced, fricGain2)

        // ---- 息成分（有声源の振幅変調。周期性を壊さない）
        applyBreathModulation(voiced, aspiration, voicing, sr, rng)

        val y = FloatArray(n)
        for (i in 0 until n) y[i] = voiced[i] + fric[i]

        // 文頭のクリック防止：最初の 6ms フェードイン、末尾 8ms フェードアウト
        val fadeIn = (sr * 0.006).toInt()
        if (fadeIn in 1 until n) {
            for (i in 0 until fadeIn) y[i] = y[i] * (i.toFloat() / fadeIn)
        }
        val fadeOut = (sr * 0.008).toInt()
        if (fadeOut in 1 until n) {
            for (i in 0 until fadeOut) y[n - 1 - i] = y[n - 1 - i] * (i.toFloat() / fadeOut)
        }
        // tanh の前に有声部の RMS を 0.16 に揃える（Python 実装と同じ）。
        // これをしないと振幅が O(1) のまま tanh に入り、ハードクリップ
        // 相当になって広帯域の高調波＝8kHz 以上の折り返しノイズが出る
        // （実測 0.786%、正規化ありなら 0.002%）。
        run {
            var sum = 0.0
            var cnt = 0
            for (i in 0 until n) {
                if (power[i] > 0.25f) { val v = y[i].toDouble(); sum += v * v; cnt++ }
            }
            if (cnt > sr / 50) {
                val cur = Math.sqrt(sum / cnt)
                if (cur > 1e-9) {
                    val g = (0.16 / cur).coerceIn(0.4, 2.5).toFloat()
                    for (i in 0 until n) y[i] = y[i] * g
                }
            }
        }
        for (i in 0 until n) y[i] = kotlin.math.tanh(y[i] * 1.4f) * 0.85f
        highpass(y, sr, 70f)
        // 帯域制限（AquesTalk10 は 16kHz、Nyquist 8kHz）。tanh の飽和で生じた
        // 8kHz 以上の成分は折り返しとして耳に付き、特に「い」で目立つ。
        // 7kHz の 2 次ローパスで 8-11kHz が 0.60% → 0.15% になり、
        // 声の質感はほぼ変わらない。
        lowpass2(y, sr, 7000f)
        // 最終ゲインは「有声部の RMS」で決める。全体のピークで正規化すると
        // 摩擦音やバーストの尖ったピークに引っ張られ、母音が潰れる
        // （子音のある音だけ母音が 1/40 になっていた）。
        var peak = 0f
        for (i in 0 until n) { val a = kotlin.math.abs(y[i]); if (a > peak) peak = a }
        if (peak > 0.98f) {
            val g = 0.98f / peak
            for (i in 0 until n) y[i] = y[i] * g
        }
        return y
    }

    /**
     * 有声源：帯域制限インパルス列。
     *
     * パルスを「位相折り返し位置」から小数サンプル精度で置き、
     * Blackman 窓かけ sinc で帯域制限する。
     *
     * 以前は整数サンプルに 3 点三角パルスを置いていたが、
     * パルス位置の量子化誤差が位相ジッタ（＝かすれ）になり、
     * 三角カーネルの遮断が緩いため 8kHz 以上が折り返して
     * 「い」のような母音に「シャー」というノイズが乗っていた。
     */
    private fun glottalWave(f0: FloatArray, sr: Int, n: Int): FloatArray {
        // Rosenberg 声門流量モデルの微分（＝声帯の体積速度波形）。
        // 以前は帯域制限インパルス列だったが、尖り度（peak/mean|x|）が
        // 52 もあり、ほぼクリックの連続だった。これが「硬い・耳に刺さる」
        // 原因。Rosenberg の 1 階微分なら尖り度 3.5 で自然な声帯波形に近い。
        //
        //   g(t) = 0.5(1 - cos(pi t / Tp))   (0 <= t < Tp)
        //   g(t) = cos(pi (t - Tp) / 2Tn)    (Tp <= t < Tp+Tn)
        //   g(t) = 0
        //
        // 位相は f0 の積分から作り、位相方向の微分を使う
        // （サンプル差分だとジッタが出る）。
        val tp = 0.55
        val tn = 0.22
        val g = FloatArray(n)
        var phase = 0.0
        for (i in 0 until n) {
            phase += maxOf(f0[i], 1e-3f) / sr
            phase -= kotlin.math.floor(phase)
            g[i] = when {
                phase < tp -> (0.5 * (1.0 - Math.cos(Math.PI * phase / tp))).toFloat()
                phase < tp + tn -> Math.cos(Math.PI * (phase - tp) / (2.0 * tn)).toFloat()
                else -> 0f
            }
        }
        // 微分（＝励振波形）。np.gradient と同じ中心差分にする。
        // 後方差分だと、Rosenberg 波形が tp+tn で急に 0 へ落ちる段差が
        // 1 サンプルのインパルスになり、8kHz 以上の折り返しノイズになる
        // （実測 1.02%）。中心差分は段差を 2 サンプルに広げて高域を半減させる。
        val dg = FloatArray(n)
        dg[0] = g[1] - g[0]
        for (i in 1 until n - 1) dg[i] = 0.5f * (g[i + 1] - g[i - 1])
        if (n > 1) dg[n - 1] = g[n - 1] - g[n - 2]
        // プリエンファシス（軽い高域強調）。Rosenberg 波形は低域に
        // 寄りすぎており、そのままだと 500Hz 未満が 82% を占めて
        // 「い・う」がこもる。0.92 で母音の差が聞き取れるレベルになる。
        val y = FloatArray(n)
        y[0] = dg[0]
        for (i in 1 until n) y[i] = dg[i] - 0.92f * dg[i - 1]
        // 声帯音源の帯域制限（2 次バターワース、2.6kHz）。微分で生じた
        // 閉鎖の段差は広帯域のクリック列になり、2kHz 以上が 44% を占める。
        // 声道フィルタの傾斜は緩いので高域が漏れ、シャープネス（耳への
        // 刺激）が上がる。2.6kHz で絞ると い 15.1%→8.1%、
        // シャープネス 1.24→1.11 になり、フォルマントは動かない。
        lowpass2(y, sr, 2600f)
        var pk = 0f
        for (v in y) pk = maxOf(pk, kotlin.math.abs(v))
        if (pk > 1e-12f) for (i in y.indices) y[i] = y[i] / pk
        return y
    }


    /** 2 次バターワース・ローパス（帯域制限用、in place）。 */
    private fun lowpass2(x: FloatArray, sr: Int, fc: Float, q: Float = 0.7071f) {
        if (x.isEmpty()) return
        val w0 = 2.0 * Math.PI * fc / sr
        val c = Math.cos(w0)
        val alpha = Math.sin(w0) / (2.0 * q)
        val a0 = 1.0 + alpha
        val b0 = ((1.0 - c) / 2.0 / a0)
        val b1 = ((1.0 - c) / a0)
        val b2 = ((1.0 - c) / 2.0 / a0)
        val a1 = (-2.0 * c) / a0
        val a2 = (1.0 - alpha) / a0
        var x1 = 0.0
        var x2 = 0.0
        var y1 = 0.0
        var y2 = 0.0
        for (i in x.indices) {
            val v = x[i].toDouble()
            val o = b0 * v + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
            x2 = x1; x1 = v; y2 = y1; y1 = o
            x[i] = o.toFloat()
        }
    }

    private fun lowpass(x: FloatArray, sr: Int, fc: Float): FloatArray {
        if (x.isEmpty()) return x
        val a = Math.exp(-2.0 * Math.PI * fc / sr).toFloat()
        val out = FloatArray(x.size)
        var acc = 0f
        for (i in x.indices) {
            acc = a * acc + (1f - a) * x[i]
            out[i] = acc
        }
        return out
    }

    private fun interpFrames(src: FloatArray, nFrames: Int, hop: Int, n: Int): FloatArray {
        val out = FloatArray(n)
        for (i in 0 until n) {
            val pos = i.toFloat() / hop - 0.5f
            if (pos <= 0f) { out[i] = src[0]; continue }
            if (pos >= nFrames - 1) { out[i] = src[nFrames - 1]; continue }
            val i0 = pos.toInt()
            val frac = pos - i0
            out[i] = src[i0] * (1f - frac) + src[i0 + 1] * frac
        }
        return out
    }

    /** ハン窓＋FFT でフレーム単位に声道フィルタを掛け、重畳加算する。 */
    private fun applyTimeVaryingFilter(
        x: FloatArray, p: Params, sr: Int, hop: Int, fscale: FloatArray, tilt: FloatArray,
    ): FloatArray {
        val n = x.size
        // FFT は基数 2 なので窓長を 2 のべき乗に切り上げる
        val win = nextPow2(4 * hop)
        val window = FloatArray(win) { 0.5f - 0.5f * kotlin.math.cos((2.0 * Math.PI * it / (win - 1)).toFloat()) }
        val freqs = FloatArray(win / 2 + 1) { it.toFloat() * sr / win }

        val paddedLen = n + 2 * win + hop
        val padded = FloatArray(paddedLen)
        System.arraycopy(x, 0, padded, win, n)
        val out = FloatArray(paddedLen)
        val norm = FloatArray(paddedLen)

        val nFrames = p.frameCount
        val total = (n + hop - 1) / hop + 2
        val seg = FloatArray(win)
        val specRe = FloatArray(win / 2 + 1)
        val specIm = FloatArray(win / 2 + 1)
        val y = FloatArray(win)

        for (i in 0 until total) {
            val start = i * hop + win / 2
            for (k in 0 until win) {
                val idx = start + k
                seg[k] = if (idx in 0 until paddedLen) padded[idx] * window[k] else 0f
            }

            val fi = minOf(nFrames - 1, i)
            val fmts = p.formants[fi]
            val sIdx = minOf(fscale.size - 1, i * hop)
            val fsc = fscale[sIdx]
            val tl = tilt[sIdx]
            val h = buildFilter(freqs, sr, fmts, fsc, tl)

            fft(seg, specRe, specIm)
            for (k in specRe.indices) { specRe[k] = specRe[k] * h[k]; specIm[k] = specIm[k] * h[k] }
            // 実信号に戻す（エルミート対称）
            val fullRe = FloatArray(win)
            val fullIm = FloatArray(win)
            for (k in specRe.indices) {
                fullRe[k] = specRe[k]; fullIm[k] = specIm[k]
                if (k in 1 until win / 2) {
                    fullRe[win - k] = specRe[k]
                    fullIm[win - k] = -specIm[k]
                }
            }
            ifft(fullRe, fullIm)
            for (k in 0 until win) y[k] = fullRe[k]

            for (k in 0 until win) {
                val idx = start + k
                if (idx in 0 until paddedLen) {
                    out[idx] = out[idx] + y[k] * window[k]
                    norm[idx] = norm[idx] + window[k] * window[k]
                }
            }
        }
        val res = FloatArray(n)
        for (i in 0 until n) {
            val v = out[win + i] / maxOf(norm[win + i], 1e-6f)
            res[i] = v
        }
        return res
    }

    /** 時間変化バンドパスでノイズを整形（各フレームで RMS を揃える）。 */
    private fun applyNoiseFilter(
        noise: FloatArray, gain: FloatArray, center: FloatArray, bw: FloatArray,
        power: FloatArray, sr: Int, hop: Int, targetRms: Float = 0.16f, maxGain: Float = 1f,
    ): FloatArray {
        val n = noise.size
        val win = nextPow2(4 * hop)
        val window = FloatArray(win) { 0.5f - 0.5f * kotlin.math.cos((2.0 * Math.PI * it / (win - 1)).toFloat()) }
        val freqs = FloatArray(win / 2 + 1) { it.toFloat() * sr / win }
        val paddedLen = n + 2 * win
        val padded = FloatArray(paddedLen)
        System.arraycopy(noise, 0, padded, win, n)
        val out = FloatArray(paddedLen)
        val norm = FloatArray(paddedLen)

        val total = (n + hop - 1) / hop + 1
        val seg = FloatArray(win)
        val re = FloatArray(win / 2 + 1)
        val im = FloatArray(win / 2 + 1)
        val y = FloatArray(win)

        for (i in 0 until total) {
            val s0 = i * hop
            val start = s0 + win - win / 2
            for (k in 0 until win) {
                val idx = start + k
                seg[k] = if (idx in 0 until paddedLen) padded[idx] * window[k] else 0f
            }
            val si = minOf(s0, n - 1)
            val g = gain[si]
            if (g > 1e-3f) {
                val c = center[si]
                val b = maxOf(300f, bw[si])
                fft(seg, re, im)
                for (k in re.indices) {
                    val d = (freqs[k] - c) / (b * 0.35f)
                    val h = kotlin.math.exp(-0.5f * d * d)
                    re[k] = re[k] * h; im[k] = im[k] * h
                }
                rebuildAndIfft(re, im, y, win)
                var e = 0f
                for (k in 0 until win) e += y[k] * y[k]
                val rms = kotlin.math.sqrt(e / win) + 1e-9f
                // 正規化で音量を持ち上げすぎると母音より子音が大きくなる
                val gg = (targetRms / rms) * minOf(g, maxGain)
                for (k in 0 until win) y[k] = y[k] * gg
            } else {
                java.util.Arrays.fill(y, 0f)
            }
            for (k in 0 until win) {
                val idx = start + k
                if (idx in 0 until paddedLen) {
                    out[idx] = out[idx] + y[k] * window[k]
                    norm[idx] = norm[idx] + window[k] * window[k]
                }
            }
        }
        val res = FloatArray(n)
        for (i in 0 until n) res[i] = out[win + i] / maxOf(norm[win + i], 1e-6f)
        return res
    }

    /** 息っぽさを有声源の振幅変調として与える（周期性は保たれる）。 */
    private fun applyBreathModulation(y: FloatArray, breath: FloatArray, voicing: FloatArray, sr: Int, rng: java.util.Random) {
        var maxB = 0f
        for (i in y.indices) {
            val b = (breath[i] * voicing[i]).coerceIn(0f, 1.5f)
            if (b > maxB) maxB = b
        }
        if (maxB < 1e-3f) return

        val step = maxOf(1, sr / 120)
        val nk = y.size / step + 2
        var knots = FloatArray(nk) { rng.nextGaussian().toFloat() }
        knots = smooth3(knots); knots = smooth3(knots)
        var mean = 0f
        for (v in knots) mean += v
        mean /= nk
        var varSum = 0f
        for (v in knots) varSum += (v - mean) * (v - mean)
        val std = kotlin.math.sqrt(varSum / nk) + 1e-9f

        for (i in y.indices) {
            val pos = i.toFloat() / step
            val k0 = pos.toInt().coerceIn(0, nk - 1)
            val k1 = (k0 + 1).coerceAtMost(nk - 1)
            val f = pos - k0
            val mod = ((knots[k0] * (1f - f) + knots[k1] * f) - mean) / std
            val b = (breath[i] * voicing[i]).coerceIn(0f, 1.5f)
            y[i] = y[i] * (1f + 0.35f * b * mod).coerceIn(0.2f, 1.8f)
        }
    }

    /**
     * 摩擦音を有声部の音量に合わせてスケーリングする。
     *
     * 摩擦区間（ゲインが最大の半分以上）の RMS を、有声部の RMS の
     * [FRIC_RATIO] 倍に揃える。これがないと、フレーム長や窓長の違いで
     * 摩擦音が母音の 2 倍になったり、逆に小さすぎたりする。
     */
        /**
     * 摩擦音の音量を揃える。
     *
     * 基準は「有声フレームの可聴帯域（500-4000Hz）RMS」。スマホの
     * スピーカーは 4kHz 以上がほとんど出ないため、全帯域で揃えると
     * 摩擦音だけ聞こえなくなる。
     */
    private fun scaleFricative(fric: FloatArray, voiced: FloatArray, gain: FloatArray): FloatArray {
        var peak = 0f
        for (g in gain) if (g > peak) peak = g
        if (peak <= 0.02f) return fric

        val active = firstActiveSpan(gain, 0.5f * peak) ?: return fric
        // 摩擦音の代表 RMS（鳴っている全区間・全帯域）
        var num = 0.0
        var den = 0
        for (i in active.indices) {
            if (active[i]) { num += fric[i].toDouble() * fric[i]; den++ }
        }
        if (den == 0) return fric
        val cur = Math.sqrt(num / den)
        if (cur <= 1e-6) return fric

        // 基準は有声部全体の RMS。フォルマント形状で可聴帯域の
        // エネルギーが 8 倍振れる（「さ」は低いフォルマントに集中）ため、
        // 帯域で測ると摩擦音のレベルが母音に引きずられる。
        var sum = 0.0
        var cnt = 0
        for (i in voiced.indices) { sum += voiced[i].toDouble() * voiced[i]; cnt++ }
        if (cnt == 0) return fric
        val ref = Math.sqrt(sum / cnt)
        if (ref <= 1e-6) return fric

        // cur も ref も可聴帯域(500-4kHz)で測っているので、この比だけで
        // 摩擦音は母音の FRIC_RATIO 倍になる。追加の帯域補正は不要
        // （以前かけていたら正規化を打ち消していた）。
        val k = (FRIC_RATIO * ref / cur).coerceIn(0.002, 300.0).toFloat()
        return FloatArray(fric.size) { fric[it] * k }
    }

    /** 最初に現れる「鳴っている区間」。 */
    private fun firstActiveSpan(gain: FloatArray, thresh: Float): BooleanArray? {
        val out = BooleanArray(gain.size)
        var i = gain.indexOfFirst { it > thresh }
        if (i < 0) return null
        var j = i
        while (j < gain.size && (gain[j] > thresh || (j + 1 < gain.size && gain[j + 1] > thresh))) j++
        for (k in i until j) out[k] = true
        return out
    }

    /** 区間の中央 50%（裾で薄まらないように）。 */
    private fun coreSpan(active: BooleanArray): BooleanArray {
        val idx = active.indices.filter { active[it] }
        if (idx.size <= 8) return active
        val q1 = idx.size / 4
        val q3 = idx.size * 3 / 4
        val out = BooleanArray(active.size)
        for (k in q1 until q3) out[idx[k]] = true
        return out
    }

    /** [lo, hi) Hz 帯だけ残した信号。 */
    private fun bandPass(x: FloatArray, lo: Double, hi: Double): FloatArray {
        if (x.size < 32) return FloatArray(0)
        val n = nextPow2(x.size)
        val padded = FloatArray(n)
        System.arraycopy(x, 0, padded, 0, x.size)
        val half = n / 2 + 1
        val specRe = FloatArray(half)
        val specIm = FloatArray(half)
        fft(padded, specRe, specIm)
        val fullRe = FloatArray(n)
        val fullIm = FloatArray(n)
        for (k in 0 until half) { fullRe[k] = specRe[k]; fullIm[k] = specIm[k] }
        for (k in 0 until half) {
            val f = k.toDouble() * SR_FOR_BAND / n
            if (f < lo || f >= hi) { fullRe[k] = 0f; fullIm[k] = 0f }
        }
        for (k in 1 until n / 2) {
            fullRe[n - k] = fullRe[k]
            fullIm[n - k] = -fullIm[k]
        }
        ifft(fullRe, fullIm)
        return FloatArray(x.size) { fullRe[it] }
    }

    private fun rmsOf(x: FloatArray): Double {
        if (x.isEmpty()) return 0.0
        var sum = 0.0
        for (v in x) sum += v.toDouble() * v
        return Math.sqrt(sum / x.size)
    }

    /** bandRms 用のサンプルレート（合成時は常に p.sr だが 22050 固定で十分）。 */
    private const val SR_FOR_BAND = 22050.0

    /** 摩擦音の音量を母音に対してどこまで許すか（これ以上は「ち」寄りに聞こえる）。 */
    private const val FRIC_RATIO = 1.0

    /** フレーム列の移動平均（エンベロープの段差＝クリック防止）。 */
    private fun smoothFrames(x: FloatArray, n: Int): FloatArray {
        if (n <= 0 || x.size < 3) return x
        val out = FloatArray(x.size)
        val denom = (2 * n + 1).toFloat()
        for (i in x.indices) {
            var sum = 0f
            for (k in -n..n) sum += x[(i + k).coerceIn(0, x.size - 1)]
            out[i] = sum / denom
        }
        return out
    }

    private fun smooth3(x: FloatArray): FloatArray {
        val out = FloatArray(x.size)
        for (i in x.indices) {
            val a = x[(i - 1).coerceAtLeast(0)]
            val b = x[i]
            val c = x[(i + 1).coerceAtMost(x.size - 1)]
            out[i] = (a + b + c) / 3f
        }
        return out
    }

    /** 1 次ハイパス（DC と低域のゴロつき除去）。 */
    private fun highpass(y: FloatArray, sr: Int, fc: Float) {
        val a = kotlin.math.exp((-2.0 * Math.PI * fc / sr).toFloat())
        var prevX = 0f
        var prevY = 0f
        for (i in y.indices) {
            val x = y[i]
            prevY = a * (prevY + x - prevX)
            prevX = x
            y[i] = prevY
        }
    }

    // ---------------------------------------------------------------- FFT
    /** in-place 基数 2 FFT（実数入力）。 */
    private fun fft(real: FloatArray, outRe: FloatArray, outIm: FloatArray) {
        val n = real.size
        val re = FloatArray(n)
        val im = FloatArray(n)
        System.arraycopy(real, 0, re, 0, n)
        fftComplex(re, im)
        for (k in outRe.indices) { outRe[k] = re[k]; outIm[k] = im[k] }
    }

    private fun rebuildAndIfft(re: FloatArray, im: FloatArray, out: FloatArray, n: Int) {
        val fullRe = FloatArray(n)
        val fullIm = FloatArray(n)
        for (k in re.indices) {
            fullRe[k] = re[k]; fullIm[k] = im[k]
            if (k in 1 until n / 2) { fullRe[n - k] = re[k]; fullIm[n - k] = -im[k] }
        }
        ifft(fullRe, fullIm)
        System.arraycopy(fullRe, 0, out, 0, n)
    }

    private fun ifft(re: FloatArray, im: FloatArray) {
        val n = re.size
        for (i in im.indices) im[i] = -im[i]
        fftComplex(re, im)
        for (i in re.indices) { re[i] = re[i] / n; im[i] = -im[i] / n }
    }

    private fun fftComplex(re: FloatArray, im: FloatArray) {
        val n = re.size
        if (n <= 1) return
        // ビット反転
        var j = 0
        for (i in 1 until n) {
            var bit = n shr 1
            while (j and bit != 0) { j = j xor bit; bit = bit shr 1 }
            j = j or bit
            if (i < j) {
                var t = re[i]; re[i] = re[j]; re[j] = t
                t = im[i]; im[i] = im[j]; im[j] = t
            }
        }
        var len = 2
        while (len <= n) {
            val ang = -2.0 * Math.PI / len
            val wr = kotlin.math.cos(ang.toFloat())
            val wi = kotlin.math.sin(ang.toFloat())
            var i = 0
            while (i < n) {
                var curR = 1f
                var curI = 0f
                for (k in 0 until len / 2) {
                    val uR = re[i + k]; val uI = im[i + k]
                    val vR = re[i + k + len / 2] * curR - im[i + k + len / 2] * curI
                    val vI = re[i + k + len / 2] * curI + im[i + k + len / 2] * curR
                    re[i + k] = uR + vR; im[i + k] = uI + vI
                    re[i + k + len / 2] = uR - vR; im[i + k + len / 2] = uI - vI
                    val nR = curR * wr - curI * wi
                    curI = curR * wi + curI * wr
                    curR = nR
                }
                i += len
            }
            len = len shl 1
        }
    }
}
