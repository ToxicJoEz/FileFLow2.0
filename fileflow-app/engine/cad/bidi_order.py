"""Right-to-left text put into display order, for the Arabic text reader.

The Arabic reading model gives its letters in the order they sit on the page, left to right. The
Unicode bidirectional algorithm (UAX #9) turns that back into reading order: Arabic runs reversed,
numbers and Latin words kept as they read. This is a plain-paragraph version of the algorithm (no
explicit embeddings, isolates or overrides, which a single line read off a drawing never holds),
written here so FileFlow needs no LGPL library for it.
"""
from __future__ import annotations

import unicodedata

_MIRROR = {"(": ")", ")": "(", "[": "]", "]": "[", "{": "}", "}": "{", "<": ">", ">": "<",
           "«": "»", "»": "«", "‹": "›", "›": "‹"}
_STRONG_R = {"R", "AL"}
_NEUTRAL = {"B", "S", "WS", "ON"}
_EXPLICIT = {"LRE", "RLE", "LRO", "RLO", "PDF", "LRI", "RLI", "FSI", "PDI", "BN"}


def _types(text):
    out = []
    for ch in text:
        kind = unicodedata.bidirectional(ch) or "L"
        out.append("BN" if kind in _EXPLICIT else kind)
    return out


def _base_level(types):
    for kind in types:
        if kind == "L":
            return 0
        if kind in _STRONG_R:
            return 1
    return 0


def _resolve_weak(types, sos):
    t = list(types)
    n = len(t)
    # W1: a combining mark takes the type of what it sits on
    prev = sos
    for i in range(n):
        if t[i] == "NSM":
            t[i] = prev if prev not in ("BN",) else sos
        if t[i] != "BN":
            prev = t[i]
    # W2: European digits after Arabic letters are Arabic numbers
    last = sos
    for i in range(n):
        if t[i] in ("L", "R", "AL"):
            last = t[i]
        elif t[i] == "EN" and last == "AL":
            t[i] = "AN"
    # W3
    t = ["R" if k == "AL" else k for k in t]
    # W4: one separator between two numbers of the same kind joins them
    for i in range(1, n - 1):
        if t[i] == "ES" and t[i - 1] == "EN" and t[i + 1] == "EN":
            t[i] = "EN"
        elif t[i] == "CS" and t[i - 1] == t[i + 1] and t[i - 1] in ("EN", "AN"):
            t[i] = t[i - 1]
    # W5: terminators (%, $, degree) next to European digits belong to them
    i = 0
    while i < n:
        if t[i] == "ET":
            j = i
            while j < n and t[j] in ("ET", "BN"):
                j += 1
            if (i > 0 and t[i - 1] == "EN") or (j < n and t[j] == "EN"):
                for k in range(i, j):
                    t[k] = "EN"
            i = j
        else:
            i += 1
    # W6: separators and terminators left over are neutral
    t = ["ON" if k in ("ES", "ET", "CS") else k for k in t]
    # W7: European digits after a left-to-right letter read left to right
    last = sos
    for i in range(n):
        if t[i] in ("L", "R"):
            last = t[i]
        elif t[i] == "EN" and last == "L":
            t[i] = "L"
    return t


def _resolve_neutral(t, level):
    n = len(t)
    embedding = "R" if level % 2 else "L"
    sos = eos = embedding

    def strong(k):
        if k == "L":
            return "L"
        if k in ("R", "EN", "AN"):
            return "R"
        return None

    i = 0
    while i < n:
        if t[i] in _NEUTRAL or t[i] == "BN":
            j = i
            while j < n and (t[j] in _NEUTRAL or t[j] == "BN"):
                j += 1
            before = strong(t[i - 1]) if i > 0 else sos
            after = strong(t[j]) if j < n else eos
            fill = before if before == after else embedding
            for k in range(i, j):
                t[k] = fill
            i = j
        else:
            i += 1
    return t


def _levels(t, base):
    out = []
    for k in t:
        if base % 2 == 0:
            out.append(base + (1 if k == "R" else 2 if k in ("AN", "EN") else 0))
        else:
            out.append(base + (1 if k in ("L", "EN", "AN") else 0))
    return out


def get_display(text, base_dir=None):
    """The text in display order. base_dir 'L' or 'R' fixes the paragraph direction; otherwise the first strong letter sets it."""
    if not text:
        return text
    types = _types(text)
    base = {"L": 0, "R": 1}.get(base_dir, _base_level(types))
    sos = "R" if base % 2 else "L"
    resolved = _resolve_neutral(_resolve_weak(types, sos), base)
    levels = _levels(resolved, base)
    # L1: spaces and separators at the end of the line go back to the paragraph level
    original = _types(text)
    k = len(text) - 1
    while k >= 0 and original[k] in ("WS", "BN", "S", "B"):
        levels[k] = base
        k -= 1
    for i, kind in enumerate(original):
        if kind in ("S", "B"):
            levels[i] = base
            j = i - 1
            while j >= 0 and original[j] in ("WS", "BN"):
                levels[j] = base
                j -= 1
    chars = list(text)
    # L4: brackets and the like shown mirrored inside right-to-left text
    chars = [_MIRROR.get(c, c) if levels[i] % 2 else c for i, c in enumerate(chars)]
    # L2: from the highest level down, reverse every run at or above it
    order = list(range(len(chars)))
    top = max(levels)
    lowest_odd = min((lv for lv in levels if lv % 2), default=top + 1)
    for level in range(top, lowest_odd - 1, -1):
        i = 0
        while i < len(order):
            if levels[order[i]] >= level:
                j = i
                while j < len(order) and levels[order[j]] >= level:
                    j += 1
                order[i:j] = order[i:j][::-1]
                i = j
            else:
                i += 1
    return "".join(chars[i] for i in order)
