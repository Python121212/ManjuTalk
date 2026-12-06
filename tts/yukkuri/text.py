"""
AquesTalk 風のテキスト記法パーサ。

ゆっくりボイス（AquesTalk）の記法に寄せつつ、VOICEVOX 的な韻律・感情タグを足している。

対応する書き方
--------------
基本
    「こんにちは。」              句読点・空白があれば間（ポーズ）が入る
音の長さ
    あー / あ〜                   長音（母音を伸ばす）
    っ                             促音（無音）
    ん                             撥音（鼻音の閉鎖）
音程・速度・音量（アクセント記号の代わり）
    あ'                            直後のモーラを半音 +1（AquesTalk 互換の「'」）
    あ`                            直後のモーラを半音 -1
    あ↑ / あ↓                     1オクターブ相当の上下（±12半音）
速度・声質の切替（インライン）
    [速さ+30] [速さ-30]
    [音程+2] [音程-2]
    [音量+20] [音量-20]
    [声=れいむ] [声=まりさ]
    [f0=1.15]    基本周波数の倍率（そのまま）
間（ポーズ）
    「、」= 120ms   「,」= 120ms   「。」= 300ms   「?」「!」= 300ms
    スペース = 60ms
感情（VOICEVOX の「スタイル」相当）
    開始: [喜] [怒] [哀] [楽] [照] [困] [驚] [普]   （英字も可: [joy] [angry] ...）
    強さ: [喜:0.8]   [強さ=0.8]   [emotion_strength=0.8]
    終了: [喜/] または [普] で通常へ戻る
    入れ子も可能

AquesTalk の記号ゆれ
    「’」「`」など全角/曲線クォートもアクセントとして解釈する。
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field


# --------------------------------------------------------------------------
# 音素（モーラ単位で扱う）
# --------------------------------------------------------------------------
VOWELS = "aiueo"
# カタカナ→ひらがな変換に使う差分
_KATA_TO_HIRA = 0x30A1 - 0x3041


def to_hiragana(text: str) -> str:
    out = []
    for ch in unicodedata.normalize("NFKC", text):
        code = ord(ch)
        if 0x30A1 <= code <= 0x30F6:  # ァ..ヶ
            out.append(chr(code - _KATA_TO_HIRA))
        else:
            out.append(ch)
    return "".join(out)


# 母音を持たない記号類
_SKIP = set(" …‥・「」『』（）()［］[]【】〈〉《》\"'*#@&%$+=<>\\/|\^_~")

_PAUSE_PUNCT = {
    "、": 0.12,
    ",": 0.12,
    "，": 0.12,
    "。": 0.30,
    ".": 0.30,
    "．": 0.30,
    "?": 0.30,
    "？": 0.30,
    "!": 0.30,
    "！": 0.30,
    "；": 0.20,
    ";": 0.20,
    "：": 0.12,
    ":": 0.12,
    " ": 0.06,
    "\u3000": 0.06,
    "\n": 0.20,
    "\t": 0.06,
}

_ACCENT_UP = set("'’‘´")
_ACCENT_DOWN = set("`")
_ACCENT_UP12 = set("↑↑")
_ACCENT_DOWN12 = set("↓↓")

EMOTIONS = {
    "普": "normal",
    "通常": "normal",
    "normal": "normal",
    "喜": "joy",
    "嬉": "joy",
    "楽": "fun",
    "joy": "joy",
    "fun": "fun",
    "怒": "angry",
    "angry": "angry",
    "哀": "sad",
    "悲": "sad",
    "sad": "sad",
    "照": "shy",
    "恥": "shy",
    "shy": "shy",
    "困": "troubled",
    "troubled": "troubled",
    "驚": "surprised",
    "surprised": "surprised",
    "囁": "whisper",
    "ささやき": "whisper",
    "whisper": "whisper",
}

# 句読点の読み（「。」などは読まずにポーズにする）
_PUNCT_ONLY = set("、。,.．?？!！;；:： 　\n\t「」『』（）()［］[]【】〈〉《》…‥・")


@dataclass
class Mora:
    """1モーラ分の中間表現。"""

    consonant: str = ""      # 'k' 's' 't' 'n' 'h' 'm' 'y' 'r' 'w' 'g' 'z' 'd' 'b' 'p' 'j' 'c' 'f' 'v' 'q'(促音) 'N'(撥音) ''
    vowel: str = ""          # a i u e o  (無音は '')
    voiced: bool = True
    accent: int = 0          # 半音単位のピッチずれ（' で +1）
    length: float = 1.0      # モーラ長の倍率（長音で伸ばす）
    is_pause: bool = False
    pause_sec: float = 0.0
    special: str = ""        # 'long' | 'sokuon' | 'hatsuon'
    text: str = ""
    emotion: str = "normal"  # このモーラの感情
    strength: float = 0.0    # 感情の強さ 0..1


@dataclass
class Utterance:
    moras: list[Mora] = field(default_factory=list)
    # 文全体の設定（インライン指令の最終値）
    speed: float = 1.0        # モーラ長倍率（1.0 = 標準）
    pitch_shift: float = 0.0  # 半音
    volume_db: float = 0.0
    voice: str = "reimu"
    f0_scale: float = 1.0


@dataclass
class _State:
    speed: float = 1.0
    pitch_shift: float = 0.0
    volume_db: float = 0.0
    voice: str = "reimu"
    f0_scale: float = 1.0
    emotion: str = "normal"
    strength: float = 0.0


_TAG_RE = re.compile(r"\[([^\[\]]*)\]")


def _apply_tag(tag: str, st: _State) -> bool:
    """[..] の中身を解釈する。解釈できたら True。"""
    t = tag.strip()
    if not t:
        return False

    # 感情の終了 [喜/]
    if t.endswith("/"):
        st.emotion = "normal"
        st.strength = 0.0
        return True

    # key=value 形式
    if "=" in t:
        key, _, val = t.partition("=")
        key = key.strip().lower()
        val = val.strip()
        if key in ("音程", "pitch", "p"):
            try:
                st.pitch_shift = float(val)
                return True
            except ValueError:
                return False
        if key in ("速さ", "speed", "tempo", "t"):
            try:
                st.speed = 1.0 / (1.0 + float(val) / 100.0)
                return True
            except ValueError:
                return False
        if key in ("音量", "volume", "vol", "v"):
            try:
                st.volume_db = float(val)
                return True
            except ValueError:
                return False
        if key in ("声", "voice"):
            st.voice = val
            return True
        if key in ("f0", "pitchscale"):
            try:
                st.f0_scale = float(val)
                return True
            except ValueError:
                return False
        if key in ("強さ", "emotion_strength", "strength", "s"):
            try:
                st.strength = max(0.0, min(1.0, float(val)))
                return True
            except ValueError:
                return False
        return False

    # 感情 + 強さ [喜:0.8]
    if ":" in t:
        name, _, sval = t.partition(":")
        emo = EMOTIONS.get(name.strip())
        if emo:
            st.emotion = emo
            try:
                st.strength = max(0.0, min(1.0, float(sval)))
            except ValueError:
                st.strength = 0.7
            return True
        return False

    # 音程の相対指令 [音程+2]
    m = re.fullmatch(r"(音程|pitch|p)\s*([+-]\d+(?:\.\d+)?)", t)
    if m:
        st.pitch_shift += float(m.group(2))
        return True
    m = re.fullmatch(r"(速さ|speed|tempo|t)\s*([+-]\d+(?:\.\d+)?)", t)
    if m:
        st.speed = 1.0 / (1.0 + float(m.group(2)) / 100.0)
        return True
    m = re.fullmatch(r"(音量|volume|vol|v)\s*([+-]\d+(?:\.\d+)?)", t)
    if m:
        st.volume_db += float(m.group(2))
        return True

    # 感情名のみ
    emo = EMOTIONS.get(t)
    if emo:
        st.emotion = emo
        st.strength = 0.7
        return True

    # 未知のタグ：読み上げ対象外（VOICEVOX の記法に近い挙動）
    return True


# --------------------------------------------------------------------------
# かな → モーラ
# --------------------------------------------------------------------------
# 拗音（単独でモーラにならない）
_YOON = set("ゃゅょぁぃぅぇぉゎャュョァィゥェォヮ")

_CONSONANTS = {
    "か": "k", "き": "k", "く": "k", "け": "k", "こ": "k",
    "が": "g", "ぎ": "g", "ぐ": "g", "げ": "g", "ご": "g",
    "さ": "s", "し": "s", "す": "s", "せ": "s", "そ": "s",
    "ざ": "z", "じ": "j", "ず": "z", "ぜ": "z", "ぞ": "z",
    "た": "t", "ち": "c", "つ": "t", "て": "t", "と": "t",
    "だ": "d", "ぢ": "j", "づ": "d", "で": "d", "ど": "d",
    "な": "n", "に": "n", "ぬ": "n", "ね": "n", "の": "n",
    "は": "h", "ひ": "h", "ふ": "f", "へ": "h", "ほ": "h",
    "ば": "b", "び": "b", "ぶ": "b", "べ": "b", "ぼ": "b",
    "ぱ": "p", "ぴ": "p", "ぷ": "p", "ぺ": "p", "ぽ": "p",
    "ま": "m", "み": "m", "む": "m", "め": "m", "も": "m",
    "や": "y", "ゆ": "y", "よ": "y",
    "ら": "r", "り": "r", "る": "r", "れ": "r", "ろ": "r",
    "わ": "w", "ゐ": "w", "ゑ": "w", "を": "o",
    "ゔ": "v",
}

_VOICELESS = set("ksthpcf")

_SMALL_VOWEL = {"ぁ": "a", "ぃ": "i", "ぅ": "u", "ぇ": "e", "ぉ": "o",
                "ゃ": "a", "ゅ": "u", "ょ": "o", "ゎ": "a"}


def _split_mora(kana: str) -> list[Mora]:
    """ひらがな文字列をモーラ列へ（長音・促音・撥音・拗音を処理）。"""
    moras: list[Mora] = []
    i = 0
    n = len(kana)
    while i < n:
        ch = kana[i]
        nxt = kana[i + 1] if i + 1 < n else ""

        if ch == "ー" or ch == "〜":
            if moras:
                moras[-1].length += 1.0
                moras[-1].text += ch
            i += 1
            continue

        if ch == "っ":
            moras.append(Mora(special="sokuon", text="っ", length=1.0))
            i += 1
            continue

        if ch == "ん":
            moras.append(Mora(consonant="N", special="hatsuon", text="ん",
                              emotion="normal"))
            i += 1
            continue

        # 拗音を吸収（きゃ, しゅ, ちょ など）
        if nxt and nxt in _YOON:
            vowel = _SMALL_VOWEL.get(nxt, "")
            cons = _CONSONANTS.get(ch, "")
            if ch == "し" and nxt == "ぇ":
                cons, vowel = "s", "e"
            if ch == "ち" and nxt == "ぇ":
                cons, vowel = "c", "e"
            if ch == "じ" and nxt == "ぇ":
                cons, vowel = "j", "e"
            moras.append(Mora(consonant=cons, vowel=vowel,
                              voiced=cons not in _VOICELESS, text=ch + nxt))
            i += 2
            continue

        if ch in "あいうえお":
            moras.append(Mora(consonant="", vowel=_vowel_of(ch), text=ch))
            i += 1
            continue

        if ch in _CONSONANTS:
            cons = _CONSONANTS[ch]
            # 母音は「そのかなの母音」で決まる
            vowel = _vowel_of(ch)
            moras.append(Mora(consonant=cons, vowel=vowel,
                              voiced=cons not in _VOICELESS, text=ch))
            i += 1
            continue

        # 未知文字は無視（読点・記号などは呼び出し側で処理済み）
        i += 1

    return moras


_GYO = {
    "a": "あかさたなはまやらわがざだばぱ",
    "i": "いきしちにひみりぎじぢびぴ",
    "u": "うくすつぬふむゆるぐずづぶぷゔ",
    "e": "えけせてねへめれげぜでべぺ",
    "o": "おこそとのほもよろをごぞどぼぽを",
}


def _vowel_of(ch: str) -> str:
    for vowel, chars in _GYO.items():
        if ch in chars:
            return vowel
    return "a"


def parse(text: str, *, voice: str = "reimu", speed: float = 1.0,
          pitch_shift: float = 0.0, volume_db: float = 0.0,
          emotion: str = "normal", strength: float = 0.0) -> Utterance:
    """テキストをモーラ列へ変換する。"""
    st = _State(speed=1.0 / max(0.05, speed), pitch_shift=pitch_shift,
                volume_db=volume_db, voice=voice, emotion=emotion,
                strength=strength)

    utt = Utterance()
    pending_accent = 0

    pos = 0
    # タグを除去しつつ、タグ位置に印を残す
    tokens: list[tuple[str, str]] = []  # (kind, value)
    for m in _TAG_RE.finditer(text):
        if m.start() > pos:
            tokens.append(("text", text[pos:m.start()]))
        tokens.append(("tag", m.group(1)))
        pos = m.end()
    if pos < len(text):
        tokens.append(("text", text[pos:]))

    for kind, value in tokens:
        if kind == "tag":
            _apply_tag(value, st)
            continue

        # 本文：1文字ずつ見て、アクセント記号・ポーズ・かなを処理
        chunk = ""
        for ch in value:
            if ch in _ACCENT_UP or ch in _ACCENT_DOWN or ch in "↑↓":
                step = 1 if ch in _ACCENT_UP else -1 if ch in _ACCENT_DOWN else (12 if ch == "↑" else -12)
                if chunk:
                    # 「あ'」のように直前のモーラに付く（AquesTalk 互換）
                    _flush(chunk, utt, st, 0)
                    chunk = ""
                    _target = [m for m in utt.moras if not m.is_pause]
                    if _target:
                        _target[-1].accent += step
                else:
                    pending_accent += step
                continue
            if ch in _PAUSE_PUNCT:
                if chunk:
                    _flush(chunk, utt, st, pending_accent)
                    chunk = ""
                    pending_accent = 0
                utt.moras.append(Mora(is_pause=True,
                                      pause_sec=_PAUSE_PUNCT[ch],
                                      text=ch))
                continue
            if ch in _SKIP or ch in _PUNCT_ONLY:
                continue
            # 漢字などかな以外は読み変換済み前提。残っていたら捨てる。
            if not ("\u3041" <= ch <= "\u3096" or ch in "ーっん"):
                continue
            chunk += ch

        if chunk:
            _flush(chunk, utt, st, pending_accent)
            pending_accent = 0

    utt.speed = st.speed
    utt.pitch_shift = st.pitch_shift
    utt.volume_db = st.volume_db
    utt.voice = st.voice
    utt.f0_scale = st.f0_scale
    return utt


def _flush(chunk: str, utt: Utterance, st: _State, accent: int) -> None:
    moras = _split_mora(to_hiragana(chunk))
    for idx, m in enumerate(moras):
        # アクセントは最初のモーラにだけ適用（'あ の直後を上げる）
        m.accent = accent if idx == 0 else 0
        m.emotion = st.emotion
        m.strength = st.strength
        # 無声化は息の成分を増やす
        utt.moras.append(m)


def kana_only(text: str) -> str:
    """かな以外（記号）を落として確認用に返す。"""
    utt = parse(text)
    return "".join(m.text for m in utt.moras)


if __name__ == "__main__":
    import sys

    src = sys.argv[1] if len(sys.argv) > 1 else "こんにちは、ゆっくりしていってね。[喜:0.8]やったー！[/喜]"
    u = parse(src)
    for m in u.moras:
        if m.is_pause:
            print(f"pause {m.pause_sec:.2f}s")
        else:
            print(f"{m.text:>3}  cons={m.consonant or '-':<2} vow={m.vowel or '-':<2} "
                  f"acc={m.accent:+d} len={m.length:.2f} emo={m.emotion}({m.strength:.1f})")
    print("speed", u.speed, "pitch", u.pitch_shift, "voice", u.voice)
