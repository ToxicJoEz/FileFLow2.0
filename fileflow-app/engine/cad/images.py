"""Pull embedded pictures out of PDF pages with their placement."""
from __future__ import annotations

import base64
import mimetypes
from dataclasses import dataclass
from pathlib import Path

from PIL import Image
import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

MIN_SIDE_PT = 2.0
PREVIEW_PICTURES = frozenset({".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".gif", ".webp"})
PREVIEW_PICTURE_BYTES = 50 * 1024 * 1024


@dataclass
class Picture:
    pil: object          # PIL image
    bounds: tuple        # left, bottom, right, top in page points
    page_area: float     # fraction of the page it covers


def display_space(mediabox, rotation):
    """Same page-to-display mapping pdfminer applies, so pictures line up with paths."""
    x0, y0, x1, y1 = mediabox
    if rotation == 90:
        return lambda x, y: (y - y0, x1 - x)
    if rotation == 180:
        return lambda x, y: (x1 - x, y1 - y)
    if rotation == 270:
        return lambda x, y: (y1 - y, x - x0)
    return lambda x, y: (x - x0, y - y0)


def page_pictures(pdf_path: str, page_index: int):
    doc = pdfium.PdfDocument(pdf_path)
    try:
        page = doc[page_index]
        w, h = page.get_size()
        rotation = page.get_rotation() % 360
        to_display = display_space(page.get_mediabox(), rotation)
        out = []
        for obj in page.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_IMAGE], max_depth=8):
            left, bottom, right, top = obj.get_bounds()
            if right - left < MIN_SIDE_PT or top - bottom < MIN_SIDE_PT:
                continue
            try:
                pil = obj.get_bitmap(render=True).to_pil()
            except Exception:
                try:
                    pil = obj.get_bitmap(render=False).to_pil()
                except Exception:
                    continue
            seen = pil
            if pil.mode in ("RGBA", "LA"):
                # a stencil (a QR code, a logo) is one colour shaped by its transparency: judge it as printed on paper
                seen = Image.new("RGB", pil.size, (255, 255, 255))
                seen.paste(pil.convert("RGBA"), mask=pil.getchannel("A"))
            low, high = seen.convert("L").getextrema()
            # one flat tone is a mask the PDF draws through, not a printed picture
            if high - low < 8:
                continue
            if rotation:
                pil = pil.rotate(-rotation, expand=True)
            (ax, ay), (bx, by) = to_display(left, bottom), to_display(right, top)
            box = (min(ax, bx), min(ay, by), max(ax, bx), max(ay, by))
            out.append(Picture(pil, box, (right - left) * (top - bottom) / (w * h)))
        return out
    finally:
        doc.close()


def svg_images(doc, to_page):
    """The drawing's pictures as SVG, placed by to_page (x, y) -> (x, y). Layers that are off stay out, and a missing file is left out."""
    hidden = {lay.dxf.name.upper() for lay in doc.layers if lay.is_off() or lay.is_frozen()}
    base = Path(doc.filename).parent if doc.filename else Path.cwd()
    out = []
    for e in doc.modelspace().query("IMAGE"):
        if e.dxf.layer.upper() in hidden or e.image_def is None:
            continue
        # only pictures inside the drawing's own folder: a DXF can name any path, network shares included
        try:
            file = (base / e.image_def.dxf.filename.replace("\\", "/")).resolve()
            inside = file.is_relative_to(base.resolve())
        except (OSError, ValueError):
            continue
        if not inside or str(file).startswith("\\\\") or file.suffix.lower() not in PREVIEW_PICTURES \
                or not file.is_file() or file.stat().st_size > PREVIEW_PICTURE_BYTES:
            continue
        w, h = e.dxf.image_size.x, e.dxf.image_size.y
        at, u, v = e.dxf.insert, e.dxf.u_pixel, e.dxf.v_pixel
        ox, oy = to_page(at.x, at.y)
        ux, uy = to_page(at.x + u.x, at.y + u.y)
        vx, vy = to_page(at.x + v.x, at.y + v.y)
        tx, ty = to_page(at.x + h * v.x, at.y + h * v.y)
        data = base64.b64encode(file.read_bytes()).decode("ascii")
        kind = mimetypes.guess_type(file.name)[0] or "image/png"
        out.append(f'<image width="{w:g}" height="{h:g}" preserveAspectRatio="none" href="data:{kind};base64,{data}" '
                   f'transform="matrix({ux - ox:.6f} {uy - oy:.6f} {ox - vx:.6f} {oy - vy:.6f} {tx:.3f} {ty:.3f})"/>')
    return "".join(out)
