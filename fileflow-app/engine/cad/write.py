"""Write a page to DXF in paper millimetres, honouring /Rotate."""
from __future__ import annotations

import math
from pathlib import Path

import ezdxf
from ezdxf import colors
from ezdxf.enums import TextEntityAlignment
from ezdxf.fonts import fonts
from shapely import STRtree, make_valid, unary_union
from shapely.geometry import LineString, Polygon, box

from .clean import chain, dedupe
from .layers import assign_layers
from .recognise import classify

PT_TO_MM = 25.4 / 72
CAP_HEIGHT = 0.7  # cap height / font size
ZERO_LENGTH = 0.02  # mm
DOT_MIN_WIDTH = 1.4  # pt: a stroke this wide with no length still prints a dot

LAYERS = {
    "GEOMETRY": 7,
    "FILLS": 8,
    "TEXT": 7,
    "PICTURES": 7,
    "REVIEW_SCAN_IMAGE": 7,
    "REVIEW_WHITE_FILLS": 9,  # white masks, off by default
    "REVIEW_WHITE_LINES": 9,
    "REVIEW_TEXT_SHAPES": 9,  # glyph outlines that became text, off by default
}
WHITE = 245

UNSURE_APP = "REDRAFT"
UNSURE_SCORE = 0.97    # scanned words read below this are listed for checking

def page_transform(page):
    """PDF point -> DXF mm, applying the page's display rotation."""
    w, h, rot = page.width, page.height, page.rotation

    def tf(p):
        x, y = p
        if rot == 90:
            x, y = y, w - x
        elif rot == 180:
            x, y = w - x, h - y
        elif rot == 270:
            x, y = h - y, x
        return (x * PT_TO_MM, y * PT_TO_MM)

    return tf, (-rot) % 360


def bezier(p0, c1, c2, p3, tol_pt=0.15):
    """Flatten a cubic Bezier (points after p0)."""
    span = math.dist(p0, c1) + math.dist(c1, c2) + math.dist(c2, p3)
    n = max(2, min(64, int(math.sqrt(span / tol_pt))))
    pts = []
    for i in range(1, n + 1):
        t = i / n
        a, b, c, d = (1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3
        pts.append((a * p0[0] + b * c1[0] + c * c2[0] + d * p3[0],
                    a * p0[1] + b * c1[1] + c * c2[1] + d * p3[1]))
    return pts


def flatten(path):
    pts = [path.start]
    for seg in path.segments:
        if seg[0] == "l":
            pts.append(seg[1])
        else:
            pts.extend(bezier(pts[-1], seg[1], seg[2], seg[3]))
    return pts


def true_color(rgb):
    return colors.rgb2int(rgb) if rgb else None


def ttf_for(pdf_font: str) -> str:
    """Closest Windows TrueType file for a PDF font name."""
    n = pdf_font.split("+")[-1].lower()
    bold = "bold" in n or "black" in n or "heavy" in n
    italic = "italic" in n or "oblique" in n
    if "narrow" in n or "condensed" in n:
        return "arialnb.ttf" if bold else "arialn.ttf"
    if "courier" in n or "mono" in n or "consol" in n:
        return {(0, 0): "cour.ttf", (1, 0): "courbd.ttf", (0, 1): "couri.ttf", (1, 1): "courbi.ttf"}[(bold, italic)]
    if "times" in n or "roman" in n or "serif" in n and "sans" not in n:
        return {(0, 0): "times.ttf", (1, 0): "timesbd.ttf", (0, 1): "timesi.ttf", (1, 1): "timesbi.ttf"}[(bold, italic)]
    return {(0, 0): "arial.ttf", (1, 0): "arialbd.ttf", (0, 1): "ariali.ttf", (1, 1): "arialbi.ttf"}[(bold, italic)]


def cap_ratio(ttf: str) -> float:
    """Capital letter height / font size for the font family."""
    if ttf.startswith("times"):
        return 0.662
    if ttf.startswith("cour"):
        return 0.571
    return 0.716


def text_style(doc, ttf, cache):
    if ttf not in cache:
        name = "PDF_" + ttf.rsplit(".", 1)[0].upper()
        if name not in doc.styles:
            doc.styles.add(name, font=ttf)
        cache[ttf] = name
    return cache[ttf]


def fit_width(text, ttf, height, length_mm):
    """Width factor that gives the text the same length as in the PDF."""
    if length_mm <= 0:
        return 1.0
    try:
        natural = fonts.make_font(ttf, height, 1.0).text_width(text)
    except Exception:
        return 1.0
    if natural <= 0:
        return 1.0
    return min(3.0, max(0.3, length_mm / natural))


def linetype_for(doc, dash, cache):
    """DXF linetype for a PDF dash pattern (page units -> mm)."""
    if not dash:
        return None
    if dash not in cache:
        mm = [v * PT_TO_MM for v in dash]
        pattern = [sum(mm)] + [v if i % 2 == 0 else -v for i, v in enumerate(mm)]
        name = f"PDF_DASH_{len(cache) + 1}"
        doc.linetypes.add(name, pattern=pattern, description="PDF dash " + " ".join(f"{v:g}" for v in dash))
        cache[dash] = name
    return cache[dash]


class WhiteMasks:
    """White fills hide whatever the PDF drew before them."""

    def __init__(self, paths, flat):
        self.polys, self.orders = [], []
        for order, (path, pts) in enumerate(zip(paths, flat)):
            if path.fill and path.fill_rgb is not None and min(path.fill_rgb) >= WHITE and len(pts) >= 3:
                poly = make_valid(Polygon(pts))
                if not poly.is_empty and poly.area > 0:
                    self.polys.append(poly)
                    self.orders.append(order)
        self.tree = STRtree(self.polys) if self.polys else None

    def over(self, pts, order):
        """Union of masks drawn after `order` that touch these points, or None."""
        if self.tree is None or not self.orders or order > self.orders[-1]:
            return None
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        hits = [i for i in self.tree.query(box(min(xs), min(ys), max(xs), max(ys))) if self.orders[i] > order]
        if not hits:
            return None
        shape = LineString(pts) if len(pts) >= 2 else None
        hits = [i for i in hits if shape is None or self.polys[i].intersects(shape)]
        return unary_union([self.polys[i] for i in hits]) if hits else None


def visible_pieces(pts, closed, cover):
    line = LineString(list(pts) + ([pts[0]] if closed else []))
    rest = line.difference(cover)
    parts = getattr(rest, "geoms", [rest])
    return [list(g.coords) for g in parts if g.geom_type == "LineString" and len(g.coords) >= 2 and g.length > 1e-6]


def visible_areas(pts, cover):
    """Fill outline minus later white masks -> list of [outer ring, holes...]."""
    if cover is None:
        return [[pts]]
    area = make_valid(Polygon(pts)).difference(cover)
    out = []
    for g in getattr(area, "geoms", [area]):
        if g.geom_type == "Polygon" and g.area > 1e-6:
            out.append([list(g.exterior.coords)] + [list(r.coords) for r in g.interiors])
    return out


def add_pictures(doc, msp, pictures, tf, out_path, stats):
    if not pictures:
        return
    out_path = Path(out_path)
    folder = out_path.with_name(out_path.stem + " images")
    folder.mkdir(exist_ok=True)
    for n, pic in enumerate(pictures, 1):
        name = f"picture {n}.png"
        pic.pil.save(folder / name)
        left, bottom, right, top = pic.bounds
        (x0, y0), (x1, y1) = tf((left, bottom)), tf((right, top))
        image_def = doc.add_image_def(f"{folder.name}/{name}", size_in_pixel=pic.pil.size)
        layer = "REVIEW_SCAN_IMAGE" if pic.page_area > 0.5 else "PICTURES"
        msp.add_image(image_def, insert=(min(x0, x1), min(y0, y1)),
                      size_in_units=(abs(x1 - x0), abs(y1 - y0)), dxfattribs={"layer": layer})
        stats["pictures"] += 1


def _stroke_length(pts):
    return sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))


def write_dxf(page, out_path, pictures=(), keep_open=False):
    doc = ezdxf.new("R2010", setup=True)
    doc.units = ezdxf.units.MM
    for name, aci in LAYERS.items():
        layer = doc.layers.add(name, color=aci)
        if name.startswith("REVIEW_"):
            layer.off()
    msp = doc.modelspace()
    tf, turn = page_transform(page)
    stats = {"polylines": 0, "hatches": 0, "texts": 0, "white_fills": 0, "circles": 0, "arcs": 0, "pictures": 0}
    strokes = []
    dashes = {}

    add_pictures(doc, msp, pictures, tf, out_path, stats)

    flat = [[tf(p) for p in flatten(path)] for path in page.paths]
    masks = WhiteMasks(page.paths, flat)

    for order, (path, pts) in enumerate(zip(page.paths, flat)):
        if len(pts) < 2:
            continue
        if path.role == "text_shape":
            if path.fill and len(pts) >= 3:
                shape = msp.add_hatch(dxfattribs={"layer": "REVIEW_TEXT_SHAPES"})
                shape.paths.add_polyline_path(pts, is_closed=True)
            else:
                msp.add_lwpolyline(pts, close=path.closed, dxfattribs={"layer": "REVIEW_TEXT_SHAPES"})
            continue
        white = path.fill_rgb is not None and min(path.fill_rgb) >= WHITE
        cover = masks.over(pts, order)
        if path.fill and white:
            msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": "REVIEW_WHITE_FILLS"})
            stats["white_fills"] += 1
        elif path.fill and len(pts) >= 3:
            for outline in visible_areas(pts, cover):
                hatch = msp.add_hatch(dxfattribs={"layer": "FILLS"})
                for ring in outline:
                    hatch.paths.add_polyline_path(ring, is_closed=True)
                for hole in path.holes:
                    hatch.paths.add_polyline_path([tf(q) for q in hole], is_closed=True)
                if path.fill_rgb:
                    hatch.rgb = path.fill_rgb
                stats["hatches"] += 1
        if path.stroke and path.stroke_rgb is not None and min(path.stroke_rgb) >= WHITE:
            msp.add_lwpolyline(pts, close=path.closed, dxfattribs={"layer": "REVIEW_WHITE_LINES"})
            continue
        if cover is not None and (path.stroke or not path.fill):
            for piece in visible_pieces(pts, path.closed, cover):
                strokes.append((piece, False, path.stroke_rgb, path.width, path.dash))
            stats["hidden_parts_cut"] = stats.get("hidden_parts_cut", 0) + 1
            continue
        if path.stroke or (not path.fill):
            shape = classify(pts, path.closed)
            attribs = {"layer": "GEOMETRY"}
            if shape:
                if shape[0] == "circle":
                    e = msp.add_circle(tuple(shape[1]), shape[2], dxfattribs=attribs)
                    stats["circles"] += 1
                else:
                    e = msp.add_arc(tuple(shape[1]), shape[2], shape[3], shape[4], dxfattribs=attribs)
                    stats["arcs"] += 1
                if path.stroke_rgb:
                    e.rgb = path.stroke_rgb
                lt = linetype_for(doc, path.dash, dashes)
                if lt:
                    e.dxf.linetype = lt
                continue
            strokes.append((pts, path.closed, path.stroke_rgb, path.width, path.dash))

    long_enough = [it for it in strokes if it[1] or it[3] >= DOT_MIN_WIDTH or _stroke_length(it[0]) > ZERO_LENGTH]
    stats["zero_length_dropped"] = len(strokes) - len(long_enough)
    strokes, stats["repeats_merged"] = dedupe(long_enough)
    strokes, stats["pieces_joined"] = chain(strokes)
    for pts, closed, rgb, width, dash in strokes:
        pl = msp.add_lwpolyline(pts, close=closed, dxfattribs={"layer": "GEOMETRY"})
        lt = linetype_for(doc, dash, dashes)
        if lt:
            pl.dxf.linetype = lt
            pl.dxf.flags |= 128  # pattern runs on across vertices
        if rgb:
            pl.rgb = rgb
        if width:
            pl.dxf.lineweight = min(211, max(0, int(round(width * PT_TO_MM * 100))))
        stats["polylines"] += 1

    styles = {}
    for t in page.texts:
        x, y = tf((t.x, t.y))
        ttf = ttf_for(t.font)
        height = max(t.size * cap_ratio(ttf) * PT_TO_MM, 0.1)
        e = msp.add_text(t.text, height=height, rotation=(t.angle + turn) % 360,
                         dxfattribs={"layer": "TEXT", "style": text_style(doc, ttf, styles),
                                     "width": fit_width(t.text, ttf, height, t.length * PT_TO_MM)})
        e.set_placement((x, y), align=TextEntityAlignment.LEFT)
        if t.rgb and t.rgb != (0, 0, 0):
            e.rgb = t.rgb
        if t.score < UNSURE_SCORE:
            if UNSURE_APP not in doc.appids:
                doc.appids.new(UNSURE_APP)
            e.set_xdata(UNSURE_APP, [(1000, "unsure"), (1040, round(t.score, 3))])
            stats["unsure"] = stats.get("unsure", 0) + 1
        stats["texts"] += 1

    stats["layers"] = assign_layers(doc, msp)
    if "GEOMETRY" in doc.layers and not any(e.dxf.layer == "GEOMETRY" for e in msp):
        doc.layers.remove("GEOMETRY")
    if keep_open:
        stats["doc"] = doc
    else:
        doc.saveas(out_path)
    return stats
