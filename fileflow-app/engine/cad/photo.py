"""Pictures of drawings: a photo taken at an angle is squared up to the sheet before tracing."""
from __future__ import annotations

import math

import cv2
import numpy as np
from PIL import Image, ImageOps

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp"}
A_SHEET_LONG_MM = 841.0  # no size is known for a photo: treated as A1 until scaled in CAD
LOOK_PX = 1400
MIN_SHEET_SHARE = 0.25
SQUARE_ENOUGH_PX = 0.004  # corners this close to a true rectangle, as a share of the long side, are left alone
SHEET_RATIOS = (1.4142, 1.5455, 1.3333, 1.5, 1.2941)
SNAP_RATIO = 0.015
SHADOW_STEPS = 3
EDGE_SAMPLES = 80
EDGE_SEARCH = 0.012
EDGE_BAND = 0.006
FLAT_RIM_SHARE = 0.8
FLAT_SPREAD_DEG = 0.6


def _order(quad):
    """Corners as top left, top right, bottom right, bottom left."""
    quad = np.array(quad, np.float64)
    centre = quad.mean(axis=0)
    angles = np.arctan2(quad[:, 1] - centre[1], quad[:, 0] - centre[0])
    quad = quad[np.argsort(angles)]
    first = int(np.argmin(quad.sum(axis=1)))
    return np.roll(quad, -first, axis=0)


def _four_corners(mask):
    """The largest bright region's outline reduced to four corners, or None."""
    contours, _h = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None
    biggest = max(contours, key=cv2.contourArea)
    if cv2.contourArea(biggest) < MIN_SHEET_SHARE * mask.size:
        return None
    hull = cv2.convexHull(biggest)
    size = cv2.arcLength(hull, True)
    for share in (0.01, 0.02, 0.03, 0.05, 0.08):
        quad = cv2.approxPolyDP(hull, share * size, True)
        if len(quad) == 4:
            return _order(quad.reshape(-1, 2))
    return None


def find_sheet(gray):
    """Corners of the paper in the picture, or of the drawing's frame when the paper's edges don't show."""
    h, w = gray.shape
    small = LOOK_PX / max(h, w)
    view = cv2.resize(gray, None, fx=small, fy=small, interpolation=cv2.INTER_AREA) if small < 1 else gray.copy()
    small = min(small, 1.0)
    k = max(int(0.012 * max(view.shape)) | 1, 5)
    paper = cv2.morphologyEx(view, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    paper = cv2.GaussianBlur(paper, (5, 5), 0)
    # a shadow can split the paper in two brightness levels: step the cut down until the whole sheet is in, not the desk
    best = None
    cut, _m = cv2.threshold(paper, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    for _step in range(SHADOW_STEPS):
        quad = _four_corners((paper > cut).astype(np.uint8) * 255)
        if quad is None or _touches_edges(quad, view.shape):
            break
        best = quad
        darker = paper[paper <= cut]
        if darker.size < 100:
            break
        cut, _m = cv2.threshold(darker.reshape(-1, 1), 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    if best is not None:
        return best / small
    # the frame printed on the sheet: long dark lines joined into one outline
    flat = cv2.divide(view, cv2.GaussianBlur(paper, (k * 2 + 1, k * 2 + 1), 0), scale=255)
    ink = (flat < 170).astype(np.uint8) * 255
    line = max(int(0.1 * min(view.shape)), 20)
    level = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((1, line), np.uint8))
    upright = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((line, 1), np.uint8))
    outline = cv2.dilate(level | upright, np.ones((5, 5), np.uint8))
    n, labels, stats, _c = cv2.connectedComponentsWithStats(outline, connectivity=8)
    if n < 2:
        return None
    biggest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    filled = (labels == biggest).astype(np.uint8) * 255
    quad = _four_corners(filled)
    return quad / small if quad is not None else None


def _touches_edges(quad, shape):
    """A corner on the edge of the picture means the sheet runs out of view."""
    h, w = shape
    near = 0.005 * max(h, w)
    return sum(1 for x, y in quad if x < near or y < near or x > w - near or y > h - near) >= 2


def refine_corners(gray, quad):
    """Corners from straight lines fitted to the sheet's edge at full size, so a few pixels of error don't skew the drawing."""
    lines = []
    reach = max(int(EDGE_SEARCH * max(gray.shape)), 6)
    blur = cv2.GaussianBlur(gray, (5, 5), 0).astype(np.float32)
    for i in range(4):
        a, b = quad[i], quad[(i + 1) % 4]
        d = b - a
        size = float(np.hypot(*d))
        if not size:
            return quad
        u, n = d / size, np.array([-d[1], d[0]]) / size
        found = []
        for t in np.linspace(0.04, 0.96, EDGE_SAMPLES):
            at = a + u * size * t
            off = np.arange(-reach, reach + 1, dtype=np.float32)
            xs = (at[0] + n[0] * off).astype(np.float32).reshape(-1, 1)
            ys = (at[1] + n[1] * off).astype(np.float32).reshape(-1, 1)
            tones = cv2.remap(blur, xs, ys, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).ravel()
            slope = np.abs(np.diff(tones))
            # the outermost strong change: lines of the drawing come after the edge of the sheet
            strong = np.flatnonzero(slope >= max(6.0, 0.5 * float(slope.max())))
            if strong.size:
                k = int(strong[0])
                while k + 1 < slope.size and slope[k + 1] > slope[k]:
                    k += 1
                found.append(at + n * (off[k] + 0.5))
        if len(found) < 8:
            lines.append((u, a))
            continue
        vx, vy, x0, y0 = cv2.fitLine(np.array(found, np.float32), cv2.DIST_HUBER, 0, 0.01, 0.01).ravel()
        lines.append((np.array([vx, vy], np.float64), np.array([x0, y0], np.float64)))
    out = []
    for i in range(4):
        (u0, p0), (u1, p1) = lines[i - 1], lines[i]
        cross = u0[0] * u1[1] - u0[1] * u1[0]
        if abs(cross) < 1e-3:
            return quad
        t = ((p1[0] - p0[0]) * u1[1] - (p1[1] - p0[1]) * u1[0]) / cross
        out.append(p0 + u0 * t)
    out = np.array(out)
    # refining only ever moves a corner a little
    return out if np.hypot(*(out - quad).T).max() < 3 * reach else quad


def sheet_ratio(quad, shape):
    """Width over height of the real sheet, worked out from how the camera sees its corners."""
    tl, tr, br, bl = quad
    top, bottom = np.hypot(*(tr - tl)), np.hypot(*(br - bl))
    left, right = np.hypot(*(bl - tl)), np.hypot(*(br - tr))
    plain = (top + bottom) / max(left + right, 1e-6)
    h, w = shape
    centre = np.array([w / 2, h / 2])
    m = [np.append(p - centre, 1.0) for p in (tl, tr, bl, br)]
    k2 = np.dot(np.cross(m[0], m[3]), m[2]) / np.dot(np.cross(m[1], m[3]), m[2])
    k3 = np.dot(np.cross(m[0], m[3]), m[1]) / np.dot(np.cross(m[2], m[3]), m[1])
    n2, n3 = k2 * m[1] - m[0], k3 * m[2] - m[0]
    ratio = plain
    if abs(n2[2] * n3[2]) > 1e-6:
        focal = -(n2[0] * n3[0] + n2[1] * n3[1]) / (n2[2] * n3[2])
        if focal > 0:
            over = (n2[0] ** 2 + n2[1] ** 2) / focal + n2[2] ** 2
            under = (n3[0] ** 2 + n3[1] ** 2) / focal + n3[2] ** 2
            if under > 0:
                ratio = math.sqrt(over / under)
    upright = ratio < 1
    long_short = 1 / ratio if upright else ratio
    best = min(SHEET_RATIOS, key=lambda r: abs(r - long_short))
    if abs(best - long_short) <= SNAP_RATIO * best:
        long_short = best
    return 1 / long_short if upright else long_short


def looks_flat(gray):
    """A scan: paper reaches the picture's edges and long lines run level and upright. Nothing to square up."""
    h, w = gray.shape
    small = min(LOOK_PX / max(h, w), 1.0)
    view = cv2.resize(gray, None, fx=small, fy=small, interpolation=cv2.INTER_AREA)
    vh, vw = view.shape
    band = max(int(EDGE_BAND * max(vh, vw)), 3)
    rim = np.concatenate([view[:band].ravel(), view[-band:].ravel(), view[:, :band].ravel(), view[:, -band:].ravel()])
    paper = float(np.percentile(view, 75))
    if float(np.median(rim)) < FLAT_RIM_SHARE * paper:
        return False
    k = max(int(0.012 * max(vh, vw)) | 1, 5)
    light = cv2.morphologyEx(view, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    ink = (cv2.divide(view, np.maximum(light, 1), scale=255) < 170).astype(np.uint8) * 255
    found = cv2.HoughLinesP(ink, 1, np.pi / 720, threshold=80, minLineLength=int(0.15 * min(vh, vw)), maxLineGap=4)
    if found is None:
        return True
    a = np.degrees(np.arctan2(found[:, 0, 3] - found[:, 0, 1], found[:, 0, 2] - found[:, 0, 0]))
    off = np.abs((a + 45) % 90 - 45)
    # drawings have real diagonals, so look at the lines nearest the axes
    near = off[off < 10]
    if near.size < 3:
        return True
    return float(np.percentile(near, 90) - np.percentile(near, 10)) <= FLAT_SPREAD_DEG


def straighten(pil):
    """(squared up picture, True if it needed it). A flat scan comes back as it was."""
    pil = ImageOps.exif_transpose(pil)
    gray = np.array(pil.convert("L"))
    if looks_flat(gray):
        return pil, False
    quad = find_sheet(gray)
    if quad is None:
        return pil, False
    quad = refine_corners(gray, quad)
    h, w = gray.shape
    if _is_square_to_picture(quad, w, h):
        return pil, False
    ratio = sheet_ratio(quad, gray.shape)
    tl, tr, br, bl = quad
    across = max(np.hypot(*(tr - tl)), np.hypot(*(br - bl)))
    down = max(np.hypot(*(bl - tl)), np.hypot(*(br - tr)))
    if across >= down * ratio:
        out_w, out_h = across, across / ratio
    else:
        out_w, out_h = down * ratio, down
    out_w, out_h = int(round(out_w)), int(round(out_h))
    target = np.array([(0, 0), (out_w - 1, 0), (out_w - 1, out_h - 1), (0, out_h - 1)], np.float32)
    warp = cv2.getPerspectiveTransform(quad.astype(np.float32), target)
    picture = np.array(pil.convert("RGB"))
    flat = cv2.warpPerspective(picture, warp, (out_w, out_h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    return Image.fromarray(flat), True


def _is_square_to_picture(quad, w, h):
    tl, tr, br, bl = quad
    tolerance = SQUARE_ENOUGH_PX * max(w, h)
    skewed = max(abs(tl[1] - tr[1]), abs(bl[1] - br[1]), abs(tl[0] - bl[0]), abs(tr[0] - br[0])) > tolerance
    # a scan with no margin, or a clean scan: the whole picture already is the sheet
    return not skewed


def sheet_size_pt(pil, was_photo):
    """Page size in points: from the file's own resolution when it has a believable one, else A1."""
    w, h = pil.size
    dpi = pil.info.get("dpi")
    if not was_photo and dpi and 50 <= float(dpi[0]) <= 1200:
        return w / float(dpi[0]) * 72, h / float(dpi[1] or dpi[0]) * 72
    long_pt = A_SHEET_LONG_MM / 25.4 * 72
    k = long_pt / max(w, h)
    return w * k, h * k
