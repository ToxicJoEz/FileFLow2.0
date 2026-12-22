"""Dimensions drawn as loose pieces (two arrowheads, the line between them, extension lines and the value) put back
together as dimension objects that keep the value written on the drawing."""
from __future__ import annotations

import math
import re

ARROW_MAX = 6.0       # mm: longest arrowhead taken
ARROW_SHAPE = 2.0     # an arrowhead is at least this much longer than it is wide
ALIGN = 0.035         # radians: arrows and lines this far off still line up
ON_LINE = 0.35        # mm: a piece this close to the dimension line is part of it
# a plain inch figure such as 1" is a pipe size on a P&ID, so inches count only in feet-and-inches form
VALUE = re.compile(r"^(?:[RØ⌀]?\s*\d+(?:[.,]\d+)?(?:\s*(?:mm|m|°))?|\d+'(?:\s*-\s*\d+(?:\s+\d+/\d+)?\")?)$")
STYLE = "REDRAFT_DIM"


def _pts(e):
    if e.dxftype() == "LWPOLYLINE":
        return [(p[0], p[1]) for p in e.get_points("xy")]
    if e.dxftype() == "LINE":
        return [(e.dxf.start.x, e.dxf.start.y), (e.dxf.end.x, e.dxf.end.y)]
    if e.dxftype() == "HATCH":
        out = []
        for path in e.paths:
            if hasattr(path, "vertices"):
                out += [(v[0], v[1]) for v in path.vertices]
            else:
                for edge in getattr(path, "edges", []):
                    if hasattr(edge, "start"):
                        out.append((edge.start[0], edge.start[1]))
        return out
    return []


def _arrow(e):
    """(tip, unit direction, length, back) for a small filled triangle, or None."""
    pts = _pts(e)
    uniq = []
    for p in pts:
        if all(math.dist(p, q) > 1e-3 for q in uniq):
            uniq.append(p)
    if not 3 <= len(uniq) <= 4:
        return None
    best = None
    for i, tip in enumerate(uniq):
        rest = [q for j, q in enumerate(uniq) if j != i]
        bx, by = sum(q[0] for q in rest) / len(rest), sum(q[1] for q in rest) / len(rest)
        length = math.dist(tip, (bx, by))
        width = max(math.dist(a, b) for a in rest for b in rest)
        if best is None or length > best[2]:
            best = (tip, (bx, by), length, width)
    tip, back, length, width = best
    if not 0.5 <= length <= ARROW_MAX or width <= 0 or length / width < ARROW_SHAPE:
        return None
    ux, uy = (tip[0] - back[0]) / length, (tip[1] - back[1]) / length
    return tip, (ux, uy), length, back


def _segment(e):
    pts = _pts(e)
    if e.dxftype() == "LWPOLYLINE" and (e.closed or len(pts) != 2):
        return None
    if len(pts) != 2 or math.dist(*pts) < 0.3:
        return None
    return pts


def _dist_to_line(p, a, u):
    return abs((p[0] - a[0]) * u[1] - (p[1] - a[1]) * u[0])


def find_dimensions(msp):
    """[{p1, p2, tips, text, angle, height, arrow, pieces}] for each dimension drawn as pieces."""
    arrows, segments, texts, closed = [], [], [], []
    for e in msp:
        t = e.dxftype()
        if t == "HATCH":
            a = _arrow(e)
            if a:
                arrows.append((e, a))
        elif t in ("LINE", "LWPOLYLINE"):
            s = _segment(e)
            if s:
                segments.append((e, s))
            elif t == "LWPOLYLINE" and len(e) <= 6:
                closed.append((e, _pts(e)))
        elif t == "TEXT" and VALUE.match(e.dxf.text.strip()):
            texts.append(e)
    # the outline drawn round a filled arrowhead is part of it
    outline = {}
    for e, (tip, u, length, back) in arrows:
        own = _pts(e)
        x0, y0 = min(q[0] for q in own) - 0.2, min(q[1] for q in own) - 0.2
        x1, y1 = max(q[0] for q in own) + 0.2, max(q[1] for q in own) + 0.2
        inside = lambda pts: all(x0 <= q[0] <= x1 and y0 <= q[1] <= y1 for q in pts)
        outline[id(e)] = [s for s, pts in segments + closed if inside(pts)]
    found, used = [], set()
    for i, (ea, a) in enumerate(arrows):
        for eb, b in arrows[i + 1:]:
            if id(ea) in used or id(eb) in used:
                continue
            (ta, ua, la, _back_a), (tb, ub, lb, _back_b) = a, b
            # two arrowheads pointing apart (or together, for a short dimension) along one line
            if ua[0] * ub[0] + ua[1] * ub[1] > -math.cos(ALIGN):
                continue
            span = math.dist(ta, tb)
            if span < 0.5:
                continue
            dx, dy = (tb[0] - ta[0]) / span, (tb[1] - ta[1]) / span
            if abs(dx * ua[1] - dy * ua[0]) > ALIGN or abs(la - lb) > 0.25 * max(la, lb):
                continue
            outward = ua[0] * dx + ua[1] * dy < 0
            u = (dx, dy)
            # the value: a number standing over the middle of the line, written along it
            angle = math.degrees(math.atan2(dy, dx))
            best = None
            for t in texts:
                if id(t) in used:
                    continue
                h = t.dxf.height
                rot = t.dxf.get("rotation", 0)
                if min(abs((rot - angle + 180) % 180), 180 - abs((rot - angle + 180) % 180)) > 3:
                    continue
                cx, cy = _text_centre(t)
                off = _dist_to_line((cx, cy), ta, u)
                along = (cx - ta[0]) * dx + (cy - ta[1]) * dy
                # the value stands over the middle; a short dimension may carry it just outside the arrows
                middle = abs(along - span / 2) <= 0.3 * span + 2 * h if span > 6 * h else -2 * span - 6 * h <= along <= 3 * span + 6 * h
                if off <= 2.5 * h and middle:
                    d = off + abs(along - span / 2) * 0.1
                    if best is None or d < best[0]:
                        best = (d, t)
            if not best:
                continue
            text = best[1]
            pieces = [ea, eb, text] + outline.get(id(ea), []) + outline.get(id(eb), [])
            # the dimension line, and the extension lines that run square to it through each tip
            ends = []
            for s, pts in segments:
                if s in pieces:
                    continue
                (x1, y1), (x2, y2) = pts
                L = math.dist(pts[0], pts[1])
                sx, sy = (x2 - x1) / L, (y2 - y1) / L
                if abs(sx * dy - sy * dx) < ALIGN and _dist_to_line(pts[0], ta, u) < ON_LINE:
                    a0 = (x1 - ta[0]) * dx + (y1 - ta[1]) * dy
                    a1 = (x2 - ta[0]) * dx + (y2 - ta[1]) * dy
                    if -span - 3 * la <= min(a0, a1) and max(a0, a1) <= 2 * span + 3 * la:
                        pieces.append(s)
                elif abs(sx * dx + sy * dy) < ALIGN:
                    for tip in (ta, tb):
                        if _dist_to_line(tip, pts[0], (sx, sy)) < ON_LINE:
                            far = max(pts, key=lambda p: math.dist(p, tip))
                            near = min(pts, key=lambda p: math.dist(p, tip))
                            if math.dist(near, tip) < 3 * la:
                                side = (far[0] - tip[0]) * -dy + (far[1] - tip[1]) * dx
                                past = (near[0] - tip[0]) * -dy + (near[1] - tip[1]) * dx
                                ends.append((tip, far, s, side, past))
            # both extension lines run to the measured side; a line through a tip that runs on the other way, such as a
            # grid line carrying on to its bubble, is left as it is
            if ends:
                up = sum(1 for e_ in ends if e_[3] > 0) >= sum(1 for e_ in ends if e_[3] < 0)
                ends = [e_ for e_ in ends if (e_[3] > 0) == up]
                pieces += [e_[2] for e_ in ends]
                # how far the extension lines run on past the dimension line
                beyond = [abs(e_[4]) for e_ in ends if (e_[4] > 0) != up]
                overshoot = sum(beyond) / len(beyond) if beyond else 0.0
                ends = [(e_[0], e_[1]) for e_ in ends]
            else:
                overshoot = 0.0
            # a long pair of arrows with no extension line at either end is two arrows on a line, not a dimension
            if not ends and span > 30 * text.dxf.height:
                continue
            p1 = next((far for tip, far in ends if tip is ta), ta)
            p2 = next((far for tip, far in ends if tip is tb), tb)
            for e in pieces:
                used.add(id(e))
            found.append({"p1": p1, "p2": p2, "tips": (ta, tb), "text": text.dxf.text.strip(), "angle": angle,
                          "at": _text_centre(text), "overshoot": overshoot,
                          "height": text.dxf.height, "arrow": (la + lb) / 2, "outward": outward, "pieces": pieces,
                          "layer": text.dxf.layer})
    return found


def _text_centre(t):
    h = t.dxf.height
    rot = math.radians(t.dxf.get("rotation", 0))
    w = 0.8 * h * len(t.dxf.text.strip())
    align, p1, p2 = t.get_placement()
    name = align.name
    p = p2 if name != "LEFT" and p2 is not None else p1
    shift = 0.0 if "CENTER" in name or name == "MIDDLE" else (-w if "RIGHT" in name else 0.0)
    cx = p.x + math.cos(rot) * (shift + (0 if "CENTER" in name or name == "MIDDLE" else w / 2)) - math.sin(rot) * h / 2
    cy = p.y + math.sin(rot) * (shift + (0 if "CENTER" in name or name == "MIDDLE" else w / 2)) + math.cos(rot) * h / 2
    return cx, cy


def make_dimensions(doc):
    """Replaces each dimension drawn as pieces with a dimension object. Returns how many were made."""
    msp = doc.modelspace()
    found = find_dimensions(msp)
    if not found:
        return 0
    if STYLE not in doc.dimstyles:
        st = doc.dimstyles.new(STYLE)
        st.dxf.dimtad = 1
        st.dxf.dimtih = 0
        st.dxf.dimtoh = 0
        st.dxf.dimdec = 0
    if "DIMENSIONS" not in doc.layers:
        doc.layers.add("DIMENSIONS", color=7)
    made = 0
    for f in found:
        (ta, tb), angle = f["tips"], f["angle"]
        h, arrow = f["height"], f["arrow"]
        override = {"dimtxt": h, "dimasz": arrow, "dimgap": 0.3 * h, "dimexo": 0.0, "dimexe": f.get("overshoot", 0.0)}
        base = ta
        a = angle % 180
        try:
            if a < 0.5 or a > 179.5:
                d = msp.add_linear_dim(base=base, p1=f["p1"], p2=f["p2"], angle=0, text=f["text"], dimstyle=STYLE, location=f["at"],
                                       override=override, dxfattribs={"layer": "DIMENSIONS"})
            elif abs(a - 90) < 0.5:
                d = msp.add_linear_dim(base=base, p1=f["p1"], p2=f["p2"], angle=90, text=f["text"], dimstyle=STYLE, location=f["at"],
                                       override=override, dxfattribs={"layer": "DIMENSIONS"})
            else:
                # aligned: the dimension line lies the offset away from the measured points, on their side
                off = _dist_to_line(f["p1"], ta, ((tb[0] - ta[0]) / math.dist(ta, tb), (tb[1] - ta[1]) / math.dist(ta, tb)))
                side = 1 if ((f["p1"][0] - ta[0]) * -(tb[1] - ta[1]) + (f["p1"][1] - ta[1]) * (tb[0] - ta[0])) < 0 else -1
                d = msp.add_aligned_dim(p1=f["p1"], p2=f["p2"], distance=side * off if off > 1e-6 else 0.0, text=f["text"], location=f["at"],
                                        dimstyle=STYLE, override=override, dxfattribs={"layer": "DIMENSIONS"})
            d.render()
        except Exception:
            continue
        for e in f["pieces"]:
            try:
                msp.delete_entity(e)
            except Exception:
                pass
        made += 1
    return made
