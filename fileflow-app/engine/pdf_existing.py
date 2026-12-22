"""Finds and edits what is already drawn on a PDF page.

`read_page` walks the page's drawing instructions (with pdf_content) while
keeping track of position, colours, fonts and so on, and records every
item that gets drawn: text runs, shapes, pictures, groups. Text runs are
then joined into lines and paragraphs so the user can edit a paragraph the
way they would in Word.

`apply_page` rewrites only the instructions of the items the user changed.
Everything else on the page stays byte-for-byte the same.
"""

from __future__ import annotations

import math

from . import pdf_content as C
from .pdf_content import Name, op as make_op
from .pdf_fonts import FontInfo, _get, _num, _obj

IDENTITY = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


# ------------------------------------------------------------------ matrices

def mul(a, b):
    """a then b (PDF row-vector convention)."""
    return (
        a[0] * b[0] + a[1] * b[2], a[0] * b[1] + a[1] * b[3],
        a[2] * b[0] + a[3] * b[2], a[2] * b[1] + a[3] * b[3],
        a[4] * b[0] + a[5] * b[2] + b[4], a[4] * b[1] + a[5] * b[3] + b[5],
    )


def inverse(m):
    det = m[0] * m[3] - m[1] * m[2]
    if abs(det) < 1e-12:
        return None
    a, b, c, d = m[3] / det, -m[1] / det, -m[2] / det, m[0] / det
    return (a, b, c, d, -(m[4] * a + m[5] * c), -(m[4] * b + m[5] * d))


def apply(m, x, y):
    return (x * m[0] + y * m[2] + m[4], x * m[1] + y * m[3] + m[5])


def vec(m, x, y):
    return (x * m[0] + y * m[2], x * m[1] + y * m[3])


def translate(dx, dy):
    return (1.0, 0.0, 0.0, 1.0, dx, dy)


def matrix_scale(m) -> float:
    return math.sqrt(abs(m[0] * m[3] - m[1] * m[2])) or 0.0


def bbox_of(points):
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return (min(xs), min(ys), max(xs), max(ys))


def bbox_intersect(a, b):
    if a is None:
        return b
    if b is None:
        return a
    return (max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3]))


def bbox_inside(inner, outer, tol=1.0) -> bool:
    if outer is None:
        return True
    return (inner[0] >= outer[0] - tol and inner[1] >= outer[1] - tol
            and inner[2] <= outer[2] + tol and inner[3] <= outer[3] + tol)


def rect_matrix(src, dst):
    """Affine map taking box src (x0,y0,x1,y1) onto box dst."""
    sw = (src[2] - src[0]) or 1e-9
    sh = (src[3] - src[1]) or 1e-9
    sx = (dst[2] - dst[0]) / sw
    sy = (dst[3] - dst[1]) / sh
    return (sx, 0.0, 0.0, sy, dst[0] - src[0] * sx, dst[1] - src[1] * sy)


# ------------------------------------------------------------------ colours

def _clamp01(v):
    return 0.0 if v < 0 else 1.0 if v > 1 else v


def cmyk_to_rgb(c, m, y, k):
    return ((1 - c) * (1 - k), (1 - m) * (1 - k), (1 - y) * (1 - k))


def rgb_hex(rgb) -> str | None:
    if rgb is None:
        return None
    return '#%02x%02x%02x' % tuple(int(round(_clamp01(v) * 255)) for v in rgb)


def hex_rgb(value: str):
    value = (value or '').lstrip('#')
    if len(value) == 3:
        value = ''.join(ch * 2 for ch in value)
    if len(value) != 6:
        raise ValueError('bad colour')
    return tuple(int(value[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def color_ops(rgb, stroke=False) -> bytes:
    r, g, b = (round(_clamp01(v), 4) for v in rgb)
    return make_op('RG' if stroke else 'rg', r, g, b)


# ------------------------------------------------------------------ state

class GState:
    __slots__ = ('ctm', 'fill_raw', 'stroke_raw', 'fill_rgb', 'stroke_rgb', 'fill_space', 'stroke_space',
                 'lw', 'lw_raw', 'style_raw', 'font_name', 'font', 'size', 'tc', 'tw', 'tz', 'tl', 'tr', 'ts',
                 'clip', 'alpha')

    def __init__(self):
        self.ctm = IDENTITY
        self.fill_raw = []
        self.stroke_raw = []
        self.fill_rgb = (0.0, 0.0, 0.0)
        self.stroke_rgb = (0.0, 0.0, 0.0)
        self.fill_space = 'DeviceGray'
        self.stroke_space = 'DeviceGray'
        self.lw = 1.0
        self.lw_raw = None
        self.style_raw = []  # raw w/J/j/M/d/ri/i/gs operations, in order
        self.font_name = None
        self.font = None
        self.size = 0.0
        self.tc = 0.0
        self.tw = 0.0
        self.tz = 100.0
        self.tl = 0.0
        self.tr = 0
        self.ts = 0.0
        self.clip = None
        self.alpha = 1.0

    def copy(self):
        other = GState.__new__(GState)
        for key in GState.__slots__:
            value = getattr(self, key)
            setattr(other, key, list(value) if isinstance(value, list) else value)
        return other


class Run:
    """One text-showing operation."""

    def __init__(self):
        self.index = 0
        self.op_index = 0
        self.op = None
        self.glyphs = []  # (Glyph, x0, x1) in text-space units along the baseline
        self.font = None
        self.font_name = None
        self.size = 0.0
        self.tc = self.tw = self.ts = 0.0
        self.tz = 100.0
        self.tr = 0
        self.tm = IDENTITY
        self.tlm = IDENTITY
        self.tm_after = IDENTITY
        self.tlm_after = IDENTITY
        self.advance = 0.0
        self.ctm = IDENTITY
        self.state = None
        self.marked = ()
        self.locked = ''
        self.in_bt = None

    # Geometry in page space.
    def frame(self):
        m = mul(self.tm, self.ctm)
        return m

    def setup(self):
        m = mul(self.tm, self.ctm)
        th = self.tz / 100.0
        ux, uy = vec(m, 1.0, 0.0)
        vx, vy = vec(m, 0.0, 1.0)
        self.x_scale = math.hypot(ux, uy) or 1e-9
        self.y_scale = math.hypot(vx, vy) or 1e-9
        self.u = (ux / self.x_scale, uy / self.x_scale)
        self.v = (vx / self.y_scale, vy / self.y_scale)
        self.origin = apply(m, 0.0, self.ts)
        self.page_size = abs(self.size) * self.y_scale
        self.length = self.advance * self.x_scale
        asc = (self.font.ascent if self.font else 800) / 1000.0
        desc = (self.font.descent if self.font else -200) / 1000.0
        self.asc = asc * self.page_size
        self.desc = desc * self.page_size
        self.angle = math.degrees(math.atan2(self.u[1], self.u[0]))
        self.skew = (self.u[0] * self.v[0] + self.u[1] * self.v[1])
        self.th = th
        ox, oy = self.origin
        corners = []
        for a in (0.0, self.length):
            for b in (self.desc, self.asc):
                corners.append((ox + a * self.u[0] + b * self.v[0], oy + a * self.u[1] + b * self.v[1]))
        self.bbox = bbox_of(corners)

    @property
    def text(self):
        return ''.join(g.text for g, _x0, _x1 in self.glyphs)


class Item:
    """A non-text item: path, image, group (form) or shading."""

    def __init__(self, kind):
        self.kind = kind
        self.index = 0
        self.first_op = 0
        self.last_op = 0
        self.paint_op = None
        self.clip_op = None
        self.bbox = None
        self.state = None
        self.ctm = IDENTITY
        self.marked = ()
        self.locked = ''
        self.extra = {}


class PageScan:
    def __init__(self):
        self.data = b''
        self.ops = []
        self.runs: list[Run] = []
        self.items: list[Item] = []
        self.objects = []  # runs and items in drawing order
        self.fonts: dict[str, FontInfo] = {}
        self.problem = ''


class FontCache:
    """FontInfo objects shared by every page of one document (keyed by object id)."""

    def __init__(self):
        self.fonts = {}

    def get(self, font_ref, font_dict, name):
        key = None
        if hasattr(font_ref, 'idnum'):
            key = (font_ref.idnum, font_ref.generation)
        else:
            key = ('direct', id(font_dict))
        info = self.fonts.get(key)
        if info is None:
            info = FontInfo(font_dict, key)
            self.fonts[key] = info
        return info


def _resource(resources, kind, name):
    group = _get(resources, '/' + kind)
    if group is None:
        return None, None
    try:
        ref = group.get('/' + name)
    except Exception:
        return None, None
    return ref, (_obj(ref) if ref is not None else None)


PATH_OPS = {'m', 'l', 'c', 'v', 'y', 'h', 're'}
PAINT_OPS = {'S', 's', 'f', 'F', 'f*', 'B', 'B*', 'b', 'b*', 'n'}
SHOW_OPS = {'Tj', 'TJ', "'", '"'}


def _space_rgb(space_name, resources):
    """Returns ('gray'|'rgb'|'cmyk'|None) for a colour space name."""
    if space_name in ('DeviceGray', 'G', 'CalGray'):
        return 'gray'
    if space_name in ('DeviceRGB', 'RGB', 'CalRGB'):
        return 'rgb'
    if space_name in ('DeviceCMYK', 'CMYK'):
        return 'cmyk'
    if space_name == 'Pattern':
        return None
    _ref, cs = _resource(resources, 'ColorSpace', space_name)
    if cs is None:
        return None
    try:
        if isinstance(cs, list):
            family = str(_obj(cs[0]))[1:]
            if family == 'ICCBased':
                n = int(_num(_get(_obj(cs[1]), '/N'), 3))
                return {1: 'gray', 3: 'rgb', 4: 'cmyk'}.get(n)
            if family in ('CalRGB', 'Lab'):
                return 'rgb' if family == 'CalRGB' else None
            if family == 'CalGray':
                return 'gray'
            return None
        return _space_rgb(str(cs)[1:], None)
    except Exception:
        return None


def _to_rgb(kind, values):
    try:
        values = [float(v) for v in values if isinstance(v, (int, float)) and not isinstance(v, bool)]
    except (TypeError, ValueError):
        return None
    if kind == 'gray' and len(values) >= 1:
        return (values[0],) * 3
    if kind == 'rgb' and len(values) >= 3:
        return tuple(values[:3])
    if kind == 'cmyk' and len(values) >= 4:
        return cmyk_to_rgb(*values[:4])
    return None


def read_page(page, fonts: FontCache) -> PageScan:
    """Scans one pypdf page object."""
    scan = PageScan()
    contents = page.get('/Contents')
    contents = _obj(contents) if contents is not None else None
    parts = []
    if isinstance(contents, list):
        for item in contents:
            obj = _obj(item)
            try:
                parts.append(obj.get_data())
            except Exception:
                continue
    elif contents is not None:
        try:
            parts.append(contents.get_data())
        except Exception:
            parts = []
    scan.data = b'\n'.join(parts)
    resources = _get(page, '/Resources')
    try:
        scan.ops = C.parse(scan.data)
    except C.ContentError as exc:
        scan.problem = f'page drawing could not be read ({exc})'
        scan.ops = []
        return scan
    _interpret(scan, resources, fonts)
    return scan


def _interpret(scan: PageScan, resources, fonts: FontCache):
    ops = scan.ops
    gs = GState()
    stack = []
    tm = tlm = IDENTITY
    in_bt = False
    bt_index = None
    path_start = None
    path_points = []
    current = None
    clip_pending = None
    marked = []
    count = 0
    font_cache_local = {}

    def font_for(name):
        if name in font_cache_local:
            return font_cache_local[name]
        ref, d = _resource(resources, 'Font', name)
        info = fonts.get(ref, d, name) if d is not None else None
        font_cache_local[name] = info
        if info is not None:
            scan.fonts[name] = info
        return info

    for i, o in enumerate(ops):
        name = o.op
        args = o.operands
        try:
            if name in PATH_OPS:
                if path_start is None:
                    path_start = i
                    path_points = []
                    current = None
                if name == 'm' and len(args) >= 2:
                    current = (float(args[0]), float(args[1]))
                    path_points.append(current)
                elif name == 'l' and len(args) >= 2:
                    current = (float(args[0]), float(args[1]))
                    path_points.append(current)
                elif name == 'c' and len(args) >= 6:
                    path_points.extend(_bezier_points(current, args[0:2], args[2:4], args[4:6]))
                    current = (float(args[4]), float(args[5]))
                elif name == 'v' and len(args) >= 4:
                    path_points.extend(_bezier_points(current, current, args[0:2], args[2:4]))
                    current = (float(args[2]), float(args[3]))
                elif name == 'y' and len(args) >= 4:
                    path_points.extend(_bezier_points(current, args[0:2], args[2:4], args[2:4]))
                    current = (float(args[2]), float(args[3]))
                elif name == 're' and len(args) >= 4:
                    x, y, w, h = (float(v) for v in args[:4])
                    path_points.extend([(x, y), (x + w, y), (x + w, y + h), (x, y + h)])
                    current = (x, y)
                continue
            if name in ('W', 'W*'):
                clip_pending = i
                continue
            if name in PAINT_OPS:
                if path_start is not None and path_points:
                    page_pts = [apply(gs.ctm, x, y) for x, y in path_points]
                    box = bbox_of(page_pts)
                else:
                    box = None
                if name != 'n' and path_start is not None:
                    item = Item('path')
                    item.first_op = path_start
                    item.last_op = i
                    item.paint_op = name
                    item.clip_op = clip_pending
                    item.state = gs.copy()
                    item.ctm = gs.ctm
                    item.marked = tuple(marked)
                    if box is not None:
                        lw = gs.lw * (matrix_scale(gs.ctm) or 1.0)
                        strokes = name in ('S', 's', 'B', 'B*', 'b', 'b*')
                        pad = lw / 2 if strokes else 0.0
                        item.bbox = (box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad)
                    else:
                        item.bbox = None
                        item.locked = 'empty shape'
                    item.extra['points'] = len(path_points)
                    item.index = count
                    count += 1
                    scan.items.append(item)
                    scan.objects.append(item)
                if clip_pending is not None and box is not None:
                    gs.clip = bbox_intersect(gs.clip, box)
                path_start = None
                path_points = []
                clip_pending = None
                continue
            if name == 'q':
                stack.append(gs.copy())
                continue
            if name == 'Q':
                if stack:
                    gs = stack.pop()
                continue
            if name == 'cm' and len(args) >= 6:
                gs.ctm = mul(tuple(float(v) for v in args[:6]), gs.ctm)
                continue
            if name in ('w', 'J', 'j', 'M', 'd', 'ri', 'i', 'gs'):
                raw = scan.data[o.start:o.end]
                gs.style_raw.append(raw)
                if name == 'w' and args:
                    gs.lw = float(args[0])
                    gs.lw_raw = raw
                elif name == 'gs' and args:
                    _ref, ext = _resource(resources, 'ExtGState', str(args[0]))
                    if ext is not None:
                        lw = _get(ext, '/LW')
                        if lw is not None:
                            gs.lw = _num(lw, gs.lw)
                            gs.lw_raw = make_op('w', gs.lw)
                        ca = _get(ext, '/ca')
                        if ca is not None:
                            gs.alpha = _num(ca, 1.0)
                        font = _get(ext, '/Font')
                        if font is not None:
                            gs.font = None
                continue
            if name in ('g', 'rg', 'k', 'G', 'RG', 'K', 'cs', 'CS', 'sc', 'scn', 'SC', 'SCN'):
                raw = scan.data[o.start:o.end]
                stroke = name in ('G', 'RG', 'K', 'CS', 'SC', 'SCN')
                if name in ('g', 'G'):
                    kind, space = 'gray', 'DeviceGray'
                elif name in ('rg', 'RG'):
                    kind, space = 'rgb', 'DeviceRGB'
                elif name in ('k', 'K'):
                    kind, space = 'cmyk', 'DeviceCMYK'
                else:
                    kind, space = None, None
                if name in ('cs', 'CS'):
                    space = str(args[0]) if args else 'DeviceGray'
                    kind = _space_rgb(space, resources)
                    initial = {'gray': (0.0, 0.0, 0.0), 'rgb': (0.0, 0.0, 0.0), 'cmyk': (0.0, 0.0, 0.0)}.get(kind)
                    if stroke:
                        gs.stroke_raw = [raw]
                        gs.stroke_space = space
                        gs.stroke_rgb = initial
                    else:
                        gs.fill_raw = [raw]
                        gs.fill_space = space
                        gs.fill_rgb = initial
                    continue
                if name in ('sc', 'scn', 'SC', 'SCN'):
                    space = gs.stroke_space if stroke else gs.fill_space
                    kind = _space_rgb(space, resources)
                    rgb = _to_rgb(kind, args) if kind else None
                    if stroke:
                        gs.stroke_raw = gs.stroke_raw[:1] + [raw] if gs.stroke_raw and gs.stroke_raw[0].rstrip().endswith(b'CS') else [raw]
                        gs.stroke_rgb = rgb
                    else:
                        gs.fill_raw = gs.fill_raw[:1] + [raw] if gs.fill_raw and gs.fill_raw[0].rstrip().endswith(b'cs') else [raw]
                        gs.fill_rgb = rgb
                    continue
                rgb = _to_rgb(kind, args)
                if stroke:
                    gs.stroke_raw = [raw]
                    gs.stroke_space = space
                    gs.stroke_rgb = rgb
                else:
                    gs.fill_raw = [raw]
                    gs.fill_space = space
                    gs.fill_rgb = rgb
                continue
            if name == 'BT':
                in_bt = True
                bt_index = i
                tm = tlm = IDENTITY
                continue
            if name == 'ET':
                in_bt = False
                continue
            if name == 'Tf' and len(args) >= 2:
                gs.font_name = str(args[0])
                gs.font = font_for(gs.font_name)
                gs.size = float(args[1])
                continue
            if name == 'Tc' and args:
                gs.tc = float(args[0])
                continue
            if name == 'Tw' and args:
                gs.tw = float(args[0])
                continue
            if name == 'Tz' and args:
                gs.tz = float(args[0])
                continue
            if name == 'TL' and args:
                gs.tl = float(args[0])
                continue
            if name == 'Tr' and args:
                gs.tr = int(args[0])
                continue
            if name == 'Ts' and args:
                gs.ts = float(args[0])
                continue
            if name == 'Td' and len(args) >= 2:
                tlm = mul(translate(float(args[0]), float(args[1])), tlm)
                tm = tlm
                continue
            if name == 'TD' and len(args) >= 2:
                gs.tl = -float(args[1])
                tlm = mul(translate(float(args[0]), float(args[1])), tlm)
                tm = tlm
                continue
            if name == 'Tm' and len(args) >= 6:
                tlm = tm = tuple(float(v) for v in args[:6])
                continue
            if name == 'T*':
                tlm = mul(translate(0.0, -gs.tl), tlm)
                tm = tlm
                continue
            if name in SHOW_OPS:
                if name in ("'", '"'):
                    if name == '"' and len(args) >= 3:
                        gs.tw = float(args[0])
                        gs.tc = float(args[1])
                    tlm = mul(translate(0.0, -gs.tl), tlm)
                    tm = tlm
                run = Run()
                run.op_index = i
                run.op = name
                run.font = gs.font
                run.font_name = gs.font_name
                run.size = gs.size
                run.tc, run.tw, run.tz, run.tr, run.ts = gs.tc, gs.tw, gs.tz, gs.tr, gs.ts
                run.tm = tm
                run.tlm = tlm
                run.ctm = gs.ctm
                run.state = gs.copy()
                run.marked = tuple(marked)
                run.in_bt = bt_index
                tx = _show(run, args, name)
                tm = mul(translate(tx, 0.0), tm)
                run.advance = tx
                run.tm_after = tm
                run.tlm_after = tlm
                if run.font is None:
                    run.locked = 'missing font'
                elif run.font.problem:
                    run.locked = run.font.problem
                elif run.tr >= 4:
                    run.locked = 'text used as a clipping mask'
                elif run.size == 0 or run.tz == 0:
                    run.locked = 'zero-size text'
                run.setup()
                if run.tr == 3:
                    run.locked = run.locked or 'invisible text (scanned page text layer)'
                if run.tr >= 4:
                    gs.clip = bbox_intersect(gs.clip, run.bbox)
                run.index = count
                count += 1
                scan.runs.append(run)
                scan.objects.append(run)
                continue
            if name == 'Do' and args:
                ref, xobj = _resource(resources, 'XObject', str(args[0]))
                subtype = str(_get(xobj, '/Subtype', '')) if xobj is not None else ''
                item = Item('image' if subtype == '/Image' else 'group' if subtype == '/Form' else 'unknown')
                item.first_op = item.last_op = i
                item.state = gs.copy()
                item.ctm = gs.ctm
                item.marked = tuple(marked)
                item.extra['name'] = str(args[0])
                if item.kind == 'image':
                    item.bbox = bbox_of([apply(gs.ctm, x, y) for x, y in ((0, 0), (1, 0), (1, 1), (0, 1))])
                    item.extra['pixels'] = (int(_num(_get(xobj, '/Width'), 0)), int(_num(_get(xobj, '/Height'), 0)))
                    item.extra['mask'] = bool(_get(xobj, '/ImageMask', False))
                elif item.kind == 'group':
                    box = _get(xobj, '/BBox')
                    matrix = _get(xobj, '/Matrix')
                    try:
                        fm = tuple(_num(v) for v in matrix) if matrix is not None else IDENTITY
                        x0, y0, x1, y1 = (_num(v) for v in box)
                        m = mul(fm, gs.ctm)
                        item.bbox = bbox_of([apply(m, x, y) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))])
                    except Exception:
                        item.bbox = None
                    item.bbox = bbox_intersect(item.bbox, gs.clip) if item.bbox else gs.clip
                else:
                    item.locked = 'unknown item'
                if item.bbox is None:
                    item.locked = item.locked or 'empty item'
                elif item.bbox[2] - item.bbox[0] < 0.01 and item.bbox[3] - item.bbox[1] < 0.01:
                    item.locked = 'empty item'
                item.index = count
                count += 1
                scan.items.append(item)
                scan.objects.append(item)
                continue
            if name == 'BI':
                item = Item('image')
                item.first_op = item.last_op = i
                item.state = gs.copy()
                item.ctm = gs.ctm
                item.marked = tuple(marked)
                item.extra['inline'] = True
                item.bbox = bbox_of([apply(gs.ctm, x, y) for x, y in ((0, 0), (1, 0), (1, 1), (0, 1))])
                head = args[0] if args else {}
                item.extra['pixels'] = (int(_num(head.get('W', head.get('Width', 0)))), int(_num(head.get('H', head.get('Height', 0)))))
                item.index = count
                count += 1
                scan.items.append(item)
                scan.objects.append(item)
                continue
            if name == 'sh':
                item = Item('shading')
                item.first_op = item.last_op = i
                item.state = gs.copy()
                item.ctm = gs.ctm
                item.marked = tuple(marked)
                item.bbox = gs.clip
                item.extra['name'] = str(args[0]) if args else ''
                if item.bbox is None:
                    item.locked = 'background fill'
                item.index = count
                count += 1
                scan.items.append(item)
                scan.objects.append(item)
                continue
            if name in ('BMC', 'BDC'):
                tag = str(args[0]) if args else ''
                props = args[1] if len(args) > 1 else None
                optional = tag == 'OC'
                marked.append((tag, optional))
                continue
            if name == 'EMC':
                if marked:
                    marked.pop()
                continue
        except (ValueError, TypeError, IndexError, ZeroDivisionError):
            continue


def _bezier_points(p0, p1, p2, p3):
    """Points along a curve (for a tight box)."""
    if p0 is None:
        p0 = (float(p1[0]), float(p1[1]))
    x0, y0 = p0
    x1, y1 = float(p1[0]), float(p1[1])
    x2, y2 = float(p2[0]), float(p2[1])
    x3, y3 = float(p3[0]), float(p3[1])
    out = []
    for k in range(1, 9):
        t = k / 8.0
        mt = 1 - t
        a, b, c, d = mt * mt * mt, 3 * mt * mt * t, 3 * mt * t * t, t * t * t
        out.append((a * x0 + b * x1 + c * x2 + d * x3, a * y0 + b * y1 + c * y2 + d * y3))
    return out


def _show(run: Run, args, name) -> float:
    """Decodes a show operation; returns the horizontal advance in text space."""
    font = run.font
    fs = run.size
    th = run.tz / 100.0
    tx = 0.0
    items = []
    if name == 'TJ':
        items = args[0] if args and isinstance(args[0], list) else []
    elif name == '"':
        items = [args[2]] if len(args) >= 3 else []
    else:
        items = [args[0]] if args else []
    glyphs = []
    for item in items:
        if isinstance(item, bytes):
            if font is None:
                continue
            for g in font.decode(item):
                w = (g.width / 1000.0) * fs
                if font.kind == 'type3':
                    w = (g.width / 1000.0) * fs
                step = (w + run.tc + (run.tw if g.space else 0.0)) * th
                glyphs.append((g, tx, tx + w * th))
                tx += step
        elif isinstance(item, (int, float)) and not isinstance(item, bool):
            adjust = -float(item) / 1000.0 * fs * th
            tx += adjust
    run.glyphs = glyphs
    return tx
