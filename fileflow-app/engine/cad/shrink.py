"""Smaller DXF files with the same drawing: touching segments joined, exact copies dropped, coordinates written to a
precision far below anything that can be seen or measured, unused blocks removed. Binary DXF and a zip copy are options."""
from __future__ import annotations

import math
import zipfile
from collections import defaultdict
from pathlib import Path

JOINABLE = ("LINE", "LWPOLYLINE")


def _decimals(doc):
    """Places to keep: one ten-millionth of the sheet's size, so a 1 m sheet keeps 0.1 micrometre."""
    from ezdxf import bbox
    ext = bbox.extents(doc.modelspace(), fast=True)
    size = max(ext.size.x, ext.size.y) if ext.has_data else 1000.0
    return max(3, min(10, int(math.ceil(-math.log10(max(size, 1e-6) * 1e-7)))))


def _has_xdata(e):
    return bool(e.xdata is not None and e.xdata.data)


def _style(e):
    d = e.dxf
    return (e.dxftype() == "LWPOLYLINE" and d.get("const_width", 0) or 0, d.layer, d.get("color", 256), d.get("linetype", "BYLAYER"),
            d.get("lineweight", -1), d.get("true_color", None), d.get("ltscale", 1.0), d.get("transparency", None))


def _plain_points(e):
    """[(x, y, bulge)] for a joinable open entity, or None when it can't be joined without changing it."""
    if e.dxftype() == "LINE":
        s, t = e.dxf.start, e.dxf.end
        if abs(s.z) > 1e-12 or abs(t.z) > 1e-12 or e.dxf.get("thickness", 0):
            return None
        return [(s.x, s.y, 0.0), (t.x, t.y, 0.0)]
    if e.closed or e.dxf.get("elevation", 0) or e.dxf.get("thickness", 0) or tuple(e.dxf.get("extrusion", (0, 0, 1))) != (0, 0, 1):
        return None
    pts = list(e.get_points("xyseb"))
    if any(p[2] or p[3] for p in pts):
        return None
    return [(p[0], p[1], p[4]) for p in pts]


def _reverse(pts):
    """The same path the other way: each bulge moves to the vertex before it and changes sign."""
    rev = list(reversed(pts))
    return [(p[0], p[1], -rev[i + 1][2] if i + 1 < len(rev) else 0.0) for i, p in enumerate(rev)]


def _join(msp, nd):
    """Chains of touching segments of the same style become one polyline. Returns how many entities were removed."""
    groups = defaultdict(list)
    for e in msp:
        if e.dxftype() in JOINABLE and not _has_xdata(e):
            pts = _plain_points(e)
            if pts and len(pts) >= 2:
                groups[_style(e)].append((e, pts))
    removed = 0
    key = lambda p: (round(p[0], nd), round(p[1], nd))
    for items in groups.values():
        if len(items) < 2:
            continue
        ends = defaultdict(list)
        for i, (_entity, pts) in enumerate(items):
            ends[key(pts[0])].append(i)
            ends[key(pts[-1])].append(i)
        used = [False] * len(items)
        for i in range(len(items)):
            if used[i]:
                continue
            used[i] = True
            chain = list(items[i][1])
            members = [i]
            for forward in (True, False):
                while True:
                    tip = key(chain[-1]) if forward else key(chain[0])
                    nxt = next((j for j in ends[tip] if not used[j]), None)
                    if nxt is None or len(ends[tip]) > 2:
                        break
                    used[nxt] = True
                    members.append(nxt)
                    pts = items[nxt][1]
                    if forward:
                        pts = pts if key(pts[0]) == tip else _reverse(pts)
                        chain = chain[:-1] + [(chain[-1][0], chain[-1][1], pts[0][2])] + pts[1:]
                    else:
                        pts = pts if key(pts[-1]) == tip else _reverse(pts)
                        chain = pts[:-1] + chain
            if len(members) < 2:
                continue
            first = items[members[0]][0]
            attribs = {k: v for k, v in first.dxfattribs().items() if k in ("layer", "color", "linetype", "lineweight", "true_color",
                                                                             "ltscale", "transparency", "const_width")}
            closed = key(chain[0]) == key(chain[-1]) and len(chain) > 3
            if closed:
                chain = chain[:-1]
            msp.add_lwpolyline(chain, format="xyb", close=closed, dxfattribs=attribs)
            for j in members:
                msp.delete_entity(items[j][0])
            removed += len(members) - 1
    return removed


def _geometry_key(e, nd):
    r = lambda v: round(v, nd)
    t = e.dxftype()
    if t == "LINE":
        a, b = (r(e.dxf.start.x), r(e.dxf.start.y)), (r(e.dxf.end.x), r(e.dxf.end.y))
        return (t,) + tuple(sorted((a, b)))
    if t == "LWPOLYLINE":
        pts = tuple((r(p[0]), r(p[1]), r(p[4])) for p in e.get_points("xyseb"))
        return (t, e.closed, pts)
    if t in ("CIRCLE", "ARC"):
        c = e.dxf.center
        extra = (r(e.dxf.start_angle), r(e.dxf.end_angle)) if t == "ARC" else ()
        return (t, r(c.x), r(c.y), r(e.dxf.radius)) + extra
    if t == "TEXT":
        p = e.dxf.insert
        return (t, e.dxf.text, r(p.x), r(p.y), r(e.dxf.height), r(e.dxf.get("rotation", 0)))
    return None


def _drop_copies(msp, nd):
    seen = set()
    gone = 0
    for e in list(msp):
        if _has_xdata(e):
            continue
        k = _geometry_key(e, nd)
        if k is None:
            continue
        k = (k, _style(e))
        if k in seen:
            msp.delete_entity(e)
            gone += 1
        else:
            seen.add(k)
    return gone


def _round(msp, nd):
    r = lambda v: round(v, nd)
    for e in msp:
        t = e.dxftype()
        try:
            if t == "LWPOLYLINE":
                pts = [(r(p[0]), r(p[1]), p[2], p[3], round(p[4], 9)) for p in e.get_points("xyseb")]
                e.set_points(pts, format="xyseb")
            elif t == "LINE":
                e.dxf.start = tuple(map(r, e.dxf.start))
                e.dxf.end = tuple(map(r, e.dxf.end))
            elif t in ("CIRCLE", "ARC"):
                e.dxf.center = tuple(map(r, e.dxf.center))
                e.dxf.radius = r(e.dxf.radius)
                if t == "ARC":
                    e.dxf.start_angle = round(e.dxf.start_angle, 9)
                    e.dxf.end_angle = round(e.dxf.end_angle, 9)
            elif t in ("TEXT", "MTEXT", "INSERT"):
                e.dxf.insert = tuple(map(r, e.dxf.insert))
                if t == "TEXT" and e.dxf.hasattr("align_point"):
                    e.dxf.align_point = tuple(map(r, e.dxf.align_point))
        except Exception:
            continue


def _purge_blocks(doc):
    used = set()
    todo = [doc.modelspace()] + [lay for lay in doc.layouts if lay.name != "Model"]
    while todo:
        space = todo.pop()
        for ins in space.query("INSERT"):
            name = ins.dxf.name
            if name not in used:
                used.add(name)
                if name in doc.blocks:
                    todo.append(doc.blocks[name])
        for h in space.query("HATCH DIMENSION"):
            name = h.dxf.get("geometry") if h.dxftype() == "DIMENSION" else None
            if name:
                used.add(name)
    gone = 0
    for block in list(doc.blocks):
        name = block.name
        if name.startswith("*") or block.block.dxf.flags & 4 or name in used:
            continue
        try:
            doc.blocks.delete_block(name, safe=True)
            gone += 1
        except Exception:
            pass
    return gone


def shrink_doc(doc, join=True):
    """The same steps on a drawing already open: {"copies", "joined", "blocks", "decimals"}."""
    msp = doc.modelspace()
    nd = _decimals(doc)
    copies = _drop_copies(msp, nd)
    joined = _join(msp, nd) if join else 0
    _round(msp, nd)
    return {"copies": copies, "joined": joined, "blocks": _purge_blocks(doc), "decimals": nd}


def shrink_dxf(src, out=None, join=True, binary=False, zip_copy=False):
    """Writes the smaller drawing to out (in place when out is the source). Returns sizes and what changed."""
    import ezdxf
    src = Path(src)
    out = Path(out) if out else src.with_name(f"{src.stem} - small.dxf")
    before = src.stat().st_size
    doc = ezdxf.readfile(src)
    msp = doc.modelspace()
    count = len(msp)
    done = shrink_doc(doc, join)
    if binary:
        doc.saveas(out, fmt="bin")
    else:
        doc.saveas(out)
    after = out.stat().st_size
    res = {"path": str(out), "before": before, "after": after, "entities_before": count, "entities_after": len(msp), **done}
    if zip_copy:
        z = out.with_suffix(".zip")
        with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as f:
            f.write(out, out.name)
        res["zip"] = str(z)
        res["zip_size"] = z.stat().st_size
    return res
