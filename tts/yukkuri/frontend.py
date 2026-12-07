"""
テキスト → 合成パラメータ列（TTS のフロントエンド）。

VOICEVOX 的な「F0 カーブ + パワー + 音素フレーム」を明示的に作る。
このレイヤーだけ差し替えれば、将来 WORLD/ニューラル音響モデルにも接続できる。
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from . import dsp
from .text import Mora, Utterance, parse, to_hiragana

# --------------------------------------------------------------------------
# 声（キャラクタ）
# --------------------------------------------------------------------------
@dataclass
class VoiceProfile:
    name: str
    f0_base: float        # 基本周波数（Hz）
    formant_scale: float  # 声道長の逆数スケール（1.15 = 子供/女性寄り）
    tilt: float           # スペクトル傾斜（大きいほど暗い）
    vibrato_rate: float   # Hz
    vibrato_depth: float  # 半音
    jitter: float         # ゆらぎ（半音）


VOICES: dict[str, VoiceProfile] = {
    # ゆっくり霊夢 = AquesTalk10 の F1E（AquesTalk-F1 の後継）。
    # 声質パラメータは AquesTalk の「女性1 / 速度100 / 音程100」に合わせる。
    # 音程を下げずに tilt を上げると 2kHz 以上のざらつきが減り、
    # シャープネスが 1.06 → 1.01 acum になって耳当たりが柔らかくなる。
    # F0 は本物 reimu.mp3 の実測（中央値 285Hz、レンジ 210-317Hz、
    # 抑揚は下 5.3 半音 / 上 +1.9 半音）。f0_base 275 で文章の中央値が
    # 286Hz・抑揚 下5.2/上+2.4 となり本物に一致する（265 では 279Hz）。
    "reimu": VoiceProfile("れいむ", f0_base=275.0, formant_scale=1.40, tilt=0.40,
                          vibrato_rate=5.4, vibrato_depth=0.16, jitter=0.10),
    # ゆっくり魔理沙 = AquesTalk10 の F2E。
    # AquesTalk の開発者によれば F2E は「F1E との違いを明確にした」声質で、
    # 「ゆっくり霊夢と魔理沙の掛け合いが似通っていて混同しやすい」のを
    # 解消するために作られている。つまり差は「音程」ではなく「声質」。
    # AquesTalk の pit は基本素片ごとにデフォルトが異なるので、
    # 霊夢と同じ音程100でも声質で区別できるのが正しい。
    # 声道長（formant_scale）で F1 を 937Hz → 785Hz と 152Hz 下げ、
    # 音程は 205Hz のまま揃えている。
    "marisa": VoiceProfile("まりさ", f0_base=265.0, formant_scale=1.00, tilt=0.60,
                           vibrato_rate=4.8, vibrato_depth=0.12, jitter=0.13),
    # 汎用（男性寄り）
    "low": VoiceProfile("low", f0_base=112.0, formant_scale=0.95, tilt=0.65,
                        vibrato_rate=4.4, vibrato_depth=0.10, jitter=0.12),
}
VOICE_ALIASES = {
    "れいむ": "reimu", "霊夢": "reimu", "reimu": "reimu",
    "まりさ": "marisa", "魔理沙": "marisa", "marisa": "marisa",
    "ゆっくり": "reimu",
}

# --------------------------------------------------------------------------
# 感情スタイル（VOICEVOX のスタイルに相当）
#   f0: 基本周波数の倍率        range: 抑揚の倍率
#   rate: 話速の倍率（>1 で遅い） bright: 明るさ（正で明るい）
#   power: 音量倍率             breath: 息成分
#   vib: ビブラート倍率         rise: 文末の上がり
# --------------------------------------------------------------------------
STYLES: dict[str, dict[str, float]] = {
    "normal":    dict(f0=1.00, range=1.00, rate=1.00, bright=0.00, power=1.00, breath=0.00, vib=1.00, rise=0.0),
    "joy":       dict(f0=1.08, range=1.35, rate=0.93, bright=0.55, power=1.08, breath=0.05, vib=1.30, rise=1.2),
    "fun":       dict(f0=1.05, range=1.30, rate=0.90, bright=0.45, power=1.05, breath=0.05, vib=1.20, rise=0.8),
    "angry":     dict(f0=1.04, range=1.20, rate=0.92, bright=0.25, power=1.18, breath=0.10, vib=0.70, rise=-0.4),
    "sad":       dict(f0=0.92, range=0.62, rate=1.16, bright=-0.45, power=0.82, breath=0.35, vib=0.60, rise=-1.2),
    "shy":       dict(f0=1.03, range=0.85, rate=1.08, bright=-0.15, power=0.80, breath=0.30, vib=0.90, rise=0.4),
    "troubled":  dict(f0=0.97, range=0.78, rate=1.05, bright=-0.25, power=0.88, breath=0.18, vib=0.80, rise=-0.6),
    "surprised": dict(f0=1.12, range=1.45, rate=0.88, bright=0.60, power=1.10, breath=0.12, vib=0.60, rise=1.6),
    "whisper":   dict(f0=1.00, range=0.80, rate=1.05, bright=-0.10, power=0.55, breath=1.60, vib=0.50, rise=0.0),
}


def _blend_style(name: str, strength: float) -> dict[str, float]:
    s = STYLES.get(name, STYLES["normal"])
    k = max(0.0, min(1.0, strength))
    out = {}
    for key, v in s.items():
        base = STYLES["normal"][key]
        out[key] = base + (v - base) * k
    return out


# --------------------------------------------------------------------------
# フレーム生成
# --------------------------------------------------------------------------
MORA_SEC = 0.126          # 1モーラ長（速度 1.0）
FRAME_SEC = 0.005         # 1 フレーム = 5ms

# フレーム数の丸め。
# 0.1575 / 0.005 のように「ちょうど .5」になる値は、言語や演算順序によって
# 31.499999999999996 と 31.500000000000004 に分かれる。round() の銀行家丸めは
# この差で 1 フレーム狂うため、「+0.5 して floor（ε 付き）」に統一する。
_ROUND_EPS = 1e-6


def frames_of(seconds: float) -> int:
    return max(1, int(math.floor(seconds / FRAME_SEC + 0.5 + _ROUND_EPS)))
VOWEL_STEADY_RATIO = 0.62


def _formant_scale_for_vowel(v: str, base: float) -> float:
    # 母音ごとの微調整（AquesTalk 系の「明るい a」「暗い u」）
    tweak = {"a": 1.00, "i": 1.03, "u": 0.97, "e": 1.00, "o": 0.98}[v]
    return base * tweak


@dataclass
class PhraseInfo:
    """ポーズで区切られたひとかたまり。"""

    start: int          # モーラ index（含む）
    end: int            # モーラ index（含まない）
    accent: int         # アクセント核（このモーラの直後で下がる）
    question: bool
    exclaim: bool


def _phrases(moras: list[Mora]) -> list[PhraseInfo]:
    phrases: list[PhraseInfo] = []
    start = 0
    for idx, m in enumerate(moras):
        if m.is_pause:
            if idx > start:
                phrases.append(_make_phrase(moras, start, idx))
            start = idx + 1
    if start < len(moras):
        phrases.append(_make_phrase(moras, start, len(moras)))
    return phrases


def _make_phrase(moras: list[Mora], start: int, end: int) -> PhraseInfo:
    # アクセント核：明示指定（accent != 0）を優先、無ければ簡易推定
    accent = -1
    for i in range(start, end):
        if moras[i].accent != 0:
            accent = i
            break
    if accent < 0:
        accent = _guess_accent(moras, start, end)

    question = False
    exclaim = False
    if end - 1 >= start:
        last_text = moras[end - 1].text
        question = last_text in ("?", "？")
        exclaim = last_text in ("!", "！")
    return PhraseInfo(start=start, end=end, accent=accent, question=question, exclaim=exclaim)


def _guess_accent(moras: list[Mora], start: int, end: int) -> int:
    """
    簡易アクセント推定（日本語の「頭高・中高・平板」をゆるく再現）。

    * 2モーラ以下：平板
    * 語頭が無声子音のみで始まる長い語：中高（後ろから2番目あたりで下がる）
    * それ以外：頭高気味に1モーラ目で下げる
    AquesTalk も辞書なしでは似た近似をしており、不自然さは出にくい。
    """
    n = end - start
    if n <= 2:
        return -1
    first = moras[start]
    if first.consonant in ("k", "s", "t", "h", "p", "c", "f"):
        return start + max(1, n - 2)
    return start


def _mora_dur(m: Mora, speed: float, style_rate: float) -> float:
    base = MORA_SEC * speed * style_rate
    if m.special == "sokuon":
        return base * 0.72
    if m.special == "hatsuon":
        return base * 0.85
    return base * m.length


def _cons_dur(cons: str, speed: float, style_rate: float) -> float:
    if cons in dsp.CONSONANTS:
        d = dsp.CONSONANTS[cons][0] / 1000.0
        return min(d * speed * style_rate, _MORA_CAP)
    return 0.0


_MORA_CAP = 0.20


def build_params(utt: Utterance, *, sr: int = 22050, text: str = "", seed: int = 0) -> dsp.Params:
    """Utterance から合成パラメータを作る。"""
    voice_name = VOICE_ALIASES.get(utt.voice, utt.voice)
    vp = VOICES.get(voice_name, VOICES["reimu"])

    style = _blend_style("normal", 0.0)
    # 文全体の感情（最初のモーラの感情を基本に、文中で変化させる）
    moras = utt.moras
    frames: int = 0

    # ---- 各モーラのフレーム列を作る
    plans = _plan_frames(moras, utt, vp, sr)
    total_frames = sum(p["frames"] for p in plans) + 8

    f0 = np.zeros(total_frames)
    power = np.zeros(total_frames)
    voicing = np.zeros(total_frames)
    aspiration = np.zeros(total_frames)
    frication = np.zeros(total_frames)
    fric_center = np.zeros(total_frames)
    fric_bw = np.zeros(total_frames)
    nasal = np.zeros(total_frames)
    tilt = np.full(total_frames, vp.tilt)
    fscale = np.full(total_frames, vp.formant_scale)
    vowel: list[str | None] = [None] * total_frames
    formants: list[list[tuple[float, float, float]]] = [
        list(dsp.VOWEL_FORMANTS["a"]) for _ in range(total_frames)
    ]

    # 感情のスタイル倍率（モーラごとに補間）
    for plan in plans:
        s, n = plan["start"], plan["frames"]
        if n <= 0:
            continue
        e, ns = s + n, n
        for k in range(n):
            idx = s + k
            if idx >= total_frames:
                break
            f0[idx] = plan["f0"]
            power[idx] = plan["power"]
            voicing[idx] = plan["voicing"]
            aspiration[idx] = plan["aspiration"]
            frication[idx] = plan["frication"]
            fric_center[idx] = plan["fric_center"]
            fric_bw[idx] = plan["fric_bw"]
            nasal[idx] = plan["nasal"]
            tilt[idx] = plan["tilt"]
            fscale[idx] = plan["fscale"]
            vowel[idx] = plan["vowel"]
            formants[idx] = plan["formants"]

    # ---- 有声フレームの F0 をなめらかに（ポーズをまたがない）
    f0 = _smooth_f0(f0)

    # ---- ビブラート・ジッター（これが無いと F0 が完全に平坦で機械的に聞こえる）
    f0 = _add_vibrato(f0, vp, style_vib=_mean_vib(plans, total_frames), sr=sr, seed=seed)
    power = _smooth(power, 2)
    voicing = _smooth(voicing, 1)
    aspiration = _smooth(aspiration, 1)
    frication = _smooth(frication, 2)

    # 末尾の無音を追加
    tail = 6
    pad = lambda a: np.concatenate([a, np.zeros(tail)])
    f0 = pad(f0); power = pad(power); voicing = pad(voicing)
    aspiration = pad(aspiration); frication = pad(frication)
    nasal = pad(nasal); fric_center = pad(fric_center); fric_bw = pad(fric_bw)
    tilt = pad(tilt); fscale = pad(fscale)
    vowel = vowel + [None] * tail
    formants = formants + [list(dsp.VOWEL_FORMANTS["a"])] * tail

    return dsp.Params(sr=sr, f0=f0, power=power, vowel=vowel, formants=formants,
                      voicing=voicing, aspiration=aspiration, frication=frication,
                      fric_center=fric_center, fric_bw=fric_bw, nasal=nasal,
                      tilt=tilt, formant_scale=fscale)


def _plan_frames(moras: list[Mora], utt: Utterance, vp: VoiceProfile,
                 sr: int) -> list[dict]:
    """モーラ列 → フレーム単位の計画（F0 は後で曲線を当てる）。"""
    plans: list[dict] = []
    phrases = _phrases(moras)

    # 文全体の感情（モーラ単位で保持されている）
    for ph in phrases:
        # フレーズ内のモーラ長を先に確定
        durs = []
        for i in range(ph.start, ph.end):
            m = moras[i]
            st = _blend_style(m.emotion, m.strength if m.strength > 0 else 0.0)
            dur = _mora_dur(m, utt.speed, st["rate"])
            durs.append(dur)

        # フレーズ内の位置（0..1）
        total = sum(durs) or 1.0
        pos = 0.0
        for k, i in enumerate(range(ph.start, ph.end)):
            m = moras[i]
            st = _blend_style(m.emotion, m.strength if m.strength > 0 else 0.0)
            dur = durs[k]
            rel = (pos + dur / 2) / total
            pos += dur

            base_f0 = vp.f0_base * utt.f0_scale * st["f0"]
            pitch = _phrase_f0_semitones(ph, i, rel, st)
            f0v = base_f0 * (2.0 ** (pitch / 12.0))
            f0v *= 2.0 ** ((utt.pitch_shift + m.accent) / 12.0)
            f0v = float(np.clip(f0v, 60.0, 700.0))

            bright = st["bright"] + utt.volume_db * 0.0
            tilt_v = vp.tilt - 0.55 * bright
            fsc = _formant_scale_for_vowel(m.vowel or "a", vp.formant_scale) * (1.0 + 0.05 * bright)
            pw = st["power"]

            if m.is_pause:
                n = frames_of(m.pause_sec)
                plans.append(dict(start=0, frames=n, f0=0.0, power=0.0, voicing=0.0,
                                  aspiration=0.0, frication=0.0, fric_center=0.0,
                                  fric_bw=0.0, nasal=0.0, tilt=tilt_v, fscale=fsc,
                                  vowel=None, formants=list(dsp.VOWEL_FORMANTS["a"])))
                continue

            if m.special == "sokuon":
                n = frames_of(dur)
                # 促音：閉鎖（無音に近い）だが声帯は止めない
                plans.append(dict(start=0, frames=n, f0=f0v * 0.98, power=0.05 * pw,
                                  voicing=0.05, aspiration=0.0, frication=0.0,
                                  fric_center=0.0, fric_bw=0.0, nasal=0.0,
                                  tilt=tilt_v, fscale=fsc, vowel=None,
                                  formants=dsp.HATSUON["default"].formants))
                continue

            if m.special == "hatsuon":
                n = frames_of(dur)
                tgt = dsp.HATSUON["default"]
                plans.append(dict(start=0, frames=n, f0=f0v, power=0.75 * pw,
                                  voicing=tgt.voicing, aspiration=0.05,
                                  frication=0.0, fric_center=0.0, fric_bw=0.0,
                                  nasal=tgt.nasal, tilt=tilt_v + 0.15,
                                  fscale=fsc, vowel=None, formants=tgt.formants))
                continue

            cons = m.consonant
            vow = m.vowel or "a"
            vowel_f = list(dsp.VOWEL_FORMANTS[vow])

            if cons and cons in dsp.CONSONANTS:
                cdur, tgt = dsp.CONSONANTS[cons]
                cdur = min(cdur / 1000.0, dur * 0.65)
                n = frames_of(cdur)

                # 子音のフォルマントは後続母音へ寄せる（調音結合）
                cf = _blend_formants(tgt.formants, vowel_f, 0.35)
                # 破裂音：前半は閉鎖、後半にバースト
                # 摩擦音（s/z/c など closure が小さいもの）は「無音＋摩擦」にしない。
                # 同じ扱いにすると「無音 → 破裂 → 摩擦」という破擦音の構造になり、
                # 「し」が「ち」に聞こえる（実際そうなっていた）。
                is_fricative = tgt.closure < 0.30
                for k in range(n):
                    frac = k / max(1, n - 1)
                    if is_fricative:
                        # 摩擦音は 10〜20ms で立ち上がり、末尾は速く落とす。
                        # 母音と重なったまま減衰すると「ジャリッ」という
                        # ノイズになるので、最後の 12% で切る。
                        ramp = min(1.0, frac / 0.12)
                        fall = min(1.0, (1.0 - frac) / 0.12)
                        fr = tgt.frication * (0.75 + 0.25 * ramp) * fall
                        cl = 0.0
                        vo = tgt.voicing
                    elif tgt.frication >= 0.5:
                        # 破擦音（ち・つ など）：閉鎖 → バースト → 摩擦。
                        # 摩擦が母音と重なったまま減衰すると「ジャリッ」
                        # というノイズになるので、摩擦は最後の 15% で切る。
                        is_burst = frac > 0.55
                        fall = min(1.0, (1.0 - frac) / 0.15)
                        vo = tgt.voicing
                        fr = tgt.frication * fall if is_burst else 0.0
                        cl = tgt.closure * (1.0 - frac) if not is_burst else 0.0
                    else:
                        # 破裂音：閉鎖のあと 2〜5ms の短い衝撃（バースト）。
                        # 20ms かけて徐々に立ち上げると衝撃にならず、
                        # 「打点」が聞こえない。急峻に立ち上げてすぐ落とす。
                        is_burst = frac > 0.62
                        vo = tgt.voicing
                        if is_burst:
                            bf = (frac - 0.62) / 0.38          # バースト内 0..1
                            fr = tgt.frication * max(0.0, 1.0 - bf * 1.6)
                        else:
                            fr = 0.0
                        cl = tgt.closure * (1.0 - frac) if not is_burst else 0.0
                    asp = tgt.aspiration * (0.4 + 0.6 * frac)
                    p = (1.0 - cl) * (vo if vo > 0 else 0.0) * pw
                    plans.append(dict(start=0, frames=1, f0=f0v,
                                      # 無声破裂音の下限。0.12 だと母音の 1/6 の音量に
                                      # なり「こもった機械音」になる。ただし摩擦音は
                                      # 独自に音量を揃えているので、ここでは上げない
                                      # （上げると「す」の摩擦が 2.3 倍に膨らむ）。
                                      power=max((0.12 if tgt.frication >= 0.5 else 0.35) * pw, p),
                                      voicing=vo, aspiration=asp,
                                      frication=fr,
                                      fric_center=tgt.fric_center,
                                      fric_bw=max(400.0, tgt.fric_bw),
                                      nasal=tgt.nasal, tilt=tilt_v,
                                      fscale=fsc, vowel=cons,
                                      formants=cf))
                # 母音区間
                vdur = max(0.02, dur - cdur)
            else:
                vdur = dur

            nv = frames_of(vdur)
            # 直前の母音から移行する（フォルマントが固定のままだと機械的に聞こえ、
            # 母音の切り替わりで STFT フィルタが急変してノイズになる）
            prev_f = _last_vowel_formants(plans)
            for k in range(nv):
                frac = k / max(1, nv - 1)
                # 最初の 45% で前の母音 → 現在の母音へ
                tgt_f = _blend_formants(prev_f, vowel_f, min(1.0, frac / 0.45)) if prev_f else vowel_f
                # 母音の立ち上がり・減衰（AquesTalk はここが明瞭さの鍵）
                # 立ち上がり・減衰は滑らかに（急峻だとクリック＝歯擦音に聞こえる）。
                # ただし下限を持ち上げないと、モーラ間で音量が 36% も振れて
                # 「機械的」に聞こえる（自然な日本語は 10〜15%）。
                env = min(1.0, 0.55 + 0.45 * (frac / 0.18)) * min(1.0, 0.68 + 0.32 * ((1.0 - frac) / 0.20))
                env = max(0.62, min(1.0, env))
                plans.append(dict(start=0, frames=1, f0=f0v,
                                  power=pw * env,
                                  voicing=1.0, aspiration=0.02 + 0.5 * _blend_style(m.emotion, m.strength)["breath"],
                                  frication=0.0, fric_center=0.0, fric_bw=0.0,
                                  nasal=0.0, tilt=tilt_v, fscale=fsc,
                                  vowel=vow, formants=tgt_f))

    # 連番を振る
    idx = 0
    for p in plans:
        p["start"] = idx
        idx += p["frames"]
    return plans


def _last_vowel_formants(plans: list[dict]):
    """直近の母音フレームのフォルマント（無ければ None）。"""
    for plan in reversed(plans):
        if plan.get("vowel") and plan.get("formants"):
            return plan["formants"]
    return None


def _blend_formants(a, b, k: float):
    n = min(len(a), len(b))
    out = []
    for i in range(n):
        out.append((a[i][0] * (1 - k) + b[i][0] * k,
                    a[i][1] * (1 - k) + b[i][1] * k,
                    a[i][2] * (1 - k) + b[i][2] * k))
    return out


def _phrase_f0_semitones(ph: PhraseInfo, idx: int, rel: float, st: dict) -> float:
    """
    フレーズ内の F0（半音、基準 0）。
    日本語のアクセント：アクセント核まで高く、直後に下げる。
    文末が疑問形なら上げる。
    """
    rng = st["range"]
    # 文末の自然な下がり（declination）。-0.9 半音では平坦に聞こえ、
    # 文末が「言い切った」感じにならない。日本語は文末で 3〜5 半音下がる。
    decl = -3.4 * (rel ** 1.3)
    if ph.accent >= 0:
        if idx <= ph.accent:
            # アクセント核まで高い。語頭だけ極端に高くすると
            # 「ゆ」だけ 260Hz に跳ねて次のモーラで急落し、不自然に
            # 聞こえる（実測でそうなっていた）。なだらかに上がる。
            if idx == ph.start and ph.accent > ph.start:
                base = 1.8
            else:
                base = 2.0
            # 語頭から核へ向けてゆるく上がる
            if ph.accent > ph.start:
                base += 0.6 * (idx - ph.start) / (ph.accent - ph.start)
            pitch = base * rng
        else:
            pitch = -1.6 * rng
    else:
        # 平板：ゆるく高いまま。ただし文末へ向けて自然に下げる
        # （一定のままだと語尾が宙に浮いて聞こえる）。
        pitch = (1.1 - 0.9 * rel) * rng

    # 文末処理
    if ph.question:
        if rel > 0.55:
            pitch += (rel - 0.55) / 0.45 * (3.2 * rng + st["rise"])
    elif ph.exclaim:
        if rel > 0.75:
            pitch += (rel - 0.75) / 0.25 * (1.2 * rng)

    return pitch + decl + 0.5


def _smooth(x: np.ndarray, n: int) -> np.ndarray:
    if n <= 0 or len(x) < 3:
        return x
    k = np.ones(2 * n + 1) / (2 * n + 1)
    pad = np.pad(x, (n, n), mode="edge")
    return np.convolve(pad, k, mode="valid")[: len(x)]


def _mean_vib(plans: list[dict], total_frames: int) -> np.ndarray:
    """フレームごとのビブラート倍率（感情スタイル vib）。"""
    out = np.ones(max(1, total_frames))
    for plan in plans:
        s0, n = plan["start"], plan["frames"]
        for k in range(n):
            idx = s0 + k
            if 0 <= idx < len(out):
                out[idx] = plan.get("vib", 1.0)
    return out


def _add_vibrato(f0: np.ndarray, vp: VoiceProfile, style_vib: np.ndarray,
                 sr: int, seed: int = 0) -> np.ndarray:
    """
    ビブラート（周期 4〜6Hz のゆれ）とジッター（微小な不規則ゆれ）を足す。

    これが無いと F0 が完全に平坦になり、機械的な声に聞こえる
    （実測で F0 の標準偏差が 0.00Hz だった）。
    有声区間だけに掛け、無音（f0=0）は動かさない。
    """
    out = f0.copy()
    n = len(out)
    if n == 0:
        return out

    frame_sec = dsp.FRAME_MS / 1000.0
    t = np.arange(n) * frame_sec
    voiced = out > 20.0
    if not voiced.any():
        return out

    # 連続した有声区間ごとに処理（区間の長さでビブラートを立ち上げる）
    idx = np.where(voiced)[0]
    splits = np.where(np.diff(idx) > 1)[0]
    groups = np.split(idx, splits + 1)
    rng = np.random.default_rng(1000 + seed)

    for g in groups:
        if len(g) < 8:
            continue
        seg = out[g]
        # ビブラート：区間内で 0→1 に立ち上げ（語頭はまっすぐ）
        ramp = np.clip((np.arange(len(g)) / max(1, len(g)) - 0.15) / 0.35, 0.0, 1.0)
        phase = 2.0 * np.pi * vp.vibrato_rate * t[g]
        vib = vp.vibrato_depth * style_vib[g[0]] * ramp * np.sin(phase)
        # ジッター：ゆっくりした不規則ゆれ（±jitter 半音）
        knots = rng.standard_normal(len(g) // 6 + 2)
        knots = np.convolve(knots, np.ones(3) / 3.0, mode="same")
        jit = np.interp(np.linspace(0, len(knots) - 1, len(g)),
                        np.arange(len(knots)), knots)
        jit = jit / (np.std(jit) + 1e-9) * vp.jitter * 0.5

        out[g] = seg * (2.0 ** ((vib + jit) / 12.0))
    return out


def _smooth_f0(f0: np.ndarray) -> np.ndarray:
    """有声区間だけを滑らかにする（ポーズをまたいで 0 に引っ張らない）。"""
    out = f0.copy()
    voiced = f0 > 20
    if not voiced.any():
        return out
    # 連続区間ごとに平滑化
    idx = np.where(voiced)[0]
    splits = np.where(np.diff(idx) > 1)[0]
    groups = np.split(idx, splits + 1)
    for g in groups:
        seg = f0[g]
        if len(seg) < 3:
            continue
        sm = _smooth(seg, 2)
        # 平均を保つ
        sm = sm + (seg.mean() - sm.mean())
        out[g] = sm
    return out


# --------------------------------------------------------------------------
# 便利関数
# --------------------------------------------------------------------------
def text_to_params(text: str, *, voice: str = "reimu", speed: float = 1.0,
                   pitch: float = 0.0, volume: float = 0.0,
                   emotion: str = "normal", strength: float = 0.0,
                   sr: int = 22050, seed: int = 0) -> dsp.Params:
    utt = parse(text, voice=voice, speed=speed, pitch_shift=pitch,
                volume_db=volume, emotion=emotion, strength=strength)
    return build_params(utt, sr=sr, text=text, seed=seed)
