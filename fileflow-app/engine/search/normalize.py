"""Search-time text normalisation (Arabic), with a map back to the original text.

Matching runs on the normalised text so that, for example, "مدرسة" finds
"مَدْرَسَةٌ" and "احمد" finds "أحمد". Highlights and snippets are always taken
from the original text, using the position map.

Rules (the same ones Lucene's Arabic normaliser uses, plus digits):
- Presentation forms (U+FB50-FDFF, U+FE70-FEFF, common in PDFs) become plain letters (NFKC).
- Harakat/tashkeel, Quranic marks and tatweel (ـ) are removed.
- أ إ آ ٱ become ا, ى and Persian ی become ي, ة becomes ه, Persian ک becomes ك.
- Arabic-Indic and Persian digits become 0-9.
Text without Arabic-script characters is returned unchanged (fast path).
"""
from functools import lru_cache
import re
import unicodedata

ARABIC_SCRIPT = re.compile('[؀-ۿݐ-ݿࢠ-ࣿﭐ-﷿ﹰ-﻿]')

_REMOVED = frozenset(
    list(range(0x0610, 0x061B)) + list(range(0x064B, 0x0660)) + [0x0670, 0x0640] +
    list(range(0x06D6, 0x06DD)) + list(range(0x06DF, 0x06E5)) + [0x06E7, 0x06E8] +
    list(range(0x06EA, 0x06EE)) + list(range(0x08D3, 0x0900)))

_LETTERS = {
    'أ': 'ا', 'إ': 'ا', 'آ': 'ا', 'ٱ': 'ا',
    'ى': 'ي', 'ی': 'ي', 'ة': 'ه', 'ک': 'ك',
}
_LETTERS.update({chr(0x0660 + d): str(d) for d in range(10)})
_LETTERS.update({chr(0x06F0 + d): str(d) for d in range(10)})


@lru_cache(maxsize=4096)
def _char(ch):
    code = ord(ch)
    if code in _REMOVED:
        return ''
    if 0xFB50 <= code <= 0xFDFF or 0xFE70 <= code <= 0xFEFF:
        ch = unicodedata.normalize('NFKC', ch)
    return ''.join(_LETTERS.get(c, c) for c in ch if ord(c) not in _REMOVED)


def has_arabic(text):
    return bool(ARABIC_SCRIPT.search(text))


def normalize(text):
    """Normalised text only (used for keywords)."""
    if not text or not has_arabic(text):
        return text
    return ''.join(_char(c) for c in text)


def normalize_with_map(text):
    """Return (normalised, starts) where starts[i] is the original index of char i.

    starts is None when the text is unchanged, so callers can skip mapping.
    """
    if not text or not has_arabic(text):
        return text, None
    out = []
    starts = []
    for index, ch in enumerate(text):
        mapped = _char(ch)
        if mapped == ch:
            out.append(ch)
            starts.append(index)
        else:
            for piece in mapped:
                out.append(piece)
                starts.append(index)
    return ''.join(out), starts


def original_span(text, starts, start, end):
    """Map a [start, end) span of the normalised text back onto the original text."""
    if starts is None:
        return start, end
    if start >= len(starts):
        return len(text), len(text)
    begin = starts[start]
    finish = starts[end - 1] + 1 if end > start else begin
    # Keep diacritics that follow the last matched letter inside the highlight.
    while finish < len(text) and _char(text[finish]) == '':
        finish += 1
    return begin, finish
