"""Choices applied to a finished DXF: line colours and the drawing's scale."""
from __future__ import annotations

import re
from collections import Counter

import ezdxf
from ezdxf.math import Matrix44

COLOURS = {"black": (0, 0, 0), "white": (255, 255, 255)}
# "SCALE 1:100", "SCALE: 1/50", or a bare "1:100" on the sheet
SCALE_RE = re.compile(r"\b1\s*[:/]\s*(\d{1,5})\b")
SCALE_WORD = re.compile(r"\bSCALE\b", re.I)


def drawing_scale(texts):
    """The N of the 1:N scale printed on the sheet, or None when there is none or it is not to scale."""
    named, bare = Counter(), Counter()
    for t in texts:
        for m in SCALE_RE.finditer(t.text):
            n = int(m.group(1))
            if 1 < n <= 5000:
                (named if SCALE_WORD.search(t.text) else bare)[n] += 1
    pick = named or bare
    return pick.most_common(1)[0][0] if pick else None


COMMENT_HEIGHT_MM = 2.5


def add_comments(doc, comments, tf):
    """The PDF's review comments, on a layer of their own so they can be shown or hidden."""
    if not comments:
        return
    if "PDF_COMMENTS" not in doc.layers:
        doc.layers.add("PDF_COMMENTS", color=1)
    msp = doc.modelspace()
    for c in comments:
        attribs = {"layer": "PDF_COMMENTS"}
        for line in c["lines"]:
            pts = [tf(p) for p in line]
            if len(pts) >= 2:
                msp.add_lwpolyline(pts, dxfattribs=attribs)
        if c["text"]:
            x, y = tf(c["at"])
            for n, row in enumerate(c["text"].splitlines()):
                msp.add_text(row, height=COMMENT_HEIGHT_MM, dxfattribs=dict(attribs, insert=(x + 1.0, y - (n + 1) * COMMENT_HEIGHT_MM * 1.5)))


def apply_output(path, colours="smart", factor=1.0, comments=None, tf=None, profile=None, doc=None, note_paragraphs=False, dimension_objects=False):
    """Recolour and rescale a written DXF in place, with the PDF's comments added. Given the open drawing,
    it is changed and left for the caller to save."""
    opened = doc is not None
    doc = doc if opened else ezdxf.readfile(path)
    if comments and tf is not None:
        add_comments(doc, comments, tf)
    msp = doc.modelspace()
    for e in msp:
        if e.dxf.layer.startswith("REVIEW_"):
            continue
        if colours in COLOURS:
            e.rgb = COLOURS[colours]
        elif colours == "pdf" and not e.has_dxf_attrib("true_color"):
            # drawn in the CAD's own black-or-white colour: the PDF printed it black
            e.rgb = (0, 0, 0)
        elif colours == "smart" and e.has_dxf_attrib("true_color") and tuple(e.rgb) == (0, 0, 0):
            # black shows white on a dark CAD screen
            e.dxf.discard("true_color")
    if abs(factor - 1.0) >= 1e-9:
        m = Matrix44.scale(factor, factor, factor)
        for e in list(msp):
            try:
                e.transform(m)
            except (NotImplementedError, AttributeError, ezdxf.DXFError):
                pass
    if note_paragraphs:
        from .layers import notes_to_mtext
        notes_to_mtext(doc)
    if dimension_objects:
        from .dimensions import make_dimensions
        make_dimensions(doc)
    if profile:
        from .profiles import apply_profile
        apply_profile(doc, profile)
    if not opened:
        doc.saveas(path)
