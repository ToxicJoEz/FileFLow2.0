"""Clean up what the OCR reads: odd characters, pieces cut by tile edges, and misread drawing words."""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np

SWAPS = {"℉": "°F", "℃": "°C", "∅": "Ø", "′": "'", "″": '"', "，": ",", "。": ".", "：": ":", "；": ";", "（": "(",
         "）": ")", "［": "[", "］": "]", "－": "-", "−": "-", "–": "-", "—": "-", "＝": "=", "＋": "+", "／": "/", "｜": "|",
         "“": '"', "”": '"', "‘": "'", "’": "'", "`": "'", "×": "X"}
FEET_INCH_FRACTION = re.compile(r"('-\d{1,2})(\d/\d{1,2}\")")
# lb read with a capital I: Ibf, Ibs, Ibm
POUND_UNIT = re.compile(r"(?<![A-Za-z])Ib(f|s|m)?(?![a-z])")
# an inch mark read as a degree sign: after a fraction, or anywhere in feet and inches
FRACTION_DEGREE = re.compile(r"(\d/\d{1,2})°(?![FC])")
DIGIT_DEGREE = re.compile(r"(\d)°(?![FC])")
# a degree sign read as a star: 400 *F
STAR_DEGREE = re.compile(r"(\d\s?)\*(\s?[FC])(?![A-Za-z])")
# feet and inches with both marks read as degree signs: 14°-3°
FEET_DEGREE = re.compile(r"^(\d{1,3})°-(\d{1,2}(?: \d{1,2}/\d{1,2})?)°$")
FOREIGN = re.compile(r"[⺀-鿿가-힯豈-﫿]")
# pairs the reader confuses in capitals, cheaper than any other change
LOOK_ALIKE = {frozenset(p) for p in ("IL", "IT", "IJ", "OD", "OQ", "OC", "EF", "EB", "VW", "VU", "UO", "PF", "RB", "HN", "HM",
                                     "MN", "CG", "EL", "RP", "KX", "DB", "AR", "ER", "SB", "TF", "NR")}
_vocabulary = None


def vocabulary():
    global _vocabulary
    if _vocabulary is None:
        _vocabulary = set(Path(__file__).with_name("drawing_words.txt").read_text(encoding="utf-8").split())
    return _vocabulary


def normalise(text):
    """Characters a drawing can't contain become the ones it means."""
    for bad, good in SWAPS.items():
        text = text.replace(bad, good)
    text = " ".join(FOREIGN.sub("", text).split())
    text = STAR_DEGREE.sub(lambda m: m.group(1) + "°" + m.group(2), text)
    text = POUND_UNIT.sub(lambda m: "lb" + (m.group(1) or ""), text)
    text = FEET_DEGREE.sub(lambda m: m.group(1) + "'-" + m.group(2) + '"' if int(m.group(2).split()[0]) < 12 else m.group(0), text)
    text = FRACTION_DEGREE.sub(lambda m: m.group(1) + '"', text)
    if re.search(r"\d'", text):
        text = DIGIT_DEGREE.sub(lambda m: m.group(1) + '"', text)
    # 7'-83/4" read without its space: feet, then inches, then a fraction
    return FEET_INCH_FRACTION.sub(r"\1 \2", text)


def _cost(a, b):
    """Edit cost between two words, cheaper for letters that look alike; stops early above 2."""
    if abs(len(a) - len(b)) > 1:
        return 3.0
    row = [float(i) for i in range(len(b) + 1)]
    for i, ca in enumerate(a, 1):
        prev, row[0] = row[0], float(i)
        for j, cb in enumerate(b, 1):
            sub = 0.0 if ca == cb else (0.6 if frozenset((ca, cb)) in LOOK_ALIKE else 1.0)
            prev, row[j] = row[j], min(row[j] + 1.0, row[j - 1] + 1.0, prev + sub)
    return row[-1]


def fix_word(word, words):
    """The drawing word this was meant to be, if exactly one is close. Numbers and tags are never touched."""
    if len(word) < 4 or not word.isalpha() or not word.isupper() or word in words:
        return word
    limit = 1.0 if len(word) < 7 else 1.6
    best, second = None, 9.0
    best_cost = 9.0
    for cand in words:
        if abs(len(cand) - len(word)) > 1:
            continue
        cost = _cost(word, cand)
        if cost < best_cost:
            best, second, best_cost = cand, best_cost, cost
        elif cost < second:
            second = cost
    if best is not None and best_cost <= limit and second - best_cost >= 0.4:
        return best
    return word


def fix_text(text):
    words = vocabulary()
    parts = re.split(r"([^A-Za-z]+)", text)
    return "".join(fix_word(p, words) if i % 2 == 0 else p for i, p in enumerate(parts))


def split_glued(text):
    """The reader drops some spaces: REFERENCEDRAWINGS, SHEET1, DIAGRAM890-170. Split only on known words."""
    words = vocabulary()
    out = []
    for token in text.split():
        # a drawing number run into the number beside it: EA-034006-00116542, 16541EA-034006-001
        glued = re.fullmatch(r"(.+-\d{3})(\d{4,})", token) or re.fullmatch(r"(\d{4,})([A-Z]{2}-.+)", token)
        if glued:
            out.append(f"{glued.group(1)} {glued.group(2)}")
            continue
        # names run together keep their capitals: KimChihyeong, LeeKwangin
        names = re.findall(r"[A-Z][a-z]+", token)
        if len(names) >= 2 and "".join(names) == token and all(len(n) >= 2 for n in names):
            out.append(" ".join(names))
            continue
        head = re.match(r"[A-Z]+", token)
        cut = None
        if head and head.group() in words and head.end() < len(token) and token[head.end()].isdigit():
            cut = head.end()
        elif token.isalpha() and token.isupper() and token not in words:
            cuts = [k for k in range(3, len(token) - 2) if token[:k] in words and token[k:] in words]
            cut = cuts[0] if len(cuts) == 1 else None
        out.append(f"{token[:cut]} {token[cut:]}" if cut else token)
    return " ".join(out)


def _row_of(box):
    """Direction of reading, start, end along it, and position across it, for one box."""
    u = box[1] - box[0]
    size = float(np.hypot(*u)) or 1.0
    u = u / size
    along = box @ u
    across = box @ np.array([-u[1], u[0]])
    return u, float(along.min()), float(along.max()), float(across.mean()), float(np.ptp(across))


def _join_overlap(left, right):
    """left + right with the text they share counted once, or None if they don't share enough."""
    limit = min(len(left), len(right))
    shortest = 2 if max(len(left), len(right)) <= 6 else 3
    for k in range(limit, shortest - 1, -1):
        if left[-k:] == right[:k]:
            return left + right[k:]
    return None


def _right_to_left(text):
    from .arabic import has_arabic
    return has_arabic(text)


def stitch(found):
    """A line longer than a tile comes back in overlapping pieces: put them back into one."""
    items = sorted(found, key=lambda f: _row_of(f[0])[1])
    done = []
    for box, txt, score in items:
        u, lo, hi, across, tall = _row_of(box)
        placed = False
        for k, (b2, t2, s2) in enumerate(done):
            u2, lo2, hi2, across2, tall2 = _row_of(b2)
            if float(np.dot(u, u2)) < 0.99 or abs(across - across2) > 0.5 * max(tall, tall2):
                continue
            if lo > hi2 or hi < lo2 or lo < lo2 + 0.05 * (hi2 - lo2) or hi <= hi2:
                continue
            # Arabic runs right to left: the piece further along the line holds the start of the text
            joined = _join_overlap(txt, t2) if _right_to_left(t2) and _right_to_left(txt) else _join_overlap(t2, txt)
            if joined is None:
                continue
            merged = b2.copy()
            merged[1], merged[2] = box[1], box[2]
            done[k] = (merged, joined, min(s2, score))
            placed = True
            break
        if not placed:
            done.append((box, txt, score))
    return done
