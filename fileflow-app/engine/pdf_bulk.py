"""Bulk PDF editing: one recipe applied to the text inside PDFs and to many files at once.

A recipe has two parts:

- rules: "find, then change" rules for text that is already in the PDF. Find by words or a
  pattern, font, size, colour, bold/italic, where it sits on the page, page range and
  heading vs paragraph. Change size, font, colour, bold/italic, replace the words, delete
  them or move them. Rules run first, on the original pages, through the same engine as the
  PDF Editor (pdf_rewrite / pdf_blocks), so only the text that matched is rewritten.
- actions: page-level steps that run after the rules, top to bottom: header/footer text and
  page numbers, a text watermark, a picture stamp (logo, "PAID"), rotate pages, delete pages
  and clean or set the document properties.

Files are never changed in place: every run writes new copies to the chosen folder and
never overwrites a file that is already there.

Only permissive libraries: pypdfium2 (Apache-2.0/BSD-3) and pypdf (BSD-3).
"""
from __future__ import annotations

import base64
import ctypes
import datetime as _dt
import hashlib
import io
import json
import math
import os
import re
import secrets
import tempfile
import threading
import time
import unicodedata
import zlib
from collections import OrderedDict
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

from . import pdf_editor as pe
from .pdf_editor import EditorError
from .search.pdf_text import PDFIUM_LOCK, PdfPasswordError, close_quietly

CM = 72 / 2.54
MAX_FILES = 5000
MAX_INVENTORY_FILES = 25
MAX_INVENTORY_PAGES = 40
SIZE_TOLERANCE = 0.26           # 11.96 pt counts as 12 pt
COLOUR_TOLERANCE = 48           # sum of channel differences (0..765)
POSITIONS = ('top-left', 'top-center', 'top-right', 'middle-left', 'center', 'middle-right',
             'bottom-left', 'bottom-center', 'bottom-right')


class BulkError(EditorError):
    """A problem with the recipe or a file that the user can understand."""


# ------------------------------------------------------------------ page ranges

def parse_pages(spec, count):
    """Page indexes (0-based, sorted) chosen by a range like "1-3, 5, 8-, odd, last".

    Empty or "all" means every page. Numbers past the end are ignored, so one recipe
    works for files of any length.
    """
    text = str(spec or '').strip().lower()
    if not text or text == 'all':
        return list(range(count))
    chosen = set()
    for raw in re.split(r'[,;]+', text):
        part = raw.strip().replace(' ', '')
        if not part:
            continue
        if part == 'all':
            chosen.update(range(count))
        elif part == 'odd':
            chosen.update(range(0, count, 2))
        elif part == 'even':
            chosen.update(range(1, count, 2))
        elif part == 'first':
            chosen.update(range(min(1, count)))
        elif part == 'last':
            chosen.update(range(max(0, count - 1), count))
        elif re.fullmatch(r'last-\d+', part):
            back = int(part[5:])
            if count - 1 - back >= 0:
                chosen.add(count - 1 - back)
        elif re.fullmatch(r'\d+', part):
            number = int(part)
            if number < 1:
                raise BulkError(f'Page numbers start at 1 ("{raw.strip()}").')
            if number <= count:
                chosen.add(number - 1)
        elif re.fullmatch(r'\d*-\d*', part) and part != '-':
            low, high = part.split('-')
            low = int(low) if low else 1
            high = int(high) if high else count
            if low < 1 or (high < low and part.split('-')[1]):
                raise BulkError(f'"{raw.strip()}" is not a page range. Use something like 2-5.')
            chosen.update(range(low - 1, min(high, count)))
        else:
            raise BulkError(f'"{raw.strip()}" is not a page range. Use numbers like 1-3, 5, 8- or the words odd, even, first, last.')
    return sorted(i for i in chosen if 0 <= i < count)


def check_pages(spec):
    """Raises BulkError when a page range cannot be read (used to check recipes up front)."""
    parse_pages(spec, 10000)


# ------------------------------------------------------------------ small helpers

def _float(value, default=None, low=None, high=None):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if number != number or number in (float('inf'), float('-inf')):
        return default
    if low is not None:
        number = max(low, number)
    if high is not None:
        number = min(high, number)
    return number


def _hex(value):
    text = str(value or '').strip().lstrip('#').lower()
    if len(text) == 3:
        text = ''.join(c * 2 for c in text)
    if not re.fullmatch(r'[0-9a-f]{6}', text):
        return None
    return '#' + text


def _rgb(value):
    text = _hex(value)
    if not text:
        return None
    return tuple(int(text[i:i + 2], 16) for i in (1, 3, 5))


def _colour_close(a, b, tolerance=COLOUR_TOLERANCE):
    ra, rb = _rgb(a), _rgb(b)
    if ra is None or rb is None:
        return False
    return sum(abs(x - y) for x, y in zip(ra, rb)) <= tolerance


def _tri(value):
    """True / False / None (do not care) from what the screen sends."""
    if value in (True, 'true', 'yes', 1, '1'):
        return True
    if value in (False, 'false', 'no', 0, '0'):
        return False
    return None


def _norm_family(name):
    return re.sub(r'[^a-z0-9]', '', str(name or '').lower())


def _box_intersection(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0.0


# ------------------------------------------------------------------ recipe

def normalise_find(find):
    find = dict(find or {})
    out = {}
    text = str(find.get('text') or '')
    out['text'] = text
    out['textMode'] = find.get('textMode') if find.get('textMode') in ('contains', 'exact', 'starts', 'regex') else 'contains'
    out['matchCase'] = bool(find.get('matchCase'))
    out['wholeWord'] = bool(find.get('wholeWord'))
    out['font'] = str(find.get('font') or '').strip()
    size = find.get('size') or {}
    op = size.get('op') if isinstance(size, dict) else None
    value = _float(size.get('value')) if isinstance(size, dict) else None
    value2 = _float(size.get('value2')) if isinstance(size, dict) else None
    out['size'] = None
    if op in ('eq', 'gt', 'lt', 'gte', 'lte') and value is not None:
        out['size'] = {'op': op, 'value': value}
    elif op == 'between' and value is not None and value2 is not None:
        out['size'] = {'op': 'between', 'value': min(value, value2), 'value2': max(value, value2)}
    out['color'] = _hex(find.get('color'))
    out['bold'] = _tri(find.get('bold'))
    out['italic'] = _tri(find.get('italic'))
    area = find.get('area') if find.get('area') in ('any', 'top', 'bottom', 'left', 'right', 'custom') else 'any'
    out['area'] = area
    out['areaSize'] = _float(find.get('areaSize'), 2.5, 0.1, 200)   # cm for strips
    custom = find.get('areaBox')
    if area == 'custom':
        if not (isinstance(custom, (list, tuple)) and len(custom) == 4):
            raise BulkError('Draw or type the custom area (left, top, right and bottom, in % of the page).')
        box = [_float(v, 0, 0, 100) for v in custom]
        if box[2] <= box[0] or box[3] <= box[1]:
            raise BulkError('The custom area is empty. Its right edge must be past its left edge, and its bottom below its top.')
        out['areaBox'] = box
    out['pages'] = str(find.get('pages') or '').strip()
    check_pages(out['pages'])
    out['lines'] = find.get('lines') if find.get('lines') in ('any', 'single', 'multi') else 'any'
    if out['textMode'] == 'regex' and text:
        try:
            re.compile(text)
        except re.error as exc:
            raise BulkError(f'The pattern "{text}" is not valid ({exc.msg}).') from exc
    return out


def normalise_act(act):
    act = dict(act or {})
    out = {}
    size = act.get('size') or {}
    if isinstance(size, dict) and size.get('mode') in ('set', 'add', 'scale') and _float(size.get('value')) is not None:
        value = _float(size.get('value'))
        if size['mode'] == 'set' and not 1 <= value <= 400:
            raise BulkError('Pick a text size between 1 and 400 pt.')
        if size['mode'] == 'scale' and not 5 <= value <= 1000:
            raise BulkError('Pick a size change between 5% and 1000%.')
        out['size'] = {'mode': size['mode'], 'value': value}
    if act.get('color'):
        colour = _hex(act.get('color'))
        if colour is None:
            raise BulkError('The new colour is not a colour.')
        out['color'] = colour
    if act.get('font'):
        out['font'] = str(act['font']).strip()
    for key in ('bold', 'italic'):
        value = _tri(act.get(key))
        if value is not None:
            out[key] = value
    # An empty replacement changes nothing (Tarek: an empty box must never delete the words;
    # removing text is the separate "Delete what was found" choice).
    if act.get('replaceOn') and str(act.get('replace') or ''):
        out['replace'] = str(act.get('replace'))
    if act.get('delete'):
        out['delete'] = True
    move = act.get('move') or {}
    dx, dy = _float(move.get('dx'), 0.0), _float(move.get('dy'), 0.0)
    if dx or dy:
        out['move'] = {'dx': max(-2000.0, min(2000.0, dx)), 'dy': max(-2000.0, min(2000.0, dy))}
    return out


def normalise_recipe(recipe):
    recipe = dict(recipe or {})
    rules = []
    for index, rule in enumerate(recipe.get('rules') or []):
        if not isinstance(rule, dict) or rule.get('off'):
            continue
        find = normalise_find(rule.get('find'))
        label = str(rule.get('label') or f'Rule {index + 1}')[:80]
        if rule.get('findOnly'):
            # Not applied yet: only find and mark the matches, change nothing.
            rules.append({'find': find, 'act': {}, 'label': label, 'findOnly': True})
            continue
        act = normalise_act(rule.get('act'))
        if 'replace' in act and not find['text']:
            raise BulkError(f'Rule {index + 1}: type the words to find before choosing what to replace them with.')
        if not act:
            raise BulkError(f'Rule {index + 1}: choose what to change (size, colour, font, replace, delete or move).')
        entry = {'find': find, 'act': act, 'label': label}
        if rule.get('latest'):
            entry['latest'] = True      # the change applied last: the preview highlights what it did
        rules.append(entry)
    actions = []
    for index, action in enumerate(recipe.get('actions') or []):
        if not isinstance(action, dict) or action.get('off'):
            continue
        actions.append(_normalise_action(action, index))
    if not rules and not actions:
        raise BulkError('Add at least one rule or action first.')
    overlap = recipe.get('overlap') if recipe.get('overlap') in ('skip', 'fit', 'keep') else 'skip'
    return {'rules': rules, 'actions': actions, 'overlap': overlap}


def _normalise_action(action, index):
    kind = action.get('kind')
    label = f'Step {index + 1}'
    pages = str(action.get('pages') or '').strip()
    check_pages(pages)
    out = {'kind': kind, 'pages': pages}
    if kind in ('text', 'pageNumbers'):
        text = str(action.get('text') or ('Page {page} of {pages}' if kind == 'pageNumbers' else '')).replace('\r', '')
        if not text.strip():
            raise BulkError(f'{label}: type the header or footer text.')
        out.update({
            'text': text[:400],
            'position': action.get('position') if action.get('position') in POSITIONS else 'bottom-center',
            'font': action.get('font') if action.get('font') in ('helvetica', 'times', 'courier') else 'helvetica',
            'size': _float(action.get('size'), 10, 4, 200),
            'color': _hex(action.get('color')) or '#333333',
            'bold': bool(action.get('bold')),
            'italic': bool(action.get('italic')),
            'margin': _float(action.get('margin'), 28.35, 0, 400),
            'start': int(_float(action.get('start'), 1, -100000, 1000000)),
            'opacity': _float(action.get('opacity'), 1.0, 0.05, 1.0),
        })
        out['kind'] = 'text'
    elif kind == 'watermark':
        text = str(action.get('text') or '').strip()
        if not text:
            raise BulkError(f'{label}: type the watermark text.')
        out.update({
            'text': text[:200],
            'font': action.get('font') if action.get('font') in ('helvetica', 'times', 'courier') else 'helvetica',
            'size': _float(action.get('size'), 0, 0, 400),           # 0 = fit the page
            'color': _hex(action.get('color')) or '#e11d48',
            'opacity': _float(action.get('opacity'), 0.18, 0.02, 1.0),
            'angle': _float(action.get('angle'), 45, -180, 180),
            'bold': action.get('bold', True) is not False,
            'layer': 'under' if action.get('layer') == 'under' else 'over',
        })
    elif kind == 'stamp':
        image = _stamp_images.get(str(action.get('image') or ''))
        if image is None:
            raise BulkError(f'{label}: choose the picture to stamp again (pictures are kept only while the app is open).')
        out.update({
            'image': str(action.get('image')),
            'position': action.get('position') if action.get('position') in POSITIONS or action.get('position') == 'custom' else 'top-right',
            # custom: x/y = centre of the picture, in % of the page width/height as displayed
            'x': _float(action.get('x'), 50, 0, 100),
            'y': _float(action.get('y'), 50, 0, 100),
            'width': _float(action.get('width'), 90, 4, 3000),
            'margin': _float(action.get('margin'), 28.35, 0, 400),
            'opacity': _float(action.get('opacity'), 1.0, 0.05, 1.0),
        })
    elif kind == 'rotate':
        angle = int(_float(action.get('angle'), 90)) % 360
        if angle not in (90, 180, 270):
            raise BulkError(f'{label}: pages turn by 90, 180 or 270 degrees.')
        out['angle'] = angle
    elif kind == 'deletePages':
        if not pages:
            raise BulkError(f'{label}: type which pages to delete (for example 1 or last).')
    elif kind == 'metadata':
        mode = 'set' if action.get('mode') == 'set' else 'clean'
        out['mode'] = mode
        fields = {}
        for key in ('title', 'author', 'subject', 'keywords'):
            value = action.get(key)
            if value is not None and str(value).strip():
                fields[key] = str(value).strip()[:500]
        out['fields'] = fields
        if mode == 'set' and not fields:
            raise BulkError(f'{label}: type at least one property to set (title, author, subject or keywords).')
    else:
        raise BulkError(f'{label}: unknown kind of step.')
    return out


# ------------------------------------------------------------------ stamp pictures

_stamp_images = OrderedDict()
_stamp_lock = threading.Lock()


def put_image(rgba_b64, pw, ph, name=''):
    """Keeps a picture (from the screen) for stamp steps; returns its id."""
    pw, ph = int(_float(pw, 0)), int(_float(ph, 0))
    if not (0 < pw <= pe.MAX_IMAGE_SIDE and 0 < ph <= pe.MAX_IMAGE_SIDE):
        raise BulkError('Please use a picture under 4000 pixels on each side.')
    try:
        rgba = base64.b64decode(str(rgba_b64 or ''), validate=True)
    except ValueError as exc:
        raise BulkError('The picture could not be read.') from exc
    if len(rgba) != pw * ph * 4:
        raise BulkError('The picture could not be read.')
    key = 'img-' + hashlib.sha1(rgba + f'{pw}x{ph}'.encode()).hexdigest()[:16]
    with _stamp_lock:
        _stamp_images[key] = {'rgba': rgba, 'pw': pw, 'ph': ph, 'name': str(name or '')[:120]}
        _stamp_images.move_to_end(key)
        while len(_stamp_images) > 12:
            _stamp_images.popitem(last=False)
    return {'image': key, 'pw': pw, 'ph': ph}


# ------------------------------------------------------------------ reading a document

class _Doc:
    """One PDF read for bulk work: page frames from PDFium, editable text from pypdf."""

    def __init__(self, data, name=''):
        self.data = data
        self.name = name
        self.frames = []
        self.signed = False
        with PDFIUM_LOCK:
            try:
                document = pe._open_bytes(data)
            except PdfPasswordError as exc:
                raise BulkError('locked with a password') from exc
            except EditorError as exc:
                raise BulkError('not a readable PDF (it may be damaged)') from exc
            try:
                for index in range(len(document)):
                    page = document[index]
                    try:
                        self.frames.append(pe._Frame(page))
                    finally:
                        close_quietly(page)
                self.signed = pdfium_c.FPDF_GetSignatureCount(document) > 0
            finally:
                close_quietly(document)
        self._editor = None

    @property
    def count(self):
        return len(self.frames)

    @property
    def editor(self):
        if self._editor is None:
            from .pdf_rewrite import DocEditor
            self._editor = DocEditor(self.data)
        return self._editor

    def page_blocks(self, index):
        """Text blocks of a page with what rules need to match them."""
        frame = self.frames[index]
        editor = self.editor
        if editor.problem:
            raise BulkError(editor.problem.rstrip('.'))
        try:
            page = editor.editor(index, frame.page_box)
        except Exception:
            return None
        return _PageInfo(page, frame)


class _PageInfo:
    def __init__(self, page_editor, frame):
        from .pdf_blocks import block_spans, describe_font, font_id
        self.page = page_editor
        self.frame = frame
        self.problem = page_editor.scan.problem or ''
        fonts = {}
        for name, info in page_editor.scan.fonts.items():
            if info is not None:
                fonts.setdefault(font_id(info), describe_font(info))
        self.fonts = fonts
        self.blocks = []
        for block in page_editor.blocks:
            try:
                spans = block_spans(block)
            except Exception:
                continue
            page_box = _block_page_box(block)
            display = _display_box(frame, page_box)
            self.blocks.append({'block': block, 'id': block.id, 'spans': spans, 'page_box': page_box,
                                'box': display, 'lines': len(block.lines), 'locked': block.locked})
        self.others = []   # pictures and shapes (page boxes) that grown text may run into
        for item in page_editor.scan.items:
            if item.bbox is None or item.kind not in ('image', 'group'):
                continue
            self.others.append(item.bbox)


def _block_page_box(block):
    from .pdf_blocks import _page
    from .pdf_existing import bbox_of
    corners = []
    for line in block.lines:
        for x in (line.x0, line.x1):
            for y in (line.baseline + line.asc, line.baseline + line.desc):
                corners.append(_page(block.frame, x, y))
    return bbox_of(corners)


def _display_box(frame, page_box):
    x0, y0, x1, y1 = page_box
    corners = [frame.to_display(x, y) for x, y in ((x0, y0), (x1, y0), (x0, y1), (x1, y1))]
    xs = [c[0] for c in corners]
    ys = [c[1] for c in corners]
    return [round(min(xs), 2), round(min(ys), 2), round(max(xs) - min(xs), 2), round(max(ys) - min(ys), 2)]


# ------------------------------------------------------------------ matching

def _span_matches(span, find, fonts):
    if find['font']:
        info = fonts.get(span.get('font')) or {}
        names = (info.get('family'), info.get('name'), span.get('font'))
        wanted = _norm_family(find['font'])
        if not any(wanted and wanted in _norm_family(n) for n in names if n):
            return False
    size = find['size']
    if size:
        value = float(span.get('size') or 0)
        op, target = size['op'], size['value']
        if op == 'eq' and abs(value - target) > SIZE_TOLERANCE:
            return False
        if op == 'gt' and not value > target + SIZE_TOLERANCE:
            return False
        if op == 'gte' and not value >= target - SIZE_TOLERANCE:
            return False
        if op == 'lt' and not value < target - SIZE_TOLERANCE:
            return False
        if op == 'lte' and not value <= target + SIZE_TOLERANCE:
            return False
        if op == 'between' and not (target - SIZE_TOLERANCE <= value <= size['value2'] + SIZE_TOLERANCE):
            return False
    if find['color'] and not _colour_close(span.get('color'), find['color']):
        return False
    if find['bold'] is not None and bool(span.get('bold')) != find['bold']:
        return False
    if find['italic'] is not None and bool(span.get('italic')) != find['italic']:
        return False
    return True


def _in_area(box, find, width, height):
    area = find['area']
    if area == 'any':
        return True
    x, y, w, h = box
    cx, cy = x + w / 2, y + h / 2
    strip = find['areaSize'] * CM
    if area == 'top':
        return cy <= strip
    if area == 'bottom':
        return cy >= height - strip
    if area == 'left':
        return cx <= strip
    if area == 'right':
        return cx >= width - strip
    left, top, right, bottom = find['areaBox']
    return (left / 100 * width <= cx <= right / 100 * width) and (top / 100 * height <= cy <= bottom / 100 * height)


def _text_pattern(find):
    text = find['text']
    if not text:
        return None
    flags = 0 if find['matchCase'] else re.IGNORECASE
    mode = find['textMode']
    if mode == 'regex':
        body = text
    else:
        body = re.escape(text).replace(r'\ ', r'\s+')
    if find['wholeWord'] and mode != 'regex':
        body = r'(?<!\w)' + body + r'(?!\w)'
    if mode == 'exact':
        body = r'\A\s*' + body + r'\s*\Z'
    elif mode == 'starts':
        body = r'\A\s*' + body
    return re.compile(body, flags | re.DOTALL)


def match_block(info, find, fonts, width, height, pattern=None):
    """Character ranges of a block that a rule changes: [(start, end, match or None)], or []."""
    if find['lines'] == 'single' and info['lines'] != 1:
        return []
    if find['lines'] == 'multi' and info['lines'] < 2:
        return []
    if not _in_area(info['box'], find, width, height):
        return []
    spans = info['spans']
    styled = []          # (start, end) of spans whose style matches
    position = 0
    for span in spans:
        length = len(span['text'])
        if _span_matches(span, find, fonts):
            styled.append((position, position + length))
        position += length
    if not styled:
        return []
    text = ''.join(span['text'] for span in spans)
    if pattern is None:
        # Join neighbouring matching spans (a line break between two 12 pt pieces stays inside).
        merged = []
        for start, end in styled:
            if merged and merged[-1][1] == start:
                merged[-1] = (merged[-1][0], end)
            else:
                merged.append((start, end))
        return [(start, end, None) for start, end in merged if text[start:end].strip()]
    flat = text.replace('\n', ' ')
    ok = [False] * len(text)
    for start, end in styled:
        for i in range(start, end):
            ok[i] = True
    found = []
    for match in pattern.finditer(flat):
        start, end = match.span()
        if start == end:
            continue
        # Every visible letter of the match must be in text of the wanted style.
        if all(ok[i] or text[i].isspace() for i in range(start, end)) and any(ok[i] for i in range(start, end)):
            found.append((start, end, match))
    return found


def _explode(spans):
    chars = []
    for span in spans:
        style = {k: v for k, v in span.items() if k != 'text'}
        for ch in span['text']:
            chars.append([ch, style])
    return chars


def _merge(chars):
    out = []
    for ch, style in chars:
        if out and out[-1][1] == style:
            out[-1][0] += ch
        else:
            out.append([ch, style])
    return [{'text': text, **style} for text, style in out if text]


def _restyle(style, act, font_for):
    style = dict(style)
    size = act.get('size')
    if size:
        current = float(style.get('size') or 12)
        if size['mode'] == 'set':
            new = size['value']
        elif size['mode'] == 'add':
            new = current + size['value']
        else:
            new = current * size['value'] / 100.0
        style['size'] = round(max(1.0, min(400.0, new)), 2)
    if 'color' in act:
        style['color'] = act['color']
    if 'bold' in act:
        style['bold'] = act['bold']
    if 'italic' in act:
        style['italic'] = act['italic']
    if 'font' in act:
        style['font'] = font_for(act['font'], style.get('bold'), style.get('italic'))
    elif 'bold' in act or 'italic' in act:
        # Same family, other weight: let the engine pick the sibling font.
        style['font'] = font_for(None, style.get('bold'), style.get('italic'), style.get('font'))
    return style


def _font_chooser(fonts):
    """Maps a family name to a font id of this page when the page has it (else the name)."""
    by_family = {}
    for key, info in fonts.items():
        for name in (info.get('family'), info.get('name')):
            if name:
                by_family.setdefault(_norm_family(name), []).append((key, info))

    def choose(family, bold, italic, current=None):
        if family is None:
            return current
        options = by_family.get(_norm_family(family)) or []
        for key, info in options:
            if bool(info.get('bold')) == bool(bold) and bool(info.get('italic')) == bool(italic):
                return key
        if options:
            return options[0][0]
        return family
    return choose


def plan_block(info, ranges, act, fonts, base_spans=None, regex=False):
    """The edit for one block, or None when nothing changes."""
    spans = base_spans if base_spans is not None else info['spans']
    text = ''.join(span['text'] for span in spans)
    if not text:
        return None
    covered = [False] * len(text)
    for start, end, _m in ranges:
        for i in range(start, min(end, len(text))):
            covered[i] = True
    whole = all(covered[i] or text[i].isspace() for i in range(len(text)))
    if act.get('delete'):
        if whole:
            return {'id': info['id'], 'delete': True}
        chars = _explode(spans)
        for start, end, _m in sorted(ranges, reverse=True):
            del chars[start:end]
        new = _merge(chars)
        if not ''.join(s['text'] for s in new).strip():
            return {'id': info['id'], 'delete': True}
        return {'id': info['id'], 'spans': _tidy(new)}
    chooser = _font_chooser(fonts)
    chars = _explode(spans)
    style_keys = {'size', 'color', 'bold', 'italic', 'font'}
    changes_style = any(key in act for key in style_keys)
    for start, end, match in sorted(ranges, key=lambda r: r[0], reverse=True):
        if 'replace' in act and match is not None:
            replacement = act['replace']
            if regex and _uses_groups(replacement):
                try:
                    replacement = match.expand(replacement)
                except (re.error, IndexError):
                    pass
            style = chars[start][1] if start < len(chars) else (chars[-1][1] if chars else {})
            if changes_style:
                style = _restyle(style, act, chooser)
            chars[start:end] = [[ch, style] for ch in replacement]
        elif changes_style:
            for i in range(start, end):
                chars[i][1] = _restyle(chars[i][1], act, chooser)
    new = _tidy(_merge(chars))
    edit = {'id': info['id']}
    if _span_key(new) != _span_key(spans):
        if not ''.join(s['text'] for s in new).strip():
            return {'id': info['id'], 'delete': True}
        edit['spans'] = new
    if act.get('move'):
        edit['dx'] = act['move']['dx']
        edit['dy'] = act['move']['dy']
    return edit if len(edit) > 1 else None


def _uses_groups(replacement):
    return bool(re.search(r'\\(\d|g<)', replacement))


def _tidy(spans):
    for span in spans:
        if 'size' in span:
            span['size'] = round(float(span['size']), 2)
    return spans


def _span_key(spans):
    return [(s.get('text'), s.get('font'), round(float(s.get('size') or 0), 2), bool(s.get('bold')),
             bool(s.get('italic')), (s.get('color') or '').lower()) for s in spans]


# ------------------------------------------------------------------ planning a whole document

def plan_rules(doc, rules, existing=None, progress=None, cancelled=None):
    """Edits per page index for every rule, plus what matched (for counts and previews).

    `existing` (from the PDF Editor) holds changes the user already made by hand; rules
    start from those so nothing is lost.
    """
    existing = existing or {}
    edits = {}
    report = {'matches': 0, 'blocks': 0, 'pages': set(), 'changed': set(), 'locked': 0, 'perRule': [0] * len(rules),
              'boxes': {}, 'words': {}, 'problems': [], 'noText': 0, 'latest': {}, 'latestDeleted': {}, 'latestWords': {}}
    if not rules:
        return edits, report
    pages_for = [set(parse_pages(rule['find']['pages'], doc.count)) for rule in rules]
    patterns = [_text_pattern(rule['find']) for rule in rules]
    wanted = sorted(set().union(*pages_for))
    text_pages = 0
    for index in wanted:
        if cancelled and cancelled():
            raise _Cancelled()
        if progress:
            progress(index)
        info = doc.page_blocks(index)
        if info is None or info.problem:
            report['problems'].append(index)
            continue
        if info.blocks:
            text_pages += 1
        frame = info.frame
        width, height = frame.width, frame.height
        page_edits = {e['id']: dict(e) for e in (existing.get(index) or existing.get(str(index)) or []) if isinstance(e, dict) and e.get('id')}
        for block in info.blocks:
            current = page_edits.get(block['id'])
            if current and current.get('delete'):
                continue
            spans = current.get('spans') if current and current.get('spans') else block['spans']
            view = dict(block, spans=spans)
            hit_any = False
            for number, rule in enumerate(rules):
                if index not in pages_for[number]:
                    continue
                ranges = match_block(view, rule['find'], info.fonts, width, height, patterns[number])
                if not ranges:
                    continue
                if block['locked']:
                    report['locked'] += 1
                    break
                report['perRule'][number] += len(ranges)
                report['matches'] += len(ranges)
                hit_any = True
                if patterns[number] is not None and all(m is not None for _s, _e, m in ranges):
                    # Words found: the preview marks the words themselves, not the paragraph.
                    flat = ''.join(span['text'] for span in spans).replace('\n', ' ')
                    for start, end, _m in ranges:
                        report['words'].setdefault(index, []).append((flat[start:end].strip(), block['page_box'], block['box']))
                else:
                    report['boxes'].setdefault(index, []).append(block['box'])
                if rule.get('findOnly'):
                    continue
                edit = plan_block(view, ranges, rule['act'], info.fonts, spans, rule['find']['textMode'] == 'regex')
                if edit is None:
                    continue
                report['changed'].add(index)
                if rule.get('latest'):
                    if edit.get('delete'):
                        report['latestDeleted'].setdefault(index, []).append(block['box'])
                    elif rule['act'].get('delete') and patterns[number] is not None and all(m is not None for _s, _e, m in ranges):
                        # Only the found words were removed: mark where each one was.
                        flat = ''.join(span['text'] for span in view['spans']).replace('\n', ' ')
                        for start, end, _m in ranges:
                            report['latestWords'].setdefault(index, []).append((flat[start:end].strip(), block['page_box'], block['box']))
                    else:
                        report['latest'].setdefault(index, set()).add(block['id'])
                merged = dict(current or {'id': block['id']})
                if edit.get('delete'):
                    merged = {'id': block['id'], 'delete': True}
                    page_edits[block['id']] = merged
                    current = merged
                    break
                if 'spans' in edit:
                    merged['spans'] = edit['spans']
                    spans = edit['spans']
                    view = dict(view, spans=spans)
                if 'dx' in edit:
                    merged['dx'] = (merged.get('dx') or 0) + edit['dx']
                    merged['dy'] = (merged.get('dy') or 0) + edit['dy']
                page_edits[block['id']] = merged
                current = merged
            if hit_any:
                report['blocks'] += 1
                report['pages'].add(index)
        if page_edits:
            edits[index] = list(page_edits.values())
    if wanted and not text_pages:
        report['noText'] = 1
    return edits, report


def _page_overlaps(info, page_edits):
    """Changed text that now runs into other text, pictures or off the page: {id: page box}.

    Reads the boxes the engine reported for the last build_page of this page.
    """
    results = info.page.result_boxes or {}
    px0, py0, px1, py1 = info.frame.page_box
    deleted = {e['id'] for e in page_edits if e.get('delete')}
    boxes = {block['id']: tuple(results.get(block['id'], block['page_box'])) for block in info.blocks}
    flagged = {}
    for edit in page_edits:
        block_id = edit['id']
        if block_id in deleted or block_id not in results:
            continue
        box = boxes.get(block_id)
        if box is None:
            continue
        bad = box[0] < px0 - 1 or box[1] < py0 - 1 or box[2] > px1 + 1 or box[3] > py1 + 1
        area = max(1.0, (box[2] - box[0]) * (box[3] - box[1]))
        if not bad:
            for other_id, other in boxes.items():
                if other_id == block_id or other_id in deleted:
                    continue
                overlap = _box_intersection(box, other)
                if overlap > 4.0 and overlap / max(1.0, min(area, (other[2] - other[0]) * (other[3] - other[1]))) > 0.08:
                    bad = True
                    break
        if not bad:
            for other in info.others:
                overlap = _box_intersection(box, other)
                if overlap > 4.0 and overlap / max(1.0, min(area, (other[2] - other[0]) * (other[3] - other[1]))) > 0.08:
                    bad = True
                    break
        if bad:
            flagged[block_id] = box
    return flagged


ANCHORS = ('baseline', 'middle')


def build_edits(doc, edits, overlap='skip', originals=None, cancelled=None, stage=None, latest=None):
    """Writes the planned edits page by page, fixing or skipping text that would overlap.

    overlap: 'skip'  try to grow text upward or from its middle instead; if it still runs
                     into something, leave that item as it was;
             'fit'   try the same, but keep the change even if it still overlaps;
             'keep'  apply exactly as planned.
    Returns (pdf bytes, report).
    """
    from .pdf_blocks import FontPool
    pool = FontPool()
    contents = {}
    report = {'overlaps': 0, 'overlapPages': [], 'fitted': 0, 'skipped': 0, 'overlapBoxes': {}, 'skippedBoxes': {}, 'latestBoxes': {}}
    originals = originals or {}
    for done, (index, page_edits) in enumerate(edits.items()):
        if cancelled and cancelled():
            raise _Cancelled()
        if stage:
            stage('apply', done, len(edits))
        if not page_edits:
            continue
        info = doc.page_blocks(index)
        frame = doc.frames[index]
        contents[index] = doc.editor.build_page(index, page_edits, frame, pool)
        flagged = _page_overlaps(info, page_edits) if info is not None else {}
        if flagged and overlap in ('skip', 'fit'):
            first = set(flagged)
            tried = {}
            for anchor in ANCHORS:
                candidates = [e for e in page_edits if e['id'] in flagged and e.get('spans') is not None]
                if not candidates:
                    break
                for edit in candidates:
                    tried.setdefault(edit['id'], edit.get('anchor'))
                    edit['anchor'] = anchor
                contents[index] = doc.editor.build_page(index, page_edits, frame, pool)
                flagged = _page_overlaps(info, page_edits)
                if not flagged:
                    break
            for edit in page_edits:
                if edit['id'] in flagged and edit['id'] in tried:
                    # Nothing fitted: go back to the usual (top kept in place) layout.
                    if tried[edit['id']] is None:
                        edit.pop('anchor', None)
                    else:
                        edit['anchor'] = tried[edit['id']]
            report['fitted'] += len(first - set(flagged))
            if flagged:
                contents[index] = doc.editor.build_page(index, page_edits, frame, pool)
                flagged = _page_overlaps(info, page_edits)
            if flagged and overlap == 'skip':
                skipped_boxes = [_display_box(frame, next(b['page_box'] for b in info.blocks if b['id'] == bid)) for bid in flagged]
                report['skippedBoxes'][index] = skipped_boxes
                report['skipped'] += len(flagged)
                kept = []
                for edit in page_edits:
                    if edit['id'] in flagged:
                        original = originals.get(index, {}).get(edit['id'])
                        if original:
                            kept.append(original)
                    else:
                        kept.append(edit)
                page_edits[:] = kept
                if kept:
                    contents[index] = doc.editor.build_page(index, kept, frame, pool)
                    flagged = _page_overlaps(info, kept)
                else:
                    contents.pop(index, None)
                    flagged = {}
        if flagged:
            report['overlaps'] += len(flagged)
            report['overlapPages'].append(index + 1)
            report['overlapBoxes'][index] = [_display_box(frame, box) for box in flagged.values()]
        wanted = (latest or {}).get(index)
        if wanted and info is not None and index in contents:
            # Where the latest change ended up (after growing, moving or rewording).
            results = info.page.result_boxes or {}
            kept = {e['id'] for e in page_edits if not e.get('delete')}
            boxes = [_display_box(frame, results[bid]) for bid in wanted if bid in kept and bid in results]
            if boxes:
                report['latestBoxes'][index] = boxes
    return doc.editor.write(contents, pool), report


class _Cancelled(Exception):
    pass


# ------------------------------------------------------------------ page actions (PDFium)

def _measure_text(document, text, key, size, fonts):
    """A PDFium text object for one line and its width (not yet placed)."""
    from . import pdf_shaping
    line = text
    if pdf_shaping.has_rtl(line):
        line = pdf_shaping.prepare_line(line, pdf_shaping.base_direction(line))
    if pe._needs_system_font(line):
        font, _buffer = pe._system_font(document, key, fonts)
        obj = pdfium_c.FPDFPageObj_CreateTextObj(document, font, ctypes.c_float(size))
    else:
        obj = pdfium_c.FPDFPageObj_NewTextObj(document, pe.STANDARD_FONTS[key].encode('ascii'), ctypes.c_float(size))
    if not obj:
        raise BulkError('Text could not be added.')
    if not pdfium_c.FPDFText_SetText(obj, pe._widestring(line)):
        pdfium_c.FPDFPageObj_Destroy(obj)
        raise BulkError('Text could not be added.')
    left, bottom, right, top = (ctypes.c_float() for _ in range(4))
    width = 0.0
    if pdfium_c.FPDFPageObj_GetBounds(obj, left, bottom, right, top):
        width = right.value - min(0.0, left.value)
    return obj, width


def _anchor(position, frame, w, h, margin):
    """Top-left display point for a w x h box at one of the nine positions."""
    vertical, _, horizontal = position.partition('-') if '-' in position else ('middle', '', 'center')
    if position == 'center':
        vertical, horizontal = 'middle', 'center'
    if horizontal == 'left':
        x = margin
    elif horizontal == 'right':
        x = frame.width - margin - w
    else:
        x = (frame.width - w) / 2
    if vertical == 'top':
        y = margin
    elif vertical == 'bottom':
        y = frame.height - margin - h
    else:
        y = (frame.height - h) / 2
    return x, y


def _fill_tokens(text, number, total, file_name, extra):
    today = _dt.date.today()
    values = {
        'page': str(number), 'pages': str(total), 'file': file_name, 'date': today.isoformat(),
        'day': f'{today.day:02d}', 'month': f'{today.month:02d}', 'year': str(today.year),
        'n': str(extra.get('n', 1)),
    }
    return re.sub(r'\{(page|pages|file|date|day|month|year|n)\}', lambda m: values[m.group(1)], text)


def _add_text_line(document, page, frame, action, text, fonts):
    from .pdf_existing import mul
    key = (action['font'], bool(action['bold']), bool(action['italic']))
    size = action['size']
    obj, width = _measure_text(document, text, key, size, fonts)
    red, green, blue = _rgb(action['color'])
    pdfium_c.FPDFPageObj_SetFillColor(obj, red, green, blue, round(action['opacity'] * 255))
    ascent, descent = 0.78 * size, 0.22 * size
    x, y = _anchor(action['position'], frame, width, ascent + descent, action['margin'])
    a, b, c, d, e, f = frame.matrix(x, y + ascent)
    pdfium_c.FPDFPageObj_Transform(obj, a, b, c, d, e, f)
    pdfium_c.FPDFPage_InsertObject(page, obj)


def _add_watermark(document, page, frame, action, fonts):
    from .pdf_existing import mul
    key = (action['font'], bool(action['bold']), False)
    probe = 100.0
    obj, width = _measure_text(document, action['text'], key, probe, fonts)
    pdfium_c.FPDFPageObj_Destroy(obj)
    cap = 0.72
    angle = math.radians(action['angle'])
    cos, sin = abs(math.cos(angle)), abs(math.sin(angle))
    if action['size']:
        size = action['size']
    else:
        w1, h1 = width / probe, cap
        fit_w = 0.86 * frame.width / max(1e-6, w1 * cos + h1 * sin)
        fit_h = 0.86 * frame.height / max(1e-6, w1 * sin + h1 * cos)
        size = max(6.0, min(fit_w, fit_h, 400.0))
    obj, width = _measure_text(document, action['text'], key, size, fonts)
    red, green, blue = _rgb(action['color'])
    pdfium_c.FPDFPageObj_SetFillColor(obj, red, green, blue, round(action['opacity'] * 255))
    local = (1.0, 0.0, 0.0, 1.0, -width / 2, -cap * size / 2)
    c, s = math.cos(angle), math.sin(angle)
    rotation = (c, s, -s, c, 0.0, 0.0)
    place = frame.matrix(frame.width / 2, frame.height / 2)
    m = mul(mul(local, rotation), place)
    pdfium_c.FPDFPageObj_Transform(obj, *m)
    if action['layer'] == 'under':
        pdfium_c.FPDFPage_InsertObjectAtIndex(page, obj, 0)
    else:
        pdfium_c.FPDFPage_InsertObject(page, obj)


def run_actions(data, actions, file_name, ctx=None):
    """Applies page actions in order with PDFium. Returns (bytes, stamps, page map, notes).

    stamps: [(original page index, image id, PDF matrix, opacity)] written later by pypdf
    (one shared picture per file instead of one copy per page).
    """
    ctx = ctx or {}
    pdfium_actions = [a for a in actions if a['kind'] != 'metadata']
    stamps = []
    if not pdfium_actions:
        return data, stamps, None, []
    notes = []
    with PDFIUM_LOCK:
        document = pe._open_bytes(data)
        fonts = {}
        try:
            alive = list(range(len(document)))     # current position -> original page index
            for action in pdfium_actions:
                count = len(document)
                chosen = parse_pages(action['pages'], count)
                kind = action['kind']
                if kind == 'deletePages':
                    if len(chosen) >= count:
                        notes.append('kept the last page (a PDF needs at least one page)')
                        chosen = chosen[1:] if chosen else chosen
                    for position in sorted(chosen, reverse=True):
                        pdfium_c.FPDFPage_Delete(document, position)
                        del alive[position]
                    continue
                for position in chosen:
                    page = document[position]
                    try:
                        if kind == 'rotate':
                            page.set_rotation((page.get_rotation() + action['angle']) % 360)
                            continue
                        frame = pe._Frame(page)
                        if kind == 'text':
                            number = position + action['start']
                            total = count + action['start'] - 1
                            text = _fill_tokens(action['text'], number, total, file_name, ctx)
                            lines = [line for line in text.split('\n')]
                            for offset, line in enumerate(lines if action['position'].startswith('top') else lines):
                                if not line.strip():
                                    continue
                                shifted = dict(action)
                                step = action['size'] * 1.25
                                if action['position'].startswith('bottom'):
                                    shifted['margin'] = action['margin'] + step * (len(lines) - 1 - offset)
                                elif action['position'].startswith('top'):
                                    shifted['margin'] = action['margin'] + step * offset
                                _add_text_line(document, page.raw, frame, shifted, line, fonts)
                        elif kind == 'watermark':
                            _add_watermark(document, page.raw, frame, action, fonts)
                        elif kind == 'stamp':
                            image = _stamp_images.get(action['image'])
                            if image is None:
                                raise BulkError('The stamp picture is no longer loaded. Choose it again.')
                            w = action['width']
                            h = w * image['ph'] / image['pw']
                            if action['position'] == 'custom':
                                x = min(max(frame.width * action['x'] / 100 - w / 2, 0), max(0, frame.width - w))
                                y = min(max(frame.height * action['y'] / 100 - h / 2, 0), max(0, frame.height - h))
                            else:
                                x, y = _anchor(action['position'], frame, w, h, action['margin'])
                            matrix = frame.matrix(x, y + h, w, h)
                            stamps.append((alive[position], action['image'], matrix, action['opacity']))
                            continue
                        if not pdfium_c.FPDFPage_GenerateContent(page.raw):
                            raise BulkError('A page could not be updated.')
                    finally:
                        close_quietly(page)
            out = io.BytesIO()
            document.save(out)
            data = out.getvalue()
        finally:
            close_quietly(document)
            fonts.clear()
    page_map = {original: position for position, original in enumerate(alive)}
    return data, stamps, page_map, notes


def finish_with_pypdf(data, stamps, page_map, metadata_actions):
    """Writes picture stamps (one shared image per file) and document properties."""
    if not stamps and not metadata_actions:
        return data
    import pypdf
    from pypdf.generic import (ArrayObject, DecodedStreamObject, DictionaryObject, FloatObject, NameObject,
                               NumberObject, StreamObject, TextStringObject)
    reader = pypdf.PdfReader(io.BytesIO(data), strict=False)
    if reader.is_encrypted:
        try:
            reader.decrypt('')
        except Exception as exc:
            raise BulkError('could not be finished (it is encrypted)') from exc
    writer = pypdf.PdfWriter(clone_from=reader)
    images = {}
    states = {}
    for number, (original, image_id, matrix, opacity) in enumerate(stamps):
        position = page_map.get(original) if page_map is not None else original
        if position is None or position >= len(writer.pages):
            continue
        if image_id not in images:
            images[image_id] = _image_xobject(writer, _stamp_images[image_id])
        gs_key = round(opacity, 3)
        if gs_key not in states:
            gs = DictionaryObject({NameObject('/Type'): NameObject('/ExtGState'),
                                   NameObject('/ca'): FloatObject(gs_key), NameObject('/CA'): FloatObject(gs_key)})
            states[gs_key] = writer._add_object(gs)
        page = writer.pages[position]
        image_name = '/FFStamp' + image_id[-6:]
        gs_name = '/FFGS%d' % int(gs_key * 1000)
        resources = page.get('/Resources')
        resources = resources.get_object() if resources is not None else DictionaryObject()
        new_res = DictionaryObject()
        for key, value in resources.items():
            new_res[NameObject(key)] = value
        for group, name, ref in (('/XObject', image_name, images[image_id]), ('/ExtGState', gs_name, states[gs_key])):
            old = new_res.get(group)
            old = old.get_object() if old is not None else DictionaryObject()
            fresh = DictionaryObject()
            for key, value in old.items():
                fresh[NameObject(key)] = value
            fresh[NameObject(name)] = ref
            new_res[NameObject(group)] = fresh
        page[NameObject('/Resources')] = new_res
        a, b, c, d, e, f = matrix
        body = ('q %s gs %.4f %.4f %.4f %.4f %.4f %.4f cm %s Do Q' % (gs_name, a, b, c, d, e, f, image_name)).encode()
        raw = page.raw_get('/Contents') if '/Contents' in page else None
        parts = []
        if raw is not None:
            contents = raw.get_object()
            if isinstance(contents, ArrayObject):
                parts = list(contents)
            elif hasattr(raw, 'idnum'):
                parts = [raw]
            else:
                parts = [writer._add_object(contents)]
        before = StreamObject()
        before.set_data(b'q\n')
        after = StreamObject()
        after.set_data(b'\nQ\n' + body + b'\n')
        page[NameObject('/Contents')] = ArrayObject([writer._add_object(before), *parts, writer._add_object(after)])
    for action in metadata_actions:
        _apply_metadata(writer, action)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def _image_xobject(writer, image):
    from pypdf.generic import DictionaryObject, NameObject, NumberObject, StreamObject
    rgba, pw, ph = image['rgba'], image['pw'], image['ph']
    rgb = bytearray(pw * ph * 3)
    rgb[0::3] = rgba[0::4]
    rgb[1::3] = rgba[1::4]
    rgb[2::3] = rgba[2::4]
    alpha = rgba[3::4]
    stream = StreamObject()
    stream.set_data(zlib.compress(bytes(rgb), 6))
    stream.update({
        NameObject('/Type'): NameObject('/XObject'), NameObject('/Subtype'): NameObject('/Image'),
        NameObject('/Width'): NumberObject(pw), NameObject('/Height'): NumberObject(ph),
        NameObject('/ColorSpace'): NameObject('/DeviceRGB'), NameObject('/BitsPerComponent'): NumberObject(8),
        NameObject('/Filter'): NameObject('/FlateDecode'),
    })
    if any(value != 255 for value in alpha):
        mask = StreamObject()
        mask.set_data(zlib.compress(bytes(alpha), 6))
        mask.update({
            NameObject('/Type'): NameObject('/XObject'), NameObject('/Subtype'): NameObject('/Image'),
            NameObject('/Width'): NumberObject(pw), NameObject('/Height'): NumberObject(ph),
            NameObject('/ColorSpace'): NameObject('/DeviceGray'), NameObject('/BitsPerComponent'): NumberObject(8),
            NameObject('/Filter'): NameObject('/FlateDecode'),
        })
        stream[NameObject('/SMask')] = writer._add_object(mask)
    return writer._add_object(stream)


def _apply_metadata(writer, action):
    from pypdf.generic import DictionaryObject, NameObject, TextStringObject
    root = writer._root_object
    if '/Metadata' in root:
        del root['/Metadata']      # the XMP copy would otherwise keep the old values
    if action['mode'] == 'clean':
        writer._info = None
        try:
            writer.metadata = None
        except Exception:
            pass
        info = DictionaryObject()
        info[NameObject('/Producer')] = TextStringObject('FileFlow')
        writer._info = writer._add_object(info)
        return
    names = {'title': '/Title', 'author': '/Author', 'subject': '/Subject', 'keywords': '/Keywords'}
    writer.add_metadata({names[key]: value for key, value in action['fields'].items()})


# ------------------------------------------------------------------ one file

def _with_word_boxes(doc, boxes, words):
    """Match boxes per page: block boxes, plus a box around each found word (from PDFium's
    text search inside that block). A word PDFium cannot find keeps its paragraph's box."""
    out = {index: list(found) for index, found in boxes.items()}
    if not words:
        return out
    with PDFIUM_LOCK:
        document = pe._open_bytes(doc.data)
        try:
            for index, entries in words.items():
                page = document[index]
                textpage = page.get_textpage()
                try:
                    frame = doc.frames[index]
                    cache = {}
                    used = set()
                    for text, page_box, block_box in entries:
                        hits = cache.get(text.lower())
                        if hits is None:
                            hits = []
                            if text:
                                searcher = textpage.search(text, match_case=False, match_whole_word=False)
                                try:
                                    while len(hits) < 2000:
                                        hit = searcher.get_next()
                                        if not hit:
                                            break
                                        start, count = hit
                                        rect = None
                                        for i in range(start, start + count):
                                            box = textpage.get_charbox(i)
                                            if box[2] - box[0] <= 0 and box[3] - box[1] <= 0:
                                                continue
                                            rect = box if rect is None else (min(rect[0], box[0]), min(rect[1], box[1]),
                                                                             max(rect[2], box[2]), max(rect[3], box[3]))
                                        if rect is not None:
                                            hits.append(rect)
                                finally:
                                    close_quietly(searcher)
                            cache[text.lower()] = hits
                        x0, y0, x1, y1 = page_box
                        chosen = None
                        for rect in hits:
                            cx, cy = (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2
                            if rect not in used and x0 - 2 <= cx <= x1 + 2 and y0 - 2 <= cy <= y1 + 2:
                                chosen = rect
                                break
                        if chosen is None:
                            out.setdefault(index, []).append(block_box)
                        else:
                            used.add(chosen)
                            pad = 1.0
                            out.setdefault(index, []).append(_display_box(frame, (chosen[0] - pad, chosen[1] - pad, chosen[2] + pad, chosen[3] + pad)))
                finally:
                    close_quietly(textpage)
                    close_quietly(page)
        finally:
            close_quietly(document)
    return out


def process_bytes(data, recipe, file_name='document', ctx=None, progress=None, cancelled=None, keep_report=False, stage=None):
    """Runs a normalised recipe on PDF bytes. Returns (new bytes, report)."""
    doc = _Doc(data, file_name)
    report = {'pages': doc.count, 'signed': doc.signed, 'matches': 0, 'blocks': 0, 'pagesChanged': 0,
              'overlaps': 0, 'locked': 0, 'perRule': [], 'notes': [], 'overlapPages': [], 'noText': False,
              'fitted': 0, 'skipped': 0, 'rules': len(recipe['rules']), 'steps': len(recipe['actions'])}
    rules, actions = recipe['rules'], recipe['actions']
    result = data
    if rules:
        if doc.editor.problem:
            raise BulkError(doc.editor.problem.rstrip('.').replace('This PDF is', 'it is'))
        def finding(index):
            if progress:
                progress(index)
            if stage:
                stage('find', index + 1, doc.count)
        edits, found = plan_rules(doc, rules, progress=finding, cancelled=cancelled)
        report.update({'matches': found['matches'], 'blocks': found['blocks'], 'pagesChanged': len(found['changed']),
                       'pagesFound': len(found['pages']), 'findOnly': sum(1 for r in rules if r.get('findOnly')),
                       'locked': found['locked'], 'perRule': found['perRule'], 'noText': bool(found['noText'])})
        if keep_report:
            report['_matchBoxes'] = _with_word_boxes(doc, found['boxes'], found['words'])
            report['_changed'] = set(found['changed'])
        if found['problems']:
            report['notes'].append(f"{len(found['problems'])} page(s) could not be read for text")
        if edits:
            from .pdf_blocks import EditError
            try:
                result, built = build_edits(doc, edits, recipe.get('overlap', 'skip'), cancelled=cancelled, stage=stage,
                                            latest=found['latest'])
            except EditError as exc:
                raise BulkError(str(exc).rstrip('.')) from exc
            report['overlaps'] = built['overlaps']
            report['overlapPages'] = built['overlapPages']
            report['fitted'] = built['fitted']
            report['skipped'] = built['skipped']
            if keep_report:
                report['_edits'] = edits
                report['_overlapBoxes'] = built['overlapBoxes']
                report['_skippedBoxes'] = built['skippedBoxes']
                removed = {i: list(b) for i, b in found['latestDeleted'].items()}
                for i, boxes in _with_word_boxes(doc, {}, found['latestWords']).items():
                    removed.setdefault(i, []).extend(boxes)
                latest_boxes = {i: list(b) for i, b in built['latestBoxes'].items()}
                for i in removed:
                    latest_boxes.setdefault(i, [])
                latest_kinds = {i: [['changed', b] for b in boxes] + [['removed', b] for b in removed.get(i, [])]
                                for i, boxes in latest_boxes.items()}
                report['_latest'] = latest_kinds
                report['latestPages'] = [i + 1 for i in sorted(k for k, v in latest_kinds.items() if v)]
    if cancelled and cancelled():
        raise _Cancelled()
    if actions:
        if stage:
            stage('steps', 0, 1)
        stem = Path(file_name).stem
        metadata = [a for a in actions if a['kind'] == 'metadata']
        result, stamps, page_map, notes = run_actions(result, actions, stem, ctx)
        report['notes'].extend(notes)
        result = finish_with_pypdf(result, stamps, page_map, metadata)
        if keep_report:
            report['_pageMap'] = page_map
    return result, report


# ------------------------------------------------------------------ files and folders

def list_pdfs(paths, recursive=True):
    """PDF files from files and folders the user picked: [{path, name, folder, bytes, root}]."""
    seen = set()
    out = []
    skipped = 0
    for raw in paths or []:
        try:
            item = Path(str(raw)).resolve(strict=True)
        except (OSError, RuntimeError):
            skipped += 1
            continue
        if item.is_dir():
            walker = item.rglob('*') if recursive else item.glob('*')
            for child in walker:
                if len(out) >= MAX_FILES:
                    break
                try:
                    if child.suffix.lower() != '.pdf' or not child.is_file():
                        continue
                    if any(part.startswith('.') or part in ('$RECYCLE.BIN', 'node_modules') for part in child.relative_to(item).parts[:-1]):
                        continue
                    key = str(child).lower()
                    if key in seen:
                        continue
                    seen.add(key)
                    out.append(_file_entry(child, item))
                except OSError:
                    skipped += 1
        elif item.suffix.lower() == '.pdf':
            key = str(item).lower()
            if key not in seen:
                seen.add(key)
                out.append(_file_entry(item, None))
        else:
            skipped += 1
    out.sort(key=lambda f: (f['root'] or '', f['path'].lower()))
    return {'files': out, 'skipped': skipped, 'capped': len(out) >= MAX_FILES}


def _file_entry(path, root):
    stat = path.stat()
    relative = str(path.relative_to(root).parent) if root else ''
    return {'path': str(path), 'name': path.name, 'folder': str(path.parent), 'bytes': stat.st_size,
            'root': str(root) if root else '', 'relative': '' if relative == '.' else relative}


def _read(path):
    file = Path(str(path)).resolve(strict=True)
    if not file.is_file():
        raise BulkError('not found')
    if file.stat().st_size > pe.MAX_FILE_BYTES:
        raise BulkError('too large (over 300 MB)')
    return file, file.read_bytes()


def _unique_target(folder, name):
    target = folder / name
    stem, suffix = Path(name).stem, Path(name).suffix or '.pdf'
    number = 2
    while target.exists():
        target = folder / f'{stem} ({number}){suffix}'
        number += 1
    return target


def output_name(pattern, source):
    stem = source.stem
    pattern = str(pattern or '{name}').strip() or '{name}'
    name = pattern.replace('{name}', stem).replace('{date}', _dt.date.today().isoformat())
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', name).strip(' .') or stem
    return name + '.pdf'


def _write_copy(data, source, out_folder, relative, pattern):
    folder = Path(out_folder)
    if relative:
        folder = folder / relative
    folder.mkdir(parents=True, exist_ok=True)
    target = _unique_target(folder, output_name(pattern, source))
    if target.resolve() == source.resolve():
        target = _unique_target(folder, source.stem + ' (edited).pdf')
    handle, temp = tempfile.mkstemp(prefix='.fileflow-', suffix='.pdf', dir=str(folder))
    try:
        with os.fdopen(handle, 'wb') as out:
            out.write(data)
        try:
            os.chmod(temp, 0o644)   # mkstemp makes owner-only files; copies should open like any other
        except OSError:
            pass
        # Never replace a file that appeared in the meantime.
        if target.exists():
            target = _unique_target(folder, target.name)
        os.replace(temp, target)
    finally:
        if os.path.exists(temp):
            try:
                os.remove(temp)
            except OSError:
                pass
    return target


# ------------------------------------------------------------------ jobs

_jobs = {}
_jobs_lock = threading.Lock()


class _Job:
    def __init__(self, kind, files, recipe, output):
        self.id = secrets.token_urlsafe(10)
        self.kind = kind
        self.files = files
        self.recipe = recipe
        self.output = output
        self.results = []
        self.current = None
        self.page = None
        self.state = 'running'
        self.started = time.time()
        self.finished = None
        self.cancel = threading.Event()
        self.error = ''

    def snapshot(self, since=0):
        done = len(self.results)
        totals = {'ok': 0, 'changed': 0, 'unchanged': 0, 'failed': 0, 'matches': 0, 'overlaps': 0, 'written': 0,
                  'skipped': 0, 'fitted': 0}
        for result in self.results:
            if result['status'] == 'failed':
                totals['failed'] += 1
                continue
            totals['ok'] += 1
            totals['matches'] += result.get('matches', 0)
            totals['overlaps'] += result.get('overlaps', 0)
            totals['skipped'] += result.get('skipped', 0)
            totals['fitted'] += result.get('fitted', 0)
            if result.get('changed'):
                totals['changed'] += 1
            else:
                totals['unchanged'] += 1
            if result.get('output'):
                totals['written'] += 1
        return {
            'job': self.id, 'kind': self.kind, 'state': self.state, 'total': len(self.files), 'done': done,
            'current': self.current, 'page': self.page, 'results': self.results[since:], 'since': since,
            'totals': totals, 'elapsed': round((self.finished or time.time()) - self.started, 1),
            'error': self.error, 'output': self.output.get('folder') if self.output else None,
        }


def start_job(kind, files, recipe, output=None):
    recipe = normalise_recipe(recipe)
    files = [f for f in (files or []) if isinstance(f, dict) and f.get('path')]
    if not files:
        raise BulkError('Add some PDF files first.')
    if len(files) > MAX_FILES:
        raise BulkError(f'Please run at most {MAX_FILES} files at a time.')
    if kind == 'run':
        output = dict(output or {})
        folder = str(output.get('folder') or '').strip()
        if not folder:
            raise BulkError('Choose the folder where the edited copies go.')
        path = Path(folder)
        try:
            path.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise BulkError('That output folder cannot be created. Pick another one.') from exc
        if not path.is_dir():
            raise BulkError('Choose a folder for the edited copies.')
        output['folder'] = str(path.resolve())
        output['pattern'] = str(output.get('pattern') or '{name} (edited)')
        output['keepFolders'] = output.get('keepFolders', True) is not False
        output['skipUnchanged'] = bool(output.get('skipUnchanged'))
    job = _Job(kind, files, recipe, output)
    with _jobs_lock:
        _jobs[job.id] = job
        for old in [k for k, v in _jobs.items() if v.state != 'running' and time.time() - (v.finished or 0) > 3600]:
            _jobs.pop(old, None)
    threading.Thread(target=_run_job, args=(job,), daemon=True, name=f'pdf-bulk-{kind}').start()
    return job.snapshot()


def _run_job(job):
    try:
        for number, entry in enumerate(job.files):
            if job.cancel.is_set():
                break
            job.current = entry.get('name') or Path(entry['path']).name
            job.page = None
            job.results.append(_run_one(job, entry, number))
        job.state = 'cancelled' if job.cancel.is_set() else 'done'
    except Exception as exc:  # pragma: no cover - safety net
        job.state = 'failed'
        job.error = f'The run stopped: {exc}'
    finally:
        job.current = None
        job.finished = time.time()


def _run_one(job, entry, number):
    started = time.perf_counter()
    result = {'path': entry['path'], 'name': entry.get('name') or Path(entry['path']).name, 'index': number}
    try:
        source, data = _read(entry['path'])
        new, report = process_bytes(
            data, job.recipe, source.name, ctx={'n': number + 1},
            progress=lambda page: setattr(job, 'page', page + 1), cancelled=job.cancel.is_set)
        changed = new != data
        result.update({k: v for k, v in report.items() if not k.startswith('_')})
        result['status'] = 'ok'
        result['changed'] = changed
        if job.kind == 'run' and (changed or not job.output['skipUnchanged']):
            relative = entry.get('relative') if job.output['keepFolders'] else ''
            target = _write_copy(new, source, job.output['folder'], relative or '', job.output['pattern'])
            result['output'] = str(target)
            result['bytesOut'] = target.stat().st_size
    except _Cancelled:
        result.update({'status': 'failed', 'error': 'stopped'})
    except BulkError as exc:
        result.update({'status': 'failed', 'error': str(exc).rstrip('.')})
    except FileNotFoundError:
        result.update({'status': 'failed', 'error': 'file not found (moved or deleted?)'})
    except PermissionError:
        result.update({'status': 'failed', 'error': 'no permission to read or write it'})
    except Exception as exc:
        result.update({'status': 'failed', 'error': f'could not be processed ({type(exc).__name__}: {exc})'[:240]})
    result['ms'] = round((time.perf_counter() - started) * 1000)
    return result


def job_status(job_id, since=0):
    with _jobs_lock:
        job = _jobs.get(job_id)
    if job is None:
        raise BulkError('That run is no longer available.')
    return job.snapshot(int(since or 0))


def cancel_job(job_id):
    with _jobs_lock:
        job = _jobs.get(job_id)
    if job is not None:
        job.cancel.set()
    return True


# ------------------------------------------------------------------ preview

_preview_cache = OrderedDict()
_preview_lock = threading.Lock()
_preview_building = {}
_preview_status = {'busy': False}


def _cached_run(path, recipe):
    file = Path(str(path)).resolve(strict=True)
    stat = file.stat()
    key = hashlib.sha1(json.dumps([str(file), stat.st_mtime_ns, stat.st_size, recipe], sort_keys=True, default=str).encode()).hexdigest()
    with _preview_lock:
        hit = _preview_cache.get(key)
        if hit is not None:
            _preview_cache.move_to_end(key)
            return hit
        # The scrolling preview asks for many pages at once: only the first call does the work.
        busy = _preview_building.setdefault(key, threading.Lock())
    with busy:
        with _preview_lock:
            hit = _preview_cache.get(key)
            if hit is not None:
                return hit
        def stage(phase, done, total):
            _preview_status.update({'key': key, 'phase': phase, 'done': done, 'total': total, 'file': file.name, 'busy': True})
        try:
            stage('read', 0, 1)
            _source, data = _read(file)
            new, report = process_bytes(data, recipe, file.name, ctx={'n': 1}, keep_report=True, stage=stage)
            entry = {'before': data, 'after': new, 'report': report}
            with _preview_lock:
                _preview_cache[key] = entry
                while len(_preview_cache) > 4:
                    _preview_cache.popitem(last=False)
        finally:
            with _preview_lock:
                _preview_building.pop(key, None)
            if _preview_status.get('key') == key:
                _preview_status.update({'phase': 'done', 'busy': False})
    return entry


def preview_status():
    """What the preview is working on right now, for a progress bar: phase find / apply / steps."""
    return dict(_preview_status)


def _render(data, index, scale):
    with PDFIUM_LOCK:
        document = pe._open_bytes(data)
        try:
            if not 0 <= index < len(document):
                return None
            page = document[index]
            try:
                width, height = page.get_size()
                if width * height * scale * scale > 5_000_000:
                    scale = (5_000_000 / (width * height)) ** 0.5
                bitmap = page.render(scale=scale, may_draw_forms=True)
                try:
                    kind, picture = pe._picture(bitmap)
                    size = (bitmap.width, bitmap.height)
                finally:
                    close_quietly(bitmap)
            finally:
                close_quietly(page)
            count = len(document)
        finally:
            close_quietly(document)
    return {'url': f'data:{kind};base64,' + base64.b64encode(picture).decode('ascii'),
            'width': size[0], 'height': size[1], 'pageWidth': round(width, 2), 'pageHeight': round(height, 2),
            'count': count}


def preview(path, recipe, page=0, scale=1.0):
    """Before and after pictures of one page, with boxes around what matched and what overlaps."""
    scale = _float(scale, 1.0, 0.2, 3.0)
    raw = dict(recipe or {})
    if not [r for r in raw.get('rules') or [] if isinstance(r, dict) and not r.get('off')] and \
            not [a for a in raw.get('actions') or [] if isinstance(a, dict) and not a.get('off')]:
        # Nothing to do yet: just the page as it is.
        _file, data = _read(path)
        before = _render(data, int(_float(page, 0, 0)), scale)
        if before is None:
            raise BulkError('That page does not exist.')
        return {'page': int(_float(page, 0, 0)), 'pages': before['count'], 'before': before, 'after': before,
                'deleted': False, 'afterPage': int(_float(page, 0, 0)), 'matches': [], 'overlaps': [], 'skipped': [],
                'matchedPages': [], 'report': None, 'empty': True}
    recipe = normalise_recipe(recipe)
    entry = _cached_run(path, recipe)
    report = entry['report']
    index = int(_float(page, 0, 0))
    before = _render(entry['before'], index, scale)
    if before is None:
        raise BulkError('That page does not exist.')
    page_map = report.get('_pageMap')
    after_index = index if page_map is None else page_map.get(index)
    after = _render(entry['after'], after_index, scale) if after_index is not None else None
    public = {k: v for k, v in report.items() if not k.startswith('_')}
    matched_pages = sorted((report.get('_matchBoxes') or {}).keys())
    return {
        'page': index, 'pages': report['pages'], 'before': before, 'after': after, 'deleted': after_index is None,
        'afterPage': after_index, 'matches': (report.get('_matchBoxes') or {}).get(index, []),
        'changed': index in (report.get('_changed') or ()),
        'overlaps': (report.get('_overlapBoxes') or {}).get(index, []),
        'skipped': (report.get('_skippedBoxes') or {}).get(index, []), 'matchedPages': [p + 1 for p in matched_pages],
        'latest': (report.get('_latest') or {}).get(index, []),
        'report': public,
    }


# ------------------------------------------------------------------ style finder

def inventory(paths, limit_files=MAX_INVENTORY_FILES, limit_pages=MAX_INVENTORY_PAGES):
    """The text styles used in some files: what a rule can look for, most used first."""
    styles = {}
    fonts_seen = {}
    files_done = 0
    problems = []
    for raw in (paths or [])[:limit_files]:
        try:
            _file, data = _read(raw)
            doc = _Doc(data, Path(str(raw)).name)
            if doc.editor.problem:
                problems.append({'name': Path(str(raw)).name, 'error': doc.editor.problem.rstrip('.')})
                continue
        except BulkError as exc:
            problems.append({'name': Path(str(raw)).name, 'error': str(exc)})
            continue
        except Exception as exc:
            problems.append({'name': Path(str(raw)).name, 'error': type(exc).__name__})
            continue
        files_done += 1
        for index in range(min(doc.count, limit_pages)):
            info = doc.page_blocks(index)
            if info is None or info.problem:
                continue
            for block in info.blocks:
                for span in block['spans']:
                    text = span['text'].strip()
                    if not text:
                        continue
                    font = info.fonts.get(span.get('font')) or {}
                    family = font.get('family') or font.get('name') or 'Unknown font'
                    fonts_seen[family] = fonts_seen.get(family, 0) + len(text)
                    key = (family, round(float(span.get('size') or 0) * 2) / 2, bool(span.get('bold')),
                           bool(span.get('italic')), (span.get('color') or '#000000').lower())
                    entry = styles.get(key)
                    if entry is None:
                        entry = styles[key] = {'font': family, 'size': key[1], 'bold': key[2], 'italic': key[3],
                                               'color': key[4], 'chars': 0, 'items': 0, 'files': set(), 'samples': [],
                                               'lines': {'single': 0, 'multi': 0}, 'top': 0, 'bottom': 0}
                    entry['chars'] += len(text)
                    entry['items'] += 1
                    entry['files'].add(files_done)
                    entry['lines']['single' if block['lines'] == 1 else 'multi'] += 1
                    cy = block['box'][1] + block['box'][3] / 2
                    if cy <= 2.5 * CM:
                        entry['top'] += 1
                    elif cy >= info.frame.height - 2.5 * CM:
                        entry['bottom'] += 1
                    sample = ' '.join(text.split())[:60]
                    if len(entry['samples']) < 3 and sample not in entry['samples']:
                        entry['samples'].append(sample)
    out = []
    for entry in styles.values():
        entry['files'] = len(entry['files'])
        role = 'text'
        if entry['top'] >= entry['items'] * 0.6:
            role = 'page header'
        elif entry['bottom'] >= entry['items'] * 0.6:
            role = 'page footer'
        elif entry['lines']['single'] >= entry['items'] * 0.8 and (entry['bold'] or entry['size'] >= 13):
            role = 'heading'
        entry['role'] = role
        del entry['lines']
        out.append(entry)
    out.sort(key=lambda e: -e['chars'])
    fonts = sorted(fonts_seen, key=lambda f: -fonts_seen[f])
    sizes = sorted({e['size'] for e in out})
    return {'styles': out[:80], 'fonts': fonts, 'sizes': sizes, 'files': files_done, 'problems': problems}


# ------------------------------------------------------------------ PDF Editor: select similar

def similar(session_id, page_index, element_id, keys=None, existing=None):
    """Everything in the open PDF that looks like one text element (same font, size, colour...)."""
    find = _find_like(session_id, page_index, element_id, keys, existing)
    return _editor_matches(session_id, find, existing)


def _session_doc(session):
    doc = getattr(session, 'bulk_doc', None)
    if doc is None:
        doc = _Doc.__new__(_Doc)
        doc.data = session.data
        doc.name = session.path.name
        doc.signed = False
        doc.frames = [pe._frame_for(session, i) for i in range(len(session.document))]
        doc._editor = pe._doc_editor(session)
        session.bulk_doc = doc
    return doc


def _find_like(session_id, page_index, element_id, keys, existing):
    session = pe._session(session_id)
    with session.edit_lock:
        doc = _session_doc(session)
        info = doc.page_blocks(int(page_index))
    if info is None:
        raise BulkError('This page could not be read.')
    block = next((b for b in info.blocks if b['id'] == element_id), None)
    if block is None:
        raise BulkError('Pick a piece of text first.')
    current = (existing or {}).get(str(page_index), {})
    change = current.get(element_id) if isinstance(current, dict) else None
    spans = (change or {}).get('spans') or block['spans']
    main = max(spans, key=lambda s: len(s['text'].strip()) or 0)
    font = info.fonts.get(main.get('font')) or {}
    keys = set(keys or ('font', 'size', 'color', 'bold', 'italic'))
    find = {'text': '', 'font': (font.get('family') or font.get('name') or '') if 'font' in keys else '',
            'size': {'op': 'eq', 'value': main.get('size')} if 'size' in keys else None,
            'color': main.get('color') if 'color' in keys else None,
            'bold': bool(main.get('bold')) if 'bold' in keys else None,
            'italic': bool(main.get('italic')) if 'italic' in keys else None,
            'lines': ('single' if block['lines'] == 1 else 'multi') if 'shape' in keys else 'any',
            'area': 'any'}
    normal = normalise_find(find)
    return normal


def _existing_by_index(existing):
    out = {}
    for key, value in (existing or {}).items():
        try:
            index = int(key)
        except (TypeError, ValueError):
            continue
        if isinstance(value, dict):
            value = list(value.values())
        out[index] = [v for v in (value or []) if isinstance(v, dict)]
    return out


def _editor_matches(session_id, find, existing):
    session = pe._session(session_id)
    with session.edit_lock:
        doc = _session_doc(session)
        rule = {'find': find, 'act': {'color': '#000000'}}
        by_index = _existing_by_index(existing)
        found = {}
        total = 0
        for index in range(doc.count):
            info = doc.page_blocks(index)
            if info is None or info.problem:
                continue
            changes = {e.get('id'): e for e in by_index.get(index, [])}
            for block in info.blocks:
                change = changes.get(block['id'])
                if change and change.get('delete'):
                    continue
                view = dict(block, spans=(change or {}).get('spans') or block['spans'])
                ranges = match_block(view, find, info.fonts, info.frame.width, info.frame.height, _text_pattern(find))
                if ranges and not block['locked']:
                    found.setdefault(str(index), []).append(block['id'])
                    total += 1
    return {'find': find, 'count': total, 'pages': len(found), 'matches': found}


def similar_apply(session_id, find, act, existing=None):
    """Edits for every similar element (merged with the user's own changes), per page index."""
    session = pe._session(session_id)
    rule = {'find': normalise_find(find), 'act': normalise_act(act)}
    if not rule['act']:
        raise BulkError('Choose what to change.')
    with session.edit_lock:
        doc = _session_doc(session)
        edits, report = plan_rules(doc, [rule], existing=_existing_by_index(existing))
        # Grown text keeps its top in place; where that runs into something, try growing
        # upward or from the middle instead (like Bulk Edit), then report what still overlaps.
        from .pdf_blocks import FontPool
        pool = FontPool()
        fitted, overlaps, overlap_ids = 0, 0, {}
        for index, page_edits in edits.items():
            info = doc.page_blocks(index)
            if info is None or not page_edits:
                continue
            frame = doc.frames[index]
            try:
                doc.editor.build_page(index, page_edits, frame, pool)
            except Exception:   # the real save reports its own errors
                continue
            flagged = _page_overlaps(info, page_edits)
            first = set(flagged)
            tried = {}
            for anchor in ANCHORS:
                candidates = [e for e in page_edits if e['id'] in flagged and e.get('spans') is not None]
                if not candidates:
                    break
                for edit in candidates:
                    tried.setdefault(edit['id'], edit.get('anchor'))
                    edit['anchor'] = anchor
                doc.editor.build_page(index, page_edits, frame, pool)
                flagged = _page_overlaps(info, page_edits)
            for edit in page_edits:
                if edit['id'] in flagged and edit['id'] in tried:
                    if tried[edit['id']] is None:
                        edit.pop('anchor', None)
                    else:
                        edit['anchor'] = tried[edit['id']]
            fitted += len(first - set(flagged))
            if flagged:
                overlaps += len(flagged)
                overlap_ids[str(index)] = sorted(flagged)
    out = {str(index): list(page_edits) for index, page_edits in edits.items()}
    return {'edits': out, 'count': report['blocks'], 'locked': report['locked'],
            'fitted': fitted, 'overlaps': overlaps, 'overlapIds': overlap_ids}
