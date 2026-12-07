"""
フォルマント合成のコア DSP。

設計方針（AquesTalk と VOICEVOX のいいとこどり）
------------------------------------------------
* AquesTalk 由来：少ないパラメータで明瞭に喋るフォルマント合成。母音 5 つ +
  子音種別のテーブルだけで音声を作るので、モデルファイルも GPU も不要。
* VOICEVOX 由来：F0（ピッチ）とパワーをなめらかな曲線として表現し、
  アクセント・感情スタイル・ポーズをまとめて制御する。合成器は
  「F0 カーブ + パワー + 母音/子音フレーム」を受け取るだけなので、
  将来 WORLD 等の外部 F0 推定器にも差し替えられる。

信号モデル（1 フレーム = 5ms）
------------------------------
    source(f0) → [放射特性] → 声道フィルタ(ケプストラム包絡 + 零点)
                → 子音ノイズ → 出力

声道フィルタは周波数領域で組み立てる：
    H(f) = 放射(1-exp(-jωT)) * LPC包絡 * 零点(1-r z^-1)
包絡はフォルマント（中心周波数・帯域幅・振幅）から作る。
これにより、子音の摩擦音・破裂音の「鋭さ」と、母音の「太さ」を
同じ枠組みでコントロールできる。
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

FRAME_MS = 5.0

# --------------------------------------------------------------------------
# 母音のフォルマント（男性話者基準 / Hz）。話者のスケール係数を掛けて使う。
# 値は日本語 5 母音の代表的な音響特性に基づく。
# --------------------------------------------------------------------------
# 補足：F1 が F0 より十分上にないと F1 が励振されず「い」が歯擦音
# （ち・し）のように聞こえる。実測で F1=300Hz / F0=237Hz だと第2倍音が
# 谷に落ちていたため、F1 を 390Hz・F2 を 1950Hz に寄せている。
VOWEL_FORMANTS = {
    # F1/F2 は本物 reimu.mp3 の LPC 実測（F1 450-550 / F2 1100-2200Hz）に
    # 合わせた。以前の 800/1200 は F1 が 1120Hz（scale 1.40 適用後）で、
    # 本物より 2 倍以上高く「あ」が明るすぎた（cent 1334 対 1060）。
    # 本物 reimu.mp3 の倍音実測（H1=0 / H2 -6.6 / H3 -17.8 / H4 -25.7 /
    # H5 -29.5 / H6 -25.1 dB, F0=273Hz）を再現する形。F1 は 280/450Hz の
    # 二重共鳴で 300-600Hz に塊を作り、帯域幅を 400Hz と広く取る。
    # 狭い F1（bw 110）だと H2 が -2.5dB と強すぎ、H4 以降が落ちすぎて
    # 「H3 が突出した薄い声」になっていた。
    "a": [(280, 400, 1.00), (450, 400, 0.80), (1650, 200, 0.95), (2500, 200, 0.45), (3400, 200, 0.15)],
    "i": [(390, 90, 1.00), (1950, 150, 0.58), (2800, 180, 0.36), (3700, 220, 0.16)],
    "u": [(360, 90, 1.00), (1350, 130, 0.52), (2300, 170, 0.30), (3400, 200, 0.14)],
    "e": [(480, 95, 1.00), (1850, 130, 0.60), (2550, 170, 0.38), (3500, 200, 0.16)],
    "o": [(520, 100, 1.00), (900, 120, 0.70), (2400, 170, 0.36), (3300, 200, 0.16)],
}

# 無声化した母音（さしすせそ の狭い母音など）用：包絡を弱く、息を混ぜる
@dataclass
class FormantTarget:
    formants: list[tuple[float, float, float]]
    voicing: float = 1.0        # 有声成分の強さ
    aspiration: float = 0.0     # 息ノイズの強さ
    frication: float = 0.0      # 摩擦ノイズの強さ
    fric_center: float = 0.0    # 摩擦ノイズの中心周波数
    fric_bw: float = 0.0        # 摩擦ノイズの帯域
    closure: float = 0.0        # 閉鎖（無音）の強さ
    nasal: float = 0.0          # 鼻音の減衰量（0..1）


# --------------------------------------------------------------------------
# 子音テーブル：(区間長ms, FormantTarget)
# 子音区間のあとに母音区間が続く。
# --------------------------------------------------------------------------
def _C(dur, **kw):
    return (dur, FormantTarget(**kw))


VOWEL_ONLY = FormantTarget(formants=VOWEL_FORMANTS["a"])

CONSONANTS: dict[str, tuple[float, FormantTarget]] = {
    # 破裂音：閉鎖 + 破裂（短い無音＋バースト）
    # バーストは全帯域のホワイトノイズではなく、低域寄りの短い雑音にする。
    # 全帯域だと 4〜8kHz にエネルギーが乗り「チリチリ」というノイズになる
    # （実測: 破裂音のフレームだけ高域エネルギー比が 60% まで跳ねていた）。
    "k": _C(55, formants=VOWEL_FORMANTS["a"], voicing=0.0, closure=0.85, frication=0.35,
            fric_center=2100, fric_bw=1400),
    "g": _C(50, formants=VOWEL_FORMANTS["a"], voicing=0.35, closure=0.55, frication=0.25,
            fric_center=1900, fric_bw=1300, nasal=0.25),
    "t": _C(48, formants=VOWEL_FORMANTS["a"], voicing=0.0, closure=0.85, frication=0.38,
            fric_center=3800, fric_bw=2000),
    "d": _C(45, formants=VOWEL_FORMANTS["a"], voicing=0.30, closure=0.55, frication=0.30,
            fric_center=3300, fric_bw=1800, nasal=0.25),
    "p": _C(55, formants=VOWEL_FORMANTS["a"], voicing=0.0, closure=0.90, frication=0.30,
            fric_center=1500, fric_bw=1200),
    "b": _C(45, formants=VOWEL_FORMANTS["a"], voicing=0.30, closure=0.60, frication=0.22,
            fric_center=1300, fric_bw=1100, nasal=0.22),
    # 破擦音
    "c": _C(62, formants=VOWEL_FORMANTS["i"], voicing=0.0, closure=0.62, frication=0.70,
            fric_center=3300, fric_bw=2400),
    "j": _C(60, formants=VOWEL_FORMANTS["i"], voicing=0.30, closure=0.45, frication=0.55,
            fric_center=3000, fric_bw=1700),
    "z": _C(65, formants=VOWEL_FORMANTS["u"], voicing=0.35, frication=0.60,
            fric_center=4200, fric_bw=2200),
    # 摩擦音
    # /s/ の摩擦は日本語では 4〜7kHz だが、スマホのスピーカーは 4kHz 以上が
    # ほとんど出ない。6.2kHz 中心だと可聴域に 0.6% しか残らず「無音」になるため、
    # 中心を下げると 4kHz 以上のヒス（＝「シャー」というノイズ）が減る。
    # 実測: 3.9kHz 中心だと 4〜8kHz が 48%、3.4kHz 中心だと 19%。
    # 明瞭度は 2〜4kHz でも保てる。
    "s": _C(105, formants=VOWEL_FORMANTS["i"], voicing=0.0, frication=0.90,
            fric_center=3400, fric_bw=2800),
    "f": _C(75, formants=VOWEL_FORMANTS["u"], voicing=0.0, frication=0.55,
            fric_center=2600, fric_bw=2400),
    "h": _C(65, formants=VOWEL_FORMANTS["a"], voicing=0.10, aspiration=0.75,
            frication=0.28, fric_center=1800, fric_bw=2400),
    # 鼻音
    "n": _C(60, formants=[(260, 70, 1.0), (1200, 200, 0.18), (2400, 260, 0.07), (3400, 300, 0.03)],
            voicing=0.75, nasal=0.55),
    "m": _C(65, formants=[(240, 70, 1.0), (1050, 190, 0.16), (2200, 250, 0.06), (3300, 300, 0.03)],
            voicing=0.75, nasal=0.55),
    # 流音
    "r": _C(35, formants=[(420, 90, 1.0), (1400, 150, 0.45), (2600, 200, 0.22), (3500, 250, 0.10)],
            voicing=0.85, nasal=0.12),
    # 半母音は短い母音として扱う
    "y": _C(45, formants=VOWEL_FORMANTS["i"], voicing=0.95),
    "w": _C(45, formants=VOWEL_FORMANTS["u"], voicing=0.95),
    "v": _C(55, formants=VOWEL_FORMANTS["u"], voicing=0.60, frication=0.25,
            fric_center=4000, fric_bw=2000),
}

# 撥音「ん」：後続の子音によって音色が変わるので近似として 3 種
HATSUON = {
    "default": FormantTarget(
        formants=[(250, 80, 1.0), (1250, 220, 0.14), (2400, 280, 0.06), (3400, 320, 0.03)],
        voicing=0.70, nasal=0.65),
}

# モーラ長（秒, 速度 1.0 のとき）
MORA_SEC = 0.115
PAUSE_MIN = 0.03


# --------------------------------------------------------------------------
# フォルマント包絡 → 伝達関数
# --------------------------------------------------------------------------
def resonance_response(freqs: np.ndarray, sr: int,
                       formants: list[tuple[float, float, float]],
                       scale: float = 1.0) -> np.ndarray:
    """
    2 次共鳴器の縦続による声道応答。

        H_k(z) = 1 / (1 - 2 r_k cos(theta_k) z^-1 + r_k^2 z^-2)

    を周波数応答で評価し、全フォルマント分を掛け合わせる。
    各共鳴器のスカートが ±6dB/oct で緩やかに落ちるので、
    フォルマント間の倍音も自然に残る（ガウス山の最大値方式だと
    谷が -34dB まで落ちて「こもった/こわれた」声になる）。

    振幅は F1 付近が最大になるように正規化する。
    """
    omega = 2.0 * np.pi * freqs / sr
    z1 = np.exp(-1j * omega)
    H = np.ones_like(omega, dtype=np.complex128)

    for f, bw, amp in formants:
        fc = f * scale
        bw_s = max(40.0, bw * max(0.7, scale))
        # ポール半径と角度
        # 帯域幅を広げる。狭い共鳴器はスカートが急で、F1 より下
        # （＝基音）が -30dB まで落ちて「細くこもった」声になる。
        r = np.exp(-np.pi * bw_s * 3.0 / sr)
        r = min(r, 0.9995)
        theta = 2.0 * np.pi * fc / sr
        # 極配置（共役極ペア）
        denom = 1.0 - 2.0 * r * np.cos(theta) * z1 + (r ** 2) * (z1 ** 2)
        H = H * (amp / denom)

    # ナイキスト端の暴れを抑える
    H = np.abs(H)
    return H


def _build_filter(freqs: np.ndarray, sr: int, formants, scale: float,
                  zero_freq: float = 0.0, zero_radius: float = 0.0,
                  tilt: float = 0.0) -> np.ndarray:
    """
    振幅応答 H(f) = 声門ローパス × 声道共鳴（縦続） × 放射特性。

    ・声道：2 次共鳴器の縦続（Klatt 方式）→ 自然なフォルマント遷移
    ・声門：-12dB/oct の低域通過（声帯の質量・粘性）
    ・放射：+6dB/oct（唇での微分）
    ・tilt：全体の明暗（0 でニュートラル、大きいほど暗い）
    """
    # 1) 声道の共鳴（縦続）
    H = resonance_response(freqs, sr, formants, scale)

    # 2) 声帯音源：1 次低域通過 ×2 （-12dB/oct）
    #    基準 tilt=0.35 をニュートラルとし、そこからの差を dB/oct で効かせる
    #    （喜び = 明るい / 悲しみ = 暗い がはっきり出るように）
    db_per_oct = (tilt - 0.35) * 11.0
    # 声帯音源の傾斜。-12dB/oct (指数 2) だと F2 以降が 20〜30dB 落ち、
    # 「い・う」が 99% 500Hz 未満＝こもった声になっていた。
    # 指数 0.7 なら F2 が -2dB 前後で残り、基音も適正レベルになる。
    ref = np.maximum(freqs, 60.0) / 300.0
    # 指数は 1.4。
    # 声帯音源 -12dB/oct ＋ 放射 +6dB/oct ＝ 正味 -6dB/oct が音声合成の
    # 標準（World/VOICEVOX 系もこの傾斜で声道のフォルマントを保つ）。
    # 以前は 2.4（正味 -14dB/oct）で 250-400Hz の占有率だけを合わせて
    # いたが、声道応答に対して H1 +17dB / F2 -14dB / F3 -30dB / F4 -54dB
    # も傾けており、フォルマントを 12〜28dB 潰していた。
    # その結果「い」が「あ」より暗く（cent 489 vs 788）、「う」が最低
    # （456Hz）という母音の崩壊が起きていた。1.0 では i 1192 /
    # u 915 / e 1345 / o 861 と母音の高低関係が正しくなる。
    h_src = 1.0 / (1.0 + ref ** 1.4) * (ref ** (-db_per_oct / 6.02))

    # 3) 放射特性（唇での微分）。本物の高域の落ち方に合わせて 0.8 乗。
    rad = np.maximum(2.0 * np.sin(np.pi * freqs / sr + 1e-6), 1e-5) ** 0.8

    H = H * h_src * rad

    # 4) 低域シェルフ：基音（200Hz 付近）を持ち上げる。
    #    共鳴器だけだと基音が F1 より 25〜34dB 低くなり、声が薄い。
    #    200Hz を +6dB 持ち上げると自然な「太さ」になる。
    # 中心 150Hz・+3dB。強くしすぎると 1kHz 付近の谷が深くなり
    # 「こもる」（2.0@200Hz だと 1kHz が -16dB だった）。
    low = np.exp(-0.5 * (np.log2(np.maximum(freqs, 80.0) / 150.0)) ** 2)
    H = H * (1.0 + 1.0 * low)

    # 5) ピーク正規化（過大振幅による発散防止）
    mx = H.max()
    if mx > 0:
        H = H / mx
    return H


# --------------------------------------------------------------------------
# パラメータ列 → 音声
# --------------------------------------------------------------------------
@dataclass
class Params:
    """フレーム単位の合成パラメータ（TTS フロントエンドの出力形式）。"""

    sr: int
    f0: np.ndarray            # Hz, 0 = 無声
    power: np.ndarray         # linear 0..1
    vowel: list[str | None]   # 各フレームの母音（None は子音/無音）
    formants: list[list[tuple[float, float, float]]]
    voicing: np.ndarray
    aspiration: np.ndarray
    frication: np.ndarray
    fric_center: np.ndarray
    fric_bw: np.ndarray
    nasal: np.ndarray
    tilt: np.ndarray
    formant_scale: np.ndarray


# 摩擦音の音量を母音に対してどこまで許すか（これ以上は「ち」寄りに聞こえる）
target_fric_ratio = 1.0


def synthesize(p: Params, seed: int = 0) -> np.ndarray:
    """パラメータ列から波形を作る。"""
    sr = p.sr
    n_frames = len(p.f0)
    hop = int(sr * FRAME_MS / 1000)
    n = n_frames * hop
    rng = np.random.default_rng(seed)

    # フレームをサンプル単位へ補間
    t_frames = (np.arange(n_frames) + 0.5) * FRAME_MS / 1000
    t = np.arange(n) / sr

    def interp(x: np.ndarray) -> np.ndarray:
        return np.interp(t, t_frames, x)

    f0 = interp(p.f0)
    power = interp(p.power)
    voicing = interp(p.voicing)
    aspiration = interp(p.aspiration)
    frication = interp(p.frication)
    fric_center = interp(p.fric_center)
    fric_bw = interp(p.fric_bw)
    tilt = interp(p.tilt)
    fscale = interp(p.formant_scale)

    # ---- 励振源：位相蓄積 + Rosenberg 声門流量モデルの微分
    phase = np.cumsum(np.maximum(f0, 1e-3) / sr) % 1.0
    glottal = _glottal_wave(phase, sr, f0)

    # ---- 声道フィルタの時間変化を STFT で適用
    out_voiced = _apply_time_varying_filter(
        glottal * voicing * power, p, sr, hop, fscale, tilt, interp)

    # 声道フィルタのピーク正規化で有声源は 1/2000 まで小さくなる。
    # 摩擦音と比べられるよう、ここで有声部を O(1) に戻しておく。
    _vm = power > 0.25
    if np.count_nonzero(_vm) > sr // 50:
        _rv = float(np.sqrt((out_voiced[_vm] ** 2).mean())) + 1e-9
        out_voiced = out_voiced * (0.28 / _rv)

    # ---- 摩擦ノイズ（子音）
    noise = rng.standard_normal(n)
    # 摩擦音は母音より小さめに。max_gain で「正規化による持ち上げ」を制限する。
    # さらに立ち上がり/立ち下がりを滑らかにしないと、オン/オフの段差が
    # クリック（「プスッ」）として聞こえる。
    fric_env = _smooth_frames(frication, 3)   # サンプル長（interp 済み）を平滑化
    # g**0.7 で「小さい区間」を持ち上げる。g をそのまま掛けると、
    # エンベロープの裾（g≈0.05）では実質無音になり、摩擦音が短く切れて
    # 「し」が破擦音「ち」のように聞こえる。
    # 摩擦区間の中だけで正規化し、母音へ向かう power の立ち上がりを
    # 使わない（そのまま掛けると摩擦音が母音の音量まで膨らむ）。
    fric_norm = fric_env / max(1e-6, float(np.max(fric_env)))
    # fric_env はここではすでにサンプル長（interp 済み）
    fric_env_s = fric_norm
    # 摩擦区間の代表パワー（区間内の有音フレームの中央値）。
    span_mask = fric_norm > 0.15
    ref_power = float(np.median(power[span_mask])) if span_mask.any() else 0.25
    fric_gain = np.power(np.clip(fric_norm * ref_power, 0.0, 1.5), 0.7)
    # 中心周波数・帯域も滑らかに（段差があるとバンドが飛んでクリックになる）
    # target_rms は「gain=1 のときの摩擦音の音量」。0.06 程度が母音と同程度になる。
    # 以前 0.075 にしていたが、正規化で 6 倍近く持ち上げられて摩擦音が
    # 母音の 2 倍の音量になり、「し」が破擦音「ち」のように聞こえていた。
    fc_s = _smooth_frames(fric_center, 3)
    fb_s = _smooth_frames(fric_bw, 3)
    out_fric = _apply_noise_filter(noise, fric_gain, fc_s, fb_s, sr, hop)
    _ = (fc_s, fb_s)  # 帯域はノイズフィルタ内で使い切っている
    # 摩擦音の音量は「gain=1 で合成したときの実測 RMS」を基準に決める。
    # フレームごとの正規化は窓の重なりで誤差が出て、窓長が変わると音量が
    # 大きくずれるため、実際に合成した波形から測る。
    # 可聴帯域（500-4000Hz）で測る：スマホのスピーカーは 4kHz 以上が
    # ほとんど出ないので、全帯域で揃えると摩擦音だけ聞こえなくなる。
    fric_ratio_target = 1.0
    fric_peak = float(np.max(fric_gain))
    if fric_peak > 0.02:
        active = _first_active_span(fric_gain, thresh=0.5 * fric_peak)
        if active is not None:
            idx = np.where(active)[0]
            if len(idx) > 8:
                q1, q3 = int(len(idx) * 0.25), int(len(idx) * 0.75)
                core = np.zeros_like(active)
                core[idx[q1:q3]] = True
            else:
                core = active
            # 摩擦音の代表 RMS（鳴っている全区間・全帯域）
            cur = float(np.sqrt((out_fric[active] ** 2).mean())) + 1e-9
            # 基準：有声部全体の RMS。フォルマント形状で可聴帯域の
            # エネルギーが 8 倍振れる（「さ」は低いフォルマントに集中）ため、
            # 帯域で測ると摩擦音のレベルが母音に引きずられる。
            voiced_mask = (power > 0.3 * max(1e-6, float(np.max(power)))) & (fric_env_s < 0.05)
            if not voiced_mask.any():
                voiced_mask = power > 0.3 * max(1e-6, float(np.max(power)))
            ref = float(np.sqrt((out_voiced[voiced_mask] ** 2).mean())) + 1e-9
            if cur > 1e-6 and ref > 1e-6:
                # 摩擦音は母音の target_fric_ratio 倍に合わせる。
                # ここでは「有声成分に対する比」だけ決めておき、実際の
                # スケーリングは最終段の後（有声部を 0.28 に正規化した後）で
                # 行う。ここで掛けると、その後ろの正規化で有声部だけが
                # 引き上げられ、摩擦音が取り残されて 1/17 に小さくなる。
                fric_ratio_target = float(np.clip(target_fric_ratio * ref / cur, 0.002, 300.0))

    # ---- 息成分（breathiness）
    # ノイズを足すと周期性が壊れて「かすれ声」になるので、
    # 有声源の振幅をゆっくり揺らして息っぽさを出す（周期は保たれる）。
    if fric_ratio_target != 1.0:
        out_fric = out_fric * fric_ratio_target

    breath = np.clip(aspiration * voicing, 0.0, 1.5)
    out_voiced = out_voiced * _breath_modulation(breath, sr, rng)

    y = out_voiced + out_fric

    # 文頭のクリック防止：最初の 6ms をフェードイン、末尾 8ms をフェードアウト
    fade_in = int(sr * 0.006)
    if 0 < fade_in < n:
        for i in range(fade_in):
            y[i] = y[i] * (i / fade_in)
    fade_out = int(sr * 0.008)
    if 0 < fade_out < n:
        for i in range(fade_out):
            y[n - 1 - i] = y[n - 1 - i] * (i / fade_out)
    # 有声部の音量を揃える。フォルマント形状で音量が 4 倍振れると
    # 「機械的」に聞こえる（自然な日本語は 10〜15% の変動）。
    # power はサンプル長（この関数内で補間済み）
    voiced_frames = power > 0.25
    if np.count_nonzero(voiced_frames) > sr // 50:
        cur = float(np.sqrt((y[voiced_frames] ** 2).mean())) + 1e-9
        target = 0.16
        # 揺らぎは残す（完全に一定にすると不自然）
        y = y * float(np.clip(target / cur, 0.4, 2.5))

    # 軽いサチュレーションとハイパスで「ゆっくり」らしい張りを出す
    y = np.tanh(y * 1.4) * 0.85
    y = _highpass(y, sr, 70.0)
    # 帯域制限（AquesTalk10 は 16kHz、Nyquist 8kHz）。tanh の飽和で生じた
    # 8kHz 以上の成分は「折り返し」として耳に付き、特に「い」で目立つ。
    # 7kHz の 2 次ローパスで 8kHz 以上を実質落とすと、8-11kHz の
    # エネルギーが 0.60% → 0.15% になり、声の質感はほぼ変わらない。
    y = _lowpass2(y, sr, 7000.0)
    # 最終ゲインは「有声部の RMS」で決める。全体のピークで正規化すると
    # 摩擦音やバーストの尖ったピークに引っ張られ、母音が小さくなる
    # （子音のある音だけ母音が 1/40 に潰れていた）。
    # ピークが 0.98 を超える場合だけ、はみ出さないよう追加で抑える。
    voiced = power > 0.25
    if np.count_nonzero(voiced) > sr // 50:
        rms_v = float(np.sqrt((y[voiced] ** 2).mean())) + 1e-9
        y = y * (0.28 / rms_v)

    peak = float(np.max(np.abs(y)))
    if peak > 0.98:
        y = y * (0.98 / peak)
    return y.astype(np.float32)


def _glottal_wave(phase: np.ndarray, sr: int, f0: np.ndarray) -> np.ndarray:
    """
    有声源：Rosenberg 声門流量モデルの微分（＝声帯の体積速度波形）。

    以前は帯域制限インパルス列だったが、尖り度（peak/mean|x|）が 52 も
    あり、ほぼクリックの連続だった。これが「硬い・耳に刺さる」原因。
    Rosenberg モデルの 1 階微分なら尖り度 4.9 で、
    自然な声帯波形に近い。

        g(t) = 0.5(1 - cos(pi t / Tp))      (0 <= t < Tp)
        g(t) = cos(pi (t - Tp) / 2Tn)       (Tp <= t < Tp+Tn)
        g(t) = 0                            (それ以外)

    位相は f0 の積分から作る（解析的な位相なので周期の揺らぎがない）。
    """
    n = len(phase)
    if n == 0:
        return np.zeros(0)

    # 位相 0..1 を開大期(0.4)・閉鎖期(0.16)・開放期(残り) に分ける
    # 開大期・閉鎖期を長めに取ると、より滑らかで耳に優しい
    # （尖り度 4.8 → 3.5、ピーク/RMS 3.0 → 2.6）
    tp, tn = 0.55, 0.22
    g = np.zeros(n)
    m1 = phase < tp
    m2 = (phase >= tp) & (phase < tp + tn)
    g[m1] = 0.5 * (1.0 - np.cos(np.pi * phase[m1] / tp))
    g[m2] = np.cos(np.pi * (phase[m2] - tp) / (2.0 * tn))

    # 声門流量の微分＝声帯の励振波形。位相方向の微分なので
    # サンプル差分より滑らかで、ジッタが出ない。
    dg = np.gradient(g)
    # プリエンファシス（高域強調）。
    # Rosenberg 波形は低域に寄りすぎており、0.7 では「い」の F2 が
    # 出力の 0.9% しか残らず、母音が区別できなかった。
    # 0.92 で 16.5% まで戻り、母音の差が聞き取れるようになる。
    y = np.empty_like(dg)
    y[0] = dg[0]
    y[1:] = dg[1:] - 0.92 * dg[:-1]
    # 声帯音源の帯域制限（2 次バターワース、2.6kHz）。
    # Rosenberg 波形を微分すると、閉鎖の段差が広帯域のクリック列になり
    # 2kHz 以上のエネルギーが 44% を占める。声道フィルタが落とすものの、
    # その傾斜は緩いので高域が漏れ、シャープネス（耳への刺激）が
    # い 1.24 / え 1.25 acum まで上がっていた。
    # 2.6kHz で絞ると い 8.1% / え 12.4% に下がり、シャープネスは
    # 1.11 / 1.16 へ。LPC で測ったフォルマントは動かない
    # （い F2 2308 → 2303Hz）ので、母音の区別は保たれる。
    # AquesTalk も「滑らかな声帯音源」を使っており、これがその実装。
    y = _lowpass2(y, sr, 2600.0)
    pk = float(np.max(np.abs(y)))
    if pk > 1e-12:
        y = y / pk
    return y


def _lowpass(x: np.ndarray, sr: int, fc: float) -> np.ndarray:
    """1 次 IIR ローパス（位相遅れは小さいので波形の形を保つ）。"""
    if len(x) == 0:
        return x
    a = float(np.exp(-2.0 * np.pi * fc / sr))
    out = np.empty_like(x)
    acc = 0.0
    for i in range(len(x)):
        acc = a * acc + (1.0 - a) * x[i]
        out[i] = acc
    return out


def _apply_time_varying_filter(x: np.ndarray, p: Params, sr: int, hop: int,
                              fscale: np.ndarray, tilt: np.ndarray, interp) -> np.ndarray:
    """
    STFT 領域でフレームごとにフォルマントフィルタを掛ける。

    解析窓にハン（窓長 4hop）→ フィルタ → 短い合成窓（hop）で重畳加算する。
    解析窓と合成窓を二重に掛けると周期的な振幅変調（＝倍音間のノイズ）が
    出るため、「ハン窓の FFT/IFFT でフレームを切り出し、合成時は 1 ブロック
    ずつ重ねる」だけにして、最後に窓和で割って振幅を一定に保つ。
    """
    n = len(x)
    win = max(4 * hop, 64)
    window = np.hanning(win)

    n_frames = len(p.f0)
    n_frames_out = int(np.ceil(n / hop)) + 2
    freqs = np.fft.rfftfreq(win, 1.0 / sr)

    padded = np.pad(x, (win, win + hop), mode="constant")
    out = np.zeros(len(padded))
    norm = np.zeros(len(padded))

    for i in range(n_frames_out):
        start = i * hop + win // 2
        seg = padded[start:start + win]
        if len(seg) < win:
            seg = np.pad(seg, (0, win - len(seg)))

        fi = min(n_frames - 1, int(round(i)))
        fmts = p.formants[fi]
        sc = float(fscale[min(len(fscale) - 1, i * hop)])
        tl = float(tilt[min(len(tilt) - 1, i * hop)])

        H = _build_filter(freqs, sr, fmts, sc, tilt=tl)
        S = np.fft.rfft(seg * window)
        y = np.fft.irfft(S * H, n=win)

        # 合成窓は hann の二乗を使わない（振幅変調を避ける）
        out[start:start + win] += y * window
        norm[start:start + win] += window ** 2

    out = out / np.maximum(norm, 1e-6)
    return out[win:win + n]


def _apply_noise_filter(noise: np.ndarray, gain: np.ndarray, center: np.ndarray,
                        bw: np.ndarray, sr: int, hop: int,
                        target_rms: float = 0.16,
                        max_gain: float = 1.0) -> np.ndarray:
    """
    時間変化するバンドパスでノイズを整形する。

    各フレームで『フィルタ後の RMS を target_rms に合わせてから gain を掛ける』
    ので、摩擦音・息の音量が母音と揃い、子音だけ突出しない。
    """
    n = len(noise)
    win = max(4 * hop, 64)
    window = np.hanning(win)
    freqs = np.fft.rfftfreq(win, 1.0 / sr)
    padded = np.pad(noise, (win, win), mode="constant")
    out = np.zeros(len(padded))
    norm = np.zeros(len(padded))
    total = int(np.ceil(n / hop))
    for i in range(total):
        s0 = int(i * hop)
        center_i = s0 + win
        start = center_i - win // 2
        seg = padded[start:start + win]
        if len(seg) < win:
            seg = np.pad(seg, (0, win - len(seg)))
        si = min(s0, n - 1)
        g = float(gain[si])
        if g > 1e-3:
            c = float(center[si])
            b = max(300.0, float(bw[si]))
            H = np.exp(-0.5 * ((freqs - c) / (b * 0.35)) ** 2)
            Sp = np.fft.rfft(seg * window)
            y = np.fft.irfft(Sp * H, n=win)
            rms = np.sqrt((y ** 2).mean()) + 1e-9
            # 正規化で音量を持ち上げすぎると母音より子音が大きくなる
            # （＝「プスッ」というノイズ）。g と max_gain で抑える。
            y = y * (target_rms / rms) * min(g, max_gain)
        else:
            y = np.zeros(win)
        out[start:start + win] += y * window
        norm[start:start + win] += window ** 2
    out = out / np.maximum(norm, 1e-6)
    return out[win:win + n]


def _first_active_span(gain: np.ndarray, thresh: float = 0.03):
    """最初に現れる『摩擦が鳴っている区間』のマスクを返す。"""
    on = gain > thresh
    if not on.any():
        return None
    i = int(np.argmax(on))
    j = i
    n = len(on)
    while j < n and (on[j] or (j + 1 < n and on[j + 1])):
        j += 1
    mask = np.zeros(len(gain), dtype=bool)
    mask[i:j] = True
    return mask if mask.any() else None


def _band_rms(x: np.ndarray, mask: np.ndarray | None, sr: int, lo: float, hi: float) -> float:
    """x の [lo, hi) Hz 帯の RMS（mask を渡すとその範囲だけ）。"""
    if len(x) < 32:
        return 0.0
    n = len(x)
    # 窓は掛けない。ハン窓はパワーを半分にするので、RMS の絶対値が
    # ずれて摩擦音の音量補正が狂う（実測で 6 倍ずれた）。
    X = np.fft.rfft(x)
    fr = np.fft.rfftfreq(n, 1.0 / sr)
    X[(fr < lo) | (fr >= hi)] = 0
    y = np.fft.irfft(X, n=n)
    if mask is not None:
        y = y[mask]
        if len(y) == 0:
            return 0.0
    return float(np.sqrt((y ** 2).mean()))


def _smooth_frames(x: np.ndarray, n: int) -> np.ndarray:
    """フレーム列を移動平均で滑らかにする（エンベロープの段差＝クリック防止）。"""
    if n <= 0 or len(x) < 3:
        return x
    k = np.ones(2 * n + 1) / (2 * n + 1)
    pad = np.pad(x, (n, n), mode="edge")
    return np.convolve(pad, k, mode="valid")[: len(x)]


def _breath_modulation(breath: np.ndarray, sr: int, rng) -> np.ndarray:
    """
    息っぽさ（breathiness）を有声源の振幅変調として作る。

    * 低周波のランダムゆらぎ（10〜30Hz 程度）で振幅を揺らす
    * 有声周期は変わらないので F0 も周期性も保たれる
    breath が 0 なら完全に無変調（1.0）を返す。
    """
    n = len(breath)
    if n == 0 or float(np.max(breath)) < 1e-3:
        return np.ones(n)
    # 粗いサンプリングの乱数を補間して「ゆらぎ」を作る
    step = max(1, int(sr / 120))
    n_knots = n // step + 2
    knots = rng.standard_normal(n_knots)
    # 2 回平滑化して 10〜30Hz 帯のゆらぎに寄せる
    k = np.ones(3) / 3.0
    knots = np.convolve(knots, k, mode="same")
    knots = np.convolve(knots, k, mode="same")
    knots /= (np.std(knots) + 1e-9)
    t_knots = np.arange(n_knots) * step
    mod = np.interp(np.arange(n), t_knots, knots)
    # breath=1 で ±35% の振幅ゆらぎ
    return np.clip(1.0 + 0.35 * breath * mod, 0.2, 1.8)


def _lowpass2(x: np.ndarray, sr: int, fc: float, q: float = 0.7071) -> np.ndarray:
    """2 次バターワース・ローパス（帯域制限用）。"""
    if len(x) == 0:
        return x
    w0 = 2.0 * np.pi * fc / sr
    c = float(np.cos(w0))
    alpha = float(np.sin(w0) / (2.0 * q))
    b0, b1, b2 = (1.0 - c) / 2.0, 1.0 - c, (1.0 - c) / 2.0
    a0, a1, a2 = 1.0 + alpha, -2.0 * c, 1.0 - alpha
    b0, b1, b2, a1, a2 = b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0
    y = np.empty_like(x)
    x1 = x2 = y1 = y2 = 0.0
    for i in range(len(x)):
        v = float(x[i])
        o = b0 * v + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        x2, x1, y2, y1 = x1, v, y1, o
        y[i] = o
    return y


def _highpass(x: np.ndarray, sr: int, fc: float) -> np.ndarray:
    """1次ハイパス（DC と低域のゴロつき除去）。"""
    a = np.exp(-2 * np.pi * fc / sr)
    y = np.empty_like(x)
    prev_x = 0.0
    prev_y = 0.0
    for i in range(len(x)):
        prev_y = a * (prev_y + x[i] - prev_x)
        prev_x = x[i]
        y[i] = prev_y
    return y
