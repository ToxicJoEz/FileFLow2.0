"""Turns a scanned page into editable elements, and writes the user's changes.

Text runs become lines and paragraphs (Word-like blocks). Shapes, pictures
and groups stay single elements. `PageEditor.apply` produces new drawing
instructions where only the edited elements change.
"""

from __future__ import annotations

import math
import unicodedata

from . import pdf_content as C
from . import pdf_shaping as shaping
from .pdf_content import Name, op as make_op
from .pdf_existing import (IDENTITY, Item, Run, apply, bbox_inside, bbox_of, color_ops, hex_rgb, inverse,
                           matrix_scale, mul, rgb_hex, translate)
from .pdf_fonts import FontInfo, Glyph, NewFont, SystemFonts

ITALIC_SHEAR = math.tan(math.radians(12))
UNKNOWN_BASE = 0xF0000  # private-use plane for glyphs without a known character


class EditError(ValueError):
    pass


# ------------------------------------------------------------------ grouping

class Line:
    def __init__(self, runs, frame):
        self.runs = runs
        self.frame = frame  # (origin, u, v) of the block coordinate system
        self.update()

    def update(self):
        runs = self.runs
        main = max(runs, key=lambda r: (r.page_size, len(r.glyphs)))
        self.main = main
        self.size = main.page_size
        self.baseline = _local(self.frame, main.origin)[1]
        self.x0 = min(_local(self.frame, r.origin)[0] for r in runs)
        self.x1 = max(_local(self.frame, r.origin)[0] + r.length for r in runs)
        self.asc = max(r.asc for r in runs)
        self.desc = min(r.desc for r in runs)


def _local(frame, point):
    origin, u, v = frame
    dx, dy = point[0] - origin[0], point[1] - origin[1]
    # Coordinates along u (x) and along the perpendicular of u (y).
    return (dx * u[0] + dy * u[1], -dx * u[1] + dy * u[0])


def _page(frame, x, y):
    origin, u, _v = frame
    return (origin[0] + x * u[0] - y * u[1], origin[1] + x * u[1] + y * u[0])


class Block:
    """A paragraph: lines of runs that read as one piece of text."""

    def __init__(self, frame):
        self.frame = frame
        self.lines: list[Line] = []
        self.id = ''
        self.locked = ''

    @property
    def runs(self):
        return [r for line in self.lines for r in line.runs]

    @property
    def left(self):
        return min(line.x0 for line in self.lines)

    @property
    def right(self):
        return max(line.x1 for line in self.lines)

    @property
    def spacing(self):
        if len(self.lines) < 2:
            return None
        gaps = [self.lines[i].baseline - self.lines[i + 1].baseline for i in range(len(self.lines) - 1)]
        gaps.sort()
        return gaps[len(gaps) // 2]


def _orientation_key(run: Run):
    return (round(run.angle * 2) / 2.0, run.skew > 0.05, run.skew < -0.05)


def table_rules(items) -> list[tuple]:
    """Thin horizontal lines (table borders) as (x0, x1, y) in page space."""
    rules = []
    for item in items or ():
        if item.kind != 'path' or item.bbox is None:
            continue
        x0, y0, x1, y1 = item.bbox
        if y1 - y0 <= 2.0 and x1 - x0 >= 3.0:
            rules.append((x0, x1, (y0 + y1) / 2))
    return rules


def group_runs(runs: list[Run], rules=None) -> list[Block]:
    usable = [r for r in runs if r.glyphs and r.tr != 3]
    by_orientation: dict = {}
    for r in usable:
        by_orientation.setdefault(_orientation_key(r), []).append(r)
    blocks = []
    for key, group in by_orientation.items():
        u = group[0].u
        frame = ((0.0, 0.0), u, (-u[1], u[0]))
        lines = _make_lines(group, frame)
        upright = abs(u[0] - 1.0) < 1e-6 and abs(u[1]) < 1e-6
        blocks.extend(_make_blocks(lines, frame, rules if upright else None))
    for block in blocks:
        block.lines.sort(key=lambda line: -line.baseline)
        first = min(r.index for r in block.runs)
        block.id = f'p{first}'
        locks = [r.locked for r in block.runs if r.locked]
        block.locked = locks[0] if locks else ''
    blocks.sort(key=lambda b: min(r.index for r in b.runs))
    return blocks


def _make_lines(runs, frame):
    items = []
    for r in runs:
        x, y = _local(frame, r.origin)
        y -= 0  # baseline including rise
        items.append((y, x, r))
    items.sort(key=lambda t: (-t[0], t[1]))
    clusters = []
    for y, x, r in items:
        placed = False
        for cluster in clusters[-6:]:
            cy, size = cluster['y'], cluster['size']
            tol = 0.32 * max(size, r.page_size)
            if r.page_size < size * 0.85:
                tol = 0.55 * size  # superscript / subscript
            if abs(y - cy) <= tol:
                cluster['runs'].append((x, r))
                if r.page_size > size:
                    cluster['size'] = r.page_size
                    cluster['y'] = y
                placed = True
                break
        if not placed:
            clusters.append({'y': y, 'size': r.page_size, 'runs': [(x, r)]})
    lines = []
    for cluster in clusters:
        entries = sorted(cluster['runs'], key=lambda t: t[0])
        current = []
        end = None
        for x, r in entries:
            size = max(r.page_size, cluster['size'] * 0.5)
            if current and (_clip_key(r) != _clip_key(current[-1][1]) or x - end > 0.95 * size or x < end - max(2.0, 0.6 * size) and x + r.length < end - 0.6 * size):
                lines.append(Line([q for _x, q in current], frame))
                current = []
                end = None
            current.append((x, r))
            end = x + r.length if end is None else max(end, x + r.length)
        if current:
            lines.append(Line([q for _x, q in current], frame))
    for line in lines:
        # Drop lines that are only spaces.
        line.blank = not ''.join(r.text for r in line.runs).strip()
    return [line for line in lines if not line.blank]


def _clip_key(run: Run):
    clip = run.state.clip if run.state is not None else None
    if clip is None:
        return None
    return tuple(round(v) for v in clip)


def _mark_tabular(lines):
    """Short lines that share their baseline with other separate lines are table cells."""
    ordered = sorted(lines, key=lambda line: line.baseline)
    for i, line in enumerate(ordered):
        line.tabular = False
        if line.x1 - line.x0 >= 12 * line.size:
            continue
        for j in range(max(0, i - 40), min(len(ordered), i + 40)):
            other = ordered[j]
            if other is line or abs(other.baseline - line.baseline) > 0.3 * line.size:
                continue
            if other.x1 < line.x0 - 0.3 * line.size or other.x0 > line.x1 + 0.3 * line.size:
                line.tabular = True
                break


def _rule_between(rules, x0, x1, y_low, y_high):
    for rx0, rx1, ry in rules:
        if y_low < ry < y_high and rx0 < x1 - 1 and rx1 > x0 + 1:
            return True
    return False


def _same_cell(rules, block, line):
    """In a table drawn with borders, wrapped lines of one cell have no border between
    them, while rows do. Only trusted where the table really has borders."""
    if not rules:
        return False
    last = block.lines[-1]
    x0 = max(block.left, line.x0)
    x1 = min(block.right, line.x1)
    if x1 <= x0:
        x0, x1 = min(block.left, line.x0), max(block.right, line.x1)
    top = block.lines[0]
    if _rule_between(rules, x0, x1, line.baseline + line.desc, last.baseline + last.asc * 0.2):
        return False
    # A border above the cell's first line proves this is a ruled table.
    return _rule_between(rules, x0, x1, top.baseline, top.baseline + 6 * top.size)


def _make_blocks(lines, frame, rules=None):
    _mark_tabular(lines)
    lines = sorted(lines, key=lambda line: (-line.baseline, line.x0))
    blocks: list[Block] = []
    for line in lines:
        best = None
        for block in blocks[-12:]:
            last = block.lines[-1]
            size = max(last.size, line.size)
            ratio = line.size / (last.size or 1)
            if not 0.8 <= ratio <= 1.25:
                continue
            d = last.baseline - line.baseline
            if not 0.75 * size <= d <= 1.95 * size:
                continue
            spacing = block.spacing
            if spacing is not None and abs(d - spacing) > 0.22 * size:
                continue
            if line.x1 < block.left - 0.5 * size or line.x0 > block.right + 0.5 * size:
                continue
            left_ok = abs(line.x0 - block.left) <= 0.6 * size
            indent_ok = len(block.lines) == 1 and line.x0 < block.left and block.left - line.x0 <= 5 * size and line.x1 > block.left
            centre_ok = abs((line.x0 + line.x1) / 2 - (block.left + block.right) / 2) <= 1.0 * size and abs(line.x0 - block.left) > 0.6 * size
            right_ok = abs(line.x1 - block.right) <= 0.6 * size and abs(line.x0 - block.left) <= 12 * size
            if not (left_ok or indent_ok or centre_ok or right_ok):
                continue
            if (last.tabular or line.tabular) and not (d <= 1.5 * size and _same_cell(rules, block, line)):
                continue
            # Separately clipped areas (spreadsheet or table cells) never join.
            if _clip_key(last.main) != _clip_key(line.main):
                continue
            # Different fonts on consecutive lines usually mean a heading.
            if last.main.font is not line.main.font and abs(ratio - 1) > 0.08:
                continue
            best = block
            break
        if best is None:
            best = Block(frame)
            blocks.append(best)
        best.lines.append(line)
    return blocks


# ------------------------------------------------------------------ text content of a block

def _run_style(run: Run):
    font = run.font
    color = rgb_hex(run.state.fill_rgb if run.tr in (0, 2, 4, 6) else run.state.stroke_rgb) or '#000000'
    return {
        'font': font_id(font),
        'size': round(run.page_size, 2),
        'color': color,
        'bold': bool(font and font.bold),
        'italic': bool(font and font.italic),
    }


def font_id(font) -> str:
    if font is None:
        return 'missing'
    key = font.key
    if isinstance(key, tuple) and key and key[0] == 'direct':
        return 'd%d' % (abs(hash(key)) % 100000)
    return 'f%d_%d' % key if isinstance(key, tuple) else str(key)


def block_spans(block: Block):
    """Spans [(text, style, run)] in reading order, with inferred spaces and line breaks."""
    spans = []
    widths = [line.x1 - line.x0 for line in block.lines]
    full = max(widths) if widths else 0
    rtl = block_direction(block) == 'rtl'
    for li, line in enumerate(block.lines):
        if li > 0:
            prev_line = block.lines[li - 1]
            prev_text = ''.join(r.text for r in prev_line.runs).rstrip()
            # A line that ends early is a real line break only if the next line's
            # first word would have fitted after it.
            room = block.right - prev_line.x1 if not rtl else prev_line.x0 - block.left
            short = room > _first_word_width(block, line, rtl) + 0.35 * line.size and room > 0.15 * full
            if short:
                spans.append(('\n', None, None))
            elif prev_text.endswith('-') and not prev_text.endswith(' -'):
                pass
            elif spans and spans[-1][0][-1:].isspace():
                pass   # the line already ends with its own space
            else:
                spans.append((' ', None, None))
        runs = sorted(line.runs, key=lambda r: _local(block.frame, r.origin)[0])
        has_arabic = any(shaping.has_rtl(r.text) for r in runs)
        line_spans = []
        prev_end = None
        for run in runs:
            x = _local(block.frame, run.origin)[0]
            text = run.text
            if prev_end is not None and x - prev_end > 0.18 * run.page_size:
                if line_spans and not line_spans[-1][0].endswith(' ') and not text.startswith(' '):
                    line_spans.append((' ', None, None))
            text = _gap_spaces(run, has_arabic)
            line_spans.append((text, _run_style(run), run))
            prev_end = x + run.length
        if has_arabic:
            visual = ''.join(t for t, _s, _r in line_spans)
            logical = shaping.logical_from_visual(visual, 'rtl' if rtl else 'ltr')
            style = next((s for _t, s, _r in line_spans if s), None)
            spans.append((logical, style, runs[0]))
        else:
            spans.extend(line_spans)
    # Strip the trailing space of each line end and merge neighbours with equal style.
    merged = []
    for text, style, run in spans:
        if style is None:
            if merged and merged[-1][1] is not None:
                merged[-1] = (merged[-1][0] + text, merged[-1][1], merged[-1][2])
            else:
                merged.append((text, style, run))
            continue
        if merged and merged[-1][1] == style:
            merged[-1] = (merged[-1][0] + text, style, merged[-1][2])
        elif merged and merged[-1][1] is None:
            if len(merged) >= 2 and merged[-2][1] == style:
                gap = merged.pop()
                merged[-1] = (merged[-1][0] + gap[0] + text, style, merged[-1][2])
            else:
                gap = merged.pop()
                merged.append((gap[0] + text, style, run))
        else:
            merged.append((text, style, run))
    out = []
    for text, style, run in merged:
        if style is None:
            style = _run_style(block.runs[0])
        text = text.replace(' ', ' ')
        out.append({'text': text, **style})
    # Clean doubled spaces at joins and trailing spaces.
    if out:
        out[-1]['text'] = out[-1]['text'].rstrip(' ')
        out[0]['text'] = out[0]['text'].lstrip(' ') if not rtl else out[0]['text']
    return [s for s in out if s['text']]


def _first_word_width(block: Block, line: Line, rtl: bool) -> float:
    """Width of the first word on a line (the last one on screen for right-to-left)."""
    points = []
    for run in line.runs:
        x = _local(block.frame, run.origin)[0]
        for g, x0, x1 in run.glyphs:
            points.append((x + x0 * run.x_scale, x + x1 * run.x_scale, g.text))
    points.sort(key=lambda p: p[0], reverse=rtl)
    start = None
    end = None
    for a, b, text in points:
        if text.isspace() or not text:
            if start is not None:
                break
            continue
        if start is None:
            start = a if not rtl else b
        end = b if not rtl else a
    if start is None:
        return 0.0
    return abs(end - start)


def unknown_glyph_char(code: int) -> str:
    return chr(UNKNOWN_BASE + code) if 0 <= code < 0xFFFE else '\ufffd'


def _gap_spaces(run: Run, visual_rtl=False) -> str:
    """Run text with spaces added where kerning gaps stand in for spaces."""
    out = []
    prev_end = None
    fs = run.page_size or 1
    scale = run.x_scale
    for g, x0, x1 in run.glyphs:
        if prev_end is not None and (x0 - prev_end) * scale > 0.2 * fs and out and out[-1] != ' ' and g.text != ' ':
            out.append(' ')
        # A letter the PDF never says the meaning of keeps its exact glyph through a
        # private-use character, so retyping the paragraph does not lose it.
        text = g.text or unknown_glyph_char(g.code)
        if visual_rtl and len(text) > 1 and shaping.has_rtl(text):
            text = text[::-1]  # a ligature glyph (lam-alef): keep its letters in order after reversal
        out.append(text)
        prev_end = x1
    return ''.join(out)


def script_rtl(block: Block) -> bool:
    text = ''.join(r.text for r in block.runs)
    rtl = sum(1 for ch in text if shaping.is_rtl_char(ch))
    ltr = sum(1 for ch in text if unicodedata.bidirectional(ch) == 'L')
    return rtl > ltr


def _hint_directions(blocks):
    """A one-line Arabic block that starts at the same left edge as left-to-right
    laid out paragraphs (and ends elsewhere) was laid out from the left too."""
    lefts = []
    rights = []
    for block in blocks:
        u = block.frame[1]
        if len(block.lines) >= 2 and abs(u[0] - 1.0) < 1e-6 and abs(u[1]) < 1e-6:
            lefts.append(block.left)
            rights.append(block.right)
    for block in blocks:
        block.direction_hint = None
        if len(block.lines) != 1 or not script_rtl(block):
            continue
        tol = max(1.0, 0.08 * block.lines[0].size)
        if any(abs(block.left - x) <= tol for x in lefts) and not any(abs(block.right - x) <= tol for x in rights):
            block.direction_hint = 'ltr'


def block_direction(block: Block) -> str:
    """Paragraph direction. Arabic text laid out from the left (lines start at the
    same left edge but end raggedly) was written as a left-to-right paragraph."""
    if not script_rtl(block):
        return 'ltr'
    if getattr(block, 'direction_hint', None):
        return block.direction_hint
    lines = block.lines
    # Arabic sentences whose full stop sits at the right end were laid out left to right
    # (a right-to-left paragraph puts it on the left).
    left_ch, right_ch = _edge_chars(block.frame, lines[-1])
    if right_ch in '.!?:;' and right_ch and left_ch and shaping.is_rtl_char(left_ch):
        return 'ltr'
    if len(lines) >= 2:
        tol = max(1.0, 0.08 * lines[0].size)
        lefts = [line.x0 for line in lines]
        rights = [line.x1 for line in lines]
        if max(lefts) - min(lefts) <= tol and max(rights) - min(rights) > 4 * tol:
            return 'ltr'
    return 'rtl'


def _edge_chars(frame, line):
    """The leftmost and rightmost visible characters of a line."""
    points = []
    for run in line.runs:
        x = _local(frame, run.origin)[0]
        for g, x0, _x1 in run.glyphs:
            if g.text and not g.text.isspace():
                points.append((x + x0 * run.x_scale, g.text))
    if not points:
        return '', ''
    points.sort(key=lambda p: p[0])
    return points[0][1][:1], points[-1][1][-1:]


def block_align(block: Block, page_box=None) -> str:
    lines = block.lines
    rtl = block_direction(block) == 'rtl'
    if rtl and len(lines) == 1:
        return 'right'
    if len(lines) == 1:
        line = lines[0]
        if page_box is not None and block.frame[1] == (1.0, 0.0):
            centre = (page_box[0] + page_box[2]) / 2
            mid = (line.x0 + line.x1) / 2
            if abs(mid - centre) < 2.0 and (line.x1 - line.x0) < 0.8 * (page_box[2] - page_box[0]):
                return 'center'
        return 'left'
    tol = max(1.0, 0.08 * lines[0].size)
    lefts = [line.x0 for line in lines]
    rights = [line.x1 for line in lines]
    left_eq = max(lefts[1:]) - min(lefts[1:]) <= tol if len(lefts) > 1 else True
    right_eq = max(rights[:-1]) - min(rights[:-1]) <= tol * 2 if len(rights) > 2 else abs(rights[0] - rights[-1]) <= tol
    centres = [(a + b) / 2 for a, b in zip(lefts, rights)]
    centre_eq = max(centres) - min(centres) <= tol * 2
    if rtl:
        all_right = max(rights) - min(rights) <= tol * 2
        all_left = max(lefts) - min(lefts) <= tol * 2
        if all_right and all_left:
            return 'justify'
        if all_left and not all_right:
            return 'left'
        if all_right:
            return 'right'
        return 'center' if centre_eq else 'right'
    if left_eq and len(lines) >= 3 and right_eq:
        return 'justify'
    if left_eq and len(lines) == 2 and abs(rights[0] - block.right) <= tol and abs(lefts[0] - lefts[1]) <= tol and rights[1] < rights[0] - tol:
        return 'left'
    if not left_eq and right_eq and abs(rights[-1] - rights[0]) <= tol * 2:
        return 'right'
    if not left_eq and centre_eq:
        return 'center'
    return 'left'


# ------------------------------------------------------------------ layout of new paragraph text

class Piece:
    """Glyphs in one style, ready to place."""

    __slots__ = ('glyphs', 'font', 'style', 'width')

    def __init__(self, glyphs, font, style, width):
        self.glyphs = glyphs
        self.font = font
        self.style = style
        self.width = width


class Style:
    def __init__(self, size, color, font, bold, italic, fake_bold=False, fake_italic=False, hscale=1.0, tc=0.0):
        self.size = size
        self.color = color
        self.font = font  # FontInfo or NewFont
        self.bold = bold
        self.italic = italic
        self.fake_bold = fake_bold
        self.fake_italic = fake_italic
        self.hscale = hscale
        self.tc = tc

    def key(self):
        return (id(self.font), self.size, self.color, self.fake_bold, self.fake_italic, self.hscale, self.tc)


def glyph_width(g: Glyph, style: Style) -> float:
    return (g.width / 1000.0 * style.size + style.tc) * style.hscale


def layout(paragraphs_tokens, width, align, indent=0.0, rtl=False):
    """Breaks styled words into lines. Returns [(items, line_width, is_last)].

    paragraphs_tokens: list (one per hard paragraph) of tokens; a token is
    ('word', [Piece...]) or ('space', Piece).
    """
    lines = []
    for tokens in paragraphs_tokens:
        current = []
        cur_w = 0.0
        first = True
        limit = width - (indent if first else 0)
        pending_space = None
        for kind, value in tokens:
            if kind == 'space':
                pending_space = value
                continue
            word_w = sum(p.width for p in value)
            space_w = pending_space.width if (pending_space is not None and current) else 0.0
            if current and cur_w + space_w + word_w > limit + 0.01:
                lines.append((current, cur_w, False))
                current = []
                cur_w = 0.0
                first = False
                limit = width
                space_w = 0.0
            if pending_space is not None and current:
                current.append(('space', pending_space))
                cur_w += space_w
            pending_space = None
            if not current and word_w > limit:
                # A word wider than the box: split it by letters.
                for piece in value:
                    for g in piece.glyphs:
                        gw = glyph_width(g, piece.style)
                        if current and cur_w + gw > limit:
                            lines.append((current, cur_w, False))
                            current = []
                            cur_w = 0.0
                            limit = width
                        current.append(('word', [Piece([g], piece.font, piece.style, gw)]))
                        cur_w += gw
                continue
            current.append(('word', value))
            cur_w += word_w
        lines.append((current, cur_w, True))
    return lines


# ------------------------------------------------------------------ editing

class PageEditor:
    def __init__(self, scan, page_box=None, fonts_pool=None):
        self.scan = scan
        self.page_box = page_box
        self.blocks = group_runs(scan.runs, table_rules(scan.items)) if not scan.problem else []
        self.block_by_id = {b.id: b for b in self.blocks}
        _hint_directions(self.blocks)
        self.item_by_id = {f'o{item.index}': item for item in scan.items}
        self.pool = fonts_pool if fonts_pool is not None else FontPool()
        self.new_resources = {}  # resource name -> ('font', NewFont) | ('image', data)
        self.result_boxes = {}  # element id -> page box after the edit (for the screen)

    # -- listing
    def elements(self, to_display):
        out = []
        fonts = {}
        for block in self.blocks:
            corners = []
            for line in block.lines:
                for x in (line.x0, line.x1):
                    for y in (line.baseline + line.asc, line.baseline + line.desc):
                        corners.append(to_display(*_page(block.frame, x, y)))
            box = bbox_of(corners)
            spans = block_spans(block)
            for run in block.runs:
                if run.font is not None:
                    fonts[font_id(run.font)] = describe_font(run.font)
            first = block.lines[0]
            spacing = block.spacing
            out.append({
                'id': block.id,
                'type': 'text',
                'box': [round(box[0], 2), round(box[1], 2), round(box[2] - box[0], 2), round(box[3] - box[1], 2)],
                'angle': round(first.main.angle, 2),
                'spans': spans,
                'text': ''.join(s['text'] for s in spans),
                'align': block_align(block, self.page_box),
                'direction': block_direction(block),
                'lineHeight': round(spacing / first.size, 3) if spacing and first.size else None,
                'lines': len(block.lines),
                'locked': block.locked,
            })
        for item in self.scan.items:
            if item.bbox is None:
                continue
            x0, y0, x1, y1 = item.bbox
            corners = [to_display(x, y) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
            box = bbox_of(corners)
            entry = {
                'id': f'o{item.index}',
                'type': {'path': 'shape'}.get(item.kind, item.kind),
                'box': [round(box[0], 2), round(box[1], 2), round(box[2] - box[0], 2), round(box[3] - box[1], 2)],
                'locked': item.locked,
            }
            if item.kind == 'path':
                fills = item.paint_op in ('f', 'F', 'f*', 'B', 'B*', 'b', 'b*')
                strokes = item.paint_op in ('S', 's', 'B', 'B*', 'b', 'b*')
                entry['fill'] = rgb_hex(item.state.fill_rgb) if fills else None
                entry['stroke'] = rgb_hex(item.state.stroke_rgb) if strokes else None
                entry['strokeWidth'] = round(item.state.lw * (matrix_scale(item.ctm) or 1), 2) if strokes else 0
                if fills and item.state.fill_rgb is None:
                    entry['fillPattern'] = True
                w, h = x1 - x0, y1 - y0
                entry['thin'] = min(w, h) < 2.5
            elif item.kind == 'image':
                entry['pixels'] = list(item.extra.get('pixels', (0, 0)))
            out.append(entry)
        return {'elements': out, 'fonts': fonts}

    # -- applying
    def apply(self, edits: list[dict], to_page_vec, to_page_box) -> bytes:
        """Returns the page's new drawing instructions.

        to_page_vec(dx, dy) converts a display move to a page vector;
        to_page_box([x,y,w,h]) converts a display box to a page box.
        """
        data = self.scan.data
        ops = self.scan.ops
        replacements = []
        appendix = []
        self.result_boxes = {}
        used = set()
        for edit in edits:
            eid = edit.get('id')
            if not eid or eid in used:
                continue
            used.add(eid)
            if eid in self.block_by_id:
                block = self.block_by_id[eid]
                if block.locked and not edit.get('delete'):
                    raise EditError(f'This text cannot be edited ({block.locked}).')
                self._edit_block(block, edit, replacements, appendix, to_page_vec, to_page_box)
            elif eid in self.item_by_id:
                item = self.item_by_id[eid]
                if item.locked and not edit.get('delete'):
                    raise EditError(f'This item cannot be edited ({item.locked}).')
                self._edit_item(item, edit, replacements, appendix, to_page_vec, to_page_box)
        if not replacements and not appendix:
            return data
        body = C.splice(data, replacements)
        if appendix:
            body = b'q\n' + body + b'\nQ\n' + b'\n'.join(appendix) + b'\n'
        return body

    # ---- items
    def _edit_item(self, item: Item, edit, replacements, appendix, to_page_vec, to_page_box):
        ops = self.scan.ops
        data = self.scan.data
        start = ops[item.first_op].start
        end = ops[item.last_op].end
        if edit.get('delete'):
            if item.kind == 'path':
                construction = self._path_construction(item)
                if item.clip_op is not None:
                    clip = ops[item.clip_op].op
                    replacements.append((start, end, construction + b' ' + clip.encode() + b' n'))
                else:
                    replacements.append((start, end, b''))
            else:
                replacements.append((start, end, b''))
            return
        transform = IDENTITY
        new_box = item.bbox
        if edit.get('box') is not None and item.bbox is not None:
            target = to_page_box(edit['box'])
            transform = rect_from_boxes(item.bbox, target, keep_frame=self._display_axes(to_page_box))
            new_box = target
        elif edit.get('dx') or edit.get('dy'):
            dx, dy = to_page_vec(edit.get('dx', 0.0), edit.get('dy', 0.0))
            transform = translate(dx, dy)
            new_box = (item.bbox[0] + dx, item.bbox[1] + dy, item.bbox[2] + dx, item.bbox[3] + dy)
        moved = transform != IDENTITY
        prefix = []
        paint = None
        if item.kind == 'path':
            fill = edit.get('fill', 'keep')
            stroke = edit.get('stroke', 'keep')
            width = edit.get('strokeWidth')
            fills = item.paint_op in ('f', 'F', 'f*', 'B', 'B*', 'b', 'b*')
            strokes = item.paint_op in ('S', 's', 'B', 'B*', 'b', 'b*')
            even_odd = item.paint_op.endswith('*')
            closes = item.paint_op in ('s', 'b', 'b*')
            if fill != 'keep':
                fills = fill is not None
                if fill is not None:
                    prefix.append(color_ops(hex_rgb(fill)))
            if stroke != 'keep':
                strokes = stroke is not None
                if stroke is not None:
                    prefix.append(color_ops(hex_rgb(stroke), stroke=True))
            if width is not None and strokes:
                scale = matrix_scale(mul(self._user_transform(item.ctm, transform), item.ctm)) or 1.0
                prefix.append(make_op('w', max(0.0, float(width)) / scale))
            if not fills and not strokes:
                self._edit_item(item, {'delete': True}, replacements, appendix, to_page_vec, to_page_box)
                return
            paint = _paint_op(fills, strokes, even_odd, closes)
        if not moved and not prefix and paint in (None, item.paint_op):
            return
        if new_box is not None:
            self.result_boxes[f'o{item.index}'] = new_box
        clip_ok = bbox_inside(new_box, item.state.clip, tol=1.5) if new_box else True
        if clip_ok:
            body = []
            body.append(b'q')
            if moved:
                m = self._user_transform(item.ctm, transform)
                if m is None:
                    raise EditError('This item cannot be moved.')
                body.append(make_op('cm', *m))
            body.extend(prefix)
            if item.kind == 'path':
                body.append(self._path_construction(item))
                body.append(paint.encode())
                body.append(b'Q')
                if item.clip_op is not None:
                    body.append(self._path_construction(item))
                    body.append(ops[item.clip_op].op.encode() + b' n')
            else:
                body.append(data[start:end])
                body.append(b'Q')
            replacements.append((start, end, b' '.join(body)))
            return
        # Moved outside the area it was clipped to: draw it on top, outside the clip.
        self._edit_item(item, {'delete': True}, replacements, appendix, to_page_vec, to_page_box)
        body = [b'q']
        body.extend(item.state.style_raw)
        body.extend(item.state.fill_raw)
        body.extend(item.state.stroke_raw)
        body.append(make_op('cm', *mul(item.ctm, transform)))
        body.extend(prefix)
        if item.kind == 'path':
            body.append(self._path_construction(item))
            body.append(paint.encode())
        else:
            body.append(data[start:end])
        body.append(b'Q')
        appendix.append(b' '.join(body))

    def _display_axes(self, to_page_box):
        return None

    def _path_construction(self, item: Item) -> bytes:
        ops = self.scan.ops
        data = self.scan.data
        parts = []
        for k in range(item.first_op, item.last_op):
            if ops[k].op in ('W', 'W*'):
                continue
            parts.append(data[ops[k].start:ops[k].end])
        return b' '.join(parts)

    @staticmethod
    def _user_transform(ctm, page_transform):
        """Matrix M so that `M cm` applies page_transform to what is drawn next."""
        inv = inverse(ctm)
        if inv is None:
            return None
        return mul(mul(ctm, page_transform), inv)

    # ---- text blocks
    def _edit_block(self, block: Block, edit, replacements, appendix, to_page_vec, to_page_box):
        runs = block.runs
        if edit.get('delete'):
            for run in runs:
                replacements.append(self._replace_run(run, b''))
            return
        dx = dy = 0.0
        if edit.get('dx') or edit.get('dy'):
            dx, dy = to_page_vec(edit.get('dx', 0.0), edit.get('dy', 0.0))
        original = block_spans(block)
        spans = edit.get('spans')
        width_change = edit.get('width') is not None
        align_change = edit.get('align') is not None and edit.get('align') != block_align(block, self.page_box)
        spacing_change = edit.get('lineHeight') is not None
        same_layout = (spans is None or _same_except_colour(original, spans)) and not width_change and not align_change and not spacing_change
        if same_layout:
            if dx or dy:
                self.result_boxes[block.id] = _block_box(block, dx, dy)
            recolour = None
            if spans is not None:
                recolour = _colour_per_run(block, original, spans)
            for run in runs:
                colour = recolour.get(id(run)) if recolour else None
                self._edit_run_in_place(run, dx, dy, colour, replacements, appendix)
            return
        self._relayout(block, edit, original, spans or original, dx, dy, replacements, appendix)

    def _edit_run_in_place(self, run: Run, dx, dy, colour, replacements, appendix):
        if not dx and not dy and colour is None:
            return
        data = self.scan.data
        show = self._show_bytes(run)
        draw = []
        if colour is not None:
            rgb = hex_rgb(colour)
            if run.tr in (0, 2, 4, 6):
                draw.append(color_ops(rgb))
            if run.tr in (1, 2, 5, 6):
                draw.append(color_ops(rgb, stroke=True))
        new_tm = run.tm
        if dx or dy:
            # Move in page space: Tm' = Tm * CTM * T * CTM^-1
            inv = inverse(run.ctm)
            if inv is None:
                raise EditError('This text cannot be moved.')
            new_tm = mul(mul(mul(run.tm, run.ctm), translate(dx, dy)), inv)
        page_box = run.bbox
        if dx or dy:
            page_box = (page_box[0] + dx, page_box[1] + dy, page_box[2] + dx, page_box[3] + dy)
        # Moved text goes on top of everything (like dragging in Word); text that stays put
        # keeps its place in the drawing order unless its clip would cut it.
        if dx or dy or not bbox_inside(page_box, run.state.clip, tol=1.5):
            replacements.append(self._replace_run(run, b''))
            body = [b'q']
            body.extend(run.state.style_raw)
            body.extend(run.state.fill_raw)
            body.extend(run.state.stroke_raw)
            body.append(make_op('cm', *run.ctm))
            body.append(b'BT')
            body.append(make_op('Tf', Name(run.font_name), run.size))
            body.append(_text_state_ops(run))
            body.extend(draw)
            body.append(make_op('Tm', *new_tm))
            body.append(show)
            body.append(b'ET Q')
            appendix.append(b' '.join(body))
            return
        draw.append(make_op('Tm', *new_tm))
        draw.append(show)
        replacements.append(self._replace_run(run, b' '.join(draw), changed_colour=colour is not None))

    def _show_bytes(self, run: Run) -> bytes:
        """The run's own text, as a Tj/TJ that does not move to a new line."""
        o = self.scan.ops[run.op_index]
        if run.op == 'TJ':
            return C.op('TJ', o.operands[0])
        if run.op == 'Tj':
            return C.op('Tj', o.operands[0])
        if run.op == "'":
            return C.op('Tj', o.operands[0])
        return C.op('Tj', o.operands[2])

    def _replace_run(self, run: Run, draw: bytes, changed_colour=True, changed_text_state=False):
        """Replacement for one show operation: optional new drawing, then restore state."""
        o = self.scan.ops[run.op_index]
        parts = []
        if run.op == "'":
            parts.append(b'T*')
        elif run.op == '"':
            parts.append(make_op('Tw', run.tw))
            parts.append(make_op('Tc', run.tc))
            parts.append(b'T*')
        fs = run.size
        th = run.tz / 100.0
        if not draw:
            if abs(run.advance) > 1e-9:
                if abs(fs * th) < 1e-9:
                    raise EditError('This text cannot be changed (zero size).')
                parts.append(C.op('TJ', [-run.advance * 1000.0 / (fs * th)]))
            return (o.start, o.end, b' '.join(parts))
        parts.append(draw)
        # Put back everything the drawing may have changed.
        parts.append(make_op('Tf', Name(run.font_name), fs) if run.font_name else b'')
        parts.append(_text_state_ops(run))
        state = run.state
        if changed_colour:
            parts.append(b' '.join(state.fill_raw) if state.fill_raw else b'0 g')
            parts.append(b' '.join(state.stroke_raw) if state.stroke_raw else b'0 G')
        if changed_text_state:
            parts.append(state.lw_raw or b'1 w')
        parts.append(make_op('Tm', *run.tlm_after))
        d = _offset_along(run.tm_after, run.tlm_after)
        if abs(d) > 1e-9:
            if abs(fs * th) < 1e-9:
                raise EditError('This text cannot be changed (zero size).')
            parts.append(C.op('TJ', [-d * 1000.0 / (fs * th)]))
        return (o.start, o.end, b' '.join(p for p in parts if p))

    def _room(self, block: Block, lo: float, hi: float):
        """How far a one-line block may grow sideways before it meets the text next to it
        on the same line or a table border (upright text only)."""
        line = block.lines[0]
        size = line.size or 12.0
        top = line.baseline + max(line.asc, 0.7 * size)
        bottom = line.baseline + min(line.desc, -0.2 * size)
        for other in self.blocks:
            if other is block or other.frame[1] != block.frame[1]:
                continue
            for o in other.lines:
                if o.baseline + o.asc < bottom or o.baseline + o.desc > top:
                    continue
                if o.x1 <= block.left + 0.5:
                    lo = max(lo, o.x1 + 0.4 * size)
                elif o.x0 >= block.right - 0.5:
                    hi = min(hi, o.x0 - 0.4 * size)
        for item in self.scan.items:
            if item.kind != 'path' or item.bbox is None:
                continue
            x0, y0, x1, y1 = item.bbox
            if x1 - x0 > 2.0 or y1 < line.baseline or y0 > line.baseline:
                continue
            middle = (x0 + x1) / 2
            if middle <= block.left:
                lo = max(lo, x1 + 0.25 * size)
            elif middle >= block.right:
                hi = min(hi, x0 - 0.25 * size)
        return lo, hi

    def _relayout(self, block: Block, edit, original, spans, dx, dy, replacements, appendix):
        first_line = block.lines[0]
        main = first_line.main
        frame = block.frame
        u = frame[1]
        direction = edit.get('direction') or block_direction(block)
        rtl = direction == 'rtl'
        align = edit.get('align') or block_align(block, self.page_box)
        size0 = first_line.size or 12.0
        width = block.right - block.left
        if edit.get('width') is not None:
            width = max(4.0, float(edit['width']))
        else:
            width = width + 0.6  # same text keeps the same line breaks
            if len(block.lines) == 1 and self.page_box is not None and abs(u[0] - 1) < 1e-3:
                # A one-line block (heading, label) grows along its line like a text box would.
                p0, p1 = self.page_box[0], self.page_box[2]
                margin = max(18.0, min(block.left - p0, p1 - block.right, 72.0))
                lo, hi = self._room(block, p0 + margin, p1 - margin)
                if align == 'center':
                    centre = (block.left + block.right) / 2
                    half = min(centre - lo, hi - centre)
                    width = max(width, 2 * half)
                elif align == 'right':
                    width = max(width, block.right - lo)
                else:
                    width = max(width, hi - block.left)
        spacing = block.spacing
        new_first_size = max((float(s.get('size') or size0) for s in spans), default=size0)
        if edit.get('lineHeight') is not None:
            spacing = float(edit['lineHeight']) * new_first_size
        elif spacing is None:
            spacing = 1.2 * new_first_size
        elif abs(new_first_size - size0) > 0.01:
            spacing = spacing * new_first_size / size0
        left = block.left
        orig_width = block.right - block.left
        if align == 'center':
            left = block.left + orig_width / 2 - width / 2
        elif align == 'right':
            left = block.right - width
        indent = 0.0
        if len(block.lines) > 1 and first_line.x0 - block.left > 0.5:
            indent = first_line.x0 - block.left
        top_baseline = first_line.baseline
        if abs(new_first_size - size0) > 0.01:
            anchor = edit.get('anchor')
            grown = first_line.asc * new_first_size / size0 - first_line.asc
            if anchor == 'baseline':
                pass   # Bulk edits: keep the first line on its baseline (grows upward).
            elif anchor == 'middle':
                top_baseline = first_line.baseline - grown / 2
            else:
                # Keep the top of the text where it was.
                top_baseline = first_line.baseline - grown
        runs_by_font = {font_id(r.font): r for r in block.runs if r.font is not None}
        styled = self._resolve_spans(spans, runs_by_font, main, rtl)
        paragraphs = _tokenise(styled, rtl)
        lines = layout(paragraphs, width, align, indent, rtl)
        # Place glyphs.
        segments = []  # (x, y, style, glyphs, extra_after_spaces)
        y = top_baseline
        for li, (items, line_w, is_last) in enumerate(lines):
            line_indent = indent if li == 0 else 0.0
            avail = width - line_indent
            spaces = sum(1 for kind, _v in items if kind == 'space')
            extra = 0.0
            if align == 'justify' and not is_last and spaces:
                extra = max(0.0, (avail - line_w) / spaces)
            if align == 'center':
                x = left + line_indent + (avail - line_w) / 2
            elif align == 'right':
                x = left + line_indent + avail - line_w
            else:
                x = left + line_indent
            if rtl or _line_has_rtl(items):
                for piece, is_space in _visual_line(items, rtl):
                    segments.append((x, y, piece.style, piece.font, piece.glyphs))
                    x += piece.width + (extra * len(piece.glyphs) if is_space else 0.0)
                y -= spacing
                continue
            for kind, value in items:
                if kind == 'space':
                    segments.append((x, y, value.style, value.font, value.glyphs))
                    x += value.width + extra
                else:
                    for piece in value:
                        segments.append((x, y, piece.style, piece.font, piece.glyphs))
                        x += piece.width
            y -= spacing
        # Page-space bounding box of the result (clip check, and the outline on screen).
        xs = [seg[0] for seg in segments if seg[4]] or [left]
        xe = [seg[0] + sum(glyph_width(g, seg[2]) for g in seg[4]) for seg in segments if seg[4]] or [left + width]
        last_baseline = y + spacing
        top = top_baseline + max((seg[2].size * _ascent(seg[3]) for seg in segments), default=new_first_size * 0.9)
        bottom = last_baseline + min((seg[2].size * _descent(seg[3]) for seg in segments), default=-new_first_size * 0.25)
        corners = []
        for cx in (min(xs), max(xe)):
            for cy in (top, bottom):
                px, py = _page(frame, cx, cy)
                corners.append((px + dx, py + dy))
        new_box = bbox_of(corners)
        self.result_boxes[block.id] = new_box
        ops_text = self._segment_ops(segments, frame, dx, dy, main, block)
        # Draw the new text where the block's last piece was drawn, so backgrounds
        # painted between its lines (table cells, highlights) stay underneath it.
        first_run = max(block.runs, key=lambda r: r.index)
        in_place = (not dx and not dy and bbox_inside(new_box, first_run.state.clip, tol=2.0)
                    and inverse(first_run.ctm) is not None)
        for run in block.runs:
            if run is first_run and in_place:
                continue
            replacements.append(self._replace_run(run, b''))
        if in_place:
            draw = b' '.join(self._emit_segments(ops_text, first_run.ctm))
            replacements.append(self._replace_run(first_run, draw, changed_colour=True, changed_text_state=True))
        else:
            body = [b'q']
            body.extend(first_run.state.style_raw)
            body.append(b'BT')
            body.extend(self._emit_segments(ops_text, IDENTITY))
            body.append(b'ET Q')
            appendix.append(b' '.join(body))

    def _resolve_spans(self, spans, runs_by_font, main: Run, rtl: bool):
        """Picks a font for every span. Returns [(text, Style)]."""
        from .pdf_fonts import family_key
        page_fonts = {}
        for name, info in self.scan.fonts.items():
            if info is not None:
                page_fonts.setdefault(font_id(info), (name, info))
        out = []
        for span in spans:
            text = span.get('text', '')
            if not text:
                continue
            size = float(span.get('size') or main.page_size or 12.0)
            colour = span.get('color') or '#000000'
            bold = bool(span.get('bold'))
            italic = bool(span.get('italic'))
            choice = span.get('font')
            plain = text.replace('\n', '')
            style = None
            original = None
            unknown = [ch for ch in plain if UNKNOWN_BASE <= ord(ch) < UNKNOWN_BASE + 0xFFFE]
            if unknown and len(unknown) < len(plain):
                # Letters the PDF gave no meaning for are drawn with their own font and
                # glyph; the rest of the text is handled as usual.
                parts = []
                for ch in text:
                    flag = UNKNOWN_BASE <= ord(ch) < UNKNOWN_BASE + 0xFFFE
                    if parts and parts[-1][1] == flag:
                        parts[-1][0] += ch
                    else:
                        parts.append([ch, flag])
                for part, _flag in parts:
                    out.extend(self._resolve_spans([dict(span, text=part)], runs_by_font, main, rtl))
                continue
            if unknown:
                pairs = ([page_fonts[choice]] if choice in page_fonts else []) + list(page_fonts.values())
                for resname, info in pairs:
                    if info.encode(plain) is not None:
                        style = Style(size, colour, info, bold, italic, False, False, 1.0, 0.0)
                        style.resource = resname
                        break
                if style is None:
                    continue   # cannot be drawn in any font here: dropped
                out.append((text, style))
                continue
            if choice in page_fonts:
                _name, original = page_fonts[choice]
                candidates = [page_fonts[choice]]
                key = family_key(original.base)
                candidates += [pair for pair in page_fonts.values()
                               if pair[1] is not original and family_key(pair[1].base) == key]
                if not (rtl or shaping.has_rtl(plain)):
                    for resname, info in candidates:
                        if info.bold != bold or info.italic != italic:
                            continue
                        if info.encode(plain) is None:
                            parts = _split_by_font(text, info)
                            if parts is not None:
                                # Keep the original font for every letter it has; only
                                # the missing letters use a look-alike font.
                                if len(parts) == 1 and parts[0][1]:
                                    raise EditError('This font cannot show some of these letters.')
                                for part, ok in parts:
                                    out.extend(self._resolve_spans([dict(span, text=part, font=choice if ok else '__lookalike__:' + choice)], runs_by_font, main, rtl))
                                style = 'done'
                                break
                            continue
                        ref = runs_by_font.get(font_id(info))
                        hscale = 1.0
                        tc = 0.0
                        if ref is not None and ref.y_scale:
                            hscale = (ref.x_scale / ref.y_scale) * (ref.tz / 100.0)
                            tc = ref.tc * ref.y_scale if ref.tc else 0.0
                        style = Style(size, colour, info, bold, italic, False, False, hscale, tc)
                        style.resource = resname
                        break
            if style == 'done':
                continue
            if style is None and choice and choice.startswith('__lookalike__:'):
                choice = choice.split(':', 1)[1]
                original = page_fonts[choice][1] if choice in page_fonts else None
            if style is None:
                family = None if (choice in page_fonts or not choice) else choice
                base_font = original if original is not None else main.font
                new_font = self.pool.pick(plain, family, bold, italic, base_font)
                if new_font is None:
                    raise EditError('No installed font can show some of these letters.')
                style = Style(size, colour, new_font, bold, italic, new_font.fake_bold, new_font.fake_italic, 1.0, 0.0)
                style.resource = self.pool.resource_name(new_font)
                self.new_resources[style.resource] = ('font', new_font)
            out.append((text, style))
        return out

    def _segment_ops(self, segments, frame, dx, dy, main: Run, block: Block):
        out = []
        u = frame[1]
        v = (-u[1], u[0])
        for x, y, style, font, glyphs in segments:
            if not glyphs:
                continue
            px, py = _page(frame, x, y)
            px += dx
            py += dy
            ux, uy = u
            vx, vy = v
            if style.fake_italic:
                vx, vy = vx + ITALIC_SHEAR * ux, vy + ITALIC_SHEAR * uy
            tm = (ux * style.hscale, uy * style.hscale, vx, vy, px, py)
            out.append((tm, style, glyphs))
        return out

    def _emit_segments(self, segments, ctm):
        inv = inverse(ctm) or IDENTITY
        out = []
        last_font = None
        last_colour = None
        last_tr = None
        out.append(b'0 Tc 0 Tw 100 Tz 0 Ts')
        for tm, style, glyphs in segments:
            font_key = (style.resource, style.size)
            if font_key != last_font:
                out.append(make_op('Tf', Name(style.resource), style.size))
                last_font = font_key
            tr = 2 if style.fake_bold else 0
            if tr != last_tr:
                out.append(make_op('Tr', tr))
                if tr == 2:
                    out.append(make_op('w', style.size * 0.03 / (matrix_scale(ctm) or 1.0)))
                last_tr = tr
            if style.color != last_colour or tr == 2:
                rgb = hex_rgb(style.color)
                out.append(color_ops(rgb))
                if tr == 2:
                    out.append(color_ops(rgb, stroke=True))
                last_colour = style.color
            if style.tc:
                out.append(make_op('Tc', style.tc / (style.hscale or 1.0)))
            out.append(make_op('Tm', *mul(tm, inv)))
            raw = b''.join(g.raw for g in glyphs)
            out.append(C.op('Tj', C.hex_string(raw) if (isinstance(style.font, NewFont) and not style.font.std) else C.PdfStr(raw)))
            if style.tc:
                out.append(b'0 Tc')
        return out


def _block_box(block, dx, dy):
    corners = []
    for line in block.lines:
        for x in (line.x0, line.x1):
            for y in (line.baseline + line.asc, line.baseline + line.desc):
                px, py = _page(block.frame, x, y)
                corners.append((px + dx, py + dy))
    return bbox_of(corners)


def _ascent(font) -> float:
    return max(0.5, min(1.2, (getattr(font, 'ascent', 800) or 800) / 1000.0))


def _descent(font) -> float:
    return min(-0.05, max(-0.6, (getattr(font, 'descent', -200) or -200) / 1000.0))


def _split_by_font(text, font):
    """[(part, font_has_it)] or None when the font has none of the letters."""
    parts = []
    any_ok = False
    space_ok = font.encode(' ') is not None
    for ch in text:
        ok = ch == '\n' or (space_ok if ch == ' ' else font.encode(ch) is not None)
        any_ok = any_ok or (ok and ch not in ' \n')
        # Line breaks (and spaces, when the font has one) join whatever is next to them.
        if parts and (parts[-1][1] == ok or ch == '\n' or (ch == ' ' and space_ok)):
            parts[-1] = (parts[-1][0] + ch, parts[-1][1])
        else:
            parts.append((ch, ok))
    if not any_ok:
        return None
    return parts


def _vlen(u, dx, dy):
    """Converts a page move (dx, dy) into block coordinates."""
    return (dx * u[0] + dy * u[1], -dx * u[1] + dy * u[0])


def _offset_along(tm_after, tlm_after) -> float:
    a, b = tlm_after[0], tlm_after[1]
    ex = tm_after[4] - tlm_after[4]
    ey = tm_after[5] - tlm_after[5]
    if abs(a) >= abs(b) and abs(a) > 1e-12:
        return ex / a
    if abs(b) > 1e-12:
        return ey / b
    return 0.0


def _text_state_ops(run: Run) -> bytes:
    return b' '.join([
        make_op('Tc', run.tc), make_op('Tw', run.tw), make_op('Tz', run.tz),
        make_op('Ts', run.ts), make_op('Tr', run.tr), make_op('TL', run.state.tl),
    ])


def _paint_op(fills, strokes, even_odd, closes):
    if fills and strokes:
        op = 'b' if closes else 'B'
    elif fills:
        op = 'f'
    else:
        op = 's' if closes else 'S'
    if even_odd and fills:
        op += '*'
    return op


def rect_from_boxes(src, dst, keep_frame=None):
    from .pdf_existing import rect_matrix
    return rect_matrix(src, dst)


def _same_except_colour(original, spans) -> bool:
    if len(original) != len(spans):
        a = ''.join(s['text'] for s in original)
        b = ''.join(s.get('text', '') for s in spans)
        return False if a != b else _style_sequence(original) == _style_sequence(spans)
    for a, b in zip(original, spans):
        if a['text'] != b.get('text'):
            return False
        for key in ('font', 'bold', 'italic'):
            if a.get(key) != b.get(key):
                return False
        if abs(float(a.get('size') or 0) - float(b.get('size') or 0)) > 0.01:
            return False
    return True


def _style_sequence(spans):
    out = []
    for s in spans:
        for ch in s.get('text', ''):
            out.append((s.get('font'), round(float(s.get('size') or 0), 2), bool(s.get('bold')), bool(s.get('italic'))))
    return out


def _colour_per_run(block: Block, original, spans) -> dict:
    """Maps each run to its new colour when only colours changed."""
    colours = []
    for s in spans:
        colours.extend([s.get('color')] * len(s.get('text', '')))
    old = []
    for s in original:
        old.extend([s.get('color')] * len(s.get('text', '')))
    result = {}
    # Walk original spans in order: each span came from runs in reading order.
    pos = 0
    for s in original:
        n = len(s['text'])
        new = colours[pos:pos + n]
        if new and any(c != s.get('color') for c in new):
            chosen = max(set(new), key=new.count)
            for run in _runs_of_span(block, s):
                result[id(run)] = chosen
        pos += n
    return result


def _runs_of_span(block: Block, span):
    style = {k: span[k] for k in ('font', 'size', 'color', 'bold', 'italic')}
    return [r for r in block.runs if _run_style(r) == style]


def _tokenise(styled, rtl):
    """Splits [(text, Style)] into hard paragraphs of word/space tokens, in reading
    order. Arabic is shaped here; the visual order is worked out per line later."""
    paragraphs = [[]]
    word = []
    for text, style in styled:
        for part in _split_keep(text):
            if part == '\n':
                if word:
                    paragraphs[-1].append(('word', word))
                    word = []
                paragraphs.append([])
                continue
            if part == ' ':
                if word:
                    paragraphs[-1].append(('word', word))
                    word = []
                glyphs = _encode(style, ' ')
                width = sum(glyph_width(g, style) for g in glyphs)
                paragraphs[-1].append(('space', Piece(glyphs, style.font, style, width)))
                continue
            content = shaping.shape(part) if (rtl or shaping.has_rtl(part)) else part
            glyphs = _encode(style, content)
            width = sum(glyph_width(g, style) for g in glyphs)
            word.append(Piece(glyphs, style.font, style, width))
    if word:
        paragraphs[-1].append(('word', word))
    return paragraphs


def _line_has_rtl(items) -> bool:
    for kind, value in items:
        pieces = [value] if kind == 'space' else value
        for piece in pieces:
            for g in piece.glyphs:
                if g.text and (shaping.is_rtl_char(g.text[0]) or 0xFB50 <= ord(g.text[0]) <= 0xFEFF):
                    return True
    return False


def _visual_line(items, rtl):
    """A line of word/space tokens (reading order) as [(piece, is_space)] from left to
    right, using the bidi rules over the whole line."""
    units = []   # (glyph, piece, is_space)
    for kind, value in items:
        pieces = [value] if kind == 'space' else value
        for piece in pieces:
            for g in piece.glyphs:
                units.append((g, piece, kind == 'space'))
    if not units:
        return []
    text = ''.join((u[0].text or '\uFFFC')[0] for u in units)
    order, mirrored = shaping.visual_indices(text, 'rtl' if rtl else 'ltr')
    out = []
    current = None
    for k in order:
        g, piece, is_space = units[k]
        if mirrored[k] != text[k]:
            swapped = piece.style.font.encode(mirrored[k])
            if swapped:
                g = swapped[0]
        if current is not None and current[0].style is piece.style and current[1] == is_space and current[2] is piece:
            current[0].glyphs.append(g)
            current[0].width += glyph_width(g, piece.style)
        else:
            current = [Piece([g], piece.font, piece.style, glyph_width(g, piece.style)), is_space, piece]
            out.append(current)
    return [(c[0], c[1]) for c in out]


def _split_keep(text):
    out = []
    current = []
    for ch in text:
        if ch in ' \n':
            if current:
                out.append(''.join(current))
                current = []
            out.append(ch)
        else:
            current.append(ch)
    if current:
        out.append(''.join(current))
    return out


def _encode(style: Style, text: str):
    glyphs = style.font.encode(text)
    if glyphs is None:
        raise EditError('Some letters are missing from the chosen font.')
    return glyphs


def describe_font(font: FontInfo) -> dict:
    return {
        'family': font.family,
        'name': font.base,
        'bold': font.bold,
        'italic': font.italic,
        'embedded': font.embedded,
        'subset': font.subset,
        'serif': font.serif,
        'mono': font.mono,
    }


class FontPool:
    """Fonts added while editing one document (shared by all its pages)."""

    def __init__(self):
        self.fonts: dict[tuple, NewFont] = {}
        self.names: dict[tuple, str] = {}

    def get(self, family, bold, italic) -> NewFont | None:
        key = (family, bold, italic)
        if key not in self.fonts:
            try:
                self.fonts[key] = NewFont(family, bold, italic)
            except Exception:
                self.fonts[key] = None
        return self.fonts[key]

    def pick(self, text, family, bold, italic, original: FontInfo | None):
        candidates = []
        if family:
            candidates.append(family)
        if original is not None:
            std = getattr(original, 'std', None)
            if std and not original.embedded:
                # A standard PDF font (not embedded): its bold/italic siblings need no embedding.
                candidates.append('Courier' if std.startswith('Courier') else 'Times' if std.startswith('Times') else 'Helvetica')
            candidates.extend(SystemFonts.lookalikes(original.base, original.serif, original.mono))
        candidates.extend(['Arial', 'Liberation Sans', 'Segoe UI', 'Tahoma', 'DejaVu Sans', 'Helvetica'])
        for name in candidates:
            font = self.get(name, bold, italic)
            if font is not None and font.can_encode(text):
                return font
        return None

    def resource_name(self, font: NewFont) -> str:
        key = font.key
        if key not in self.names:
            self.names[key] = 'FFE%d' % (len(self.names) + 1)
        return self.names[key]
