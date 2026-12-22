"""Check a DXF for drafting faults, fix the safe ones, and list the rest for the drafter."""
from __future__ import annotations

import itertools
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import ezdxf
from ezdxf import disassemble
from ezdxf.fonts import fonts
from shapely import STRtree
from shapely.affinity import rotate as shp_rotate
from shapely.affinity import translate as shp_translate
from shapely.geometry import LineString, Polygon, box
from shapely.ops import polygonize, unary_union

FIXED_TEXT_LAYERS = {"TITLE_BLOCK_TEXT", "TABLE_TEXT", "BORDER"}
MARK_MIN_TEXT = 6
SCHEMATIC_TAGS = 20
TINY_RATIO = 0.35
TITLE_RATIO = 1.4
MOVE_MAX = 2.5
SNAP = 0.05
ZONE_COLS = "12345678"
ZONE_ROWS = "ABCDEF"
NOTE_RE = re.compile(r"^\s*(\d{1,3})\s*(?:[.)]\s*|-\s+)\S")
NOTE_MIN_LEN = 15
PATH_RE = re.compile(r"[A-Za-z]:\\|\\\\|\.(dgn|dwg|dxf|pdf|pid)\b", re.I)
_FONT = []


@dataclass
class Finding:
    kind: str
    title: str
    guide: str
    where: tuple            # x, y of the marker
    box: tuple = ()         # x0, y0, x1, y1 to zoom to
    fixed: bool = False
    count: int = 1
    detail: str = ""
    zone: str = ""
    was: tuple = ()         # where it was before the fix
    said: str = ""          # the same finding in a checker's words
    rank: str = ""
    fix: dict = None        # a change the checker can approve: {handle, old, new, label}


@dataclass
class Label:
    entity: object
    text: str
    x: float
    y: float
    w: float
    h: float
    angle: float
    layer: str
    poly: object = None
    core: object = None
    was: tuple = ()


@dataclass
class Result:
    findings: list = field(default_factory=list)
    stats: dict = field(default_factory=dict)
    frame: tuple = None
    extents: tuple = None
    summary: str = ""
    facts: dict = None


def text_width(text, height, factor=1.0):
    if not _FONT:
        _FONT.append(fonts.make_font("arial.ttf", 1.0, 1.0))
    return _FONT[0].text_width(text) * height * factor


def label_boxes(x, y, w, h, angle):
    """Whole text box, and its core: the middle of the letters, where a crossing line really hurts."""
    whole = box(x, y, x + w, y + h)
    core = box(x + 0.04 * w, y + 0.22 * h, x + 0.96 * w, y + 0.8 * h)
    if angle:
        whole = shp_rotate(whole, angle, origin=(x, y))
        core = shp_rotate(core, angle, origin=(x, y))
    return whole, core


# a reviewer's comments sit on top of the sheet; they are not part of the drawing being checked
NOT_DRAWING = {"PDF_COMMENTS"}


def _with_attribs(msp):
    """Every entity, and the tag attributes of every block insert, which read like text."""
    for e in msp:
        yield e
        if e.dxftype() == "INSERT":
            # hidden attributes hold data, not text drawn on the sheet
            yield from (a for a in e.attribs if not a.is_invisible)


def _with_block_parts(msp):
    """Every entity, with each block insert opened into the pieces it draws."""
    for e in msp:
        if e.dxftype() != "INSERT":
            yield e
            continue
        try:
            for part in e.virtual_entities():
                if part.dxftype() not in ("ATTDEF",):
                    yield part
        except Exception:
            continue


def read_labels(msp, hidden):
    from .profiles import drawn_layer
    out = []
    for e in _with_attribs(msp):
        kind = e.dxftype()
        if kind not in ("TEXT", "MTEXT", "ATTRIB") or e.dxf.layer.upper() in hidden or drawn_layer(e).upper() in NOT_DRAWING:
            continue
        try:
            if kind in ("TEXT", "ATTRIB"):
                s = e.dxf.text.strip()
                h = e.dxf.height
                factor = e.dxf.get("width", 1.0) or 1.0
                ang = e.dxf.get("rotation", 0.0)
                p = e.dxf.insert
                x, y = p.x, p.y
            else:
                s = e.plain_text().strip()
                h = e.dxf.char_height
                m = re.search(r"\\W([0-9.]+);", e.text)
                factor = float(m.group(1)) if m else 1.0
                d = e.dxf.get("text_direction", None)
                ang = math.degrees(math.atan2(d.y, d.x)) if d is not None else e.dxf.get("rotation", 0.0)
                p = e.dxf.insert
                x, y = p.x, p.y
        except Exception:
            continue
        if not s or "\n" in s or h <= 0:
            out.append(Label(e, s, 0, 0, 0, 0, 0, drawn_layer(e))) if not s else None
            continue
        w = text_width(s, h, factor)
        lab = Label(e, s, x, y, w, h, ang % 360, drawn_layer(e))
        lab.poly, lab.core = label_boxes(x, y, w, h, lab.angle)
        out.append(lab)
    return out


def read_lines(msp, hidden):
    """(entity, points) for everything drawn as a line."""
    from .profiles import drawn_layer
    out = []
    for e in _with_block_parts(msp):
        kind = e.dxftype()
        if kind in ("TEXT", "MTEXT", "HATCH", "IMAGE", "INSERT", "ATTDEF", "ATTRIB", "POINT"):
            continue
        if e.dxf.get("layer", "0").upper() in hidden or drawn_layer(e).upper() in NOT_DRAWING:
            continue
        try:
            prim = disassemble.make_primitive(e, max_flattening_distance=0.1)
            if prim.path is None:
                continue
            pts = [(v.x, v.y) for v in prim.path.flattening(0.1)]
        except Exception:
            continue
        out.append((e, pts))
    return out


def find_frame(lines):
    """Inner rectangle of the sheet frame, or None. Long straight lines near all four edges."""
    pts = [p for _e, ps in lines for p in ps]
    if not pts:
        return None, None
    x0, y0 = min(p[0] for p in pts), min(p[1] for p in pts)
    x1, y1 = max(p[0] for p in pts), max(p[1] for p in pts)
    w, h = x1 - x0, y1 - y0
    if w <= 0 or h <= 0:
        return None, (x0, y0, x1, y1)
    left, right, low, top = [], [], [], []
    for _e, ps in lines:
        for (ax, ay), (bx, by) in zip(ps, ps[1:]):
            if abs(ay - by) < 0.2 and abs(bx - ax) >= 0.5 * w:
                (low if ay - y0 < 0.06 * h else top if y1 - ay < 0.06 * h else []).append(ay)
            elif abs(ax - bx) < 0.2 and abs(by - ay) >= 0.5 * h:
                (left if ax - x0 < 0.06 * w else right if x1 - ax < 0.06 * w else []).append(ax)
    if not (left and right and low and top):
        return None, (x0, y0, x1, y1)
    return (max(left), max(low), min(right), min(top)), (x0, y0, x1, y1)


def zone_name(x, y, area):
    x0, y0, x1, y1 = area
    c = min(len(ZONE_COLS) - 1, max(0, int((x - x0) / max(x1 - x0, 1e-6) * len(ZONE_COLS))))
    r = min(len(ZONE_ROWS) - 1, max(0, int((y1 - y) / max(y1 - y0, 1e-6) * len(ZONE_ROWS))))
    return f"{ZONE_ROWS[r]}{ZONE_COLS[c]}"


def geometry_key(kind, pts, layer_free=True):
    k = tuple((round(p[0] / SNAP), round(p[1] / SNAP)) for p in pts)
    return (kind, min(k, tuple(reversed(k))))


def group_by_zone(items, area):
    """items: [(x, y, payload)] -> {zone: [payload]} with the zone's centre."""
    zones = defaultdict(list)
    for x, y, payload in items:
        zones[zone_name(x, y, area)].append((x, y, payload))
    return zones


def _centre(points):
    return (sum(p[0] for p in points) / len(points), sum(p[1] for p in points) / len(points))


def _zone_box(points, pad=3.0):
    return (min(p[0] for p in points) - pad, min(p[1] for p in points) - pad,
            max(p[0] for p in points) + pad, max(p[1] for p in points) + pad)


def find_stacked_groups(groups, labels, lines, area, msp, res, fix):
    """DGN: a copy is a whole element or cell repeated in place. Neighbouring cells sharing an edge are not copies."""
    parts = defaultdict(list)
    for e, pts in lines:
        if id(e) in groups and len(pts) >= 2:
            parts[groups[id(e)]].append((e, e.dxf.layer, geometry_key("LINE", pts), pts[0]))
    for lab in labels:
        if id(lab.entity) in groups and lab.text:
            parts[groups[id(lab.entity)]].append((lab.entity, lab.layer, (lab.text, round(lab.x / 0.5), round(lab.y / 0.5), round(lab.angle)), (lab.x, lab.y)))
    seen, removed = {}, []
    for gid, items in parts.items():
        key = tuple(sorted((layer, str(k)) for _e, layer, k, _p in items))
        if key in seen:
            removed.append(items)
        else:
            seen[key] = gid
    zones = group_by_zone([(items[0][3][0], items[0][3][1], items) for items in removed], area)
    for zone, found in zones.items():
        pts = [(x, y) for x, y, _i in found]
        res.findings.append(Finding(
            "duplicates", f"{len(found)} stacked duplicate{'s' if len(found) > 1 else ''}",
            "The same item was drawn twice in the same place. Removed the extra copies." if fix
            else "The same item is drawn twice in the same place. Delete the extra copies.",
            _centre(pts), _zone_box(pts), fixed=fix, count=len(found), zone=zone))
    if fix:
        gone = {id(item[0]) for items in removed for item in items}
        for items in removed:
            for item in items:
                msp.delete_entity(item[0])
        lines[:] = [(e, p) for e, p in lines if id(e) not in gone]
        labels[:] = [lab for lab in labels if id(lab.entity) not in gone]
    return len(removed)


def find_duplicates(labels, lines, area, msp, res, fix):
    seen, removed = {}, []
    for e, pts in lines:
        if len(pts) < 2:
            continue
        key = geometry_key(e.dxftype(), pts)
        if key in seen:
            removed.append((e, pts[0]))
        else:
            seen[key] = e
    seen_text = {}
    for lab in labels:
        if not lab.text:
            continue
        key = (lab.text, round(lab.x / 0.5), round(lab.y / 0.5), round(lab.angle))
        if key in seen_text:
            removed.append((lab.entity, (lab.x, lab.y)))
            lab.text = ""
        else:
            seen_text[key] = lab
    if removed:
        pts = [p for _e, p in removed]
        res.findings.append(Finding(
            "duplicates", f"{len(removed)} stacked duplicate{'s' if len(removed) > 1 else ''}",
            "The same item was drawn twice in the same place. Removed the extra copies." if fix
            else "The same item is drawn twice in the same place. Delete the extra copies.",
            _centre(pts), (), fixed=fix, count=len(removed), zone="whole sheet"))
    if fix:
        gone = {id(e) for e, _p in removed}
        for e, _p in removed:
            msp.delete_entity(e)
        lines[:] = [(e, p) for e, p in lines if id(e) not in gone]
        labels[:] = [lab for lab in labels if id(lab.entity) not in gone]
    return len(removed)


def find_empties(labels, lines, area, msp, res, fix):
    bad = []
    for lab in labels:
        if not lab.text.strip():
            bad.append((lab.entity, (lab.x, lab.y)))
    for e, pts in lines:
        length = sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))
        if length < 0.01:
            bad.append((e, pts[0] if pts else (area[0], area[1])))
    if bad:
        pts = [p for _e, p in bad]
        res.findings.append(Finding(
            "empties", f"{len(bad)} empty text or zero-length item{'s' if len(bad) > 1 else ''}",
            "These draw nothing and only clutter the file. Removed." if fix else "These draw nothing. Delete them.",
            _centre(pts), (), fixed=fix, count=len(bad), zone="whole sheet"))
    if fix:
        gone = {id(e) for e, _p in bad}
        for e, _p in bad:
            msp.delete_entity(e)
        lines[:] = [(e, p) for e, p in lines if id(e) not in gone]
        labels[:] = [lab for lab in labels if id(lab.entity) not in gone]


def clash_index(labels, lines):
    geoms, owners = [], []
    for e, pts in lines:
        if len(pts) >= 2:
            geoms.append(LineString(pts))
            owners.append(e)
    return (STRtree(geoms) if geoms else None), geoms, owners


def line_hits(core, h, tree, geoms):
    """Lines that cross the letters of a label; glyph-sized strokes and box edges don't count."""
    if tree is None:
        return []
    hits = []
    near = core.buffer(1.5 * h)
    for i in tree.query(core):
        g = geoms[i]
        # strokes of drawn lettering stay inside the text box; a real line runs on past it
        if g.length < 2.0 * h or near.contains(g):
            continue
        piece = g.intersection(core)
        if not piece.is_empty and piece.length >= 0.5 * h:
            hits.append(i)
    return hits


def text_hits(lab, others, tree):
    out = []
    for i in tree.query(lab.poly):
        other = others[i]
        if other is lab or not other.text or other.text == lab.text:
            continue
        area = lab.poly.intersection(other.poly).area
        if area > 0.2 * min(lab.poly.area, other.poly.area):
            out.append(other)
    return out


def free_spot(lab, line_tree, line_geoms, text_tree, others):
    """Nearest place within a short reach where the label touches nothing; further than that it stops reading against its item."""
    a = math.radians(lab.angle)
    ux, uy, vx, vy = math.cos(a), math.sin(a), -math.sin(a), math.cos(a)
    h = lab.h
    best = None
    for dv in (0.9, -0.9, 1.3, -1.3, 1.8, -1.8, 2.4, -2.4, 3.0, -3.0, 0.0):
        for du in (0.0, 0.5, -0.5, 1.5, -1.5, 3.0, -3.0):
            if dv == 0.0 and du == 0.0:
                continue
            dx, dy = (du * ux + dv * vx) * h, (du * uy + dv * vy) * h
            whole, core = label_boxes(lab.x + dx, lab.y + dy, lab.w, h, lab.angle)
            if line_hits(core, h, line_tree, line_geoms):
                continue
            if line_tree is not None and any(
                    line_geoms[i].intersects(whole) and line_geoms[i].length >= 2.0 * h for i in line_tree.query(whole)):
                continue
            if any(others[i] is not lab and others[i].text and others[i].poly.intersects(whole)
                   for i in text_tree.query(whole)):
                continue
            d = math.hypot(dx, dy)
            if d > MOVE_MAX * h:
                continue
            if best is None or d < best[0]:
                best = (d, dx, dy)
    return best


# wire tags are written along their wire, and a loop number sits under the line across its bubble
ON_LINE_BY_DESIGN = re.compile(r"^\d{3}-\d{3}-[A-Z]{1,4}-\d+[A-Z]?$|^\d{4,6}\s*[A-Z]?$|^MATCH\s*LINE|^FOR CONT|SEE DWG")


def find_clashes(labels, lines, area, res, fix):
    live = [lab for lab in labels if lab.poly is not None and lab.text]
    if not live:
        return
    line_tree, line_geoms, _owners = clash_index(labels, lines)
    text_tree = STRtree([lab.poly for lab in live])
    on_lines, on_text = [], []
    # a shrunken pasted copy has its own finding: its specks aren't labels to tidy
    usual = sorted(lab.h for lab in live)[len(live) // 2]
    x0, y0, x1, y1 = area
    in_marks = {id(lab) for _e, _s, inner in revision_marks(labels, lines, usual) for lab in inner}
    for lab in live:
        c = lab.poly.centroid
        if id(lab) in in_marks:
            continue
        # sheet titles run across the line work on purpose; lettering off the sheet has its own finding
        if not TINY_RATIO * usual <= lab.h <= TITLE_RATIO * usual or not (x0 <= c.x <= x1 and y0 <= c.y <= y1):
            continue
        hit_l = line_hits(lab.core, lab.h, line_tree, line_geoms)
        hit_t = text_hits(lab, live, text_tree)
        if hit_l and is_enclosed(lab, line_tree, line_geoms):
            hit_l = False
        if hit_l and (lab.layer in FIXED_TEXT_LAYERS or ON_LINE_BY_DESIGN.match(" ".join(lab.text.split()))):
            hit_l = False
        if hit_l:
            on_lines.append(lab)
        if hit_t:
            on_text.append((lab, hit_t))
    moved, stuck = [], []
    paired = set()
    candidates = [(lab, "line") for lab in on_lines]
    for lab, hits in on_text:
        for other in hits:
            pair = frozenset((id(lab), id(other)))
            if pair in paired:
                break
            paired.add(pair)
            candidates.append((lab, "text"))
            break
    done = set()
    for lab, why in candidates:
        if id(lab) in done:
            continue
        done.add(id(lab))
        movable = fix and lab.layer not in FIXED_TEXT_LAYERS
        spot = free_spot(lab, line_tree, line_geoms, text_tree, live) if movable else None
        if spot:
            _d, dx, dy = spot
            lab.was = lab.poly.bounds
            ins = lab.entity.dxf.insert
            lab.entity.dxf.insert = (ins.x + dx, ins.y + dy, ins.z)
            lab.x, lab.y = lab.x + dx, lab.y + dy
            lab.poly, lab.core = label_boxes(lab.x, lab.y, lab.w, lab.h, lab.angle)
            moved.append((lab, why, dx, dy))
        else:
            stuck.append((lab, why))
    for lab, why, dx, dy in moved:
        cx, cy = lab.poly.centroid.x, lab.poly.centroid.y
        res.findings.append(Finding(
            "moved", f'Moved "{lab.text[:40]}" off a {"line" if why == "line" else "label"}',
            "Check it still reads against the right item.",
            (cx, cy), lab.poly.bounds, fixed=True, zone=zone_name(cx, cy, area),
            detail=f"moved {math.hypot(dx, dy):.1f} mm", was=lab.was))
    for lab, why in stuck:
        cx, cy = lab.poly.centroid.x, lab.poly.centroid.y
        where = "a table or title block" if lab.layer in FIXED_TEXT_LAYERS else "a tight spot"
        res.findings.append(Finding(
            "clash", f'"{lab.text[:40]}" sits on a {"line" if why == "line" else "label"}',
            f"It is in {where}, so it was left in place. Move or shorten it by hand.",
            (cx, cy), lab.poly.bounds, zone=zone_name(cx, cy, area)))


def is_enclosed(lab, tree, geoms):
    """Lettering inside its own bubble, flag or box: the lines round it are the symbol, not a clash."""
    if tree is None:
        return False
    centre = lab.poly.centroid
    near = centre.buffer(max(lab.w, lab.h) / 2 + 4 * lab.h)
    for face in polygonize(unary_union([geoms[i] for i in tree.query(near)])):
        if face.contains(centre):
            x0, y0, x1, y1 = face.bounds
            long, short = max(x1 - x0, y1 - y0), min(x1 - x0, y1 - y0)
            return (long <= max(lab.w, lab.h) + 6 * lab.h and short <= 6 * lab.h
                    and face.intersection(lab.poly).area >= 0.6 * lab.poly.area)
    return False


def revision_marks(labels, lines, typical):
    """Near-equilateral triangles with a short number or letter inside, drawn as one shape or as three lines."""
    live = [lab for lab in labels if lab.poly is not None and 0 < len(lab.text) <= 3 and lab.text.isalnum()]
    segs = [(e, pts) for e, pts in lines if len(pts) == 2 and typical <= math.dist(*pts) <= 5 * typical]
    tree = STRtree([LineString(pts) for _e, pts in segs]) if segs else None
    found, taken = [], set()

    def fits(corners):
        sides = [math.dist(corners[i], corners[(i + 1) % 3]) for i in range(3)]
        return max(sides) <= 1.3 * min(sides) and 1.5 * typical <= max(sides) <= 5 * typical

    shapes = [([e], list(pts[:3])) for e, pts in lines
              if len(pts) == 4 and math.dist(pts[0], pts[3]) <= 0.05 and fits(pts[:3])]
    for lab in live:
        if tree is None:
            break
        near = [segs[i] for i in tree.query(lab.poly.centroid.buffer(3 * typical))]
        for trio in itertools.combinations(near[:12], 3):
            ends = [p for _e, pts in trio for p in pts]
            corners = []
            for q in ends:
                if not any(math.dist(q, c) <= 0.05 for c in corners):
                    corners.append(q)
            if len(corners) == 3 and fits(corners):
                shapes.append(([e for e, _p in trio], corners))
    for ents, corners in shapes:
        key = frozenset(id(e) for e in ents)
        if key in taken:
            continue
        shape = Polygon(corners)
        inner = [lab for lab in live if shape.contains(lab.poly.centroid)]
        if shape.is_valid and inner:
            taken.add(key)
            found.append((ents, shape, inner))
    return found


def find_marks_on_text(labels, lines, area, res, fix):
    """Revision triangles laid over note text: slide the triangle sideways, with its number, until it reads clear."""
    live = [lab for lab in labels if lab.poly is not None and lab.text]
    if not live:
        return
    typical = sorted(lab.h for lab in live)[len(live) // 2]
    tree = STRtree([lab.core for lab in live])
    line_tree, line_geoms, _o = clash_index(labels, lines)
    for ents, shape, inner in revision_marks(labels, lines, typical):
        x0, _y0, x1, _y1 = shape.bounds
        hits = [lab for lab in (live[i] for i in tree.query(shape))
                if lab not in inner and len(lab.text) >= MARK_MIN_TEXT and shape.intersects(lab.core)]
        if not hits:
            continue
        cx, cy = shape.centroid.x, shape.centroid.y
        name = hits[0].text[:30]
        shift = None
        if fix:
            size = x1 - x0
            for step in (0.6, -0.6, 1.0, -1.0, 1.5, -1.5, 2.2, -2.2):
                moved = shp_translate(shape, step * size, 0)
                if any(moved.intersects(live[i].core) for i in tree.query(moved) if live[i] not in inner):
                    continue
                if line_tree is not None and any(
                        line_geoms[i].intersects(moved) and line_geoms[i].length > 1.5 * size
                        and not any(id(e) == id(_o[i]) for e in ents) for i in line_tree.query(moved)):
                    continue
                shift = step * size
                break
        if shift is None:
            res.findings.append(Finding(
                "clash", f'A revision mark sits on "{name}"',
                "No clear spot nearby, so it was left in place. Move it by hand.",
                (cx, cy), shape.bounds, zone=zone_name(cx, cy, area)))
            continue
        for e in ents:
            e.translate(shift, 0, 0)
        lines[:] = [(o, [(p[0] + shift, p[1]) for p in q] if any(o is e for e in ents) else q) for o, q in lines]
        for lab in inner:
            ins = lab.entity.dxf.insert
            lab.entity.dxf.insert = (ins.x + shift, ins.y, ins.z)
            lab.x += shift
            lab.poly, lab.core = label_boxes(lab.x, lab.y, lab.w, lab.h, lab.angle)
        res.findings.append(Finding(
            "moved", f'Moved a revision mark off "{name}"', "Check it still marks the right change.",
            (cx + shift, cy), shp_translate(shape, shift, 0).bounds, fixed=True, zone=zone_name(cx, cy, area),
            detail=f"moved {abs(shift):.1f} mm", was=shape.bounds))


def find_repeated_notes(labels, area, res):
    """Two numbered notes saying the same thing: one of them was probably meant to say something else."""
    seen = {}
    for lab in labels:
        if lab.poly is None or not lab.text:
            continue
        m = re.match(r"^\s*(\d{1,3})\s*[.\-)]\s*(.{15,})$", lab.text)
        if not m or not NOTE_RE.match(lab.text):
            continue
        body = " ".join(m.group(2).upper().split())
        if body in seen and seen[body][0] != m.group(1):
            cx, cy = lab.poly.centroid.x, lab.poly.centroid.y
            res.findings.append(Finding(
                "notes", f"Note {m.group(1)} repeats note {seen[body][0]}",
                "Check whether one of them should say something else.",
                (cx, cy), lab.poly.bounds, zone=zone_name(cx, cy, area)))
        else:
            seen.setdefault(body, (m.group(1), lab))


def find_outside(labels, lines, frame, res, area, extents):
    if not frame:
        return
    x0, y0, x1, y1 = frame
    ex0, ey0, ex1, ey1 = extents

    def on_frame(b):
        """Frame lines and the tick marks that hang off them."""
        return (min(abs(b[0] - x0), abs(b[2] - x0), abs(b[0] - ex0)) < 1.0
                or min(abs(b[0] - x1), abs(b[2] - x1), abs(b[2] - ex1)) < 1.0
                or min(abs(b[1] - y0), abs(b[3] - y0), abs(b[1] - ey0)) < 1.0
                or min(abs(b[1] - y1), abs(b[3] - y1), abs(b[3] - ey1)) < 1.0)

    def outside(b):
        return b[2] < x0 - 0.3 or b[0] > x1 + 0.3 or b[3] < y0 - 0.3 or b[1] > y1 + 0.3

    stamps = [lab for lab in labels if lab.poly is not None and lab.text and outside(lab.poly.bounds)
              and PATH_RE.search(lab.text)]
    for lab in stamps:
        cx, cy = lab.poly.centroid.x, lab.poly.centroid.y
        res.findings.append(Finding(
            "outside", f'File path outside the frame: "{lab.text[:50]}"',
            "Looks like a leftover stamp. Delete it unless it belongs on the sheet.",
            (cx, cy), lab.poly.bounds, zone=zone_name(cx, cy, area)))
    stray, long_ones = [], 0
    for e, pts in lines:
        b = (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts))
        if outside(b) and not on_frame(b):
            stray.append(((b[0] + b[2]) / 2, (b[1] + b[3]) / 2))
            if max(b[2] - b[0], b[3] - b[1]) > 0.04 * (x1 - x0):
                long_ones += 1
    if long_ones >= 3 or len(stray) >= 30:
        c = _centre(stray)
        res.findings.append(Finding(
            "outside", f"{len(stray)} lines outside the frame",
            "Drawing content should sit inside the frame. Delete these or move them in.",
            c, _zone_box(stray), count=len(stray), zone=zone_name(*c, area)))


def find_shrunken_copy(labels, frame, area, res):
    """A patch of tiny text far below the sheet's normal size: often a pasted, scaled-down drawing."""
    sized = [lab for lab in labels if lab.poly is not None and lab.text and lab.layer not in FIXED_TEXT_LAYERS]
    reported = set()
    if len(sized) < 20:
        return reported
    heights = sorted(lab.h for lab in sized)
    normal = heights[len(heights) // 2]
    tiny = [lab for lab in sized if lab.h < 0.45 * normal]
    cells = defaultdict(list)
    size = 0.12 * max(area[2] - area[0], area[3] - area[1])
    for lab in tiny:
        cells[(int(lab.x / size), int(lab.y / size))].append(lab)
    for members in cells.values():
        if len(members) < 8:
            continue
        pts = [(lab.x, lab.y) for lab in members]
        c = _centre(pts)
        reported.update(id(lab) for lab in members)
        res.findings.append(Finding(
            "shrunken", f"{len(members)} tiny labels in one patch",
            "This may be a scaled-down copy of another drawing pasted in by mistake. "
            "If it is not a key plan, delete it.",
            c, _zone_box(pts), count=len(members), zone=zone_name(*c, area)))
    return reported


def find_note_problems(labels, area, res):
    """Repeated or missing numbers in a numbered notes list."""
    columns = defaultdict(list)
    for lab in labels:
        ok = lab.poly is not None and abs(lab.angle) < 1 and (len(lab.text) >= NOTE_MIN_LEN or "DELETED" in lab.text.upper())
        m = NOTE_RE.match(lab.text) if ok else None
        if m:
            columns[round(lab.x / 3.0)].append((int(m.group(1)), lab))
    for items in columns.values():
        if len(items) < 3:
            continue
        counts = Counter(n for n, _lab in items)
        for n, c in counts.items():
            if c > 1:
                labs = [lab for m, lab in items if m == n]
                pts = [(lab.x, lab.y) for lab in labs]
                where = _centre(pts)
                res.findings.append(Finding(
                    "notes", f"Note {n} appears {c} times",
                    "Keep one, or renumber. Check anything on the sheet that refers to this note.",
                    where, _zone_box(pts, 6.0), count=c, zone=zone_name(*where, area)))
        nums = sorted(counts)
        missing = [n for n in range(nums[0], nums[-1] + 1) if n not in counts]
        if missing and len(missing) <= 5:
            lab = items[0][1]
            res.findings.append(Finding(
                "notes", f"Note list skips {', '.join(map(str, missing))}",
                "Add the missing note or renumber the list.",
                (lab.x, lab.y), lab.poly.bounds, zone=zone_name(lab.x, lab.y, area)))


def find_tiny_text(labels, area, res):
    if max(area[2] - area[0], area[3] - area[1]) > 3000:
        return
    tiny = [lab for lab in labels if lab.poly is not None and lab.text and lab.h < 0.9 and lab.layer != "TITLE_BLOCK_TEXT"]
    if len(tiny) < 3:
        return
    zones = group_by_zone([(lab.x, lab.y, lab) for lab in tiny], area)
    zone, items = max(zones.items(), key=lambda kv: len(kv[1]))
    pts = [(x, y) for x, y, _l in items]
    res.findings.append(Finding(
        "tiny", f"{len(tiny)} labels under 0.9 mm high",
        f"These will be hard to read once plotted. Most are around {zone}. Enlarge them if there is room.",
        _centre(pts), _zone_box(pts), count=len(tiny), zone=zone))


def find_upside_down(labels, area, res):
    """Text should read from the bottom or the right of the sheet."""
    wrong = [lab for lab in labels if lab.poly is not None and len(lab.text.strip()) >= 2 and 91 < lab.angle % 360 < 271]
    for zone, items in group_by_zone([(lab.x, lab.y, lab) for lab in wrong], area).items():
        pts = [(x, y) for x, y, _l in items]
        c = _centre(pts)
        f = Finding(
            "direction", f"{len(items)} label{'s' if len(items) > 1 else ''} reading upside down or from the left",
            f'For example "{items[0][2].text[:30]}". Turn text so it reads from the bottom or the right of the sheet.',
            c, _zone_box(pts), count=len(items), zone=zone)
        handles = [lab.entity.dxf.handle for _x, _y, lab in items if lab.entity.dxftype() in ("TEXT", "MTEXT")]
        if len(handles) == len(items):
            f.fix = {"kind": "turn", "handles": handles, "label": "Turn them to read the right way up" if len(items) > 1 else "Turn it to read the right way up"}
        res.findings.append(f)


def find_review_comments(msp, area, res):
    """Comments a reviewer left on the sheet, from the PDF's own comments or pen on a scan, listed to act on."""
    texts = [e for e in msp.query("TEXT MTEXT") if e.dxf.layer.upper() in NOT_DRAWING]
    if not texts:
        return
    rows = []
    for e in texts:
        text = (e.text if e.dxftype() == "MTEXT" else e.dxf.text).strip()
        if text:
            p = e.dxf.insert
            rows.append([p.x, p.y, float(e.dxf.get("height", 2.5) if e.dxftype() == "TEXT" else e.dxf.get("char_height", 2.5)), text])
    rows.sort(key=lambda r: (-r[1], r[0]))
    groups = []
    for x, y, h, text in rows:
        g = next((g for g in groups if abs(g[-1][0] - x) < 2 * h and 0 < g[-1][1] - y < 2.2 * h), None)
        (g.append((x, y, text)) if g else groups.append([(x, y, text)]))
    for g in groups:
        x, y = g[0][0], g[0][1]
        words = " ".join(t for _x, _y, t in g)
        res.findings.append(Finding("comment", f'Reviewer comment: "{words[:120]}"',
                                    "A comment marked on the sheet. Act on it, or answer it.", (x, y),
                                    (x - 5, y - 5 * len(g), x + 5 + 1.5 * len(words[:60]), y + 5), zone=zone_name(x, y, area)))


def check_doc(doc, fix=True, source_name=""):
    from .connect import check_connections
    from .placement import find_angle_errors, find_chain_errors, find_dimension_errors
    from .tables import find_empty_cells
    from .understand import check_sheet, describe, read_facts
    msp = doc.modelspace()
    hidden = {lay.dxf.name.upper() for lay in doc.layers if lay.is_off() or lay.is_frozen()} | {"CHECK_CHANGES"}
    labels = read_labels(msp, hidden)
    lines = read_lines(msp, hidden)
    frame, ext = find_frame(lines)
    res = Result(frame=frame, extents=ext or (0, 0, 1, 1))
    area = frame or res.extents
    find_empties(labels, lines, area, msp, res, fix)
    groups = getattr(doc, "dgn_groups", None)
    if groups:
        find_stacked_groups(groups, labels, lines, area, msp, res, fix)
    else:
        find_duplicates(labels, lines, area, msp, res, fix)
    find_marks_on_text(labels, lines, area, res, fix)
    find_clashes(labels, lines, area, res, fix)
    find_outside(labels, lines, frame, res, area, res.extents)
    patches = find_shrunken_copy(labels, frame, area, res)
    find_note_problems(labels, area, res)
    find_empty_cells(labels, lines, area, res)
    find_repeated_notes(labels, area, res)
    find_tiny_text([lab for lab in labels if id(lab) not in patches], area, res)
    find_upside_down(labels, area, res)
    find_review_comments(msp, area, res)
    res.facts = read_facts(doc)
    find_dimension_errors(labels, lines, area, res, schematic=len(res.facts["instruments"]) >= SCHEMATIC_TAGS)
    find_angle_errors(labels, lines, area, res)
    find_chain_errors(labels, lines, area, res)
    res.summary = describe(res.facts, source_name)
    res.findings.extend(check_sheet(res.facts, source_name, area))
    check_connections(lines, [lab for lab in labels if lab.text and lab.poly is not None], res.facts["instruments"], area, res.findings)
    res.stats = {"labels": len(labels), "lines": len(lines),
                 "fixed": sum(f.count for f in res.findings if f.fixed and f.kind != "empties"),
                 "to_check": sum(1 for f in res.findings if not f.fixed)}
    return res


def check_file(dxf_path, out_dir=None, fix=True):
    """Writes '<name> - checked.dxf' (when fixing) and returns (Result, doc, checked path)."""
    src = Path(dxf_path)
    out_dir = Path(out_dir) if out_dir else src.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    from .dgn_read import read_drawing
    doc = read_drawing(src)
    res = check_doc(doc, fix=fix, source_name=src.name)
    checked = None
    if fix:
        checked = out_dir / f"{src.stem} - checked.dxf"
        doc.saveas(checked)
    return res, doc, checked
