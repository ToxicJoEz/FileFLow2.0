"""Read PDF pages into paths and text runs."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from pdfminer.converter import PDFPageAggregator
from pdfminer.layout import (LAParams, LTChar, LTCurve, LTFigure, LTImage, LTTextBox,
                             LTTextLine)
from pdfminer.pdfinterp import PDFPageInterpreter, PDFResourceManager
from pdfminer.pdfpage import PDFPage


from .arabic import fix_page as fix_arabic, has_arabic  # noqa: E402


@dataclass
class Path:
    """One PDF path. segments: list of ("l", p) or ("c", c1, c2, p); p = (x, y)."""
    start: tuple
    segments: list
    closed: bool
    stroke: bool
    fill: bool
    width: float
    stroke_rgb: tuple | None
    fill_rgb: tuple | None
    dash: tuple = ()     # on/off lengths in page units; empty = solid
    role: str = ""       # "text_shape" for glyph outlines replaced by real text
    holes: tuple = ()    # inner rings left empty in a fill, in page units


@dataclass
class Text:
    text: str
    x: float          # baseline start
    y: float
    size: float       # font size in page units
    angle: float      # degrees, counter-clockwise
    rgb: tuple | None
    font: str = ""
    length: float = 0.0   # advance length along the baseline, page units
    words: list = field(default_factory=list, repr=False)  # (text, x, y, length) per word
    invisible: bool = False  # render mode 3: searchable but not printed
    score: float = 1.0       # how sure the reader was of a scanned word


@dataclass
class Page:
    width: float
    height: float
    rotation: int
    paths: list = field(default_factory=list)
    texts: list = field(default_factory=list)
    images: int = 0
    chars: list = field(default_factory=list, repr=False)
    markup: list = field(default_factory=list, repr=False)   # pen marks found on a colour scan


def to_rgb(color):
    """pdfminer colour (gray, RGB or CMYK tuple, or a pattern name) -> 0..255 RGB."""
    if color is None or isinstance(color, str):
        return None
    if isinstance(color, (int, float)):
        color = (color,)
    try:
        c = [float(v) for v in color]
    except (TypeError, ValueError):
        return None
    if len(c) == 1:
        g = round(c[0] * 255)
        return (g, g, g)
    if len(c) == 3:
        return tuple(round(v * 255) for v in c)
    if len(c) == 4:
        k = c[3]
        return tuple(round(255 * (1 - v) * (1 - k)) for v in c[:3])
    return None


def split_subpaths(original_path):
    """pdfminer's original_path -> list of (start, segments, closed) per subpath."""
    out, start, segs, cur = [], None, [], None
    for op in original_path or []:
        kind = op[0]
        if kind == "m":
            if start is not None and segs:
                out.append((start, segs, False))
            start = cur = tuple(op[1])
            segs = []
        elif kind == "l":
            cur = tuple(op[1])
            segs.append(("l", cur))
        elif kind in ("c", "v", "y"):
            pts = [tuple(p) for p in op[1:]]
            if kind == "v":
                pts = [cur] + pts
            elif kind == "y":
                pts = pts + [pts[-1]]
            segs.append(("c", pts[0], pts[1], pts[2]))
            cur = pts[2]
        elif kind == "h":
            if start is not None and segs:
                out.append((start, segs, True))
            segs = []
            cur = start
    if start is not None and segs:
        out.append((start, segs, False))
    return out


def dash_pattern(item):
    style = getattr(item, "dashing_style", None)
    if not style or not item.stroke:
        return ()
    try:
        values = tuple(round(float(v), 3) for v in style[0])
    except (TypeError, ValueError):
        return ()
    if not values or sum(values) <= 0:
        return ()
    if len(values) % 2:
        values = values * 2
    return values


def text_angle(ch: LTChar) -> float:
    a, b = ch.matrix[0], ch.matrix[1]
    return math.degrees(math.atan2(b, a))


def walk(items, page: Page):
    for item in items:
        if isinstance(item, LTTextBox):
            walk(item, page)
        elif isinstance(item, LTTextLine):
            add_text_line(item, page)
        elif isinstance(item, LTChar):
            add_chars([item], page)
        elif isinstance(item, LTCurve):  # LTLine and LTRect are LTCurves too
            for start, segs, closed in split_subpaths(getattr(item, "original_path", None)):
                page.paths.append(Path(
                    start, segs, closed or (item.fill and not closed),
                    bool(item.stroke), bool(item.fill), float(item.linewidth or 0),
                    to_rgb(item.stroking_color) if item.stroke else None,
                    to_rgb(item.non_stroking_color) if item.fill else None,
                    dash_pattern(item)))
        elif isinstance(item, LTImage):
            page.images += 1
        elif isinstance(item, LTFigure):
            walk(item, page)


def add_text_line(line: LTTextLine, page: Page):
    add_chars([c for c in line if isinstance(c, LTChar)], page)


def add_chars(chars, page: Page):
    page.chars.extend(chars)


SHX_CAP_PER_ADVANCE = 1.09
ARIAL_CAP = 0.716


def line_font_sizes(chars):
    """Font size per (font, scale) for fonts whose glyph units make the reported size meaningless.

    SHX lettering stored as a Type 3 font reports a height far below its advance width.
    """
    groups = {}
    for ch in chars:
        if ch.fontname == "unknown" and ch.get_text().strip():
            groups.setdefault((ch.fontname, round(math.hypot(ch.matrix[2], ch.matrix[3]), 3)), []).append(ch)
    sizes = {}
    for (font, scale), members in groups.items():
        advs = sorted(c.adv for c in members)
        adv = advs[len(advs) // 2]
        sample = members[0]
        across = sample.width if abs(sample.matrix[1]) > abs(sample.matrix[0]) else sample.height
        along = adv * math.hypot(sample.matrix[0], sample.matrix[1])
        if across > 0 and along > 4 * across:
            sizes[(font, scale)] = SHX_CAP_PER_ADVANCE * adv * scale / ARIAL_CAP
    return sizes


def split_overprinted(line):
    """Two labels printed over each other a little apart read as one line with their letters shuffled: part them."""
    marks = [it for it in line if not it[6]]
    if len(marks) < 4:
        return [line]
    across = sorted(it[1] for it in marks)
    size = sorted(it[4] for it in marks)[len(marks) // 2]
    gaps = [(b - a, i) for i, (a, b) in enumerate(zip(across, across[1:]))]
    gap, at = max(gaps)
    if gap < OVERPRINT_GAP * size:
        return [line]
    cut = (across[at] + across[at + 1]) / 2
    low = [it for it in line if it[1] <= cut]
    high = [it for it in line if it[1] > cut]
    lo_span = (min(it[2] for it in low), max(it[2] for it in low))
    hi_span = (min(it[2] for it in high), max(it[2] for it in high))
    # only when the two really lie over each other, not a sub- or superscript beside its word
    overlap = min(lo_span[1], hi_span[1]) - max(lo_span[0], hi_span[0])
    if overlap < OVERPRINT_SPAN * size or min(len(low), len(high)) < 2:
        return [line]
    return split_overprinted(low) + split_overprinted(high)


OVERPRINT_GAP = 0.12
OVERPRINT_SPAN = 1.5


def _shown(ch):
    """A glyph's letters in the order they are seen. A joined Arabic glyph (a ligature such as baa-alef) names its
    letters in reading order, right to left, so they are turned round to sit in a line read left to right."""
    text = ch.get_text()
    return text[::-1] if len(text) > 1 and has_arabic(text) else text


def _arabic_far_edge(line):
    """Arabic glyphs in a row put by where each ends, not where it starts. A glyph's start can be pulled back
    under the letter before it (raa and zain sit lower and reach under alef), which would swap them; where each
    ends keeps the order they were set in. Only runs of Arabic glyphs are touched: Latin text keeps its order."""
    def end(it):
        ch = it[3]
        return it[2] + (getattr(ch, "adv", 0) or 0) * math.hypot(ch.matrix[0], ch.matrix[1]), it[2]
    out, run = [], []
    for it in line + [None]:
        if it is not None and not it[6] and has_arabic(it[3].get_text()):
            run.append(it)
            continue
        out.extend(sorted(run, key=end) if len(run) > 1 else run)
        run = []
        if it is not None:
            out.append(it)
    return out


def group_chars(chars):
    """Group characters into text runs along their own baseline (handles rotated text)."""
    items = []
    true_sizes = line_font_sizes(chars)
    for ch in chars:
        ang = text_angle(ch)
        u = (math.cos(math.radians(ang)), math.sin(math.radians(ang)))
        # matrix has no font size; use the glyph box across the baseline
        size = ch.width if abs(u[1]) > abs(u[0]) else ch.height
        size = true_sizes.get((ch.fontname, round(math.hypot(ch.matrix[2], ch.matrix[3]), 3)), size)
        if size <= 0:
            continue
        x, y = ch.matrix[4], ch.matrix[5]
        items.append((round(ang / 2) * 2, -x * u[1] + y * u[0], x * u[0] + y * u[1], ch, size, ang,
                      not ch.get_text().strip()))
    items.sort(key=lambda it: (it[0], it[1]))

    # one line = same angle, baselines within 0.3 of the smaller glyph size
    lines, cur = [], []
    sum_across = sum_size = count = 0.0
    for it in items:
        if cur and count and (it[0] != cur[-1][0]
                              or abs(it[1] - sum_across / count) > 0.3 * min(it[4], sum_size / count)):
            lines.append(cur)
            cur, sum_across, sum_size, count = [], 0.0, 0.0, 0.0
        cur.append(it)
        if not it[6] or not count:
            sum_across, sum_size, count = sum_across + it[1], sum_size + it[4], count + 1
    if cur:
        lines.append(cur)
    lines = [part for line in lines for part in split_overprinted(line)]

    runs = []
    for line in lines:
        line.sort(key=lambda it: it[2])
        line = _arabic_far_edge(line)
        sizes = sorted(it[4] for it in line if not it[6]) or [line[0][4]]
        size = sizes[len(sizes) // 2]
        run, prev_end, spaced, kept, run_size = [], None, False, [], size
        for _a, _c, along, ch, own, ang, blank in line:
            width = (getattr(ch, "adv", 0) or 0) * math.hypot(ch.matrix[0], ch.matrix[1])
            if blank:
                spaced = True
                continue
            # fake bold: the same glyph printed again a hair to the side
            if any(t == ch.get_text() and abs(along - a) < 0.25 * size for a, t in kept[-3:]):
                continue
            kept.append((along, ch.get_text()))
            gap = None if prev_end is None else along - prev_end
            if gap is not None and (gap > 1.2 * size or (gap > 0.05 * size and abs(own - run_size) > 0.35 * run_size)):
                runs.append((run, size))
                run = []
            elif run and (spaced or (gap is not None and gap > 0.18 * size)):
                run.append(" ")
            if not run:
                run_size = own
            run.append((ch, ang, along, width, own))
            prev_end, spaced = along + width, False
        runs.append((run, size))
    out = []
    for run, size in runs:
        glyphs = [r for r in run if r != " "]
        if not glyphs:
            continue
        s = "".join(" " if r == " " else _shown(r[0]) for r in run).strip()
        first, ang, start, _w, _s = glyphs[0]
        _l, _a, last_along, last_width, _s = glyphs[-1]
        own_sizes = sorted(g[4] for g in glyphs)
        size = own_sizes[len(own_sizes) // 2]
        words, cur = [], []
        for r in run + [" "]:
            if r != " ":
                cur.append(r)
            elif cur:
                words.append(("".join(_shown(g[0]) for g in cur), cur[0][0].matrix[4], cur[0][0].matrix[5],
                              cur[-1][2] + cur[-1][3] - cur[0][2]))
                cur = []
        out.append(Text(s, first.matrix[4], first.matrix[5], size, ang,
                        to_rgb(first.graphicstate.ncolor), first.fontname,
                        last_along + last_width - start, words, getattr(first, "invisible", False)))
    return out


def split_at_borders(page):
    """A text run that crosses a table or box line is two texts, one on each side of the line."""
    across = {"h": [], "v": []}
    for path in page.paths:
        pts = [path.start] + [seg[-1] for seg in path.segments if seg[0] == "l"]
        if len(pts) != len(path.segments) + 1:
            continue
        if path.closed:
            pts.append(path.start)
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            if abs(ax - bx) < 0.3 and abs(ay - by) > 2:
                across["v"].append(((ax + bx) / 2, min(ay, by), max(ay, by)))
            elif abs(ay - by) < 0.3 and abs(ax - bx) > 2:
                across["h"].append(((ay + by) / 2, min(ax, bx), max(ax, bx)))
    out, made = [], 0
    for t in page.texts:
        a = t.angle % 360
        flat = a < 1 or a > 359
        upright = abs(a - 90) < 1
        if len(t.words) < 2 or not (flat or upright):
            out.append(t)
            continue
        walls = across["v"] if flat else across["h"]
        cut, group = [], [t.words[0]]
        for prev, word in zip(t.words, t.words[1:]):
            if flat:
                lo, hi, band = prev[1] + prev[3], word[1], t.y + 0.3 * t.size
            else:
                lo, hi, band = prev[2] + prev[3], word[2], t.x - 0.3 * t.size
            hit = any(lo - 0.2 <= w[0] <= hi + 0.2 and w[1] <= band <= w[2] for w in walls)
            if hit:
                cut.append(group)
                group = []
            group.append(word)
        cut.append(group)
        if len(cut) == 1:
            out.append(t)
            continue
        made += len(cut) - 1
        for g in cut:
            end = (g[-1][1] if flat else g[-1][2]) + g[-1][3]
            length = end - (g[0][1] if flat else g[0][2])
            out.append(Text(" ".join(w[0] for w in g), g[0][1], g[0][2], t.size, t.angle, t.rgb, t.font, length, g,
                            t.invisible))
    page.texts = out
    return made


class _Device(PDFPageAggregator):
    """Marks each character with whether the PDF prints it."""
    _mode = 0

    def render_string(self, textstate, seq, ncs, graphicstate):
        self._mode = getattr(textstate, "render", 0) or 0
        super().render_string(textstate, seq, ncs, graphicstate)

    def render_char(self, *args, **kwargs):
        adv = super().render_char(*args, **kwargs)
        self.cur_item._objs[-1].invisible = self._mode == 3
        return adv


def layouts(path, pagenos=None):
    params = LAParams(char_margin=1.0, line_margin=0.3, word_margin=0.15, detect_vertical=True)
    manager = PDFResourceManager()
    device = _Device(manager, laparams=params)
    interpreter = PDFPageInterpreter(manager, device)
    with open(path, "rb") as f:
        for pdf_page in PDFPage.get_pages(f, pagenos=pagenos):
            interpreter.process_page(pdf_page)
            yield device.get_result()


def read_pdf(path: str, pagenos=None):
    """Yield one Page per PDF page, or only for the page numbers given (counted from 0)."""
    numbers = list(pagenos) if pagenos is not None else None
    for i, layout in enumerate(layouts(path, pagenos)):
        page = Page(layout.width, layout.height, int(getattr(layout, "rotate", 0) or 0) % 360)
        walk(layout, page)
        page.texts = group_chars(page.chars)
        page.chars = []
        split_at_borders(page)
        if any(has_arabic(t.text) for t in page.texts):
            try:
                fix_arabic(page, path, numbers[i] if numbers else i)
            except Exception:
                pass
        yield page
