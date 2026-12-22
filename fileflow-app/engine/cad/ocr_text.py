"""Recover text the PDF does not give back as characters: broken font maps and text drawn as outlines."""
from __future__ import annotations

import math
import re

import numpy as np

from .read import Text

MIN_GLYPHS = 12        # outline shapes needed before a page is checked
MIN_LINE_GLYPHS = 3    # outline shapes needed in one area before it is read
OCR_SCORE = 0.8
RENDER_PX_PER_PT = 4.0  # 288 dpi crops
MAX_CROP_PX = 3000
OCR_BOX_TO_SIZE = 0.66  # OCR box height -> font size
STROKE_TEXT = True     # lettering drawn as pen strokes (plotted CAD fonts) is read back as text
STROKE_MAX_PT = 20.0   # a stroke piece of a letter is no bigger than this
STROKE_MAX_WIDTH = 1.2
TILE_PT = 300.0        # big areas are read in tiles this size, so the lettering stays sharp
TILE_OVERLAP_PT = 40.0
_BROKEN = re.compile(r"\(cid:\d+\)|[�\x00-\x08\x0e-\x1f]")


def broken(text: str) -> bool:
    bad = sum(len(m.group(0)) for m in _BROKEN.finditer(text))
    return bad > 0.3 * max(len(text), 1)


def _path_box(path):
    pts = [path.start] + [s[-1] for s in path.segments] + [p for s in path.segments if s[0] == "c" for p in s[1:3]]
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def _glyph_like(path, box):
    if not path.fill or path.stroke:
        return False
    if path.fill_rgb is not None and min(path.fill_rgb) >= 200:
        return False
    w, h = box[2] - box[0], box[3] - box[1]
    return 1.0 <= max(w, h) <= 40 and max(w, h) <= 4 * max(min(w, h), 0.3) + 6 and len(path.segments) >= 3


def _stroke_like(path, box):
    """A thin pen stroke the size of a letter or part of one."""
    if not path.stroke or path.fill or path.dash or path.width > STROKE_MAX_WIDTH:
        return False
    if path.stroke_rgb is not None and min(path.stroke_rgb) >= 200:
        return False
    return max(box[2] - box[0], box[3] - box[1]) <= STROKE_MAX_PT


def _reads_like_text(boxes):
    """At least MIN_LINE_GLYPHS shapes on one baseline, similar height, close together, varied widths."""
    if len(boxes) < MIN_LINE_GLYPHS:
        return False
    heights = sorted(b[3] - b[1] for b in boxes)
    mid = heights[len(heights) // 2]
    tall = sorted((b for b in boxes if b[3] - b[1] >= 0.45 * mid), key=lambda b: b[1])
    rows, cur = [], []
    for b in tall:
        if cur and b[1] - cur[0][1] > 0.25 * mid:
            rows.append(cur)
            cur = []
        cur.append(b)
    if cur:
        rows.append(cur)
    for row in rows:
        row.sort(key=lambda b: b[0])
        run = [row[0]]
        for b in row[1:]:
            prev = run[-1]
            h = max(prev[3] - prev[1], b[3] - b[1])
            close = b[0] - prev[2] < 1.2 * h
            similar = abs((b[3] - b[1]) - (prev[3] - prev[1])) < 0.45 * h
            run = run + [b] if close and similar else [b]
            if len(run) >= MIN_LINE_GLYPHS:
                widths = np.array([r[2] - r[0] for r in run])
                if widths.std() > 0.08 * widths.mean() or len(run) >= 6:
                    return True
    return False


def _regions(boxes, pad=None):
    """Merge nearby boxes into crop regions."""
    regions = []
    for b in sorted(boxes):
        gh = max(b[3] - b[1], 2.0)
        b = (b[0] - 3 * gh, b[1] - 0.8 * gh, b[2] + 3 * gh, b[3] + 0.8 * gh)
        for i, r in enumerate(regions):
            if b[0] <= r[2] and r[0] <= b[2] and b[1] <= r[3] and r[1] <= b[3]:
                regions[i] = (min(r[0], b[0]), min(r[1], b[1]), max(r[2], b[2]), max(r[3], b[3]))
                break
        else:
            regions.append(b)
    changed = True
    while changed:
        changed = False
        out = []
        for r in regions:
            for i, o in enumerate(out):
                if r[0] <= o[2] and o[0] <= r[2] and r[1] <= o[3] and o[1] <= r[3]:
                    out[i] = (min(r[0], o[0]), min(r[1], o[1]), max(r[2], o[2]), max(r[3], o[3]))
                    changed = True
                    break
            else:
                out.append(r)
        regions = out
    return regions


def _ocr_region(pdf_page, region):
    """OCR one page area. Returns [(text, box, angle, baseline start, length, height)] in page points."""
    from .scan import ocr_engine
    x0, y0, x1, y1 = region
    scale = min(RENDER_PX_PER_PT, MAX_CROP_PX / max(x1 - x0, y1 - y0, 1))
    w, h = pdf_page.get_size()
    x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, w), min(y1, h)
    crop = (x0, y0, w - x1, h - y1)
    img = pdf_page.render(scale=scale, crop=crop, draw_annots=False).to_numpy()
    if img.ndim == 3 and img.shape[2] == 4:
        img = img[:, :, :3]
    res = ocr_engine()(np.ascontiguousarray(img), use_det=True, use_cls=True, use_rec=True)
    out = []
    for box, txt, score in zip(res.boxes if res.boxes is not None else [], res.txts or [], res.scores or []):
        if score < OCR_SCORE or not txt.strip() or (len(txt.strip()) < 2 and score < 0.9):
            continue
        b = np.array(box, float)
        pts = [(x0 + px / scale, y1 - py / scale) for px, py in b]
        bl, br = pts[3], pts[2]
        angle = math.degrees(math.atan2(br[1] - bl[1], br[0] - bl[0]))
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        out.append((txt.strip(), (min(xs), min(ys), max(xs), max(ys)), angle, bl, math.dist(bl, br),
                    math.dist(pts[0], pts[3])))
    return out


def _ocr_tiled(pdf_page, region):
    """A big area read in overlapping tiles; a word read twice where tiles overlap is kept once."""
    x0, y0, x1, y1 = region
    if max(x1 - x0, y1 - y0) <= TILE_PT + TILE_OVERLAP_PT:
        return _ocr_region(pdf_page, region)
    step = TILE_PT - TILE_OVERLAP_PT
    found = []
    y = y0
    while y < y1:
        x = x0
        while x < x1:
            for w in _ocr_region(pdf_page, (x, y, min(x + TILE_PT, x1), min(y + TILE_PT, y1))):
                b = w[1]
                # a word cut by a tile edge is read whole by the next tile
                cut = (b[0] - x < 1 and x > x0) or (b[1] - y < 1 and y > y0) or (x + TILE_PT - b[2] < 1 and x + TILE_PT < x1)                     or (y + TILE_PT - b[3] < 1 and y + TILE_PT < y1)
                if cut:
                    continue
                same = next((i for i, o in enumerate(found) if _overlap(o[1], b) > 0.5), None)
                if same is None:
                    found.append(w)
                elif len(w[0]) > len(found[same][0]):
                    found[same] = w
            x += step
        y += step
    return found


def _overlap(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    return w * h / max(min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1])), 1e-9)


def _join_lines(words):
    """Join OCR words that sit on one baseline with a word-sized gap."""
    lines = []
    for w in sorted(words, key=lambda w: w[3][1]):
        for line in lines:
            ref = line[0]
            if abs(w[3][1] - ref[3][1]) < 0.35 * ref[5] and abs(w[5] - ref[5]) < 0.35 * ref[5]:
                line.append(w)
                break
        else:
            lines.append([w])
    out = []
    for line in lines:
        line.sort(key=lambda w: w[3][0])
        cur = line[0]
        for w in line[1:]:
            txt, box, ang, bl, length, height = cur
            gap = w[3][0] - (bl[0] + length)
            if abs(ang) < 5 and abs(w[2]) < 5 and -0.7 * height < gap < 1.5 * height:
                nb = (min(box[0], w[1][0]), min(box[1], w[1][1]), max(box[2], w[1][2]), max(box[3], w[1][3]))
                cur = (txt + " " + w[0], nb, ang, bl, w[3][0] + w[4] - bl[0], max(height, w[5]))
            else:
                out.append(cur)
                cur = w
        out.append(cur)
    return out


def adopt_outlines(page):
    """Some PDFs print letter shapes over an invisible text layer: size the text from what is printed."""
    hidden = [t for t in page.texts if t.invisible and t.length and abs(t.angle) < 1 and not broken(t.text)]
    if not hidden:
        return 0
    shapes = []
    for path in page.paths:
        box = _path_box(path)
        if max(box[2] - box[0], box[3] - box[1]) <= 30 and path.role != "text_shape":
            shapes.append((path, box))
    if not shapes:
        return 0
    centres = np.array([((b[0] + b[2]) / 2, (b[1] + b[3]) / 2) for _p, b in shapes])
    adopted = 0
    for t in hidden:
        on = (centres[:, 0] >= t.x - 0.5) & (centres[:, 0] <= t.x + t.length + 0.5)
        on &= (centres[:, 1] >= t.y - 0.5 * t.size) & (centres[:, 1] <= t.y + 2.2 * t.size)
        idx = np.nonzero(on)[0]
        if len(idx) < max(2, 0.6 * len(t.text.replace(" ", ""))):
            continue
        heights = sorted(shapes[i][1][3] - shapes[i][1][1] for i in idx)
        cap = heights[int(len(heights) * 0.75)]
        if cap < 0.5 * t.size or cap > 3 * t.size:
            continue
        for i in idx:
            box = shapes[i][1]
            w, h = box[2] - box[0], box[3] - box[1]
            # underlines, rules and symbols are not letters: flat and long, or bigger than a capital
            if (h < 0.25 * cap and w > cap) or h > 1.35 * cap or w > 1.6 * cap:
                continue
            shapes[i][0].role = "text_shape"
        t.size, t.font = cap / 0.716, "Arial"
        adopted += 1
    return adopted


STROKE_MIN = 200       # stroke pieces needed before a page is read as plotted lettering
STROKE_MAX_REAL_TEXT = 20  # a page with more real text than this has its lettering as text already
STROKE_DPI = 200


def recover_strokes(pdf_path, page_index, page):
    """Lettering plotted as pen strokes, read from the drawn page with the scan reader. Where a word stands on stroke pieces,
    the pieces are put aside and the word is written as text. Returns stats."""
    strokes = []
    for path in page.paths:
        if path.role != "text_shape":
            box = _path_box(path)
            if _stroke_like(path, box):
                strokes.append((path, box))
    if len(strokes) < STROKE_MIN:
        return {}
    # only a page whose lettering is plotted: one with text, even a hidden text layer over the strokes, keeps it
    real = [t for t in page.texts if t.text.strip() and not broken(t.text)]
    if len(real) > STROKE_MAX_REAL_TEXT:
        return {}
    # plotted CAD fonts draw letters with straight pieces only; then curved pieces are clouds and circles, not letters
    straight = [all(seg[0] == "l" for seg in p_.segments) for p_, _b in strokes]
    if sum(straight) >= 0.9 * len(strokes):
        strokes = [st for st, ok in zip(strokes, straight) if ok]
    import pypdfium2 as pdfium
    from .scan import read_text
    try:
        from .convert import SCAN_LOCK
    except Exception:
        SCAN_LOCK = None
    k = STROKE_DPI / 72.0

    def draw():
        doc = pdfium.PdfDocument(pdf_path)
        try:
            pg = doc[page_index]
            # a turned page is read as shown, in the same turned frame the page's paths are in
            x0, y0 = (0.0, 0.0) if pg.get_rotation() else pg.get_mediabox()[:2]
            return np.array(pg.render(scale=k, draw_annots=False).to_pil().convert("L")), x0, y0
        finally:
            doc.close()
    if SCAN_LOCK is not None:
        with SCAN_LOCK:
            drawn = draw()
    else:
        drawn = draw()
    if drawn is None:
        return {}
    gray, x0, y0 = drawn
    H = gray.shape[0]
    centres = np.array([((b[0] + b[2]) / 2, (b[1] + b[3]) / 2) for _p, b in strokes])
    sizes = np.array([max(b[2] - b[0], b[3] - b[1]) for _p, b in strokes])
    live = [t for t in page.texts if not t.invisible and not broken(t.text)]
    hidden, made = set(), 0
    gone = np.zeros(len(strokes), bool)

    caps = []

    def take(words, cap_limit=None):
        nonlocal made
        for box, txt in words:
            # a table rule beside a word reads as a bar
            txt = re.sub(r"\s*\|\s*", " ", txt).strip()
            if not txt:
                continue
            pts = [(x0 + px / k, y0 + (H - py) / k) for px, py in np.asarray(box, float)]
            xs, ys = [q[0] for q in pts], [q[1] for q in pts]
            wb = (min(xs) - 0.5, min(ys) - 0.5, max(xs) + 0.5, max(ys) + 0.5)
            if any(wb[0] <= t.x <= wb[2] and wb[1] <= t.y <= wb[3] for t in live):
                continue
            height = math.dist(pts[0], pts[3])
            on = ((centres[:, 0] >= wb[0]) & (centres[:, 0] <= wb[2]) & (centres[:, 1] >= wb[1]) & (centres[:, 1] <= wb[3])
                  & (sizes <= 1.5 * max(height, 1.0)) & ~gone)
            idx = np.nonzero(on)[0]
            # a word read from a picture or from real text has no stroke pieces under it
            if len(idx) < max(2, len(re.sub(r"\W", "", txt)) // 2):
                continue
            bl, br = pts[3], pts[2]
            angle = math.degrees(math.atan2(br[1] - bl[1], br[0] - bl[0]))
            # the second reading takes level words only: upright pieces left over are mostly dimension lines and ticks
            if cap_limit and abs(angle) > 2:
                continue
            size, length = height * OCR_BOX_TO_SIZE, math.dist(bl, br)
            # the letters' own strokes give the cap height, the baseline and the length, more truly than the reader's box
            ux, uy = math.cos(math.radians(angle)), math.sin(math.radians(angle))
            corners = [(c[0], c[1]) for i in idx for c in ((strokes[i][1][0], strokes[i][1][1]), (strokes[i][1][2], strokes[i][1][3]),
                                                          (strokes[i][1][0], strokes[i][1][3]), (strokes[i][1][2], strokes[i][1][1]))]
            along = [x * ux + y * uy for x, y in corners]
            across = [-x * uy + y * ux for x, y in corners]
            if abs(angle % 90) < 2 or abs(angle % 90) > 88:
                tall = sorted(abs((-strokes[i][1][0] * uy + strokes[i][1][1] * ux) - (-strokes[i][1][2] * uy + strokes[i][1][3] * ux))
                              for i in idx)
                cap = tall[int(0.85 * (len(tall) - 1))]
                if cap_limit and cap > cap_limit:
                    continue
                caps.append(cap)
                if 0.4 * height <= cap <= 1.2 * height:
                    size = cap / 0.716
                    start, base = min(along), min(across)
                    length = max(along) - start
                    bl = (start * ux - base * uy, start * uy + base * ux)
            for i in idx:
                hidden.add(id(strokes[i][0]))
                gone[i] = True
            page.texts.append(Text(txt, bl[0], bl[1], size, angle, None, "Arial", length))
            made += 1

    take(read_text(gray))
    # a second reading of only the letter strokes left over, drawn alone: clouds, boxes and lines no longer get in the way
    left = [i for i in range(len(strokes)) if not gone[i]]
    if len(left) >= MIN_GLYPHS:
        import cv2
        alone = np.full(gray.shape, 255, np.uint8)
        for i in left:
            path = strokes[i][0]
            pts = [path.start] + [seg[-1] for seg in path.segments]
            px = np.array([((x - x0) * k, H - (y - y0) * k) for x, y in pts], np.int32)
            cv2.polylines(alone, [px], bool(path.closed), 0, thickness=max(1, int(round(path.width * k))) + 1, lineType=cv2.LINE_AA)
        # left-over pieces read as one word much bigger than the page's lettering are lines and ticks, not letters
        take(read_text(alone), 1.4 * float(np.median(caps)) if caps else None)
    for path, _b in strokes:
        if id(path) in hidden:
            path.role = "text_shape"
    return {"stroke_text_read": made, "stroke_pieces_hidden": len(hidden)} if made else {}


def recover_text(pdf_path, page_index, page):
    """Replace broken text runs and turn outline glyphs into text. Returns stats."""
    stroke_stats = recover_strokes(pdf_path, page_index, page) if STROKE_TEXT else {}
    stats = _recover_outlines(pdf_path, page_index, page)
    return {**stroke_stats, **stats}


def _recover_outlines(pdf_path, page_index, page):
    bad = [t for t in page.texts if broken(t.text)]
    candidates = []
    for path in page.paths:
        box = _path_box(path)
        if path.role != "text_shape" and _glyph_like(path, box):
            candidates.append((path, box))
    if not bad and len(candidates) < MIN_GLYPHS:
        return {}

    live = np.array([(t.x, t.y - 0.25 * t.size, t.x + (t.length or 0.6 * t.size * len(t.text)), t.y + 1.6 * t.size)
                     for t in page.texts if not broken(t.text) and abs(t.angle) < 1]).reshape(-1, 4)
    if len(live) and candidates:
        # glyph shapes lying on a live text are outlines doubling that text, not missing text
        keep = []
        for path, box in candidates:
            cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
            on = (live[:, 0] <= cx) & (cx <= live[:, 2]) & (live[:, 1] <= cy) & (cy <= live[:, 3])
            if not on.any():
                keep.append((path, box))
        candidates = keep
    if not bad and len(candidates) < MIN_GLYPHS:
        return {}

    boxes = [b for _p, b in candidates]
    for t in bad:
        length = t.length or t.size * 0.6 * len(t.text)
        boxes.append((t.x, t.y - 0.3 * t.size, t.x + length, t.y + t.size))
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(pdf_path)
    try:
        pdf_page = doc[page_index]
        words = []
        bad_boxes = boxes[len(boxes) - len(bad):] if bad else []
        for region in _regions(boxes):
            inside = [b for b in boxes[:len(boxes) - len(bad_boxes)]
                      if region[0] <= b[0] and b[2] <= region[2] and region[1] <= b[1] and b[3] <= region[3]]
            has_bad = any(region[0] <= b[0] and b[2] <= region[2] and region[1] <= b[1] and b[3] <= region[3] for b in bad_boxes)
            if has_bad or _reads_like_text(inside):
                words.extend(_ocr_region(pdf_page, region))
    finally:
        doc.close()

    words = _join_lines(words)
    replaced = made = 0
    hidden = set()
    for txt, wb, angle, bl, length, height in words:
        inside = [p for p, b in candidates
                  if wb[0] - 1 <= (b[0] + b[2]) / 2 <= wb[2] + 1 and wb[1] - 1 <= (b[1] + b[3]) / 2 <= wb[3] + 1]
        hit = [t for t in bad if wb[0] - 2 <= t.x <= wb[2] + 2 and wb[1] - 2 <= t.y <= wb[3] + 2]
        if hit:
            for t in hit:
                t.text = ""
            replaced += 1
        elif len(inside) < max(2, len(txt.replace(" ", "")) // 3):
            continue
        for p in inside:
            hidden.add(id(p))
        page.texts.append(Text(txt, bl[0], bl[1], height * OCR_BOX_TO_SIZE, angle, None, "Arial", length))
        made += 1
    page.texts = [t for t in page.texts if t.text]
    for p in page.paths:
        if id(p) in hidden:
            p.role = "text_shape"
    return {"text_recovered": made, "broken_runs_fixed": replaced, "text_shapes_hidden": len(hidden)}
