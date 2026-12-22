"""Outline tracing for logos, lettering to cut and photographed parts: every coloured area becomes closed outlines,
holes included, one layer per colour, at true size. Then the checks a laser, plasma or CNC cutter needs."""
from __future__ import annotations

import math
from pathlib import Path

import cv2
import ezdxf
import numpy as np
from PIL import Image

SMOOTH_PX = 0.8          # how far a simplified outline may stray from the traced edge
MIN_AREA_PX = 12         # specks smaller than this are left out
# detail: (how far an outline may stray, smallest speck kept, softening of ragged edges first), in pixels
DETAIL = {"fine": (0.5, 4, 0.0), "normal": (SMOOTH_PX, MIN_AREA_PX, 0.0), "smooth": (1.5, 60, 1.5)}
PAPER_SHARE = 0.35       # the colour covering most of the picture edge is the background
CURVES = True            # outlines as straight pieces and true arcs, which cutters follow more smoothly
MAX_ARC_PX = 2000        # a bend wider than this is drawn straight
PAPER_MM = {"A4": (210.0, 297.0), "A3": (297.0, 420.0), "Letter": (215.9, 279.4)}
PAPER_TRIM = 0.015       # the edge of the sheet, where it meets the table, is cut away
LIGHT_FIT_PX = 240       # the light across the sheet is measured on a picture this small


def even_light(rgb):
    """Uneven light and soft shade across the paper taken out: the paper's brightness is fitted with a smooth
    surface, from the paper only, and every colour divided by it."""
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
    h, w = gray.shape
    k = LIGHT_FIT_PX / max(h, w)
    small = cv2.resize(gray, (max(int(w * k), 8), max(int(h * k), 8)), interpolation=cv2.INTER_AREA)
    sh, sw = small.shape
    yy, xx = np.mgrid[0:sh, 0:sw]
    u, v = xx.ravel() / sw - 0.5, yy.ravel() / sh - 0.5
    terms = np.stack([np.ones_like(u), u, v, u * u, u * v, v * v, u ** 3, u * u * v, u * v * v, v ** 3], axis=1)
    level = small.ravel()
    surface = np.full_like(level, float(np.percentile(level, 90)))
    for _ in range(3):
        ratio = level / np.maximum(surface, 1.0)
        paper = ratio > max(cv2.threshold(np.clip(ratio * 128, 0, 255).astype(np.uint8), 0, 255,
                                          cv2.THRESH_BINARY + cv2.THRESH_OTSU)[0] / 128, 0.75)
        if paper.sum() < terms.shape[1] * 4:
            break
        coef, *_ = np.linalg.lstsq(terms[paper], level[paper], rcond=None)
        surface = terms @ coef
    full = cv2.resize(surface.reshape(sh, sw).astype(np.float32), (w, h), interpolation=cv2.INTER_CUBIC)
    flat = rgb.astype(np.float32) * (235.0 / np.maximum(full, 1.0))[..., None]
    return np.clip(flat, 0, 255).astype(np.uint8)


def part_photo(pil, paper):
    """A part photographed lying on a sheet of paper: the sheet squared up and trimmed, the light evened out.
    Returns (picture as RGB array, mm per pixel from the paper, or None when the sheet was not found)."""
    from .photo import straighten
    flat, squared = straighten(pil)
    rgb = np.array(flat.convert("RGB"))
    mm_per_px = None
    if squared:
        h, w = rgb.shape[:2]
        short_mm, long_mm = PAPER_MM.get(paper, PAPER_MM["A4"])
        mm_per_px = (long_mm / w + short_mm / h) / 2 if w >= h else (short_mm / w + long_mm / h) / 2
        cut = int(round(PAPER_TRIM * max(h, w)))
        rgb = rgb[cut:h - cut, cut:w - cut]
    return even_light(rgb), mm_per_px


def _colours(rgb, count):
    """The picture reduced to a few flat colours: (label per pixel, colour of each label)."""
    small = cv2.bilateralFilter(rgb, 7, 40, 7)
    data = small.reshape(-1, 3).astype(np.float32)
    count = max(int(count), 2)
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.5)
    _c, labels, centres = cv2.kmeans(data, count, None, criteria, 3, cv2.KMEANS_PP_CENTERS)
    return labels.reshape(rgb.shape[:2]), centres.astype(np.uint8)


def _background(labels):
    edge = np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]])
    values, counts = np.unique(edge, return_counts=True)
    return int(values[np.argmax(counts)])


def _circle(a, b, c):
    """Centre and radius of the circle through three points, or None when they lie on a line."""
    d = 2 * (a[0] * (b[1] - c[1]) + b[0] * (c[1] - a[1]) + c[0] * (a[1] - b[1]))
    if abs(d) < 1e-9:
        return None
    sa, sb, sc = a @ a, b @ b, c @ c
    ux = (sa * (b[1] - c[1]) + sb * (c[1] - a[1]) + sc * (a[1] - b[1])) / d
    uy = (sa * (c[0] - b[0]) + sb * (a[0] - c[0]) + sc * (b[0] - a[0])) / d
    centre = np.array([ux, uy])
    return centre, float(np.linalg.norm(a - centre))


def _fits_line(pts, tol):
    a, b = pts[0], pts[-1]
    d = b - a
    n = float(np.hypot(*d))
    if n < 1e-9:
        return False
    return float(np.abs((pts[:, 0] - a[0]) * d[1] - (pts[:, 1] - a[1]) * d[0]).max()) / n <= tol


def _fits_arc(pts, tol, max_radius):
    if len(pts) < 5:
        return None
    circle = _circle(pts[0], pts[len(pts) // 2], pts[-1])
    if circle is None or circle[1] > max_radius:
        return None
    centre, r = circle
    if float(np.abs(np.hypot(*(pts - centre).T) - r).max()) > tol:
        return None
    # the sweep, signed, through the middle point
    a0 = math.atan2(*(pts[0] - centre)[::-1])
    am = math.atan2(*(pts[len(pts) // 2] - centre)[::-1])
    a1 = math.atan2(*(pts[-1] - centre)[::-1])
    sweep = (a1 - a0 + math.pi) % (2 * math.pi) - math.pi
    half = (am - a0 + math.pi) % (2 * math.pi) - math.pi
    if half * sweep < 0:
        sweep = sweep - math.copysign(2 * math.pi, sweep)
    if abs(sweep) > 1.5 * math.pi:
        return None
    return math.tan(sweep / 4)


def fit_curve(points, tol, max_radius):
    """A closed outline as few straight pieces and circular arcs as fit within tol: [(x, y, bulge)] for a polyline."""
    pts = np.asarray(points, float)
    n = len(pts)
    if n < 8:
        return [(x, y, 0.0) for x, y in pts]
    # start at the sharpest corner, so a piece never has to bend round the seam
    a, b = pts - np.roll(pts, 1, 0), np.roll(pts, -1, 0) - pts
    turn = np.abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0])
    start = int(np.argmax(turn))
    pts = np.vstack([np.roll(pts, -start, 0), pts[start:start + 1]])
    out, i = [], 0
    while i < n:
        best, best_end = 0.0, i + 1
        j = i + 2
        while j <= n:
            piece = pts[i:j + 1]
            if _fits_line(piece, tol):
                best, best_end = 0.0, j
            else:
                bulge = _fits_arc(piece, tol, max_radius)
                if bulge is None:
                    break
                best, best_end = bulge, j
            j += 1
        out.append((float(pts[i][0]), float(pts[i][1]), best))
        i = best_end
    return out


def _rings(mask, min_area=MIN_AREA_PX):
    """Closed outlines of a mask: [(outer ring, [hole rings])] in pixels, simplified."""
    mask = cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    contours, tree = cv2.findContours(mask, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    if tree is None:
        return []
    shapes = []
    for n, c in enumerate(contours):
        if tree[0][n][3] != -1 or cv2.contourArea(c) < min_area:
            continue
        outer = c.reshape(-1, 2).astype(float)
        holes = []
        child = tree[0][n][2]
        while child != -1:
            if cv2.contourArea(contours[child]) >= min_area:
                holes.append(contours[child].reshape(-1, 2).astype(float))
            child = tree[0][child][0]
        if len(outer) >= 3:
            shapes.append((outer, [h for h in holes if len(h) >= 3]))
    return shapes


def offset_shapes(shapes, offset_px):
    """Every outline moved out (positive) or in (negative) by offset_px, corners rounded as a cutter rounds them:
    the path the middle of the cut follows, so the part comes out at its drawn size."""
    from shapely.geometry import MultiPolygon, Polygon
    out = []
    for outer, holes in shapes:
        try:
            poly = Polygon(outer, holes).buffer(0)
            # points every pixel, as a traced edge has, so the curve fitting judges the whole edge
            moved = poly.buffer(offset_px, join_style="round", quad_segs=16).segmentize(1.0)
        except Exception:
            continue
        for piece in (moved.geoms if isinstance(moved, MultiPolygon) else [moved]):
            if piece.is_empty or piece.area < MIN_AREA_PX:
                continue
            ring = np.asarray(piece.exterior.coords)[:-1]
            inner = [np.asarray(h.coords)[:-1] for h in piece.interiors if Polygon(h).area >= MIN_AREA_PX]
            out.append((ring, inner))
    return out


def cut_checks(mask, shapes, mm_per_px, tool_mm):
    """What a cutter would trip over: parts that fall out, and places narrower than the tool."""
    found = {"outlines": len(shapes), "holes": sum(len(h) for _o, h in shapes)}
    # a hole with nothing joining its middle to the rest is a piece that drops out when cut (the inside of O, A, R)
    found["islands"] = found["holes"]
    if tool_mm:
        # where a tool of this size can't reach: what an opening with the tool's own shape takes away;
        # every sharp outer corner loses a sliver too, so only pieces bigger than that count
        size = max(int(round(tool_mm / mm_per_px)), 3) | 1
        disk = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size))
        solid = mask.astype(np.uint8)
        lost = solid & (1 - cv2.morphologyEx(solid, cv2.MORPH_OPEN, disk))
        n, _l, stats, centres = cv2.connectedComponentsWithStats(lost, connectivity=8)
        least = 0.35 * size * size
        found["too_thin"] = [(float(centres[i][0]), float(centres[i][1])) for i in range(1, n) if stats[i, cv2.CC_STAT_AREA] >= least]
        # gaps and slots between parts the tool is too wide to get into: what a closing with the tool's shape fills
        filled = cv2.morphologyEx(solid, cv2.MORPH_CLOSE, disk) & (1 - solid)
        n, _l, stats, _c = cv2.connectedComponentsWithStats(filled, connectivity=8)
        found["tight_gaps"] = sum(1 for i in range(1, n) if stats[i, cv2.CC_STAT_AREA] >= least)
    return found


def bridged(ring_mm, bridge_mm, count=2):
    """A hole's cut broken at count places, bridge_mm wide, so the piece inside stays joined: open pieces."""
    pts = np.asarray(ring_mm, float)
    steps = np.hypot(*np.diff(np.vstack([pts, pts[:1]]), axis=0).T)
    along = np.concatenate([[0.0], np.cumsum(steps)[:-1]])
    total = float(steps.sum())
    if total < 4 * bridge_mm * count:
        return None
    # bridges at the top and the bottom of the hole, then spread evenly
    first = float(along[int(np.argmax(pts[:, 1]))])
    centres = [(first + i * total / count) % total for i in range(count)]
    gap = np.zeros(len(pts), bool)
    for c in centres:
        d = np.abs(along - c)
        gap |= np.minimum(d, total - d) <= bridge_mm / 2
    pieces, current = [], []
    start = int(np.argmax(gap)) if gap.any() else 0
    order = np.roll(np.arange(len(pts)), -start)
    for i in order:
        if gap[i]:
            if len(current) >= 2:
                pieces.append(np.array(current))
            current = []
        else:
            current.append(pts[i])
    if len(current) >= 2:
        pieces.append(np.array(current))
    return pieces


def trace_outlines(picture: Path, out_dxf: Path, colours=2, width_mm=None, dpi=None, tool_mm=None, bridge_mm=None, paper=None, detail="normal", kerf_mm=None, keep="parts"):
    """Closed outlines of every non-background colour. Size: width_mm sets the traced picture's width,
    else dpi, else the picture's own resolution, else 300 dpi. Returns what was made and the cut checks."""
    pil = Image.open(picture)
    paper_mm_px = None
    if paper:
        rgb, paper_mm_px = part_photo(pil, paper)
    else:
        rgb = np.array(pil.convert("RGB"))
    h, w = rgb.shape[:2]
    if width_mm:
        mm_per_px = float(width_mm) / w
    elif paper_mm_px:
        mm_per_px = paper_mm_px
    else:
        res = dpi or (pil.info.get("dpi") or (300, 300))[0] or 300
        mm_per_px = 25.4 / float(res)
    stray, min_area, soften = DETAIL.get(detail, DETAIL["normal"])
    labels, centres = _colours(rgb, colours)
    back = _background(labels)
    doc = ezdxf.new("R2010")
    doc.units = ezdxf.units.MM
    msp = doc.modelspace()
    report = {"layers": [], "checks": {}, "mm_per_px": mm_per_px, "paper_found": bool(paper_mm_px) if paper else None}
    to_mm = lambda pts: [(x * mm_per_px, (h - y) * mm_per_px) for x, y in pts]
    for k, colour in enumerate(centres):
        if k == back:
            continue
        mask = labels == k
        if soften:
            mask = cv2.GaussianBlur(mask.astype(np.float32), (0, 0), soften) > 0.5
        if mask.mean() < 1e-5:
            continue
        name = "OUTLINE_{:02X}{:02X}{:02X}".format(*(int(v) for v in colour))
        layer = doc.layers.add(name)
        layer.rgb = tuple(int(v) for v in colour)
        shapes = _rings(mask, min_area)
        checks = cut_checks(mask, shapes, mm_per_px, tool_mm)
        if kerf_mm:
            # parts to keep: the cut runs outside them; openings to cut away: the cut runs inside them
            shapes = offset_shapes(shapes, (0.5 if keep == "parts" else -0.5) * float(kerf_mm) / mm_per_px)
        hole_ids = {id(r) for _o, hs in shapes for r in hs}
        bridged_count = 0
        for ring in [r for outer, holes in shapes for r in [outer] + holes]:
            ring_mm = to_mm(ring)
            pieces = bridged(ring_mm, float(bridge_mm)) if bridge_mm and id(ring) in hole_ids else None
            if pieces:
                bridged_count += 1
                for piece in pieces:
                    simple = cv2.approxPolyDP(np.array(piece, np.float32).reshape(-1, 1, 2), stray * mm_per_px, False).reshape(-1, 2)
                    msp.add_lwpolyline([tuple(q) for q in simple], close=False, dxfattribs={"layer": name})
                    report["nodes"] = report.get("nodes", 0) + len(simple)
                continue
            if CURVES:
                points = fit_curve(ring_mm, stray * mm_per_px, MAX_ARC_PX * mm_per_px)
                msp.add_lwpolyline(points, format="xyb", close=True, dxfattribs={"layer": name})
            else:
                simple = cv2.approxPolyDP(np.array(ring, np.float32).reshape(-1, 1, 2), stray, True).reshape(-1, 2)
                msp.add_lwpolyline(to_mm(simple), close=True, dxfattribs={"layer": name})
            report["nodes"] = report.get("nodes", 0) + (len(points) if CURVES else len(simple))
        if bridge_mm:
            checks["bridged"] = bridged_count
            checks["islands"] = max(checks["islands"] - bridged_count, 0)
        if "too_thin" in checks:
            checks["too_thin"] = [((x * mm_per_px), (h - y) * mm_per_px) for x, y in checks["too_thin"]]
        report["layers"].append({"layer": name, "colour": [int(v) for v in colour], **{k2: v for k2, v in checks.items() if k2 != "too_thin"},
                                 "too_thin": len(checks.get("too_thin", []))})
        report["checks"][name] = checks
    doc.saveas(str(out_dxf))
    write_svg(doc, Path(out_dxf).with_suffix(".svg"), w * mm_per_px, h * mm_per_px)
    write_pdf(doc, Path(out_dxf).with_suffix(".pdf"), w * mm_per_px, h * mm_per_px)
    write_plt(doc, Path(out_dxf).with_suffix(".plt"))
    report["dxf"] = str(out_dxf)
    report["size_mm"] = (round(w * mm_per_px, 2), round(h * mm_per_px, 2))
    return report


def write_plt(doc, out_plt):
    """The cut paths as HP-GL, which older vinyl cutters and plotters read: 40 plotter units to the millimetre, one pen."""
    from ezdxf import path as dxf_path
    lines = ["IN;", "SP1;"]
    for e in doc.modelspace().query("LWPOLYLINE"):
        pts = [(round(q.x * 40), round(q.y * 40)) for q in dxf_path.make_path(e).flattening(0.02, segments=8)]
        if e.closed and pts and pts[0] != pts[-1]:
            pts.append(pts[0])
        if len(pts) < 2:
            continue
        lines.append(f"PU{pts[0][0]},{pts[0][1]};")
        lines.append("PD" + ",".join(f"{x},{y}" for x, y in pts[1:]) + ";")
    lines += ["PU;", "SP0;"]
    Path(out_plt).write_text("\n".join(lines) + "\n", encoding="ascii")


def write_pdf(doc, out_pdf, width_mm, height_mm):
    """The same outlines as a one-page PDF at true size, for print-and-cut and laser software."""
    from ezdxf import path as dxf_path
    ops = [b"q 2.834646 0 0 2.834646 0 0 cm 1 J 1 j"]
    for layer in doc.layers:
        if not layer.dxf.name.startswith("OUTLINE_"):
            continue
        fill, cuts = [], []
        for e in doc.modelspace().query(f'LWPOLYLINE[layer=="{layer.dxf.name}"]'):
            pts = [(q.x, q.y) for q in dxf_path.make_path(e).flattening(0.01, segments=8)]
            if len(pts) >= 2:
                line = f"{pts[0][0]:.3f} {pts[0][1]:.3f} m " + " ".join(f"{x:.3f} {y:.3f} l" for x, y in pts[1:])
                (fill if e.closed else cuts).append(line + (" h" if e.closed else ""))
        r, g, b = (v / 255 for v in (layer.rgb or (0, 0, 0)))
        if fill:
            ops.append(f"{r:.3f} {g:.3f} {b:.3f} rg\n".encode() + "\n".join(fill).encode() + b"\nf*")
        if cuts:
            ops.append(b"1 0 0 RG 0.1 w\n" + "\n".join(cuts).encode() + b"\nS")
    ops.append(b"Q")
    content = b"\n".join(ops)
    w_pt, h_pt = width_mm * 72 / 25.4, height_mm * 72 / 25.4
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {w_pt:.3f} {h_pt:.3f}] /Contents 4 0 R /Resources << >> >>".encode(),
               f"<< /Length {len(content)} >>\nstream\n".encode() + content + b"\nendstream"]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for n, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{n} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    Path(out_pdf).write_bytes(bytes(out))


def write_svg(doc, out_svg, width_mm, height_mm):
    """The same outlines as an SVG in millimetres, for vinyl cutters and laser software; holes cut through (even-odd)."""
    from ezdxf import path as dxf_path
    parts = []
    for layer in doc.layers:
        if not layer.dxf.name.startswith("OUTLINE_"):
            continue
        d = []
        cuts = []
        for e in doc.modelspace().query(f'LWPOLYLINE[layer=="{layer.dxf.name}"]'):
            pts = [(q.x, height_mm - q.y) for q in dxf_path.make_path(e).flattening(0.01, segments=8)]
            if len(pts) >= 2:
                line = "M" + " L".join(f"{x:.3f},{y:.3f}" for x, y in pts)
                (d if e.closed else cuts).append(line + (" Z" if e.closed else ""))
        r, g, b = layer.rgb or (0, 0, 0)
        if d:
            parts.append(f'<path fill="#{r:02x}{g:02x}{b:02x}" fill-rule="evenodd" d="{" ".join(d)}"/>')
        if cuts:
            # a bridged hole is a cut line, red as laser software expects, not an edge of the fill
            parts.append(f'<path fill="none" stroke="#ff0000" stroke-width="0.1" d="{" ".join(cuts)}"/>')
    out_svg.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{width_mm:.3f}mm" height="{height_mm:.3f}mm" '
                       f'viewBox="0 0 {width_mm:.3f} {height_mm:.3f}">{"".join(parts)}</svg>\n', encoding="utf-8")


def closed_paths_ok(dxf_path):
    """Every path in the file closes on itself, as a cutter needs."""
    doc = ezdxf.readfile(str(dxf_path))
    open_paths = 0
    for e in doc.modelspace().query("LWPOLYLINE"):
        pts = [p[:2] for p in e.get_points()]
        if not e.closed and len(pts) > 1 and math.dist(pts[0], pts[-1]) > 0.1:
            open_paths += 1
    return open_paths == 0, open_paths
