"""Put entities on layers by what they are: frame, title block, tables, text, line styles."""
from __future__ import annotations

from collections import defaultdict

AXIS_TOL = 0.15      # mm off horizontal/vertical still counts as straight
SNAP = 0.3           # mm grid for matching spans and joints
FRAME_LEN = 0.5      # frame lines run at least this share of the drawing
FRAME_BAND = 0.03    # frame lines sit within this share of the drawing edge
EXTENT_SHARE = 0.1   # lines shorter than this share of the longest don't set the drawing's extent
TITLE_STRIP = (0.05, 0.35)  # a title column/row starts this far in from the frame edge
REPEATS = 3          # equal spans needed before lines count as table rows/columns

LAYERS = {
    "BORDER": 7, "TITLE_BLOCK": 7, "TITLE_BLOCK_TEXT": 7, "TABLES": 7, "TABLE_TEXT": 7,
    "LINES": 7, "CENTER_LINES": 7, "HIDDEN_LINES": 7, "TEXT": 7, "REVISION_CLOUDS": 1,
    "LINE_NUMBERS": 7, "TAGS": 7, "NOTES": 7, "DIMENSIONS": 7,
}
TEXT_KINDS = ("LINE_NUMBERS", "TAGS", "NOTES")  # text sorted by what it says; a layer standard without them treats them as TEXT
CLOUD_MIN_BUMPS = 4        # scallops in a row
CLOUD_BUMP_MM = (1.2, 9.0) # length of one scallop
CLOUD_CUSP_DEG = 45        # turn where two scallops meet
CLOUD_BULGE = 1.12         # a scallop's path is this much longer than its chord
CLOUD_JOIN = 0.4           # mm: scallop ends this close meet
CLOUD_MIN_RUN = 8          # scallops joined end to end
CLOUD_MIN_MM = 25          # length of the run


def _box(points):
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def _inside(inner, outer, pad=0.5):
    return (inner[0] >= outer[0] - pad and inner[1] >= outer[1] - pad
            and inner[2] <= outer[2] + pad and inner[3] <= outer[3] + pad)


def _snap(v):
    return round(v / SNAP)


def _segments(entity):
    """Axis-aligned pieces of a straight polyline: [('h'|'v', fixed, lo, hi)]."""
    pts = [(p[0], p[1]) for p in entity.get_points("xy")]
    if entity.closed and len(pts) > 2:
        pts.append(pts[0])
    segs = []
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if abs(y1 - y0) <= AXIS_TOL and abs(x1 - x0) > AXIS_TOL:
            segs.append(("h", (y0 + y1) / 2, min(x0, x1), max(x0, x1)))
        elif abs(x1 - x0) <= AXIS_TOL and abs(y1 - y0) > AXIS_TOL:
            segs.append(("v", (x0 + x1) / 2, min(y0, y1), max(y0, y1)))
        else:
            return []
    return segs


class _Strip:
    """A thin filled bar drawn in place of a line (common for table borders)."""
    closed = False

    def __init__(self, hatch, box):
        self.entity = hatch
        x0, y0, x1, y1 = box
        if x1 - x0 >= y1 - y0:
            yc = (y0 + y1) / 2
            self.points = [(x0, yc), (x1, yc)]
        else:
            xc = (x0 + x1) / 2
            self.points = [(xc, y0), (xc, y1)]

    def get_points(self, _fmt="xy"):
        return self.points


def _strips(msp, fill_layer):
    from ezdxf import bbox
    out = []
    for e in msp:
        if e.dxftype() != "HATCH" or e.dxf.layer != fill_layer:
            continue
        ext = bbox.extents([e], fast=True)
        if not ext.has_data:
            continue
        w, h = ext.size.x, ext.size.y
        if min(w, h) <= 0.8 and max(w, h) >= 3.0:
            out.append(_Strip(e, (ext.extmin.x, ext.extmin.y, ext.extmax.x, ext.extmax.y)))
    return out


class _Groups:
    def __init__(self, n):
        self.parent = list(range(n))

    def find(self, i):
        while self.parent[i] != i:
            self.parent[i] = self.parent[self.parent[i]]
            i = self.parent[i]
        return i

    def join(self, a, b):
        self.parent[self.find(a)] = self.find(b)


def _dash_layer(doc, entity):
    lt = entity.dxf.get("linetype", "BYLAYER")
    if not lt.startswith("PDF_DASH"):
        return None
    try:
        pattern = doc.linetypes.get(lt).dxf.description.split()[2:]
    except Exception:
        return "HIDDEN_LINES"
    return "CENTER_LINES" if len(pattern) >= 4 else "HIDDEN_LINES"


def _title_zone(lines, segs, boxes, frame, tables, border):
    """Title column (full-height divider near the right), title row, or the bottom-right table."""
    fw, fh = frame[2] - frame[0], frame[3] - frame[1]
    if fw <= 0 or fh <= 0:
        return None
    lo, hi = TITLE_STRIP
    best = None
    for e in lines:
        if id(e) in border:
            continue
        for kind, fixed, a, b in segs[id(e)]:
            if kind == "v" and b - a >= 0.9 * fh and lo * fw <= frame[2] - fixed <= hi * fw:
                zone = (fixed, frame[1], frame[2], frame[3])
                if best is None or zone[0] < best[0]:
                    best = zone
    if best:
        return best
    for e in lines:
        if id(e) in border:
            continue
        for kind, fixed, a, b in segs[id(e)]:
            if kind == "h" and b - a >= 0.9 * fw and lo * fh <= fixed - frame[1] <= hi * fh:
                zone = (frame[0], frame[1], frame[2], fixed)
                if best is None or zone[3] > best[3]:
                    best = zone
    if best:
        return best
    corner = [t for t in tables if t[1] - frame[1] <= 0.04 * fh and frame[2] - t[2] <= 0.04 * fw]
    return max(corner, key=lambda t: (t[2] - t[0]) * (t[3] - t[1])) if corner else None


def is_cloud(points):
    """A revision cloud: a run of equal scallops, each a bulging curve, meeting at sharp cusps."""
    import math
    pts = [(p[0], p[1]) for p in points]
    if len(pts) < 3 * CLOUD_MIN_BUMPS:
        return False
    steps = [(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:]) if (b[0] - a[0]) or (b[1] - a[1])]
    if len(steps) < 3 * CLOUD_MIN_BUMPS:
        return False
    cusps = [0]
    for i in range(1, len(steps)):
        (ax, ay), (bx, by) = steps[i - 1], steps[i]
        turn = abs(math.degrees(math.atan2(ax * by - ay * bx, ax * bx + ay * by)))
        if turn >= CLOUD_CUSP_DEG:
            cusps.append(i)
    cusps.append(len(steps))
    bumps = 0
    lengths = []
    for a, b in zip(cusps, cusps[1:]):
        if b - a < 2:
            continue
        path = sum(math.hypot(*steps[k]) for k in range(a, b))
        sx = sum(steps[k][0] for k in range(a, b))
        sy = sum(steps[k][1] for k in range(a, b))
        chord = math.hypot(sx, sy)
        if CLOUD_BUMP_MM[0] <= chord <= CLOUD_BUMP_MM[1] and path >= CLOUD_BULGE * chord:
            bumps += 1
            lengths.append(chord)
    if bumps < CLOUD_MIN_BUMPS:
        return False
    lengths.sort()
    middle = lengths[len(lengths) // 2]
    return sum(1 for x in lengths if 0.5 * middle <= x <= 2.0 * middle) >= 0.7 * len(lengths)


def _scallop(e):
    """End points of one scallop of a cloud (a short bulging curve), or None."""
    import math
    if e.dxftype() == "ARC":
        r = e.dxf.radius
        sweep = (e.dxf.end_angle - e.dxf.start_angle) % 360
        if CLOUD_BUMP_MM[0] / 2 <= r <= CLOUD_BUMP_MM[1] / 2 and 60 <= sweep <= 300:
            return (e.start_point.x, e.start_point.y), (e.end_point.x, e.end_point.y)
        return None
    if e.dxftype() != "LWPOLYLINE" or e.closed:
        return None
    pts = [(p[0], p[1]) for p in e.get_points("xy")]
    if len(pts) < 3:
        return None
    chord = math.dist(pts[0], pts[-1])
    path = sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))
    if CLOUD_BUMP_MM[0] <= chord <= CLOUD_BUMP_MM[1] and path >= CLOUD_BULGE * chord:
        return pts[0], pts[-1]
    return None


def cloud_pieces(entities):
    """Scallops joined end to end in runs of several: the pieces of revision clouds."""
    ends = {}
    for e in entities:
        got = _scallop(e)
        if got:
            ends[id(e)] = (e, got)
    if not ends:
        return set()
    keys = list(ends)
    groups = _Groups(len(keys))
    spot = defaultdict(list)
    for n, k in enumerate(keys):
        for x, y in ends[k][1]:
            spot[(round(x / CLOUD_JOIN), round(y / CLOUD_JOIN))].append(n)
    for (gx, gy), members in spot.items():
        near = [m for dx in (-1, 0, 1) for dy in (-1, 0, 1) for m in spot.get((gx + dx, gy + dy), [])]
        for m in near:
            groups.join(members[0], m)
    import math
    chords = defaultdict(list)
    for n, k in enumerate(keys):
        a, b = ends[k][1]
        chords[groups.find(n)].append(math.dist(a, b))
    good = set()
    for root, sizes in chords.items():
        if len(sizes) < CLOUD_MIN_RUN or sum(sizes) < CLOUD_MIN_MM:
            continue
        sizes = sorted(sizes)
        middle = sizes[len(sizes) // 2]
        # a cloud's scallops are all about one size; bolt heads and weld marks are not
        if sum(1 for x in sizes if 0.6 * middle <= x <= 1.6 * middle) >= 0.75 * len(sizes):
            good.add(root)
    return {keys[n] for n in range(len(keys)) if groups.find(n) in good}


def assign_layers(doc, msp, geometry_layer="GEOMETRY", text_layer="TEXT", fill_layer="FILLS"):
    for name, aci in LAYERS.items():
        if name not in doc.layers:
            doc.layers.add(name, color=aci)

    lines = [e for e in msp if e.dxftype() == "LWPOLYLINE" and e.dxf.layer == geometry_layer]
    lines += _strips(msp, fill_layer)
    others = [e for e in msp if e.dxftype() in ("CIRCLE", "ARC") and e.dxf.layer == geometry_layer]
    texts = [e for e in msp if e.dxftype() == "TEXT" and e.dxf.layer == text_layer]
    if not lines:
        for e in texts:
            e.dxf.layer = "TEXT"
        return {}

    boxes = {id(e): _box([(p[0], p[1]) for p in e.get_points("xy")]) for e in lines}
    # specks at the paper's edge on a scan would stretch the drawing past its frame: measure it by lines of some length
    sizes = {k: max(b[2] - b[0], b[3] - b[1]) for k, b in boxes.items()}
    longest = max(sizes.values())
    allb = [b for k, b in boxes.items() if sizes[k] >= EXTENT_SHARE * longest] or list(boxes.values())
    ext = (min(b[0] for b in allb), min(b[1] for b in allb), max(b[2] for b in allb), max(b[3] for b in allb))
    w, h = ext[2] - ext[0], ext[3] - ext[1]
    segs = {id(e): _segments(e) for e in lines}

    # frame: long straight lines close to the drawing's edges
    border = set()
    found = set()
    inner = list(ext)
    for e in lines:
        for kind, fixed, lo, hi in segs[id(e)]:
            if kind == "h" and hi - lo >= FRAME_LEN * w and (fixed - ext[1] <= FRAME_BAND * h or ext[3] - fixed <= FRAME_BAND * h):
                border.add(id(e))
                if fixed - ext[1] <= FRAME_BAND * h:
                    inner[1] = max(inner[1], fixed)
                    found.add(1)
                else:
                    inner[3] = min(inner[3], fixed)
                    found.add(3)
            if kind == "v" and hi - lo >= FRAME_LEN * h and (fixed - ext[0] <= FRAME_BAND * w or ext[2] - fixed <= FRAME_BAND * w):
                border.add(id(e))
                if fixed - ext[0] <= FRAME_BAND * w:
                    inner[0] = max(inner[0], fixed)
                    found.add(0)
                else:
                    inner[2] = min(inner[2], fixed)
                    found.add(2)
    frame = tuple(inner)
    has_frame = len(found) == 4
    if not has_frame:
        frame = ext

    def in_margin(b):
        return has_frame and (b[2] <= frame[0] + 0.3 or b[0] >= frame[2] - 0.3
                              or b[3] <= frame[1] + 0.3 or b[1] >= frame[3] - 0.3)

    for e in lines:
        if id(e) not in border and in_margin(boxes[id(e)]):
            border.add(id(e))

    # tables: straight lines whose spans repeat (rows of equal width, columns of equal height)
    straight = [e for e in lines if id(e) not in border and segs[id(e)]]
    spans = defaultdict(int)
    for e in straight:
        for kind, _f, lo, hi in segs[id(e)]:
            spans[(kind, _snap(lo), _snap(hi))] += 1
    grid = [e for e in straight
            if any(spans[(k, _snap(lo), _snap(hi))] >= REPEATS for k, _f, lo, hi in segs[id(e)])]

    groups = _Groups(len(grid))
    cells = defaultdict(list)
    for i, e in enumerate(grid):
        b = boxes[id(e)]
        for cx in range(_snap(b[0]) // 20, _snap(b[2]) // 20 + 1):
            for cy in range(_snap(b[1]) // 20, _snap(b[3]) // 20 + 1):
                cells[(cx, cy)].append(i)
    for members in cells.values():
        for a in members:
            ba = boxes[id(grid[a])]
            for b_i in members:
                if b_i <= a:
                    continue
                bb = boxes[id(grid[b_i])]
                if ba[0] <= bb[2] + SNAP and bb[0] <= ba[2] + SNAP and ba[1] <= bb[3] + SNAP and bb[1] <= ba[3] + SNAP:
                    groups.join(a, b_i)
    regions = defaultdict(list)
    for i, e in enumerate(grid):
        regions[groups.find(i)].append(e)
    text_points = [(e.dxf.insert.x, e.dxf.insert.y) for e in texts]

    def texts_in(b):
        return sum(1 for x, y in text_points if b[0] <= x <= b[2] and b[1] <= y <= b[3])

    tables = []
    for members in regions.values():
        if len(members) < 2 * REPEATS:
            continue
        b = _box([pt for e in members for pt in (boxes[id(e)][:2], boxes[id(e)][2:])])
        # a table holds text; repeated lines without text are drawing content
        if texts_in(b) >= max(3, 0.1 * len(members)):
            tables.append(b)

    title = _title_zone(lines, segs, boxes, frame, tables, border)
    if title:
        tables = [t for t in tables if not _inside(t, title)]

    clouds = cloud_pieces([e for e in lines if not isinstance(e, _Strip)] + others)
    counts = defaultdict(int)
    for e in lines:
        b = boxes[id(e)]
        if id(e) in border:
            layer = "BORDER"
        elif title and _inside(b, title):
            layer = "TITLE_BLOCK"
        elif segs[id(e)] and any(_inside(b, t) for t in tables):
            layer = "TABLES"
        elif isinstance(e, _Strip):
            continue
        elif id(e) in clouds or is_cloud(e.get_points("xy")):
            layer = "REVISION_CLOUDS"
        else:
            layer = _dash_layer(doc, e) or "LINES"
        target = e.entity if isinstance(e, _Strip) else e
        target.dxf.layer = layer
        counts[layer] += 1
    for e in others:
        e.dxf.layer = "REVISION_CLOUDS" if id(e) in clouds else _dash_layer(doc, e) or "LINES"
        counts[e.dxf.layer] += 1
    plain = []
    for e in texts:
        p = e.dxf.insert
        b = (p.x, p.y, p.x, p.y)
        if in_margin(b):
            layer = "BORDER"
        elif title and _inside(b, title):
            layer = "TITLE_BLOCK_TEXT"
        elif any(_inside(b, t) for t in tables):
            layer = "TABLE_TEXT"
        else:
            layer = "TEXT"
            plain.append(e)
        e.dxf.layer = layer
        counts[layer] += 1
    for e, layer in sort_text(plain).items():
        e.dxf.layer = layer
        counts["TEXT"] -= 1
        counts[layer] += 1
    return dict(counts)


def notes_to_mtext(doc):
    """Each numbered note, with the lines that carry on under it, becomes one MTEXT with the same line breaks.
    Returns how many notes were joined."""
    from .understand import NOTE_ITEM_RE
    msp = doc.modelspace()
    lines = [e for e in msp.query('TEXT[layer=="NOTES"]') if abs(e.dxf.get("rotation", 0)) < 1]
    if not lines:
        return 0
    columns = defaultdict(list)
    for e in lines:
        columns[round(e.dxf.insert.x / 25)].append(e)
    made = 0
    for col in columns.values():
        col.sort(key=lambda e: -e.dxf.insert.y)
        notes, current = [], []
        for e in col:
            words = " ".join(e.dxf.text.split())
            starts = bool(NOTE_ITEM_RE.match(words))
            gap = current and current[-1].dxf.insert.y - e.dxf.insert.y > 2.2 * max(e.dxf.height, current[-1].dxf.height)
            if starts or gap or not current:
                if current:
                    notes.append(current)
                current = [e]
            else:
                current.append(e)
        if current:
            notes.append(current)
        for note in notes:
            if len(note) < 2:
                continue
            first = note[0]
            h = first.dxf.height
            rows = [" ".join(e.dxf.text.split()) for e in note]
            # every line break starts a paragraph, so the lines under the number are set in from the left
            hang = (min(e.dxf.insert.x for e in note[1:]) - first.dxf.insert.x) / h
            if hang > 0.2:
                text = rows[0] + f"\\P\\pi0,l{hang:.3f};" + "\\P".join(rows[1:])
            else:
                text = "\\P".join(rows)
            m = msp.add_mtext(text, dxfattribs={"layer": "NOTES", "char_height": h, "style": first.dxf.get("style", "Standard")})
            m.dxf.insert = (first.dxf.insert.x, first.dxf.insert.y + h)
            m.dxf.attachment_point = 1
            m.dxf.width = max(0.8 * e.dxf.height * len(e.dxf.text) for e in note) * 1.1
            spacing = (first.dxf.insert.y - note[-1].dxf.insert.y) / max(len(note) - 1, 1)
            m.dxf.line_spacing_factor = max(0.25, min(4.0, spacing / (1.666 * h)))
            for attr in ("true_color", "color"):
                if first.dxf.hasattr(attr):
                    m.dxf.set(attr, first.dxf.get(attr))
            for e in note:
                msp.delete_entity(e)
            made += 1
    return made


def _words(e):
    return " ".join((e.dxf.text if e.dxftype() == "TEXT" else e.plain_text()).split())


def sort_text(texts):
    """{entity: layer} for drawing text that is a line number, an equipment tag or part of the notes."""
    from .understand import EQUIP_RE, LINE_RE, NOTE_ITEM_RE
    out = {}
    items = []
    for e in texts:
        try:
            words = _words(e)
        except Exception:
            continue
        if LINE_RE.match(words):
            out[e] = "LINE_NUMBERS"
        elif EQUIP_RE.match(words):
            out[e] = "TAGS"
        else:
            m = NOTE_ITEM_RE.match(words)
            if m and len(words) >= 15 and len(m.group(2).split()) >= 2 and abs(e.dxf.get("rotation", 0)) < 1:
                items.append(e)
    if len(items) < 2:
        return out
    # the notes: numbered items standing in one column, the lines that carry on under them, and the NOTES heading
    columns = defaultdict(list)
    for e in items:
        columns[round(e.dxf.insert.x / 2)].append(e)
    for col in columns.values():
        if len(col) < 2:
            continue
        h = max(e.dxf.get("height", 0) or e.dxf.get("char_height", 0) or 2.5 for e in col)
        x0 = min(e.dxf.insert.x for e in col)
        top = max(e.dxf.insert.y for e in col) + 3 * h
        bottom = min(e.dxf.insert.y for e in col) - 4 * h
        right = max(e.dxf.insert.x + 0.8 * h * len(_words(e)) for e in col) + 5 * h
        for e in texts:
            p = e.dxf.insert
            if e in out or abs(e.dxf.get("rotation", 0)) >= 1:
                continue
            if x0 - h <= p.x <= right and bottom <= p.y <= top:
                words = _words(e)
                if e in col or words.upper().rstrip(":") in ("NOTES", "NOTE", "GENERAL NOTES") or p.x >= x0 + 0.5 * h:
                    out[e] = "NOTES"
    return out
