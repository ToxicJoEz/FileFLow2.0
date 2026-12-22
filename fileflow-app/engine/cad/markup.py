"""Red and blue pen mark-ups on a colour scan: kept out of the drawing's line work and turned into review comments."""
from __future__ import annotations

import cv2
import numpy as np

PEN_MARGIN = 60        # a pen colour stands this far above the other two channels
PEN_LEVEL = 110        # and is at least this bright in its own channel
MIN_MARK_PX = 150      # fewer marked pixels than this is a speck of colour, not a mark-up
GROUP_PX = 25          # pen strokes this close together are one mark
SIMPLIFY_PX = 1.5
MAX_PAGE_SHARE = 0.15   # more colour than this is coloured paper
MAX_INK_SHARE = 0.5     # pen is added to a drawing, so most of the ink is still the drawing's own


def pen_mask(pil):
    """Pixels written in red or blue pen, or None when the scan has no colour mark-up."""
    if pil.mode not in ("RGB", "RGBA", "P"):
        return None
    rgb = np.asarray(pil.convert("RGB")).astype(np.int16)
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    red = (r >= PEN_LEVEL) & (r - np.maximum(g, b) >= PEN_MARGIN)
    blue = (b >= PEN_LEVEL) & (b - np.maximum(r, g) >= PEN_MARGIN)
    mask = (red | blue).astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    marked = int(np.count_nonzero(mask))
    if marked < MIN_MARK_PX or marked > MAX_PAGE_SHARE * mask.size:
        return None
    # a blueprint or a drawing printed in colour: the colour is the drawing itself, not a reviewer's pen
    dark = int(np.count_nonzero(rgb.max(axis=2) < 110))
    return mask if marked <= MAX_INK_SHARE * (marked + dark) else None


def without_pen(pil, mask):
    """The scan with the pen marks taken off, so the drawing is traced without them. A drawing line the pen
    crossed is joined up again: ink either side of the mark is closed across it, and only inside it."""
    from PIL import Image
    rgb = np.array(pil.convert("RGB"))
    grown = cv2.dilate(mask, np.ones((5, 5), np.uint8)) > 0
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    paper = np.percentile(rgb.reshape(-1, 3), 90, axis=0).astype(np.uint8)
    ink = ((gray < 140) & ~grown).astype(np.uint8)
    half = float(np.percentile(cv2.distanceTransform(mask, cv2.DIST_L2, 3)[mask > 0], 90))
    reach = int(np.clip(1.5 * (2 * half + 4), 7, 31)) | 1
    across = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (reach, reach))) > 0
    rgb[grown] = paper
    rgb[grown & across] = np.percentile(rgb[ink > 0], 20, axis=0).astype(np.uint8) if ink.any() else 0
    return Image.fromarray(rgb)


def pen_comments(mask, to_pt, read_text):
    """[{kind, lines, text, at, colour}] for each mark, its strokes as outlines and any words read from it."""
    pen_only = np.where(mask > 0, 0, 255).astype(np.uint8)
    words = read_text(pen_only, [])
    joined = cv2.dilate(mask, np.ones((GROUP_PX, GROUP_PX), np.uint8))
    # the words of one written phrase are one comment
    for box, _t in words:
        x0, y0 = np.floor(box.min(axis=0)).astype(int)
        x1, y1 = np.ceil(box.max(axis=0)).astype(int)
        cv2.rectangle(joined, (int(x0), int(y0)), (int(x1), int(y1)), 255, -1)
    n, labels, stats, _c = cv2.connectedComponentsWithStats(joined, connectivity=8)
    marks = []
    for i in range(1, n):
        x, y, w, h = stats[i, :4]
        part = np.where(labels[y:y + h, x:x + w] == i, mask[y:y + h, x:x + w], 0).astype(np.uint8)
        if np.count_nonzero(part) < MIN_MARK_PX // 5:
            continue
        contours, _h = cv2.findContours(part, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        lines = []
        for c in contours:
            if cv2.contourArea(c) < 4 and len(c) < 6:
                continue
            simple = cv2.approxPolyDP(c, SIMPLIFY_PX, True).reshape(-1, 2)
            pts = [to_pt(px + x, py + y) for px, py in simple]
            if len(pts) >= 2:
                lines.append(pts + [pts[0]])
        said = [(box, txt) for box, txt in words
                if x <= float(np.mean(box[:, 0])) <= x + w and y <= float(np.mean(box[:, 1])) <= y + h]
        said.sort(key=lambda bt: (round(float(bt[0][:, 1].min()) / 20), float(bt[0][:, 0].min())))
        text = "\n".join(t for _b, t in said if t.strip())
        marks.append({"kind": "ink", "lines": lines, "text": text, "at": to_pt(x, y), "colour": (255, 0, 0), "pen": True})
    return marks
