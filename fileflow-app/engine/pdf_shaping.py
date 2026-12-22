"""Arabic letter joining and right-to-left ordering for text written into PDFs.

PDF text is drawn glyph by glyph from left to right, so Arabic must be
"shaped" (each letter swapped for its joined form: start, middle, end or
alone, plus the lam-alef ligature) and put into visual order before it is
written. The tables come from Python's own Unicode database, so no extra
library (and no GPL code such as python-bidi) is needed.
"""

from __future__ import annotations

import unicodedata

_FORMS: dict[str, dict[str, str]] = {}  # base letter -> {isolated, final, initial, medial: char}
_LIGATURES: dict[tuple[str, str], dict[str, str]] = {}  # (lam, alef) -> forms


def _build_tables():
    for cp in list(range(0xFB50, 0xFE00)) + list(range(0xFE70, 0xFF00)):
        ch = chr(cp)
        decomposition = unicodedata.decomposition(ch)
        if not decomposition.startswith('<'):
            continue
        tag, _, rest = decomposition.partition('>')
        tag = tag[1:]
        if tag not in ('isolated', 'final', 'initial', 'medial'):
            continue
        parts = [chr(int(p, 16)) for p in rest.split()]
        if len(parts) == 1:
            _FORMS.setdefault(parts[0], {}).setdefault(tag, ch)
        elif len(parts) == 2 and parts[0] == 'ل' and parts[1] in 'آأإا':
            _LIGATURES.setdefault((parts[0], parts[1]), {}).setdefault(tag, ch)


_build_tables()

_TATWEEL = 'ـ'
_ZWJ = '‍'


def _joining(ch: str) -> str:
    """D (joins both sides), R (joins only to the letter before), T (mark), U (none)."""
    if ch in (_TATWEEL, _ZWJ):
        return 'D'
    if unicodedata.category(ch) in ('Mn', 'Me', 'Cf') and ch != '‌':
        return 'T'
    forms = _FORMS.get(ch)
    if not forms:
        return 'U'
    if 'initial' in forms or 'medial' in forms:
        return 'D'
    if 'final' in forms:
        return 'R'
    return 'U'


def is_rtl_char(ch: str) -> bool:
    return unicodedata.bidirectional(ch) in ('R', 'AL')


def has_rtl(text: str) -> bool:
    return any(is_rtl_char(ch) for ch in text)


def needs_shaping(text: str) -> bool:
    return any(ch in _FORMS for ch in text)


def shape(text: str) -> str:
    """Replaces Arabic letters with their joined presentation forms (logical order kept)."""
    if not needs_shaping(text):
        return text
    chars = list(text)
    kinds = [_joining(c) for c in chars]
    n = len(chars)

    def prev_joiner(i):
        j = i - 1
        while j >= 0 and kinds[j] == 'T':
            j -= 1
        return j

    def next_joiner(i):
        j = i + 1
        while j < n and kinds[j] == 'T':
            j += 1
        return j

    out = list(chars)
    skip = set()
    for i, ch in enumerate(chars):
        if i in skip or kinds[i] in ('T', 'U'):
            continue
        p = prev_joiner(i)
        joins_prev = p >= 0 and kinds[p] == 'D'
        nxt = next_joiner(i)
        # Lam followed by alef becomes one ligature glyph.
        if ch == 'ل' and nxt < n and (ch, chars[nxt]) in _LIGATURES:
            forms = _LIGATURES[(ch, chars[nxt])]
            out[i] = forms.get('final' if joins_prev else 'isolated', out[i])
            out[nxt] = ''
            skip.add(nxt)
            continue
        joins_next = kinds[i] == 'D' and nxt < n and kinds[nxt] in ('D', 'R')
        forms = _FORMS.get(ch, {})
        if joins_prev and joins_next:
            form = forms.get('medial') or forms.get('final')
        elif joins_prev:
            form = forms.get('final')
        elif joins_next:
            form = forms.get('initial')
        else:
            form = forms.get('isolated')
        if form:
            out[i] = form
    return ''.join(out)


_MIRROR = {'(': ')', ')': '(', '[': ']', ']': '[', '{': '}', '}': '{', '<': '>', '>': '<',
           '«': '»', '»': '«', '‹': '›', '›': '‹'}


def base_direction(text: str) -> str:
    for ch in text:
        kind = unicodedata.bidirectional(ch)
        if kind in ('R', 'AL'):
            return 'rtl'
        if kind == 'L':
            return 'ltr'
    return 'ltr'


def visual_order(text: str, direction: str | None = None, _indices: bool = False):
    """Reorders one line from logical to visual (left-to-right) order."""
    if not text:
        return text
    direction = direction or base_direction(text)
    if direction == 'ltr' and not has_rtl(text):
        return text
    base = 1 if direction == 'rtl' else 0
    kinds = [unicodedata.bidirectional(ch) or 'ON' for ch in text]
    # Glyphs the PDF gave no letter for (private-use stand-ins) belong to the script
    # around them: right-to-left if either nearest strong neighbour is.
    for i, ch in enumerate(text):
        if 0xF0000 <= ord(ch) < 0xFFFFE:
            near = [kinds[k] for k in range(i - 1, -1, -1) if kinds[k] in ('L', 'R', 'AL') and not 0xF0000 <= ord(text[k]) < 0xFFFFE][:1]
            near += [unicodedata.bidirectional(text[k]) for k in range(i + 1, len(text)) if unicodedata.bidirectional(text[k]) in ('L', 'R', 'AL') and not 0xF0000 <= ord(text[k]) < 0xFFFFE][:1]
            kinds[i] = 'AL' if any(k in ('R', 'AL') for k in near) else 'L'
    # Numbers after Arabic letters count as Arabic numbers.
    last_strong = 'R' if base else 'L'
    for i, kind in enumerate(kinds):
        if kind in ('L', 'R', 'AL'):
            last_strong = kind
        elif kind == 'EN' and last_strong == 'AL':
            kinds[i] = 'AN'
    strong = []
    for kind in kinds:
        if kind == 'L':
            strong.append('L')
        elif kind in ('R', 'AL', 'AN', 'EN'):
            strong.append('R' if kind in ('R', 'AL') else ('N' if base == 0 and kind == 'EN' else 'R'))
        else:
            strong.append(None)
    # Separators between digits stay with the number (1,000 / 3.5).
    for i in range(1, len(kinds) - 1):
        if kinds[i] in ('CS', 'ES') and kinds[i - 1] in ('EN', 'AN') and kinds[i + 1] in ('EN', 'AN'):
            kinds[i] = kinds[i - 1]
            strong[i] = strong[i - 1]
    n = len(text)
    resolved = list(strong)
    i = 0
    while i < n:
        if resolved[i] is not None and resolved[i] != 'N':
            i += 1
            continue
        j = i
        while j < n and (strong[j] is None or strong[j] == 'N') and kinds[j] not in ('EN',):
            j += 1
        if j == i:
            j = i + 1
        before = next((resolved[k] for k in range(i - 1, -1, -1) if resolved[k] in ('L', 'R')), 'R' if base else 'L')
        after = next((strong[k] for k in range(j, n) if strong[k] in ('L', 'R')), 'R' if base else 'L')
        fill = before if before == after else ('R' if base else 'L')
        for k in range(i, j):
            if strong[k] == 'N':
                resolved[k] = 'L'
            else:
                resolved[k] = fill
        i = j
    levels = []
    for i, kind in enumerate(kinds):
        if kind in ('EN', 'AN'):
            levels.append(2 if base else (2 if resolved[i] == 'R' and kind == 'AN' else 0))
        elif resolved[i] == 'R':
            levels.append(1)
        else:
            levels.append(2 if base else 0)
    # Trailing spaces take the paragraph level.
    k = n - 1
    while k >= 0 and kinds[k] == 'WS':
        levels[k] = base
        k -= 1
    chars = list(text)
    for i, ch in enumerate(chars):
        if levels[i] % 2 and ch in _MIRROR:
            chars[i] = _MIRROR[ch]
    if _indices:
        return _reorder(levels, chars), chars
    return ''.join(chars[k] for k in _reorder(levels, chars))


def visual_indices(text: str, direction: str | None = None):
    """Like visual_order, but returns (order, chars): order[i] is the index in `text`
    of the i-th character from the left; chars has mirrored brackets applied."""
    if not text:
        return [], []
    direction = direction or base_direction(text)
    if direction == 'ltr' and not has_rtl(text):
        return list(range(len(text))), list(text)
    return visual_order(text, direction, _indices=True)


def _reorder(levels, chars):
    n = len(chars)
    top = max(levels)
    lowest_odd = 1
    order = list(range(n))
    for level in range(top, lowest_odd - 1, -1):
        i = 0
        while i < n:
            if levels[order[i]] >= level:
                j = i
                while j < n and levels[order[j]] >= level:
                    j += 1
                order[i:j] = reversed(order[i:j])
                i = j
            else:
                i += 1
    return order


def prepare_line(text: str, direction: str | None = None) -> str:
    """Shape then reorder one logical line, ready to draw left to right."""
    return visual_order(shape(text), direction)


def logical_from_visual(text: str, direction: str | None = None) -> str:
    """Best effort: turns text read from a PDF in visual order back into logical order.

    PDFs store Arabic glyphs left to right, so text read from them comes out
    reversed. Reversing the whole line and then re-reversing runs of
    left-to-right text (numbers, Latin words) restores reading order.
    """
    if not has_rtl(text):
        return text
    rtl = sum(1 for ch in text if is_rtl_char(ch))
    ltr = sum(1 for ch in text if unicodedata.bidirectional(ch) == 'L')
    logical = visual_order(text, direction or ('rtl' if rtl >= ltr else 'ltr'))
    # Undo presentation forms (after reordering, so lam-alef comes out right).
    if needs_unshaping(logical):
        logical = ''.join(unicodedata.normalize('NFKC', ch) if needs_unshaping(ch) else ch for ch in logical)
    return logical


def needs_unshaping(text: str) -> bool:
    return any(0xFB50 <= ord(ch) <= 0xFDFF or 0xFE70 <= ord(ch) <= 0xFEFF for ch in text)
