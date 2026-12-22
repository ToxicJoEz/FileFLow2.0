"""Review comments a PDF carries on top of its drawing: clouds, notes, boxes, lines and pen marks."""
from __future__ import annotations

import ctypes
import math

import pypdfium2 as pdfium
import pypdfium2.raw as raw

LAYER = "PDF_COMMENTS"
KINDS = {
    raw.FPDF_ANNOT_POLYGON: "polygon", raw.FPDF_ANNOT_POLYLINE: "polyline", raw.FPDF_ANNOT_SQUARE: "square",
    raw.FPDF_ANNOT_CIRCLE: "circle", raw.FPDF_ANNOT_LINE: "line", raw.FPDF_ANNOT_INK: "ink",
    raw.FPDF_ANNOT_FREETEXT: "text", raw.FPDF_ANNOT_TEXT: "note",
}


def _string(annot, key):
    size = raw.FPDFAnnot_GetStringValue(annot, key.encode(), None, 0)
    if size <= 2:
        return ""
    buf = ctypes.create_string_buffer(size)
    raw.FPDFAnnot_GetStringValue(annot, key.encode(), ctypes.cast(buf, ctypes.POINTER(raw.FPDF_WCHAR)), size)
    return buf.raw[:size - 2].decode("utf-16-le", errors="ignore").strip()


def _points(buf, count):
    return [(buf[i].x, buf[i].y) for i in range(count)]


def _rect(annot):
    r = raw.FS_RECTF()
    if not raw.FPDFAnnot_GetRect(annot, ctypes.byref(r)):
        return None
    return min(r.left, r.right), min(r.bottom, r.top), max(r.left, r.right), max(r.bottom, r.top)


def _colour(annot):
    rgba = [ctypes.c_uint() for _ in range(4)]
    if raw.FPDFAnnot_GetColor(annot, raw.FPDFANNOT_COLORTYPE_Color, *[ctypes.byref(v) for v in rgba]):
        return tuple(v.value for v in rgba[:3])
    return None


def _shape(annot, kind):
    """The comment's marks as polylines in PDF user space."""
    if kind in ("polygon", "polyline"):
        n = raw.FPDFAnnot_GetVertices(annot, None, 0)
        if n < 2:
            return []
        buf = (raw.FS_POINTF * n)()
        raw.FPDFAnnot_GetVertices(annot, buf, n)
        pts = _points(buf, n)
        return [pts + [pts[0]] if kind == "polygon" else pts]
    if kind == "ink":
        out = []
        for i in range(raw.FPDFAnnot_GetInkListCount(annot)):
            n = raw.FPDFAnnot_GetInkListPath(annot, i, None, 0)
            if n >= 2:
                buf = (raw.FS_POINTF * n)()
                raw.FPDFAnnot_GetInkListPath(annot, i, buf, n)
                out.append(_points(buf, n))
        return out
    if kind == "line":
        a, b = raw.FS_POINTF(), raw.FS_POINTF()
        if raw.FPDFAnnot_GetLine(annot, ctypes.byref(a), ctypes.byref(b)):
            return [[(a.x, a.y), (b.x, b.y)]]
        return []
    rect = _rect(annot)
    if rect is None:
        return []
    x0, y0, x1, y1 = rect
    if kind == "circle":
        cx, cy, rx, ry = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2
        return [[(cx + rx * math.cos(t * math.pi / 24), cy + ry * math.sin(t * math.pi / 24)) for t in range(49)]]
    if kind == "square":
        return [[(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]]
    return []


def page_comments(pdf_path: str, page_index: int):
    """[{kind, lines, text, at, height, colour}] in the same page space the drawing is read in."""
    doc = pdfium.PdfDocument(pdf_path)
    try:
        page = doc[page_index]
        x0, y0, x1, y1 = page.get_mediabox()
        turn = page.get_rotation() % 360

        def place(x, y):
            # as the drawing reader places a turned page
            if turn == 90:
                return y - y0, x1 - x
            if turn == 180:
                return x1 - x, y1 - y
            if turn == 270:
                return y1 - y, x - x0
            return x - x0, y - y0

        out = []
        for i in range(raw.FPDFPage_GetAnnotCount(page.raw)):
            annot = raw.FPDFPage_GetAnnot(page.raw, i)
            if not annot:
                continue
            try:
                kind = KINDS.get(raw.FPDFAnnot_GetSubtype(annot))
                if kind is None:
                    continue
                text = _string(annot, "Contents")
                rect = _rect(annot)
                lines = [[place(x, y) for x, y in line] for line in _shape(annot, kind)]
                if not lines and not text:
                    continue
                at = place(rect[0], rect[3]) if rect else (lines[0][0] if lines else (0.0, 0.0))
                out.append({"kind": kind, "lines": lines, "text": text, "at": at, "colour": _colour(annot)})
            finally:
                raw.FPDFPage_CloseAnnot(annot)
        return out
    finally:
        doc.close()
