"""Kana → phoneme conversion.

The mapper is deliberately explicit: every Japanese mora is spelled out
so that the pronunciation can be tuned or extended without surprises.
Katakana is folded to hiragana first, ``っ`` becomes a geminate marker,
``ー`` lengthens the previous vowel, ``ん`` picks a contextual allophone
and small ``ゃゅょ`` palatalise the preceding consonant.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, List, Optional

from . import phonemes as P


# --------------------------------------------------------------------------
# Data
# --------------------------------------------------------------------------
MORA: dict[str, tuple[str, ...]] = {
    # vowels
    "あ": ("a",), "い": ("i",), "う": ("u",), "え": ("e",), "お": ("o",),
    # k
    "か": ("k", "a"), "き": ("k", "i"), "く": ("k", "u"), "け": ("k", "e"), "こ": ("k", "o"),
    "が": ("g", "a"), "ぎ": ("g", "i"), "ぐ": ("g", "u"), "げ": ("g", "e"), "ご": ("g", "o"),
    # s
    "さ": ("s", "a"), "し": ("sh", "i"), "す": ("s", "u"), "せ": ("s", "e"), "そ": ("s", "o"),
    "ざ": ("z", "a"), "じ": ("j", "i"), "ず": ("z", "u"), "ぜ": ("z", "e"), "ぞ": ("z", "o"),
    # t
    "た": ("t", "a"), "ち": ("ch", "i"), "つ": ("ts", "u"), "て": ("t", "e"), "と": ("t", "o"),
    "だ": ("d", "a"), "ぢ": ("j", "i"), "づ": ("z", "u"), "で": ("d", "e"), "ど": ("d", "o"),
    # n
    "な": ("n", "a"), "に": ("n", "i"), "ぬ": ("n", "u"), "ね": ("n", "e"), "の": ("n", "o"),
    # h
    "は": ("h", "a"), "ひ": ("h", "i"), "ふ": ("f", "u"), "へ": ("h", "e"), "ほ": ("h", "o"),
    "ば": ("b", "a"), "び": ("b", "i"), "ぶ": ("b", "u"), "べ": ("b", "e"), "ぼ": ("b", "o"),
    "ぱ": ("p", "a"), "ぴ": ("p", "i"), "ぷ": ("p", "u"), "ぺ": ("p", "e"), "ぽ": ("p", "o"),
    # m
    "ま": ("m", "a"), "み": ("m", "i"), "む": ("m", "u"), "め": ("m", "e"), "も": ("m", "o"),
    # y
    "や": ("y", "a"), "ゆ": ("y", "u"), "よ": ("y", "o"),
    # r
    "ら": ("r", "a"), "り": ("r", "i"), "る": ("r", "u"), "れ": ("r", "e"), "ろ": ("r", "o"),
    # w
    "わ": ("w", "a"), "ゐ": ("i",), "ゑ": ("e",), "を": ("o",),
    # v (loanwords)
    "ゔ": ("v", "u"),
    # punctuation-ish
    "ー": ("-",),
    "っ": ("Q",),
    "ん": ("N",),
    "ゎ": ("w", "a"),
}

# small kana that palatalise the preceding mora
PALATAL = {
    "ゃ": "a",
    "ゅ": "u",
    "ょ": "o",
}

# consonants that need an explicit /j/ glide when palatalised
_NEEDS_GLIDE = {"k", "g", "n", "h", "b", "p", "m", "r"}

PAUSE_CHARS = {
    "、": 0.14, ",": 0.14, "，": 0.14, "・": 0.04,
    "。": 0.34, ".": 0.30, "！": 0.32, "!": 0.32,
    "？": 0.32, "?": 0.32, "…": 0.30, "‥": 0.20,
}

_OPEN_BRACKETS = "（(「『【〈《“["
_CLOSE_BRACKETS = "）)」』】〉》”]"


@dataclass
class Mora:
    """One kana unit with all the prosodic decorations attached."""

    kana: str
    phones: List[str] = field(default_factory=list)
    accent: bool = False      # accent nucleus follows this mora (^)
    devoice: bool = False     # vowel should be devoiced (_)
    emphasis: bool = False    # stressed mora (*)
    lengthen: float = 0.0     # extra duration in seconds (~ / ー)
    special: bool = False     # っ / ん / long-vowel marker
    pause_after: float = 0.0

    @property
    def vowel(self) -> Optional[str]:
        if not self.phones:
            return None
        if self.phones[-1] in P.VOWELS:
            return self.phones[-1]
        return None

    @property
    def onset(self) -> List[str]:
        return [p for p in self.phones if p not in P.VOWELS]


def to_hiragana(text: str) -> str:
    out = []
    for ch in text:
        o = ord(ch)
        if 0x30A1 <= o <= 0x30F6:          # katakana → hiragana
            out.append(chr(o - 0x60))
        elif ch == "ヴ":
            out.append("ゔ")
        else:
            out.append(ch)
    return "".join(out)


def is_kana(ch: str) -> bool:
    o = ord(ch)
    return 0x3041 <= o <= 0x309F


def _merge_n(before: str, after: str) -> str:
    """Pick the ``ん`` allophone based on the following phoneme."""
    if after in {"m", "b", "p"}:
        return "m"
    if after in {"k", "g"}:
        return "ng"
    return "N"


def kana_to_moras(kana: str) -> List[Mora]:
    """Split a hiragana string into decorated :class:`Mora` objects."""
    text = to_hiragana(kana)
    moras: List[Mora] = []
    i = 0
    n = len(text)
    pending_devoice = False

    while i < n:
        ch = text[i]

        # ---- control symbols ------------------------------------------
        if ch in "^":
            if moras:
                moras[-1].accent = True
            i += 1
            continue
        if ch in "_":
            if moras:
                moras[-1].devoice = True
                moras[-1].special = True
            i += 1
            continue
        if ch == "*":
            if moras:
                moras[-1].emphasis = True
            i += 1
            continue
        if ch == "~":
            if moras:
                moras[-1].lengthen += 0.08
            i += 1
            continue
        if ch in PAUSE_CHARS:
            sec = PAUSE_CHARS[ch]
            if moras:
                moras[-1].pause_after = max(moras[-1].pause_after, sec)
            else:
                moras.append(Mora(kana=ch, phones=["sil"], special=True, pause_after=sec))
            i += 1
            continue
        if ch in _OPEN_BRACKETS or ch in _CLOSE_BRACKETS or ch in " \t\n　":
            i += 1
            continue

        # ---- small tsu / long vowel ------------------------------------
        if ch == "っ":
            if moras:
                moras.append(Mora(kana="っ", phones=["Q"], special=True))
            else:
                moras.append(Mora(kana="っ", phones=["Q"], special=True))
            i += 1
            continue
        if ch == "ー":
            if moras and moras[-1].vowel:
                moras[-1].lengthen += 0.055
            i += 1
            continue

        # ---- palatalisation ------------------------------------------
        if ch in PALATAL and moras:
            vowel = PALATAL[ch]
            prev = moras[-1]
            if prev.phones and prev.phones[-1] in P.VOWELS:
                cons = prev.phones[:-1]
                if cons and cons[0] in _NEEDS_GLIDE and "y" not in cons:
                    prev.phones = cons + ["y", vowel]
                elif cons and cons[0] in {"sh", "ch", "j"}:
                    prev.phones = cons + [vowel]
                else:
                    prev.phones = cons + ["y", vowel]
            i += 1
            continue

        # ---- normal mora ---------------------------------------------
        if ch in MORA:
            phones = list(MORA[ch])
            mora = Mora(kana=ch, phones=phones)

            # contextual ん
            if phones == ["N"]:
                nxt = _next_consonant(text, i + 1)
                mora.phones = [_merge_n("", nxt)]
                mora.special = True
            # long-vowel-esque を / は handled by the text layer
            if phones == ["Q"]:
                mora.special = True
            if pending_devoice and mora.vowel:
                mora.devoice = True
                pending_devoice = False
            moras.append(mora)
            i += 1
            continue

        # ---- unknown char: just skip --------------------------------
        i += 1

    _merge_long_vowels(moras)
    _apply_vowel_devoicing(moras)
    return moras


_LONG = {"a": "a", "u": "u", "o": "u"}


def _merge_long_vowels(moras: List[Mora]) -> None:
    """Fold vowel sequences into length, e.g. きょう → きょー, おかあさん."""
    i = 0
    while i < len(moras) - 1:
        cur, nxt = moras[i], moras[i + 1]
        if (cur.vowel and nxt.phones and len(nxt.phones) == 1
                and nxt.phones[0] in P.VOWELS and not nxt.special
                and not nxt.accent and not nxt.emphasis and not nxt.devoice):
            v, w = cur.vowel, nxt.vowel
            if (v in {"a", "o"} and w in {"a", "u"}) or (v == "u" and w == "u"):
                cur.lengthen += 0.060
                # keep the boundary but make the absorbed vowel a no-op
                nxt.phones = ["-"]
                nxt.special = True
        i += 1
    # drop the absorbed placeholders
    moras[:] = [m for m in moras if m.phones != ["-"]]


def _next_consonant(text: str, start: int) -> str:
    for j in range(start, len(text)):
        ch = text[j]
        if ch in MORA:
            phones = MORA[ch]
            if len(phones) > 1:
                return phones[0]
            if phones[0] in P.VOWELS:
                return "a"
            return phones[0]
        if ch in "ゃゅょ":
            continue
    return "N"


def _apply_vowel_devoicing(moras: List[Mora]) -> None:
    """Japanese devoices /i/ and /u/ between voiceless consonants."""
    voiceless = {"k", "s", "sh", "t", "ts", "ch", "h", "f", "p", "Q"}
    for idx, m in enumerate(moras):
        if m.vowel not in {"i", "u"} or m.devoice:
            continue
        prev_cons = None
        for k in range(idx - 1, -1, -1):
            if moras[k].onset:
                prev_cons = moras[k].onset[0]
                break
            if moras[k].vowel:
                break
        nxt_cons = None
        for k in range(idx + 1, len(moras)):
            if moras[k].onset:
                nxt_cons = moras[k].onset[0]
                break
            if moras[k].vowel:
                break
        # sentence-final です / ます style devoicing
        is_final = not any(x.vowel for x in moras[idx + 1:])
        if (prev_cons in voiceless and nxt_cons in voiceless) or (
            prev_cons in {"s", "sh", "ts"} and is_final
        ):
            m.devoice = True


def moras_to_phones(moras: Iterable[Mora]) -> List[str]:
    out: List[str] = []
    for m in moras:
        out.extend(m.phones)
    return out


def text_to_phones(text: str) -> List[str]:
    return moras_to_phones(kana_to_moras(text))


__all__ = [
    "Mora",
    "MORA",
    "PALATAL",
    "kana_to_moras",
    "text_to_phones",
    "moras_to_phones",
    "to_hiragana",
    "is_kana",
]
