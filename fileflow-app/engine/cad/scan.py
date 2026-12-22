"""Turn a scanned page image into paths and text."""
from __future__ import annotations

import math
import os
import re

from pathlib import Path as FsPath

from difflib import SequenceMatcher

import cv2
import numpy as np
from skimage.morphology import skeletonize

from .ocr_words import fix_text, normalise, split_glued, stitch
from .read import Path, Text

MIN_OCR_SCORE = 0.6
MIN_SPECK_PX = 6
LEVEL_TOO = False
SIMPLIFY_PX = 1.3
SQUARE_DEG = 1.5
SQUIGGLE_LETTERS = 2.0
SQUIGGLE_BEND = 1.4
SQUIGGLE_NEAR_LETTERS = 4.0
SQUIGGLE_NEAR_BEND = 1.12
SOLID_ZONE_LETTERS = 1.0
SHARPEN_BELOW_LETTER_PX = 14
SHARPEN_TARGET_LETTER_PX = 9.0
SHRINK_LARGE_SCANS = True
SHARPEN_MODEL = "drawing_x2.onnx"
READER_MODEL = "drawing_reader.onnx"
TRACER_MODEL = None
TRACER_DRAWS = False
TRACER_MAX_HOLE_PX = 60
TRACER_THICKEST = 1.6
TRACER_JUDGES = False
TRACER_LINE = 0.5
TRACER_PROVIDERS = ["DmlExecutionProvider", "CPUExecutionProvider"]
TRACER_LETTER_PX = 11.0
TRACER_MAX_WIDTH_PX = 12.0
TRACER_CENTRE_HIGH = 0.6
TRACER_CENTRE_LOW = 0.3
TRACER_MIN_PIECE_PX = 3.0
TRACER_CORNER_PX = 2.5
TRACER_MIN_DASH_PX = 25
READER_LINE = 0.5
READER_JUDGES = True
READER_KEEP_FILL = 0.2
READER_KEEP_RING = 0.7
READER_RING_CLEAR = 0.2
FILL_MODEL = "drawing_fills.onnx"
FILL_LETTER_PX = 14.0
FILL_KEEP = 0.5
FILL_MIN_PX = 6
FILL_MIN_INK = 0.75
FILL_MAX_ON_LINES = 0.75
FILL_CUT_ON_LINES = 0.6
FILL_MAX_TEXT = 0.7
FILL_MIN_WIDE = 1.0
FILL_LONG_RATIO = 3.0
FILL_MIN_TAPER = 1.5
RING_KEEP_TEXT = 0.4
RING_KEEP_LINE = 0.3
RING_MAX_LETTERS = 2.5
READER_KEEP_LINE = 0.08
SURE_LINE_LETTERS = 6.0
SURE_LINE_INK = 0.8
SURE_LINE_REACH = 0.35
SURE_LINE_SIDES = 0.1
READER_DASHED = 0.5
READER_FILLED = 0.35
READER_TEXT = 0.85
READER_MARK_LETTERS = 6.0
READER_MIN_MARK_PX = 12
READER_MIN_FILL_PX = 16
READER_MAX_FILL_LETTERS = 12.0
READER_FILL_SOLID = 0.7
READER_DASH_PATTERN = (6.0, 3.0)
SHARPEN_TILE_PX = 512
SHARPEN_OVERLAP_PX = 32
CIRCLE_MIN_COVER = 0.88
CIRCLE_CONTRAST = 15.0
CIRCLE_CLEAR_SHARE = 0.6
CIRCLE_NUDGES = [(x, y) for x in (-1.5, 0.0, 1.5) for y in (-1.5, 0.0, 1.5)]
ARC_RING_SHARE = 0.55
CIRCLE_MAX_INSIDE = 0.08
CIRCLE_MAX_LETTERS = 40
SHADOW_SHARE = 0.75
SOLID_MAX_ON_LINES = 0.4
RIDGE_SIGMA_PX = 0.8
RIDGE_MIN = 6.0
RIDGE_NOISE_RATIO = 6.0
SLANT_MIN_COVER = 0.85
SLANT_GAP_LETTERS = 1.5  # a leader crossing a bank of lines is cut at each one
BRIDGE_MIN_COVER = 0.7
TRACE_LETTER_PX = 24
AXIS_MIN_LETTERS = 3.0  # shorter runs may be the flat top of a circle or a letter's stroke
AXIS_MAX_THICK = 5.0
AXIS_SPLIT_RATIO = 1.5
PALE_MIN_CONTRAST = 40
PALE_MAX_HUG = 0.5
PALE_NOISE_RATIO = 5.0
PALE_MIN_LENGTH_PX = 20
FAINT_RUN_CONTRAST = 10
FAINT_NOISE_RATIO = 6.0
FAINT_RUN_PX = 15
FAINT_MIN_LENGTH_PX = 40
FAINT_MAX_WIDTH_PX = 6
HEAVY_RATIO = 1.6
MEASURE_WEIGHTS = True
WEIGHT_SAMPLES = 12
SPLIT_ARCS = True
ARC_MIN_SWEEP = 45
ARC_FIT_PX = 1.0
ARC_FIT_SHARE = 0.015
ARC_LETTER_R = 1.5
WEIGHT_EDGE = 0.12
WEIGHT_PEAK = 0.15
WEIGHT_FLAT_PX = 3.0
WEIGHT_MIN_LONG = 10.0
END_ARROWS = True
ARROW_CROSSING = 4.0
ARROW_EVEN = 0.6
ARROW_PEAK = 1.5
ARROW_EDGE_CLEAR = 0.25
ARROW_ASPECT = 3.0
ARROW_THICKER = 1.5
ARROW_LONG_PX = (6, 18)
ARROW_MIN_WIDE_PX = 2.0
ARROW_MIN_LINE_PX = 45
WEIGHT_INK_SHARE = 5
STANDARD_WEIGHTS_MM = (0.13, 0.18, 0.25, 0.35, 0.5, 0.7, 1.0, 1.4)
DASH_MAX_PX = 45
DASH_ANGLE_DEG = 5
DASH_MIN_PIECES = 4
DASH_MIN_LINE_PX = 30
DASH_DIP = 0.6
DASH_MIN_DIP = 10.0
DASH_STEP_SHARE = 0.12
DASH_MIN_ROW_PIECES = 5
DASH_MAX_LETTERS = 16.0
DASH_MAX_CORNERS = 0.4
DASH_REGULAR_SHARE = 0.7
DASH_MAX_ON_TEXT = 0.4
DASH_FROM_PAPER = True
MIN_TAG_SCORE = 0.45
MIN_SHORT_SCORE = 0.85
HUGE_LETTER_RATIO = 3.5
TALL_DIGIT_RATIO = 2.0
# a section or view mark in quotes ("A") is drawn large on purpose
SECTION_MARK = re.compile(r"^[\"'][A-Z0-9]{1,3}[\"']$")
MIN_STROKES_SCORE = 0.97  # a row of ticks reads as II or 11
SURE_SCORE = 0.97
READ_PEN = False         # red and blue pen on a colour scan becomes comments, not drawing (the app switches it on)
TAG_PATTERN = re.compile(r"[A-Z0-9]{1,8}(-[A-Z0-9]{1,10}){1,6}")
EDGE_PX = 4
TILE_PX = 1600
TILE_OVERLAP_PX = 400
LETTER_PX = 32  # letter height the reader does best with
TRIM_BOXES = True
SNUG_TEXT = True
SNUG_DEG = 3.0
SNUG_CAP = 0.716
SNUG_LENGTH = True
SNUG_LETTERS = True
SHORT_UPRIGHT_ASPECT = 1.1
SHORT_UPRIGHT_SCORE = 0.95
TRIM_GAP_LETTERS = 0.3
TRIM_TOO_WIDE = 1.6
TRIM_MAX_LETTERS = 4
TRIM_MARK_LETTERS = 1.2
MARK_LONG = 1.2
MARK_LOW = 0.45
CAREFUL_READ = False
CAREFUL_PROGRESS = None  # called with (areas read, areas to read) during the second read
FRAME_MIN_LETTERS = 2.5
FRAME_MIN_HELD = 2
TEXT_ROW_REACH = 0.4
LETTER_BIT_PAD = 0.0
_ocr = None
OCR_REC_MODEL = None
# FileFlow runs pages side by side in helper processes, each told how many processor threads its models may use
ORT_THREADS = int(os.environ.get("FILEFLOW_CAD_THREADS") or 0) or None
# and whether its models may use the graphics card: only one helper does, since several sharing one card wait on each other
USE_GPU = os.environ.get("FILEFLOW_CAD_GPU", "1") != "0"


def _providers():
    return (["DmlExecutionProvider"] if USE_GPU else []) + ["CPUExecutionProvider"]
# the reader's own direction step turns some level labels over ([900] read as [006]): it is left off,
# and a box read poorly is read again turned over, kept only if that reads clearly better
READ_TURNED = True
TURNED_RETRY_SCORE = 0.8
READER_TEXT_SCORE = 0.5     # the reader's own floor: less sure readings are dropped
READ_ARABIC = True          # a box the drawing reader is unsure of is read again by the Arabic reader
ARABIC_RETRY_SCORE = 0.85
ARABIC_MIN_SCORE = 0.8      # how sure the Arabic reader must be
ARABIC_MIN_LETTERS = 2
ARABIC_MIN_ON_PAGE = 2      # a page with a single Arabic reading has none: it was line work read as letters
TURNED_MARGIN = 0.15
_sharpen = None
_reader = None
_fills = None
_tracer = None


def ocr_engine():
    global _ocr
    if _ocr is None:
        from rapidocr import ModelType, OCRVersion, RapidOCR
        settings = {
            "Global.model_root_dir": str(FsPath(__file__).with_name("ocr_models")), "Global.log_level": "error",
            "EngineConfig.onnxruntime.use_dml": USE_GPU,
            # every reading comes back, unsure ones too, so a box of Arabic (which this reader cannot read) can
            # go to the Arabic reader; below READER_TEXT_SCORE nothing else is kept, as the reader itself would do
            "Global.text_score": 0.0,
            "Det.ocr_version": OCRVersion.PPOCRV6, "Det.model_type": ModelType.MEDIUM,
            "Rec.ocr_version": OCRVersion.PPOCRV6, "Rec.model_type": ModelType.MEDIUM}
        if ORT_THREADS:
            settings["EngineConfig.onnxruntime.intra_op_num_threads"] = ORT_THREADS
        if OCR_REC_MODEL:
            settings["Rec.model_path"] = str(FsPath(__file__).with_name("ocr_models") / OCR_REC_MODEL)
        _ocr = RapidOCR(params=settings)
        _keep_unread_boxes(_ocr)
    return _ocr


UNREAD = "\x00"   # a box the reader found but could not read a letter of (Arabic, to this reader)


def _keep_unread_boxes(engine):
    """The reader drops boxes it read nothing in. They come back with no text and no score, so the Arabic reader
    can look at them; anything it does not read is dropped as before. (rapidocr 3.10, pinned.)"""
    original = engine.build_final_output

    def build_final_output(ori_img, det_res, cls_res, rec_res, cropped_img_list, op_record):
        if rec_res.txts is not None and READ_ARABIC:
            read = [bool(t.strip()) for t in rec_res.txts]
            rec_res.scores = tuple(sc if ok else 0.0 for ok, sc in zip(read, rec_res.scores))
            rec_res.txts = tuple(t if ok else UNREAD for ok, t in zip(read, rec_res.txts))
        return original(ori_img, det_res, cls_res, rec_res, cropped_img_list, op_record)
    engine.build_final_output = build_final_output


def sharpen_engine():
    global _sharpen
    if _sharpen is None:
        import onnxruntime as ort
        options = ort.SessionOptions()
        if ORT_THREADS:
            options.intra_op_num_threads = ORT_THREADS
        options.log_severity_level = 3
        _sharpen = ort.InferenceSession(str(FsPath(__file__).with_name("ocr_models") / SHARPEN_MODEL), options,
                                        providers=_providers())
    return _sharpen


def run_in_tiles(engine, gray, zoom=2):
    """A model's answers for a whole sheet, zoom times its size, from overlapping tiles."""
    name = engine.get_inputs()[0].name
    h, w = gray.shape
    canvas, weight = None, np.zeros((h * zoom, w * zoom), np.float32)
    edge = np.minimum(np.arange(1, zoom * SHARPEN_TILE_PX + 1), np.arange(zoom * SHARPEN_TILE_PX, 0, -1)).astype(np.float32)
    feather = np.minimum(np.outer(edge, np.ones_like(edge)), np.outer(np.ones_like(edge), edge))
    feather = np.minimum(feather / (zoom * SHARPEN_OVERLAP_PX), 1.0)
    step = SHARPEN_TILE_PX - SHARPEN_OVERLAP_PX
    colours = engine.get_inputs()[0].shape[1]
    for top in list(range(0, max(h - SHARPEN_TILE_PX, 0), step)) + [max(h - SHARPEN_TILE_PX, 0)]:
        for left in list(range(0, max(w - SHARPEN_TILE_PX, 0), step)) + [max(w - SHARPEN_TILE_PX, 0)]:
            tile = gray[top:top + SHARPEN_TILE_PX, left:left + SHARPEN_TILE_PX]
            th, tw = tile.shape
            # the model works on sizes it can divide evenly
            ph, pw = (8 - th % 8) % 8, (8 - tw % 8) % 8
            full = np.pad(tile, ((0, ph), (0, pw)), mode="edge").astype(np.float32) / 255.0
            out = engine.run(None, {name: np.repeat(full[None, None], colours, axis=1)})[0][0][:, :th * zoom, :tw * zoom]
            if canvas is None:
                canvas = np.zeros((out.shape[0], h * zoom, w * zoom), np.float32)
            f = feather[:th * zoom, :tw * zoom]
            canvas[:, top * zoom:(top + th) * zoom, left * zoom:(left + tw) * zoom] += out * f
            weight[top * zoom:(top + th) * zoom, left * zoom:(left + tw) * zoom] += f
    return canvas / np.maximum(weight, 1e-6)


def sharpen_small_scan(gray):
    """A low resolution scan, rebuilt at twice the size with crisp lines, in overlapping tiles."""
    return np.clip(run_in_tiles(sharpen_engine(), gray).mean(axis=0) * 255.0, 0, 255).astype(np.uint8)


def reader_engine():
    global _reader
    if _reader is None:
        import onnxruntime as ort
        options = ort.SessionOptions()
        if ORT_THREADS:
            options.intra_op_num_threads = ORT_THREADS
        options.log_severity_level = 3
        _reader = ort.InferenceSession(str(FsPath(__file__).with_name("ocr_models") / READER_MODEL), options,
                                       providers=_providers())
    return _reader


def fill_engine():
    global _fills
    if _fills is None:
        import onnxruntime as ort
        options = ort.SessionOptions()
        if ORT_THREADS:
            options.intra_op_num_threads = ORT_THREADS
        options.log_severity_level = 3
        _fills = ort.InferenceSession(str(FsPath(__file__).with_name("ocr_models") / FILL_MODEL), options,
                                      providers=_providers())
    return _fills


def looks_like_line_piece(one):
    """Long and even all the way along: part of a thick line. An arrowhead that long narrows towards one end."""
    ys, xs = np.nonzero(one)
    if len(xs) < 6:
        return True
    (cx, cy), (w, h), angle = cv2.minAreaRect(np.column_stack([xs, ys]).astype(np.float32))
    long_, short = max(w, h), max(min(w, h), 1.0)
    if long_ < FILL_LONG_RATIO * short:
        return False
    turn = math.radians(angle if w >= h else angle + 90)
    along = (xs - cx) * math.cos(turn) + (ys - cy) * math.sin(turn)
    across = -(xs - cx) * math.sin(turn) + (ys - cy) * math.cos(turn)
    edges = np.linspace(along.min(), along.max() + 1e-3, 7)
    widths = []
    for k in range(6):
        part = across[(along >= edges[k]) & (along < edges[k + 1])]
        widths.append(float(part.max() - part.min() + 1) if part.size else 0.0)
    ends = (widths[0] + widths[1]) / 2, (widths[4] + widths[5]) / 2
    return max(ends) / max(min(ends), 1.0) < FILL_MIN_TAPER


def model_fills(gray, tall, big):
    """Filled shapes as the fill model sees them, as outlines at the tracing size."""
    k = FILL_LETTER_PX / tall
    src = cv2.resize(gray, None, fx=k, fy=k, interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC)
    answer = (run_in_tiles(fill_engine(), src)[0] > FILL_KEEP).astype(np.uint8)
    contours, _h = cv2.findContours(answer, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    shapes = []
    for c in contours:
        if cv2.contourArea(c) >= FILL_MIN_PX:
            poly = cv2.approxPolyDP(c, SIMPLIFY_PX, True).reshape(-1, 2).astype(float)
            if len(poly) >= 3:
                shapes.append(poly * big / (2 * k))
    return shapes


def to_gray(pil):
    if pil.mode in ("RGBA", "LA", "P"):
        from PIL import Image
        bg = Image.new("RGB", pil.size, "white")
        rgba = pil.convert("RGBA")
        bg.paste(rgba, mask=rgba.split()[3])
        pil = bg
    return np.array(pil.convert("L"))


def flatten_light(gray):
    """Divide out uneven paper brightness (shadows, yellowing, copier gradients)."""
    k = max(15, (min(gray.shape) // 60) | 1)
    background = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    background = cv2.GaussianBlur(background, (k, k), 0)
    flat = cv2.divide(gray, np.maximum(background, 1), scale=255)
    return np.clip(flat, 0, 255).astype(np.uint8)


def deskew_angle(gray):
    """Small page tilt in degrees from long straight lines, or 0."""
    _t, ink = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    h, w = ink.shape
    lines = cv2.HoughLinesP(ink, 1, np.pi / 1800, threshold=200, minLineLength=int(0.15 * min(w, h)), maxLineGap=4)
    if lines is None:
        return 0.0
    angles = []
    for x0, y0, x1, y1 in lines[:, 0]:
        a = np.degrees(np.arctan2(y1 - y0, x1 - x0))
        a = (a + 45) % 90 - 45
        if abs(a) < 10:
            angles.append(a)
    if len(angles) < 3:
        return 0.0
    a = float(np.median(angles))
    return a if abs(a) >= 0.15 else 0.0


def rotate_gray(gray, angle):
    h, w = gray.shape
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    fill = int(np.percentile(gray, 90))
    return cv2.warpAffine(gray, m, (w, h), flags=cv2.INTER_LINEAR, borderValue=fill)


def binarise(gray, speck_px=MIN_SPECK_PX):
    blur = cv2.GaussianBlur(gray, (3, 3), 0)
    _t, ink = cv2.threshold(blur, 0, 1, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    n, labels, stats, _c = cv2.connectedComponentsWithStats(ink, connectivity=8)
    small = stats[:, cv2.CC_STAT_AREA] < speck_px
    small[0] = False
    ink[small[labels]] = 0
    return ink | pale_lines(gray, ink)


def ridge_ink(gray, ink, sigma, solid_sigma=None):
    """Where the picture has a dark line, from its shape in the gray tones rather than a cut-off.

    On a low resolution scan thin lines are pale and blurred, and close pairs run together under any threshold.
    Across a line the tone curves down and back up: that curvature finds pale lines and keeps close pairs apart.
    """
    soft = cv2.GaussianBlur(255.0 - gray.astype(np.float32), (0, 0), sigma)
    xx = cv2.Sobel(soft, cv2.CV_32F, 2, 0, ksize=3)
    yy = cv2.Sobel(soft, cv2.CV_32F, 0, 2, ksize=3)
    xy = cv2.Sobel(soft, cv2.CV_32F, 1, 1, ksize=3)
    # the strongest downward curvature at each point, scaled so it reads in gray levels
    strength = -(0.5 * (xx + yy) - np.sqrt(0.25 * (xx - yy) ** 2 + xy * xy)) * sigma * sigma
    paper = strength[ink == 0]
    level = float(np.median(paper))
    noise = 1.4826 * float(np.median(np.abs(paper - level)))
    lines = (strength > max(RIDGE_MIN, level + RIDGE_NOISE_RATIO * noise)).astype(np.uint8)
    n, labels, stats, _c = cv2.connectedComponentsWithStats(lines, connectivity=8)
    keep = np.maximum(stats[:, cv2.CC_STAT_WIDTH], stats[:, cv2.CC_STAT_HEIGHT]) >= 3 * sigma
    keep[0] = False
    lines = keep[labels].astype(np.uint8)
    # solid bars and big dots have no curvature inside: keep those from the plain dark parts
    k = max(int(round(6 * (solid_sigma or sigma))) | 1, 3)
    solid = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    return (lines | solid).astype(np.uint8)


def pale_lines(gray, ink):
    """Thin pale strokes the page threshold loses, at any angle: lighter ink away from what's already found."""
    paper = gray[ink == 0]
    level = float(np.median(paper))
    noise = 1.4826 * float(np.median(np.abs(paper.astype(np.float32) - level)))
    pale = (cv2.GaussianBlur(gray, (3, 3), 0) < level - max(PALE_MIN_CONTRAST, PALE_NOISE_RATIO * noise)).astype(np.uint8)
    pale[cv2.dilate(ink, np.ones((5, 5), np.uint8)) == 1] = 0
    n, labels, stats, _c = cv2.connectedComponentsWithStats(pale, connectivity=8)
    long_ = np.maximum(stats[:, cv2.CC_STAT_WIDTH], stats[:, cv2.CC_STAT_HEIGHT]) >= PALE_MIN_LENGTH_PX
    # scanner halo hugs real lines and letters; a pale line of its own mostly doesn't
    hugging = cv2.dilate(ink, np.ones((11, 11), np.uint8))
    close = np.bincount(labels.ravel(), weights=hugging.ravel(), minlength=n)
    long_ &= close <= PALE_MAX_HUG * np.maximum(stats[:, cv2.CC_STAT_AREA], 1)
    long_[0] = False
    return long_[labels].astype(np.uint8)


def faint_runs(gray, ink):
    """Pale or hair-thin level and upright lines the page threshold loses, as ((x0, y0), (x1, y1)) in pixels."""
    near_ink = cv2.dilate(ink, np.ones((5, 5), np.uint8))
    runs = []
    for along_x in (True, False):
        run, across = ((FAINT_RUN_PX, 1), (1, 7)) if along_x else ((1, FAINT_RUN_PX), (7, 1))
        # averaging along the run lifts a pale line out of paper noise
        found = cv2.morphologyEx(cv2.blur(gray, run), cv2.MORPH_BLACKHAT, cv2.getStructuringElement(cv2.MORPH_RECT, across))
        level = float(np.median(found))
        spread = 1.4826 * float(np.median(np.abs(found.astype(np.float32) - level)))
        mask = (found > max(FAINT_RUN_CONTRAST, level + FAINT_NOISE_RATIO * spread)).astype(np.uint8)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, run))
        n, labels, stats, _c = cv2.connectedComponentsWithStats(mask, connectivity=8)
        for i in range(1, n):
            x, y, w, h = stats[i, :4]
            long_, wide = (w, h) if along_x else (h, w)
            if long_ < FAINT_MIN_LENGTH_PX or wide > FAINT_MAX_WIDTH_PX:
                continue
            piece = labels[y:y + h, x:x + w] == i
            # beside a line already found this is only that line's shadow
            if near_ink[y:y + h, x:x + w][piece].mean() > 0.4:
                continue
            ys, xs = np.nonzero(piece)
            if along_x:
                row = y + float(np.median(ys))
                runs.append(((float(x + FAINT_RUN_PX // 2), row), (float(x + w - 1 - FAINT_RUN_PX // 2), row)))
            else:
                col = x + float(np.median(xs))
                runs.append(((col, float(y + FAINT_RUN_PX // 2)), (col, float(y + h - 1 - FAINT_RUN_PX // 2))))
    return [r for r in runs if math.dist(*r) >= FAINT_MIN_LENGTH_PX / 2]


def _box_crop(rgb, box):
    w = int(round(max(np.linalg.norm(box[1] - box[0]), np.linalg.norm(box[2] - box[3]))))
    h = int(round(max(np.linalg.norm(box[3] - box[0]), np.linalg.norm(box[2] - box[1]))))
    if w < 4 or h < 4:
        return None
    target = np.array([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]], np.float32)
    return cv2.warpPerspective(rgb, cv2.getPerspectiveTransform(box.astype(np.float32), target), (w, h),
                               borderMode=cv2.BORDER_REPLICATE)


def _arabic_reading(rgb, box, txt, score):
    """A box the drawing reader could not read surely, read by the Arabic reader: kept when that one is sure and
    finds Arabic letters (the drawing reader knows no Arabic, so Arabic text comes to it as poor guesses)."""
    if not READ_ARABIC or score >= ARABIC_RETRY_SCORE:
        return txt, score
    from . import arabic
    crop = _box_crop(rgb, box)
    if crop is None or crop.shape[1] < 1.2 * crop.shape[0]:
        return txt, score
    res = arabic._reader()(crop, use_det=False, use_cls=False, use_rec=True)
    other = " ".join(((res.txts or [""])[0]).split())
    other_score = float((res.scores or [0.0])[0])
    letters = sum(1 for c in other if arabic.ARABIC.match(c) and not arabic.ARABIC_DIGITS.match(c))
    if letters >= ARABIC_MIN_LETTERS and other_score >= ARABIC_MIN_SCORE and other_score > score:
        return other, other_score
    return txt, score


def _turned_reading(rgb, box, txt, score):
    crop = _box_crop(rgb, box)
    if crop is None:
        return txt, score
    res = ocr_engine()(cv2.rotate(crop, cv2.ROTATE_180), use_det=False, use_cls=False, use_rec=True)
    other = (res.txts or [""])[0]
    other_score = float((res.scores or [0.0])[0])
    return (other, other_score) if other.strip() and other_score > score + TURNED_MARGIN else (txt, score)


def _read_once(gray):
    """(corner points, text, score) for one image."""
    rgb = cv2.cvtColor(gray, cv2.COLOR_GRAY2RGB)
    res = ocr_engine()(rgb, use_det=True, use_cls=not READ_TURNED, use_rec=True)
    found = []
    for box, txt, score in zip(res.boxes if res.boxes is not None else [], res.txts or [], res.scores or []):
        box = np.array(box, float)
        if score < READER_TEXT_SCORE:
            # too unsure to keep: perhaps Arabic, which the Arabic reader may read
            txt, score = _arabic_reading(rgb, box, txt, score)
            if score < READER_TEXT_SCORE:
                continue
        else:
            if READ_TURNED and score < TURNED_RETRY_SCORE:
                txt, score = _turned_reading(rgb, box, txt, score)
            txt, score = _arabic_reading(rgb, box, txt, score)
        if not txt.strip():
            continue
        # the reader turns a tall box to read it: the text runs up the page, so its corners start bottom left
        if len(txt.strip()) >= 3 and np.linalg.norm(box[3] - box[0]) > 1.5 * np.linalg.norm(box[1] - box[0]):
            box = box[[3, 0, 1, 2]]
        found.append((box, txt.strip(), float(score)))
    return found


def letter_height(gray):
    """Median height of letter-sized blobs on the page, in pixels."""
    n, _labels, stats, _c = cv2.connectedComponentsWithStats((gray < 128).astype(np.uint8), connectivity=8)
    h, w = stats[1:, cv2.CC_STAT_HEIGHT], stats[1:, cv2.CC_STAT_WIDTH]
    keep = (h >= 5) & (h <= 120) & (w <= 1.5 * h) & (w >= 0.15 * h)
    letters = h[keep]
    if len(letters) < 10:
        return 0.0
    plain = float(np.median(letters))
    # faint or thin lettering breaks into specks: weighed by ink, whole letters count for more than their pieces
    ink = stats[1:, cv2.CC_STAT_AREA][keep].astype(float)
    order = np.argsort(letters)
    cum = np.cumsum(ink[order])
    weighed = float(letters[order][np.searchsorted(cum, cum[-1] / 2)])
    return weighed if weighed >= 1.8 * plain else plain


def _read_tiles(gray, scale):
    """The reader shrinks big images, so read overlapping tiles, sized so the letters suit it."""
    found = []
    h, w = gray.shape
    size = int(round(TILE_PX / scale))
    step = int(round((TILE_PX - TILE_OVERLAP_PX) / scale))
    for top in range(0, max(h - size + step, 1), step):
        for left in range(0, max(w - size + step, 1), step):
            tile = gray[top:top + size, left:left + size]
            if tile.size == 0 or (tile < 128).mean() < 0.0005:
                continue
            method = cv2.INTER_CUBIC if scale > 1 else cv2.INTER_AREA
            big = cv2.resize(tile, None, fx=scale, fy=scale, interpolation=method) if scale != 1 else tile
            bh, bw = big.shape
            for box, txt, score in _read_once(big):
                # cut by this tile's edge: the next tile sees it whole, unless it's longer than their overlap
                cut = ((box[:, 0].min() < EDGE_PX and left > 0) or (box[:, 1].min() < EDGE_PX and top > 0)
                       or (box[:, 0].max() > bw - EDGE_PX and left + size < w)
                       or (box[:, 1].max() > bh - EDGE_PX and top + size < h))
                if cut and max(np.ptp(box[:, 0]), np.ptp(box[:, 1])) < 0.8 * TILE_OVERLAP_PX:
                    continue
                found.append((box / scale + (left, top), txt, score))
    return found


def _upright(box):
    """Corners in reading order. Drawings read left to right or up the page, so a box pointing the other way is flipped."""
    dx, dy = box[1] - box[0]
    backwards = dx < 0 if abs(dx) >= abs(dy) else dy > 0
    return box[[2, 3, 0, 1]] if backwards else box


def _overlap(a, b):
    """Share of the smaller box covered by the other, on their upright bounding boxes."""
    ax0, ay0, ax1, ay1 = a[:, 0].min(), a[:, 1].min(), a[:, 0].max(), a[:, 1].max()
    bx0, by0, bx1, by1 = b[:, 0].min(), b[:, 1].min(), b[:, 0].max(), b[:, 1].max()
    w, h = min(ax1, bx1) - max(ax0, bx0), min(ay1, by1) - max(ay0, by0)
    if w <= 0 or h <= 0:
        return 0.0
    return w * h / max(min((ax1 - ax0) * (ay1 - ay0), (bx1 - bx0) * (by1 - by0)), 1e-6)


def _same_line(a, b):
    """Two readings of one line: same direction, on the same row, overlapping along it."""
    ua, ub = a[1] - a[0], b[1] - b[0]
    size_a, size_b = float(np.hypot(*ua)), float(np.hypot(*ub))
    if not size_a or not size_b or float(np.dot(ua, ub)) < 0.98 * size_a * size_b:
        return False
    u = ua / size_a
    n = np.array([-u[1], u[0]])
    tall = max(float(np.linalg.norm(a[3] - a[0])), float(np.linalg.norm(b[3] - b[0])))
    if abs(float(np.mean(a @ n)) - float(np.mean(b @ n))) > 0.6 * tall:
        return False
    lo = max((a @ u).min(), (b @ u).min())
    hi = min((a @ u).max(), (b @ u).max())
    return hi - lo > 0.5 * min(np.ptp(a @ u), np.ptp(b @ u))


def ring_chain(text):
    """Small circles strung on a line read as -o-o-: they are line work, not text."""
    plain = [ch for ch in text if ch.isalnum()]
    others = [ch for ch in plain if ch not in "oO0"]
    if not plain or len(others) > 0.25 * len(plain):
        return False
    if len(plain) < 6 and any(ch in "123456789" for ch in others):
        return False
    return "-" in text or len(plain) >= 5


def required_score(text):
    """Numbers are worth keeping at a lower score; one or two loose characters need a high one."""
    if TAG_PATTERN.fullmatch(text):
        return MIN_TAG_SCORE
    if text in ("O", "o", "0"):
        return 2.0  # a lone round mark is a small circle, not a letter
    if set(text) <= set("Il|1 "):
        return MIN_STROKES_SCORE if len(text) <= 3 else 2.0
    return MIN_SHORT_SCORE if len(text) <= 2 else MIN_OCR_SCORE


def _square_box(box):
    d = box[1] - box[0]
    return abs(d[0]) < 1e-6 or abs(d[1]) < 1e-6 or abs(d[1] / d[0]) < 0.05 or abs(d[0] / d[1]) < 0.05


def _text_width(txt):
    """Rough width of a reading, in letter heights."""
    return sum(0.35 if c in " .,:;'\"!|1Iil()[]/\\" else 0.9 if c in "MWmw" else 0.65 for c in txt)


def trim_box(ink, box, txt):
    """A reader's box can take in a mark beside the words, such as a section arrow: cut it back to the words."""
    x0, y0 = np.floor(box.min(axis=0)).astype(int)
    x1, y1 = np.ceil(box.max(axis=0)).astype(int)
    h, w = ink.shape
    x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, w), min(y1, h)
    if x1 - x0 < 4 or y1 - y0 < 4:
        return box
    cut = ink[y0:y1, x0:x1]
    across = (x1 - x0) >= (y1 - y0)
    along, side = (cut.any(axis=0), cut.any(axis=1)) if across else (cut.any(axis=1), cut.any(axis=0))
    if not side.any():
        return box
    rows = np.flatnonzero(side)
    tall = rows[-1] - rows[0] + 1
    expected = _text_width(txt) * tall
    gap = max(int(TRIM_GAP_LETTERS * tall), 3)
    runs, start, last = [], None, None
    for i in np.flatnonzero(along):
        if start is None:
            start = i
        elif i - last > gap:
            runs.append([start, last + 1])
            start = i
        last = i
    if start is None:
        return box
    runs.append([start, last + 1])
    # only a short reading with one long mark at an end: a section mark, a tag arrow
    if len(txt.replace(" ", "")) > TRIM_MAX_LETTERS or len(runs) < 2 or runs[-1][1] - runs[0][0] <= TRIM_TOO_WIDE * expected:
        return box
    ends = [k for k in (0, -1) if runs[k][1] - runs[k][0] >= TRIM_MARK_LETTERS * tall]
    if len(ends) != 1:
        return box
    runs.pop(ends[0])
    if runs[-1][1] - runs[0][0] > TRIM_TOO_WIDE * expected:
        return box
    lo, hi = runs[0][0] - 1, runs[-1][1] + 1
    if across:
        return np.array([(x0 + lo, y0), (x0 + hi, y0), (x0 + hi, y1), (x0 + lo, y1)], float)
    return np.array([(x0, y0 + lo), (x1, y0 + lo), (x1, y0 + hi), (x0, y0 + hi)], float)


def read_text(gray, scores=None):
    h, _w = gray.shape
    tall = letter_height(gray)
    scale = min(max(LETTER_PX / tall, 0.5), 3.0) if tall else 1.0
    found = _read_tiles(gray, scale)
    level = list(found)
    # upright lettering: read the page turned clockwise, keep only boxes that read along the turned page
    for box, txt, score in _read_tiles(cv2.rotate(gray, cv2.ROTATE_90_CLOCKWISE), scale):
        aspect = np.linalg.norm(box[1] - box[0]) / max(np.linalg.norm(box[3] - box[0]), 1e-6)
        turned = np.column_stack([box[:, 1], h - 1 - box[:, 0]])
        # a short label (75°, 2") is barely longer than tall: keep a sure reading the level pass did not read surely
        if aspect > 1.5 or (aspect > SHORT_UPRIGHT_ASPECT and score >= SHORT_UPRIGHT_SCORE
                            and not any(sc >= SHORT_UPRIGHT_SCORE and _overlap(turned, b) > 0.3 for b, _t, sc in level)):
            found.append((turned, txt, score))
    found = [(_upright(box), normalise(txt), score) for box, txt, score in found]
    # Arabic readings count only on a page that has a few: one alone is line work read as letters
    from .arabic import has_arabic
    if sum(1 for f in found if has_arabic(f[1])) < ARABIC_MIN_ON_PAGE:
        found = [f for f in found if not has_arabic(f[1])]
    found = [f for f in found if f[1] and f[2] >= required_score(f[1]) and not ring_chain(f[1])]
    # a few "letters" many times the page's lettering are line work the reader took for text
    if tall:
        found = [f for f in found if len(f[1]) > 4 or SECTION_MARK.match(f[1]) or np.linalg.norm(f[0][3] - f[0][0]) <= HUGE_LETTER_RATIO * tall]
        # and a tall lone digit is usually a valve or a bow tie
        found = [f for f in found if not (len(f[1]) <= 2 and f[1].isdigit() and np.linalg.norm(f[0][3] - f[0][0]) > TALL_DIGIT_RATIO * tall)]
    found = stitch(found)
    if TRIM_BOXES:
        ink = gray < 128
        found = [(trim_box(ink, box, txt) if _square_box(box) else box, txt, score) for box, txt, score in found]
    # the most text at the best score first, so a whole number beats a piece cut by a tile edge
    found.sort(key=lambda f: (-len(f[1]) * f[2]))
    words = []
    for box, txt, score in found:
        if not any(_overlap(box, other) > 0.5 or (_same_line(box, other) and SequenceMatcher(None, txt, t2).ratio() > 0.85)
                   for other, t2 in words):
            # a confident reading is left as printed, spelling mistakes included
            words.append((box, split_glued(txt if score >= SURE_SCORE else fix_text(txt))))
            if scores is not None:
                scores.append(score)
    return words


def remove_text(ink, words):
    """Clear glyph components that sit inside an OCR box."""
    if not words:
        return ink
    n, labels, stats, centres = cv2.connectedComponentsWithStats(ink, connectivity=8)
    boxes = np.zeros(ink.shape, np.uint8)
    for box, _txt in words:
        cv2.fillPoly(boxes, [np.round(box).astype(np.int32)], 1)
    inside = np.bincount(labels.ravel(), weights=boxes.ravel(), minlength=n)
    area = stats[:, cv2.CC_STAT_AREA].astype(float)
    heights = [np.linalg.norm(b[3] - b[0]) for b, _t in words]
    limit = 1.6 * (np.median(heights) if heights else 0)
    big = np.maximum(stats[:, cv2.CC_STAT_WIDTH], stats[:, cv2.CC_STAT_HEIGHT]) > 4 * limit
    glyph = (inside >= 0.9 * area) & ~big
    # a long low mark is an arrow or a rule the reader's box took in, not a letter: judged against its own box
    box_tall = np.zeros(ink.shape, np.float32)
    for box, _txt in words:
        cv2.fillPoly(box_tall, [np.round(box).astype(np.int32)], float(min(np.linalg.norm(box[3] - box[0]), np.linalg.norm(box[1] - box[0]))))
    cy = np.clip(centres[:, 1].astype(int), 0, ink.shape[0] - 1)
    cx = np.clip(centres[:, 0].astype(int), 0, ink.shape[1] - 1)
    own = box_tall[cy, cx]
    wide, low = stats[:, cv2.CC_STAT_WIDTH], stats[:, cv2.CC_STAT_HEIGHT]
    lying = (own > 0) & (np.maximum(wide, low) >= MARK_LONG * own) & (np.minimum(wide, low) <= MARK_LOW * own)
    glyph &= ~lying
    glyph[0] = False
    # a frame round a tag sits inside the box too, but its letters sit inside it
    wide = np.flatnonzero(glyph & (stats[:, cv2.CC_STAT_WIDTH] >= FRAME_MIN_LETTERS * limit / 1.6) & (stats[:, cv2.CC_STAT_HEIGHT] >= limit / 1.6))
    if len(wide):
        xs, ys = centres[:, 0], centres[:, 1]
        for i in wide:
            x, y, w, h = stats[i, :4]
            held = ((xs > x) & (xs < x + w) & (ys > y) & (ys < y + h)).sum() - 1
            if held >= FRAME_MIN_HELD:
                glyph[i] = False
    out = ink.copy()
    out[glyph[labels]] = 0
    return out


def split_solids(ink, stroke_half_px):
    """Separate filled regions (arrowheads, dots, bars) from line work."""
    dist = cv2.distanceTransform(ink, cv2.DIST_L2, 3)
    thr = max(2.6 * stroke_half_px, 3.0)
    core = (dist > thr).astype(np.uint8)
    if not core.any():
        return ink, []
    r = int(math.ceil(thr)) + 1
    grown = cv2.dilate(core, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1)))
    solid = grown & ink
    contours, _h = cv2.findContours(solid, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    shapes = []
    for c in contours:
        area = cv2.contourArea(c)
        if area < 4 * thr * thr:
            continue
        hull = cv2.contourArea(cv2.convexHull(c))
        if hull <= 0 or area / hull < 0.75:
            continue
        # lines crowding together make a long sliver; a real arrowhead or dot is compact
        size = max(c[:, 0, 0].max() - c[:, 0, 0].min(), c[:, 0, 1].max() - c[:, 0, 1].min())
        if size > 10 * stroke_half_px and area < 0.2 * size * size:
            continue
        c = cv2.approxPolyDP(c, SIMPLIFY_PX, True).reshape(-1, 2)
        if len(c) >= 3:
            shapes.append(c.astype(float))
    return (ink & (1 - solid)).astype(np.uint8), shapes


_STEPS = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]


def trace(skel):
    """Skeleton pixels -> pixel polylines between end and junction points."""
    sk = skel.astype(np.uint8)
    h, w = sk.shape
    pad = np.pad(sk, 1)
    nb = sum(np.roll(np.roll(pad, dy, 0), dx, 1) for dy, dx in _STEPS)[1:-1, 1:-1] * sk
    node = (sk == 1) & (nb != 2)
    seen = np.zeros_like(sk, bool)

    def neighbours(y, x):
        for dy, dx in _STEPS:
            yy, xx = y + dy, x + dx
            if 0 <= yy < h and 0 <= xx < w and sk[yy, xx]:
                yield yy, xx

    def walk(y, x, py, px):
        line = [(py, px), (y, x)]
        while not node[y, x]:
            seen[y, x] = True
            nxt = None
            for yy, xx in neighbours(y, x):
                if (yy, xx) != (py, px) and not seen[yy, xx] and (yy, xx) != line[0]:
                    nxt = (yy, xx)
                    break
            if nxt is None:
                break
            py, px, (y, x) = y, x, nxt
            line.append((y, x))
        return line

    lines = []
    for y, x in zip(*np.nonzero(node)):
        seen[y, x] = True
        for yy, xx in neighbours(y, x):
            if node[yy, xx]:
                if (yy, xx) > (y, x):
                    lines.append([(y, x), (yy, xx)])
            elif not seen[yy, xx]:
                lines.append(walk(yy, xx, y, x))
    for y, x in zip(*np.nonzero(sk.astype(bool) & ~seen)):
        if seen[y, x]:
            continue
        seen[y, x] = True
        nxt = next(iter(neighbours(y, x)), None)
        if nxt is not None and not seen[nxt]:
            loop = walk(nxt[0], nxt[1], y, x)
            loop.append((y, x))
            lines.append(loop)
    return lines


def direction(line, n):
    """Unit vector from the first point towards the point n pixels in."""
    a = np.array(line[0], float)
    b = np.array(line[min(n, len(line) - 1)], float)
    d = b - a
    norm = np.hypot(*d)
    return d / norm if norm else d


def join_through_junctions(lines, sk, stroke_px):
    """Drop short spurs, then join line pairs that run straight through a junction."""
    def degree(p):
        y, x = p
        return int(sk[max(y - 1, 0):y + 2, max(x - 1, 0):x + 2].sum()) - 1

    keep = []
    for ln in lines:
        d0, d1 = degree(ln[0]), degree(ln[-1])
        if (d0 == 1) != (d1 == 1) and len(ln) < stroke_px:
            continue
        keep.append(ln)
    lines = keep

    cell = max(2, int(round(stroke_px)))
    ends = {}
    for i, ln in enumerate(lines):
        if ln[0] == ln[-1]:
            continue
        for side in (0, 1):
            y, x = ln[0] if side == 0 else ln[-1]
            ends.setdefault((y // cell, x // cell), []).append((i, side))
    look = max(4, int(3 * stroke_px))
    partner = {}
    for group in ends.values():
        if len(group) < 2:
            continue
        dirs = [((i, side), direction(lines[i] if side == 0 else lines[i][::-1], look)) for i, side in group]
        pairs = sorted((float(np.dot(da, db)), a, b) for n, (a, da) in enumerate(dirs)
                       for (b, db) in dirs[n + 1:] if a[0] != b[0])
        used = set()
        for dot, a, b in pairs:
            if dot > -0.94 or a in used or b in used:
                continue
            used.update((a, b))
            partner[a], partner[b] = b, a

    done, out = set(), []
    for i in range(len(lines)):
        if i in done:
            continue
        # walk back to one end of the chain
        cur, side, guard = i, 0, {i}
        while (cur, side) in partner:
            j, js = partner[(cur, side)]
            if j in guard:
                break
            guard.add(j)
            cur, side = j, 1 - js
        merged = []
        entry = side
        while True:
            done.add(cur)
            ln = lines[cur] if entry == 0 else lines[cur][::-1]
            merged.extend(ln if not merged else ln[1:])
            nxt = partner.get((cur, 1 - entry))
            if nxt is None or nxt[0] in done:
                break
            cur, entry = nxt
        out.append(merged)
    return out


def fit_round(line, stroke_px):
    """('circle', (cx, cy), r) or ('arc', (cx, cy), r, a0, a1) in pixels, or None."""
    pts = np.array([(x, y) for y, x in line], float)
    if len(pts) < 12:
        return None
    x, y = pts[:, 0], pts[:, 1]
    a = np.column_stack([x, y, np.ones_like(x)])
    (cx2, cy2, c), *_ = np.linalg.lstsq(a, x * x + y * y, rcond=None)
    cx, cy = cx2 / 2, cy2 / 2
    r2 = c + cx * cx + cy * cy
    if r2 <= 0:
        return None
    r = math.sqrt(r2)
    if r < 2 * stroke_px or r > 4 * len(pts):
        return None
    dev = np.abs(np.hypot(x - cx, y - cy) - r)
    closed = math.dist(pts[0], pts[-1]) <= 2
    if dev.max() > (max(1.2, 0.04 * r) if closed else max(1.0, 0.015 * r)):
        return None
    ang = np.unwrap(np.arctan2(y - cy, x - cx))
    sweep = abs(ang[-1] - ang[0])
    if (closed and sweep > 1.8 * math.pi) or sweep > 1.95 * math.pi:
        return ("circle", (cx, cy), r)
    if sweep < math.radians(45) or len(pts) < 20:
        return None
    chord = math.dist(pts[0], pts[-1])
    if r - math.sqrt(max(r * r - chord * chord / 4, 0)) < 1.5:
        return None
    return ("arc", (cx, cy), r, float(ang[0]), float(ang[-1]))


def _arc_fit(pts, stroke_px):
    """(cx, cy, r, a0, a1) when the points keep to one circle and bend enough to be an arc, else None."""
    if len(pts) < 20:
        return None
    x, y = pts[:, 0], pts[:, 1]
    a = np.column_stack([x, y, np.ones_like(x)])
    (cx2, cy2, c), *_ = np.linalg.lstsq(a, x * x + y * y, rcond=None)
    cx, cy = cx2 / 2, cy2 / 2
    r2 = c + cx * cx + cy * cy
    if r2 <= 0:
        return None
    r = math.sqrt(r2)
    if r < 2 * stroke_px or r > 4 * len(pts):
        return None
    if np.abs(np.hypot(x - cx, y - cy) - r).max() > max(ARC_FIT_PX, ARC_FIT_SHARE * r):
        return None
    ang = np.unwrap(np.arctan2(y - cy, x - cx))
    if abs(ang[-1] - ang[0]) < math.radians(ARC_MIN_SWEEP) or abs(ang[-1] - ang[0]) > 1.9 * math.pi:
        return None
    chord = math.dist(pts[0], pts[-1])
    if r - math.sqrt(max(r * r - chord * chord / 4, 0)) < 1.5:
        return None
    return cx, cy, r, float(ang[0]), float(ang[-1])


def _straight_fit(pts):
    if len(pts) < 3:
        return True
    d = pts[-1] - pts[0]
    n = float(np.hypot(*d))
    if n < 1e-6:
        return False
    return float(np.abs((pts[:, 0] - pts[0, 0]) * d[1] - (pts[:, 1] - pts[0, 1]) * d[0]).max()) / n <= 1.0


def _longest(ok, pts, i, first=8):
    """The furthest end j for which ok(pts[i:j]) holds, grown by doubling then halving."""
    n = len(pts)
    good, step = None, first
    j = min(i + step, n)
    while True:
        if ok(pts[i:j]):
            good = j
            if j == n:
                return good
            step *= 2
            j = min(i + step, n)
        else:
            break
    if good is None:
        return None
    lo, hi = good, j
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if ok(pts[i:mid]):
            lo = mid
        else:
            hi = mid
    return lo


def split_round(line, stroke_px):
    """A traced chain cut into its arcs and the runs between them: [(arc or None, chain piece)]."""
    pts = np.array([(x, y) for y, x in line], float)
    if len(pts) < 24:
        return [(None, line)]
    out, run, i, found = [], 0, 0, False
    while i < len(pts) - 1:
        ja = _longest(lambda q: _arc_fit(q, stroke_px) is not None, pts, i, 20) if len(pts) - i >= 20 else None
        jl = _longest(_straight_fit, pts, i) or i + 2
        if ja and ja > jl + 4:
            if i > run:
                out.append((None, line[run:i + 1]))
            out.append((_arc_fit(pts[i:ja], stroke_px), line[i:ja]))
            found = True
            run = i = ja - 1
        else:
            i = max(jl - 1, i + 1)
    if not found:
        return [(None, line)]
    if run < len(pts) - 1:
        out.append((None, line[run:]))
    return out


def simplify(line):
    pts = np.array([(x, y) for y, x in line], np.float32).reshape(-1, 1, 2)
    if len(pts) > 2:
        pts = cv2.approxPolyDP(pts, SIMPLIFY_PX, False)
    return pts.reshape(-1, 2)


def _curves_away(im, row, a, b):
    """Does a straight run bend off the same way at both ends, as the flat top of a circle does?"""
    h, w = im.shape
    step = max((b - a) // 3, 4)
    reach = max((b - a) // 4, 3)
    bends = []
    for x in (a - step, b + step):
        if not 0 <= x < w:
            return False
        r = int(round(row))
        if im[max(r - 1, 0):min(r + 2, h), x].any():
            return False
        above = im[max(r - reach, 0):max(r - 1, 0), x].any()
        below = im[min(r + 2, h):min(r + reach + 1, h), x].any()
        if above == below:
            return False
        bends.append(above)
    return bends[0] == bends[1]


def axis_lines(gray, ink, min_length, stroke_px):
    """Level and upright lines read straight from the picture: one entity each, with no knots at crossings.

    Returns the lines (x0, y0, x1, y1 in pixels) and the ink that belongs to them.
    """
    found, taken = [], np.zeros(ink.shape, np.uint8)
    for level in (True, False):
        im = ink if level else ink.T
        tone = gray if level else gray.T
        solid = cv2.morphologyEx(im, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (min_length, 1)))
        n, labels, stats, _c = cv2.connectedComponentsWithStats(solid, connectivity=8)
        mark = np.zeros(im.shape, np.uint8)
        for i in range(1, n):
            x, y, w, h = stats[i, :4]
            if h > AXIS_MAX_THICK * stroke_px:
                continue
            band = labels[y:y + h, x:x + w] == i
            depth = (255.0 - tone[y:y + h, x:x + w]) * band
            profile = depth.sum(axis=1)
            # close lines merged into one band still show as separate dark rows
            peaks = []
            gap = max(2, int(round(AXIS_SPLIT_RATIO * stroke_px)))
            for row in np.argsort(-profile):
                if profile[row] < 0.35 * profile.max():
                    break
                if all(abs(row - other) >= gap for other in peaks):
                    peaks.append(int(row))
            for row in sorted(peaks):
                lo, hi = max(row - 1, 0), min(row + 2, h)
                weights = profile[lo:hi]
                centre = y + float((np.arange(lo, hi) * weights).sum() / max(weights.sum(), 1e-6))
                here = band[lo:hi].any(axis=0)
                # one run per stretch of ink; a gap this short is only noise on the line
                edges = np.flatnonzero(np.diff(np.concatenate(([0], here.astype(np.int8), [0]))))
                spans = []
                for a, b in zip(edges[0::2], edges[1::2]):
                    if spans and a - spans[-1][1] <= stroke_px:
                        spans[-1][1] = b
                    else:
                        spans.append([a, b])
                for a, b in spans:
                    if b - a >= min_length / 2 and not _curves_away(im, centre, x + a, x + b):
                        found.append((x + a, centre, x + b - 1, centre) if level else (centre, x + a, centre, x + b - 1))
                    else:
                        # part of a curve: leave its ink for the curve tracing
                        band[:, a:b] = False
            mark[y:y + h, x:x + w][band] = 1
        taken |= mark if level else mark.T
    return found, taken


def slanted_lines(rest, all_ink, min_length, stroke_px, text_boxes, letter_px):
    """Straight lines at any angle, fitted to all their ink so crossings don't bend them.

    Returns the fitted lines and the ink left over. Dashes and curves don't pass the checks and stay in the ink.
    """
    skel = skeletonize(rest.astype(bool)).astype(np.uint8)
    found = cv2.HoughLinesP(skel, 1, math.pi / 720, threshold=max(int(min_length * 0.6), 10),
                            minLineLength=min_length, maxLineGap=int(max(3 * stroke_px, SLANT_GAP_LETTERS * letter_px, 6)))
    if found is None:
        return [], rest
    h, w = rest.shape
    left = rest.copy()
    wide_ink = cv2.dilate(all_ink, np.ones((3, 3), np.uint8))
    lines = []
    reach = max(1.0, 0.75 * stroke_px)
    candidates = sorted((tuple(float(v) for v in f[0]) for f in found), key=lambda f: -math.hypot(f[2] - f[0], f[3] - f[1]))
    for x0, y0, x1, y1 in candidates:
        size = math.hypot(x1 - x0, y1 - y0)
        n = int(size) + 1
        t = np.linspace(0.0, 1.0, n)
        cols = np.clip(np.round(x0 + (x1 - x0) * t).astype(int), 0, w - 1)
        rows = np.clip(np.round(y0 + (y1 - y0) * t).astype(int), 0, h - 1)
        if left[rows, cols].mean() < 0.25 or wide_ink[rows, cols].mean() < SLANT_MIN_COVER or text_boxes[rows, cols].mean() > 0.3:
            continue
        band = np.zeros((h, w), np.uint8)
        x_lo, x_hi = int(max(min(x0, x1) - 6, 0)), int(min(max(x0, x1) + 7, w))
        y_lo, y_hi = int(max(min(y0, y1) - 6, 0)), int(min(max(y0, y1) + 7, h))
        cv2.line(band, (int(x0), int(y0)), (int(x1), int(y1)), 1, max(int(2 * reach) + 1, 3))
        ys, xs = np.nonzero(band[y_lo:y_hi, x_lo:x_hi] & left[y_lo:y_hi, x_lo:x_hi])
        if len(xs) < 0.5 * n:
            continue
        pts = np.column_stack([xs + x_lo, ys + y_lo]).astype(np.float64)
        centre = pts.mean(axis=0)
        _vals, vecs = np.linalg.eigh(np.cov((pts - centre).T))
        u = vecs[:, 1]
        along = (pts - centre) @ u
        off = (pts - centre) @ np.array([-u[1], u[0]])
        # a curve drifts away from its chord; a straight line doesn't
        ends = np.abs(along) > 0.7 * np.abs(along).max()
        if ends.any() and (~ends).any() and abs(off[ends].mean() - off[~ends].mean()) > 0.5:
            continue
        lines.append((centre + u * along.min(), centre + u * along.max()))
        left[band == 1] = 0
    return [np.array(line, float) for line in lines], left


def bridge_runs(polys, ink, stroke_px):
    """Level and upright pieces on one line, with ink between them, are one line."""
    reach = 20.0 * stroke_px
    for axis in (0, 1):
        runs = [n for n, pts in enumerate(polys) if len(pts) == 2 and abs(pts[0, 1 - axis] - pts[1, 1 - axis]) < 0.5]
        runs.sort(key=lambda n: (round(polys[n][0, 1 - axis] / max(stroke_px, 1.0)), polys[n][:, axis].min()))
        prev = None
        for n in runs:
            if prev is None:
                prev = n
                continue
            a, b = polys[prev], polys[n]
            hi = a[:, axis].max()
            lo = b[:, axis].min()
            if abs(a[0, 1 - axis] - b[0, 1 - axis]) <= max(1.0, 0.5 * stroke_px) and 0 <= lo - hi <= reach:
                line = int(round(a[0, 1 - axis]))
                span = ink[line, int(hi):int(lo) + 1] if axis == 0 else ink[int(hi):int(lo) + 1, line]
                if span.size == 0 or span.mean() >= BRIDGE_MIN_COVER:
                    start = a[np.argmin(a[:, axis])].copy()
                    end = b[np.argmax(b[:, axis])].copy()
                    end[1 - axis] = start[1 - axis]
                    polys[n] = np.array([start, end])
                    polys[prev] = polys[prev][:0]
            prev = n
    return [pts for pts in polys if len(pts) >= 2]


def ring_believed(judge, cx, cy, r):
    """Does the reader see a line all round this ring, and none through its middle?"""
    a = np.linspace(0, 2 * math.pi, max(int(2 * math.pi * r), 16))
    rows = np.clip((cy + r * np.sin(a)).astype(int), 0, judge.shape[0] - 1)
    cols = np.clip((cx + r * np.cos(a)).astype(int), 0, judge.shape[1] - 1)
    y0, y1 = int(max(cy - 0.7 * r, 0)), int(cy + 0.7 * r) + 1
    x0, x1 = int(max(cx - 0.7 * r, 0)), int(cx + 0.7 * r) + 1
    return float(judge[rows, cols].mean()) >= READER_KEEP_RING and float(judge[y0:y1, x0:x1].mean()) <= READER_RING_CLEAR


def find_circles(gray, ink, stroke_px, min_r, max_r, judge=None):
    """Whole circles, checked against the ink all the way round. Returns (cx, cy, r) in pixels and the ink without them."""
    # looking on a smaller copy keeps this quick on a big sheet; the radius is settled on the full picture below
    small = max(int(min(gray.shape) / 2000), 1)
    view = cv2.resize(gray, None, fx=1 / small, fy=1 / small, interpolation=cv2.INTER_AREA) if small > 1 else gray
    found = cv2.HoughCircles(view, cv2.HOUGH_GRADIENT_ALT, 1.5, max(2.0 * min_r / small, 8.0), param1=100, param2=0.3,
                             minRadius=max(int(min_r / small), 3), maxRadius=int(max_r / small))
    if found is None:
        return [], ink
    found = found * small
    left = ink.copy()
    wide = cv2.dilate(ink, np.ones((3, 3), np.uint8))
    circles = []
    h, w = ink.shape
    for cx, cy, r in sorted(found[0].tolist(), key=lambda c: -c[2]):
        best = None
        # the detector's middle and radius are rough: settle on the ones the ink agrees with most
        for rr in np.arange(r - 3.0, r + 3.01, 0.5):
            n = max(int(2 * math.pi * rr), 16)
            a = np.linspace(0, 2 * math.pi, n, endpoint=False)
            for ox, oy in CIRCLE_NUDGES:
                cols = np.round(cx + ox + rr * np.cos(a)).astype(int)
                rows = np.round(cy + oy + rr * np.sin(a)).astype(int)
                inside = (cols >= 0) & (cols < w) & (rows >= 0) & (rows < h)
                if inside.mean() < 0.99:
                    continue
                cover = wide[rows[inside], cols[inside]].mean()
                if best is None or cover > best[0]:
                    best = (cover, rr, ox, oy)
        if best is None or best[0] < CIRCLE_MIN_COVER:
            continue
        rr = best[1]
        cx, cy = cx + best[2], cy + best[3]
        # rows of lines can line up into a false ring; a real one here has its middle clear
        y0, y1 = int(max(cy - 0.7 * rr, 0)), int(min(cy + 0.7 * rr, h))
        x0, x1 = int(max(cx - 0.7 * rr, 0)), int(min(cx + 0.7 * rr, w))
        if rr < 8 * stroke_px or ink[y0:y1, x0:x1].mean() > CIRCLE_MAX_INSIDE:
            continue
        # a real ring is a dark line with paper either side of it, all the way round; in a grid the "ring" is only other lines
        a = np.linspace(0, 2 * math.pi, max(int(2 * math.pi * rr), 16), endpoint=False)
        side = max(2.5 * stroke_px, 3.0)

        def tones(radius):
            cols = np.clip(np.round(cx + radius * np.cos(a)).astype(int), 0, w - 1)
            rows = np.clip(np.round(cy + radius * np.sin(a)).astype(int), 0, h - 1)
            return gray[rows, cols].astype(np.float32)

        on_ring = np.min([tones(rr + d) for d in (-1.0, 0.0, 1.0)], axis=0)
        beside = np.minimum(tones(rr - side), tones(rr + side))
        if (on_ring + CIRCLE_CONTRAST < beside).mean() < CIRCLE_CLEAR_SHARE:
            continue
        if any(math.hypot(cx - c[0], cy - c[1]) < 0.5 * max(rr, c[2]) for c in circles):
            continue
        if judge is not None and not ring_believed(judge, cx, cy, rr):
            continue
        circles.append((cx, cy, rr))
        cv2.circle(left, (int(round(cx)), int(round(cy))), int(round(rr)), 0, max(int(round(3 * stroke_px)), 5))
    return circles, left


def ink_width(gray, pts, paper, ink_tone, stroke_px):
    """How wide a line is printed, to a fraction of a pixel: the darkness summed across it, at points along it."""
    reach = max(3.0 * stroke_px, 4.0)
    offsets = np.arange(-reach, reach + 0.01, 0.5)
    widths = []
    for a, b in zip(pts, pts[1:]):
        d = b - a
        length = float(np.hypot(*d))
        if length < 4:
            continue
        u = d / length
        n = np.array([-u[1], u[0]])
        for t in np.linspace(0.15, 0.85, min(WEIGHT_SAMPLES, max(int(length / 6), 1))):
            c = a + d * t
            xs = (c[0] + n[0] * offsets).astype(np.float32).reshape(1, -1)
            ys = (c[1] + n[1] * offsets).astype(np.float32).reshape(1, -1)
            line = cv2.remap(gray, xs, ys, cv2.INTER_LINEAR, borderValue=paper).astype(np.float32).ravel()
            ground = min(paper, float(np.percentile(line, 75)))
            dark = np.clip((ground - line) / max(ground - ink_tone, 1.0), 0, 1)
            # only the run of ink through the line's own centre, not a neighbour's
            near = np.flatnonzero(np.abs(offsets) <= max(1.5, 0.75 * stroke_px))
            mid = int(near[np.argmax(dark[near])])
            # a thick line has a flat top: measure from its middle
            first = last = mid
            while first > 0 and dark[first - 1] >= 0.95 * dark[mid]:
                first -= 1
            while last < len(dark) - 1 and dark[last + 1] >= 0.95 * dark[mid]:
                last += 1
            mid = (first + last) // 2
            lo = mid
            while lo > 0 and dark[lo - 1] > WEIGHT_EDGE:
                lo -= 1
            hi = mid
            while hi < len(dark) - 1 and dark[hi + 1] > WEIGHT_EDGE:
                hi += 1
            if dark[mid] > WEIGHT_PEAK:
                # a line drawn close beside this one joins its run on one side only: take the narrower side twice
                left, right = float(dark[lo:mid].sum()), float(dark[mid + 1:hi + 1].sum())
                side = min(left, right)
                k = mid - lo if left <= right else hi - mid
                run = dark[max(mid - k, 0):mid + k + 1]
                top = float(run.max())
                # a pale line (a coloured one, printed grey) has a flat top below full ink: its width is the top's width
                flat = float((run >= 0.8 * top).sum()) * 0.5
                widths.append((float(dark[mid]) + 2.0 * side) * 0.5 / (top if flat >= WEIGHT_FLAT_PX else 1.0))
    return float(np.median(widths)) if widths else stroke_px


def line_arrows(gray, a, b, paper, ink_tone):
    """Small arrowheads on a line show on a scan only as the line thickening next to where it meets another line or ends.

    Returns [(tip, back, half width)] in pixels.
    """
    size = float(np.hypot(*(b - a)))
    u = (b - a) / size
    n = np.array([-u[1], u[0]])
    offsets = np.arange(-5.0, 5.01, 0.5)
    t = np.arange(0.0, size, 1.0)
    xs = (a[0] + u[0] * t[:, None] + n[0] * offsets[None, :]).astype(np.float32)
    ys = (a[1] + u[1] * t[:, None] + n[1] * offsets[None, :]).astype(np.float32)
    tone = cv2.remap(gray, xs, ys, cv2.INTER_LINEAR, borderValue=paper).astype(np.float32)
    dark = np.clip((paper - tone) / max(paper - ink_tone, 1.0), 0, 1)
    widths = dark.sum(axis=1) * 0.5
    mid = len(offsets) // 2
    left, right = dark[:, :mid].sum(axis=1), dark[:, mid + 1:].sum(axis=1)
    outer = np.abs(offsets) >= 4.0
    body = float(np.median(widths))
    if body <= 0.3:
        return []
    crossing = widths >= ARROW_CROSSING * body
    thick = (widths >= ARROW_THICKER * body) & ~crossing
    edges = np.flatnonzero(np.diff(np.concatenate(([0], thick.astype(np.int8), [0]))))
    found = []
    for lo, hi in zip(edges[0::2], edges[1::2]):
        if not ARROW_LONG_PX[0] <= hi - lo <= ARROW_LONG_PX[1] or float(widths[lo:hi].max()) < max(ARROW_MIN_WIDE_PX, ARROW_PEAK * body):
            continue
        # the tip touches the line the arrow points at, or the line's end; the back drops straight to the line's own width
        at_lo = lo <= 2 or crossing[max(lo - 3, 0):lo].any()
        at_hi = hi >= len(widths) - 3 or crossing[hi:hi + 3].any()
        if at_lo == at_hi:
            continue
        # an arrowhead swells evenly to both sides and widens from its tip back; a mark beside the line does neither
        l, r = float(left[lo:hi].sum()), float(right[lo:hi].sum())
        if min(l, r) < ARROW_EVEN * max(l, r):
            continue
        # an arrowhead stays within a few pixels of its line; a line just beyond darkens the whole width
        edge = float(dark[lo:hi][:, outer].mean())
        if edge > ARROW_EDGE_CLEAR * float(dark[lo:hi][:, ~outer].mean()):
            continue
        stretch = widths[lo:hi] if at_lo else widths[lo:hi][::-1]
        third = max(len(stretch) // 3, 1)
        if stretch[:third].mean() >= stretch[-third:].mean():
            continue
        half = float(np.percentile(widths[lo:hi], 80)) / 2
        # the tip runs on to the line it touches, where the swelling can't be seen
        if at_lo:
            touch = next((j for j in range(lo - 1, max(lo - 5, -1), -1) if crossing[j]), max(lo - 2, 0))
            tip, back = a + u * touch, a + u * hi
        else:
            touch = next((j for j in range(hi, min(hi + 4, len(widths))) if crossing[j]), min(hi + 1, len(widths) - 1))
            tip, back = a + u * touch, a + u * lo
        half = max(half, float(np.hypot(*(tip - back))) / ARROW_ASPECT / 2)
        found.append((tip, back, half))
    return found


def standard_weight(points):
    """The nearest drawing line weight, in points."""
    mm = points * 25.4 / 72
    best = min(STANDARD_WEIGHTS_MM, key=lambda w: abs(math.log(mm / w)) if mm > 0 else w)
    return best * 72 / 25.4


def small_rings(ink, stroke_px, longest, line_map, text_map, zoom):
    """Small circles: paper holes that are round and closed all the way round, which the reader calls line work, not letters."""
    closed = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, np.ones((2, 2), np.uint8))
    contours, tree = cv2.findContours(closed, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    rings = []
    if tree is None:
        return rings
    for c, node in zip(contours, tree[0]):
        if node[3] < 0:
            continue
        area = cv2.contourArea(c)
        _x, _y, bw, bh = cv2.boundingRect(c)
        if area < 12 or max(bw, bh) > 2 * longest or abs(bw - bh) > 0.15 * max(bw, bh) or area < 0.8 * math.pi * bw * bh / 4:
            continue
        (cx, cy), inner = cv2.minEnclosingCircle(c)
        if area < 0.8 * math.pi * inner * inner:
            continue
        # the ring's centre line: half way across the ink, read outward all round; lines joining it are outvoted
        spokes = np.linspace(0, 2 * math.pi, 32, endpoint=False)
        reach = np.arange(inner, inner + 2.0 * stroke_px + 2.0, 0.5)
        walk_y = np.clip(np.round(cy + np.outer(np.sin(spokes), reach)).astype(int), 0, closed.shape[0] - 1)
        walk_x = np.clip(np.round(cx + np.outer(np.cos(spokes), reach)).astype(int), 0, closed.shape[1] - 1)
        outer = reach[np.argmin(closed[walk_y, walk_x], axis=1)]
        r = (inner + float(np.median(outer))) / 2
        a = np.linspace(0, 2 * math.pi, max(int(2 * math.pi * r * zoom), 16), endpoint=False)
        rows = np.clip(((cy + r * np.sin(a)) * zoom).astype(int), 0, line_map.shape[0] - 1)
        cols = np.clip(((cx + r * np.cos(a)) * zoom).astype(int), 0, line_map.shape[1] - 1)
        if float(text_map[rows, cols].mean()) <= RING_KEEP_TEXT and float(line_map[rows, cols].mean()) >= RING_KEEP_LINE:
            rings.append((cx, cy, r))
    return rings


def arcs_to_circles(polys, stroke_px):
    """Pieces of one circle, broken by lines that touch it, become that circle. Returns (circles, remaining pieces)."""
    fits = []
    for n, pts in enumerate(polys):
        if len(pts) < 4:
            continue
        x, y = pts[:, 0], pts[:, 1]
        (a, b, c), *_ = np.linalg.lstsq(np.column_stack([x, y, np.ones_like(x)]), x * x + y * y, rcond=None)
        cx, cy = a / 2, b / 2
        square = c + cx * cx + cy * cy
        if square <= 0:
            continue
        r = math.sqrt(square)
        far = np.abs(np.hypot(x - cx, y - cy) - r)
        if r >= 4 * stroke_px and far.max() <= max(1.5, 0.75 * stroke_px, 0.05 * r):
            fits.append((n, cx, cy, r))
    circles, used = [], set()
    for n, cx, cy, r in sorted(fits, key=lambda f: -f[3]):
        if n in used:
            continue
        group = [m for m, ox, oy, or_ in fits if m not in used and math.hypot(ox - cx, oy - cy) <= 0.15 * r and abs(or_ - r) <= 0.15 * r]
        slots = np.zeros(72, bool)
        for m in group:
            sample = polys[m]
            for u, v in zip(sample, sample[1:]):
                for t in np.linspace(0, 1, 8):
                    q = u + (v - u) * t
                    slots[int((math.atan2(q[1] - cy, q[0] - cx) + math.pi) / (2 * math.pi) * 71.999)] = True
        if slots.mean() >= ARC_RING_SHARE:
            points = np.vstack([polys[m] for m in group])
            x, y = points[:, 0], points[:, 1]
            (a, b, c), *_ = np.linalg.lstsq(np.column_stack([x, y, np.ones_like(x)]), x * x + y * y, rcond=None)
            circles.append((a / 2, b / 2, math.sqrt(max(c + a * a / 4 + b * b / 4, 1.0))))
            used.update(group)
    return circles, [pts for n, pts in enumerate(polys) if n not in used]


def drop_squiggles(polys, letter_px, zone=None):
    """Short wandering scraps are scanner noise; a real short mark is straight. Stricter beside a filled shape."""
    keep = []
    for pts in polys:
        path = float(np.hypot(*np.diff(pts, axis=0).T).sum())
        chord = float(np.hypot(*(pts[-1] - pts[0])))
        strict = False
        if zone is not None:
            rows = np.clip(pts[:, 1].astype(int), 0, zone.shape[0] - 1)
            cols = np.clip(pts[:, 0].astype(int), 0, zone.shape[1] - 1)
            # one clean corner is an arrow's shaft or a symbol's arm, not a scrap
            strict = len(pts) > 3 and bool(zone[rows, cols].any())
        letters, bend = (SQUIGGLE_NEAR_LETTERS, SQUIGGLE_NEAR_BEND) if strict else (SQUIGGLE_LETTERS, SQUIGGLE_BEND)
        if path >= letters * letter_px or path <= bend * chord:
            keep.append(pts)
    return keep


def drop_shadow_pieces(polys, keepers, shape, stroke_px):
    """Scraps that only run alongside a line already found are that line's blur, not more drawing."""
    if not keepers:
        return polys
    canvas = np.full(shape, 255, np.uint8)
    for pts in keepers:
        cv2.polylines(canvas, [np.round(pts).astype(np.int32).reshape(-1, 1, 2)], False, 0, 1)
    away = cv2.distanceTransform(canvas, cv2.DIST_L2, 3)
    h, w = shape
    near = max(1.25 * stroke_px, 3.0)
    keep = []
    for pts in polys:
        # the lines kept so far are mostly level and upright: only scraps running their way can be their blur
        dx, dy = np.abs(pts[-1] - pts[0])
        if min(dx, dy) > 0.35 * max(dx, dy):
            keep.append(pts)
            continue
        samples = []
        for a, b in zip(pts, pts[1:]):
            n = max(int(math.dist(a, b)), 1)
            samples.append(a + (b - a) * (np.arange(n + 1) / n)[:, None])
        at = np.vstack(samples)
        cols = np.clip(at[:, 0].astype(int), 0, w - 1)
        rows = np.clip(at[:, 1].astype(int), 0, h - 1)
        if (away[rows, cols] <= near).mean() < SHADOW_SHARE:
            keep.append(pts)
    return keep


def clear_text_rows(polys, words):
    """A line running along a row of text goes behind it on the sheet: don't strike it through the letters."""
    out = []
    for pts in polys:
        pieces = [pts]
        if len(pts) == 2:
            for box, _t in words:
                u = box[1] - box[0]
                size = float(np.hypot(*u)) or 1.0
                u = u / size
                tall = float(np.linalg.norm(box[3] - box[0]))
                centre = box.mean(axis=0)
                n = np.array([-u[1], u[0]])
                next_pieces = []
                for piece in pieces:
                    a, b = piece
                    d = b - a
                    length = float(np.hypot(*d))
                    if not length or abs(float(np.dot(d / length, u))) < 0.99 or \
                            abs(float(np.dot((a + b) / 2 - centre, n))) > TEXT_ROW_REACH * tall:
                        next_pieces.append(piece)
                        continue
                    t0, t1 = sorted((float(np.dot(a - centre, u)), float(np.dot(b - centre, u))))
                    lo, hi = max(t0, -size / 2), min(t1, size / 2)
                    if lo >= hi:
                        next_pieces.append(piece)
                        continue
                    sign = 1.0 if float(np.dot(d, u)) > 0 else -1.0
                    first = float(np.dot(a - centre, u)) * sign
                    cut_a, cut_b = sorted(((lo - first * sign) * sign, (hi - first * sign) * sign))
                    if cut_a > 1.0:
                        next_pieces.append(np.array([a, a + d / length * cut_a]))
                    if length - cut_b > 1.0:
                        next_pieces.append(np.array([a + d / length * cut_b, b]))
                pieces = next_pieces
        out.extend(pieces)
    return out


def drop_letter_bits(polys, words, shape):
    """Bits of letters that touched a line get traced: drop pieces shorter than the text height inside an OCR box."""
    if not words:
        return polys
    h, w = shape
    boxes = np.zeros(shape, np.uint8)
    for box, _txt in words:
        cv2.fillPoly(boxes, [np.round(box).astype(np.int32)], 1)
    tall = float(np.median([np.linalg.norm(b[3] - b[0]) for b, _t in words]))
    pad = max(int(LETTER_BIT_PAD * tall) | 1, 1)
    boxes = cv2.dilate(boxes, np.ones((pad, pad), np.uint8))
    keep = []
    for pts in polys:
        size = float(np.hypot(*np.diff(pts, axis=0).T).sum())
        cols = np.clip(np.round(pts[:, 0]).astype(int), 0, w - 1)
        rows = np.clip(np.round(pts[:, 1]).astype(int), 0, h - 1)
        if size >= 2 * tall or not boxes[rows, cols].all():
            keep.append(pts)
    return keep


def square_up(polys, stroke_px):
    """Snap nearly level and upright segments to the axis, then give close parallel runs one common position."""
    level, upright = [], []
    limit = math.tan(math.radians(SQUARE_DEG))
    for n, pts in enumerate(polys):
        for i in range(len(pts) - 1):
            dx, dy = pts[i + 1] - pts[i]
            if max(abs(dx), abs(dy)) < 3 * stroke_px:
                continue
            if abs(dy) <= limit * abs(dx):
                pts[i, 1] = pts[i + 1, 1] = (pts[i, 1] + pts[i + 1, 1]) / 2
                level.append((n, i))
            elif abs(dx) <= limit * abs(dy):
                pts[i, 0] = pts[i + 1, 0] = (pts[i, 0] + pts[i + 1, 0]) / 2
                upright.append((n, i))

    def line_up(runs, axis):
        runs = sorted(runs, key=lambda r: polys[r[0]][r[1], axis])
        group = []

        def settle():
            if len(group) < 2:
                return
            ranked = sorted(group, key=lambda r: polys[r[0]][r[1], axis])
            sizes = [abs(polys[n][i + 1, 1 - axis] - polys[n][i, 1 - axis]) for n, i in ranked]
            total, half, where = 0.0, sum(sizes) / 2, polys[ranked[0][0]][ranked[0][1], axis]
            for (n, i), size in zip(ranked, sizes):
                total += size
                if total >= half:
                    where = polys[n][i, axis]
                    break
            for n, i in ranked:
                polys[n][i, axis] = polys[n][i + 1, axis] = where

        for r in runs:
            if group and polys[r[0]][r[1], axis] - polys[group[0][0]][group[0][1], axis] > 0.6 * stroke_px:
                settle()
                group = []
            group.append(r)
        settle()

    line_up(level, 1)
    line_up(upright, 0)


def join_dashes(polys, stroke_px, big=1):
    """Rows of short pieces with regular gaps are one dashed line: (other polylines, [(start, end, pattern)])."""
    pieces = {}
    for n, pts in enumerate(polys):
        if len(pts) != 2:
            continue
        d = pts[1] - pts[0]
        size = float(np.hypot(*d))
        if max(2.0, 0.8 * stroke_px) <= size <= DASH_MAX_PX * big:
            angle = math.degrees(math.atan2(d[1], d[0])) % 180
            # level and upright rows are settled by row_dashes
            if not LEVEL_TOO and min(angle % 90, 90 - angle % 90) < SQUARE_DEG:
                continue
            pieces.setdefault(round(angle / DASH_ANGLE_DEG) % round(180 / DASH_ANGLE_DEG), []).append((n, size))
    gone, dashed = set(), []
    tol = max(1.0, 0.5 * stroke_px)

    def settle(chain, ux, uy):
        if len(chain) < DASH_MIN_PIECES:
            return
        gaps = [b[1] - a[2] for a, b in zip(chain, chain[1:])]
        sizes = sorted(c[2] - c[1] for c in chain)
        gap = float(np.median(gaps))
        if gap > 3 * sizes[len(sizes) // 2]:
            return
        long_, short = sizes[int(len(sizes) * 0.8)], sizes[int(len(sizes) * 0.2)]
        pattern = (long_, gap, short, gap) if long_ > 2.5 * short else (float(np.median(sizes)), gap)
        off = chain[0][0]
        start = (chain[0][1] * ux - off * uy, chain[0][1] * uy + off * ux)
        end = (chain[-1][2] * ux - off * uy, chain[-1][2] * uy + off * ux)
        dashed.append((start, end, pattern))
        gone.update(c[3] for c in chain)

    for key, group in pieces.items():
        if len(group) < DASH_MIN_PIECES:
            continue
        ang = math.radians(key * DASH_ANGLE_DEG)
        ux, uy = math.cos(ang), math.sin(ang)
        items = []
        for n, size in group:
            a, b = polys[n]
            lo, hi = sorted((a[0] * ux + a[1] * uy, b[0] * ux + b[1] * uy))
            items.append((((a[1] + b[1]) * ux - (a[0] + b[0]) * uy) / 2, lo, hi, n))
        items.sort()
        rows, row = [], []
        for item in items:
            if row and item[0] - row[-1][0] > tol:
                rows.append(row)
                row = []
            row.append(item)
        rows.append(row)
        for row in rows:
            row.sort(key=lambda t: t[1])
            chain = [row[0]]
            for item in row[1:] + [None]:
                if item is not None and 0.5 <= item[1] - chain[-1][2] <= DASH_MAX_PX * big:
                    chain.append(item)
                    continue
                # one missing dash only ends a stretch: the rest of the line still counts
                gaps = [b[1] - a[2] for a, b in zip(chain, chain[1:])]
                beat = float(np.median(gaps)) if gaps else 0.0
                stretch = chain[:1]
                for k, c in enumerate(chain[1:] + [None]):
                    if c is not None and gaps[k] <= 3 * beat:
                        stretch.append(c)
                        continue
                    for i, j in regular_stretches([q[1] - r[1] for r, q in zip(stretch, stretch[1:])]):
                        settle(stretch[i:j + 1], ux, uy)
                    stretch = [c]
                chain = [item] if item is not None else []
    return [pts for n, pts in enumerate(polys) if n not in gone], dashed


def row_dashes(ink, stroke_px, longest):
    """Level and upright dashed lines read off the ink before tracing can run them together.

    Returns [(start, end, pattern)] and the ink without them.
    """
    found = []
    left = ink.copy()
    shortest = max(int(round(2 * stroke_px)), 3)
    side = max(int(round(1.5 * stroke_px)), 2)
    probe = max(int(round(3 * stroke_px)), 4)
    for level in (True, False):
        im = left if level else left.T
        solid = cv2.morphologyEx(im, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (shortest, 1)))
        across = cv2.morphologyEx(im, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 2 * probe + 1)))
        n, _labels, stats, _c = cv2.connectedComponentsWithStats(solid, connectivity=8)
        items = []
        for i in range(1, n):
            x, y, w, h = stats[i, :4]
            if shortest <= w <= longest and h <= 2.5 * stroke_px:
                items.append((y + (h - 1) / 2, x, x + w, h))
        items.sort()
        rows, row = [], []
        for item in items:
            if row and item[0] - row[-1][0] > max(1.0, 0.5 * stroke_px):
                rows.append(row)
                row = []
            row.append(item)
        rows.append(row)

        def has_corner(y, x):
            # a dash ends in clear paper; the edge of a box or the bar across a bubble ends on other ink
            lo, hi = max(x - 1, 0), min(x + 2, im.shape[1])
            top = im[max(int(y) - probe, 0):max(int(y) - side, 0), lo:hi]
            low = im[min(int(y) + side + 1, im.shape[0]):min(int(y) + probe + 1, im.shape[0]), lo:hi]
            return top.any() or low.any()

        def settle(chain):
            if len(chain) < DASH_MIN_ROW_PIECES:
                return
            corners = sum(has_corner(c[0], c[1]) + has_corner(c[0], c[2] - 1) for c in chain)
            if corners > DASH_MAX_CORNERS * 2 * len(chain):
                return
            y = float(np.median([c[0] for c in chain]))
            a, b = chain[0][1], chain[-1][2]
            r0, r1 = max(int(y) - side, 0), min(int(y) + side + 1, im.shape[0])
            line = im[r0:r1, a:b].any(axis=0) & ~across[r0:r1, a:b].any(axis=0)
            edges = np.flatnonzero(np.diff(np.concatenate(([0], line.astype(np.int8), [0]))))
            inks = sorted(j - i for i, j in zip(edges[0::2], edges[1::2]))
            gaps = sorted(i - j for i, j in zip(edges[2::2], edges[1::2]))
            if not inks or not gaps:
                return
            gap = float(np.median(gaps))
            long_, short = inks[int(len(inks) * 0.8)], inks[int(len(inks) * 0.2)]
            pattern = (long_, gap, short, gap) if long_ > 2.0 * short else (float(np.median(inks)), gap)
            found.append(((a, y), (b - 1, y), pattern) if level else ((y, a), (y, b - 1), pattern))
            band = im[r0:r1, a:b]
            band[~across[r0:r1, a:b].astype(bool)] = 0

        for row in rows:
            row.sort(key=lambda t: t[1])
            chain = row[:1]
            for item in row[1:] + [None]:
                if item is not None and 1 <= item[1] - chain[-1][2] <= longest:
                    chain.append(item)
                    continue
                gaps = [b[1] - a[2] for a, b in zip(chain, chain[1:])]
                beat = float(np.median(gaps)) if gaps else 0.0
                stretch = chain[:1]
                for k, c in enumerate(chain[1:] + [None]):
                    if c is not None and gaps[k] <= 3 * beat:
                        stretch.append(c)
                        continue
                    for i, j in regular_stretches([q[1] - r[1] for r, q in zip(stretch, stretch[1:])]):
                        settle(stretch[i:j + 1])
                    stretch = [c]
                chain = [item] if item is not None else []
    return found, left


def regular_stretches(steps):
    """Runs where the distance between marks repeats, one after the next or every second one as in a dash-dot line.

    One odd step inside a run is forgiven: a crossing line can fill a gap. Returns (first mark, last mark) pairs.
    """
    fits = []
    for i, step in enumerate(steps):
        fits.append(any(0 <= j < len(steps) and abs(steps[j] - step) <= max(1.5, DASH_STEP_SHARE * step)
                        for j in (i - 2, i - 1, i + 1, i + 2)))
    runs, start, last = [], None, None
    for i, fit in enumerate(fits):
        if not fit:
            continue
        if start is None:
            start = i
        elif i - last > 2:
            runs.append((start, last + 1))
            start = i
        last = i
    if start is not None:
        runs.append((start, last + 1))
    return runs


def _nearly_straight(pts, tol=1.0):
    """A polyline that never strays more than tol pixels from the line between its ends."""
    a, b = pts[0], pts[-1]
    d = b - a
    size = float(np.hypot(*d))
    if size < 1e-6:
        return False
    return float(np.abs((pts[:, 0] - a[0]) * d[1] - (pts[:, 1] - a[1]) * d[0]).max()) / size <= tol


def split_dashed(polys, gray, big, stroke_px, words):
    """Lines whose ink comes and goes at a steady beat are dashed, even where tracing ran them together.

    Reads the tones along each line in the scan itself. Returns (other lines, [(start, end, pattern)]).
    """
    keep, dashed = [], []
    h, w = gray.shape
    # the paper's own tone: on a grey scan a gap is never darker than nothing
    base = 255.0 - float(np.percentile(gray[::4, ::4], 90)) if DASH_FROM_PAPER else 0.0
    boxes = np.zeros((h, w), np.uint8)
    for box, _t in words:
        cv2.fillPoly(boxes, [np.round(((box + 0.5) / big - 0.5)).astype(np.int32)], 1)
    for pts in polys:
        a, b = (pts[0] + 0.5) / big - 0.5, (pts[-1] + 0.5) / big - 0.5
        size = float(np.hypot(*(b - a)))
        if size < DASH_MIN_LINE_PX or len(pts) != 2 and not _nearly_straight((pts + 0.5) / big - 0.5):
            keep.append(pts)
            continue
        u = (b - a) / size
        n = np.array([-u[1], u[0]])
        t = np.arange(0.0, size, 0.5, dtype=np.float32)
        # ink added up across the line: a thin slanted line beats against the pixels if read along one row
        tones = []
        for off in (-1.5, -1.0, -0.5, 0.0, 0.5, 1.0, 1.5):
            xs = (a[0] + u[0] * t + n[0] * off).astype(np.float32).reshape(-1, 1)
            ys = (a[1] + u[1] * t + n[1] * off).astype(np.float32).reshape(-1, 1)
            tones.append(cv2.remap(gray, xs, ys, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).ravel())
        depth = 255.0 - np.mean(tones, axis=0).astype(np.float32)
        depth = cv2.GaussianBlur(depth.reshape(-1, 1), (1, 5), 0, sigmaY=1.0).ravel()
        top = float(np.percentile(depth, 85))
        light = depth < top - max(DASH_DIP * (top - base), DASH_MIN_DIP)
        edges = np.flatnonzero(np.diff(np.concatenate(([0], light.astype(np.int8), [0]))))
        gaps = [(float(i), float(j)) for i, j in zip(edges[0::2] * 0.5, edges[1::2] * 0.5)]
        centres = [(i + j) / 2 for i, j in gaps]
        steps = list(np.diff(centres))
        if len(gaps) < DASH_MIN_PIECES:
            keep.append(pts)
            continue
        chains = [list(range(i, j + 1)) for i, j in regular_stretches(steps)]
        at = 0.0
        pieces = []
        for chain in chains:
            part = np.diff([centres[k] for k in chain])
            if len(chain) < DASH_MIN_PIECES or sum(gaps[k][1] - gaps[k][0] for k in chain) > 0.65 * (centres[chain[-1]] - centres[chain[0]]):
                continue
            first, last = gaps[chain[0]], gaps[chain[-1]]
            reach = 1.5 * float(np.median(part))
            lo = 0.0 if first[0] <= reach else first[0]
            hi = size if size - last[1] <= reach else last[1]
            inks = sorted(gaps[k + 1][0] - gaps[k][1] for k in chain[:-1])
            gap = float(np.median([gaps[k][1] - gaps[k][0] for k in chain]))
            # dark marks shorter than the gaps are other lines crossing a pale one, not dashes
            if sum(inks) / len(inks) < gap:
                continue
            spots = a + u[None, :] * np.arange(lo, hi, 1.0)[:, None]
            on_text = boxes[np.clip(spots[:, 1].astype(int), 0, h - 1), np.clip(spots[:, 0].astype(int), 0, w - 1)].mean()
            # a beat that comes from rows of letters was never a line at all
            if on_text < DASH_MAX_ON_TEXT:
                long_, short = inks[int(len(inks) * 0.8)], inks[int(len(inks) * 0.2)]
                pattern = (long_, gap, short, gap) if long_ > 2.0 * short else (float(np.median(inks)), gap)
                dashed.append(((a + u * lo + 0.5) * big - 0.5, (a + u * hi + 0.5) * big - 0.5, tuple(v * big for v in pattern)))
            if lo - at > 0:
                pieces.append((at, lo))
            at = hi
        if not pieces and at == 0.0:
            keep.append(pts)
            continue
        if size - at > 0:
            pieces.append((at, size))
        for lo, hi in pieces:
            if hi - lo >= 2.0:
                keep.append(np.array([(a + u * lo + 0.5) * big - 0.5, (a + u * hi + 0.5) * big - 0.5]))
    return keep, dashed


def close_gaps(polys, stroke_px):
    """Join line ends that nearly meet, and bring ends that stop just short of a line onto it."""
    reach = max(2 * stroke_px, 4.0)
    tiny = 0.5
    ends = [(n, side) for n, pts in enumerate(polys) for side in (0, -1)
            if not (len(pts) > 3 and np.hypot(*(pts[0] - pts[-1])) < tiny)]
    if not ends:
        return
    where = np.array([polys[n][side] for n, side in ends])
    grid = {}
    for k, (x, y) in enumerate(where):
        grid.setdefault((int(x // reach), int(y // reach)), []).append(k)

    def neighbours(k):
        x, y = where[k]
        cx, cy = int(x // reach), int(y // reach)
        for ax in (cx - 1, cx, cx + 1):
            for ay in (cy - 1, cy, cy + 1):
                for j in grid.get((ax, ay), ()):
                    if j != k:
                        yield j, float(np.hypot(*(where[j] - where[k])))

    free = [k for k in range(len(ends)) if not any(d < tiny for _j, d in neighbours(k))]
    free_set = set(free)

    def along(k):
        n, side = ends[k]
        pts = polys[n]
        d = pts[0] - pts[1] if side == 0 else pts[-1] - pts[-2]
        size = float(np.hypot(*d))
        return (d / size if size else d), size

    def length(n):
        return float(np.hypot(*np.diff(polys[n], axis=0).T).sum())

    pairs = sorted((d, k, j) for k in free for j, d in neighbours(k) if j in free_set and j > k and d <= reach)
    used = set()
    for d, k, j in pairs:
        if k in used or j in used or ends[k][0] == ends[j][0]:
            continue
        uk, _ = along(k)
        uj, _ = along(j)
        dot = float(np.dot(uk, uj))
        # dashes keep their gaps: two short pieces in a row are left alone
        if dot < -0.9 and min(length(ends[k][0]), length(ends[j][0])) < 8 * reach:
            continue
        if abs(dot) > 0.9 and dot > 0:
            continue
        nk, sk_ = ends[k]
        nj, sj = ends[j]
        pk, pj = polys[nk][sk_].copy(), polys[nj][sj].copy()
        if abs(dot) < 0.3:
            # a corner: run each line on to where the other one is
            cross = uk[0] * uj[1] - uk[1] * uj[0]
            if abs(cross) < 1e-6:
                continue
            t = ((pj[0] - pk[0]) * uj[1] - (pj[1] - pk[1]) * uj[0]) / cross
            meet = pk + t * uk
            if float(np.hypot(*(meet - pk))) > 2 * reach or float(np.hypot(*(meet - pj))) > 2 * reach:
                continue
        else:
            meet = (pk + pj) / 2
        polys[nk][sk_] = meet
        polys[nj][sj] = meet
        used.update((k, j))

    starts = np.vstack([pts[:-1] for pts in polys])
    stops = np.vstack([pts[1:] for pts in polys])
    owner = np.concatenate([np.full(len(pts) - 1, n) for n, pts in enumerate(polys)])
    run = stops - starts
    sizes = np.maximum((run * run).sum(axis=1), 1e-9)
    for k in free:
        if k in used:
            continue
        n, side = ends[k]
        u, _size = along(k)
        p = polys[n][side]
        off = p - starts
        t = np.clip((off * run).sum(axis=1) / sizes, 0, 1)
        gap = np.hypot(*(off - t[:, None] * run).T)
        gap[owner == n] = np.inf
        near = np.nonzero(gap <= reach)[0]
        best = None
        for g in near:
            r = run[g]
            cross = u[0] * r[1] - u[1] * r[0]
            size = math.sqrt(sizes[g])
            if abs(cross) / size < 0.5:
                continue
            a = (off[g][1] * r[0] - off[g][0] * r[1]) / cross
            b = (off[g][1] * u[0] - off[g][0] * u[1]) / cross
            if abs(a) <= reach and 0 <= b <= 1 and (best is None or abs(a) < abs(best)):
                best = a
        if best is not None:
            polys[n][side] = p + best * u


def merge_straight(polys, stroke_px):
    """A line broken at crossings is one line in CAD: join pieces that meet end to end in a straight run."""
    reach = max(3.0 * stroke_px, 6.0)
    while True:
        grid = {}
        for n, pts in enumerate(polys):
            if len(pts) >= 2:
                for side in (0, -1):
                    x, y = pts[side]
                    grid.setdefault((int(x // reach), int(y // reach)), []).append((n, side))
        used = set()
        merged = []
        changed = False
        for n, pts in enumerate(polys):
            if n in used:
                continue
            used.add(n)
            for side in (-1, 0):
                while True:
                    x, y = pts[side]
                    away = pts[side] - pts[side + 1 if side == 0 else side - 1]
                    size = float(np.hypot(*away))
                    if size < 1e-6:
                        break
                    u = away / size
                    best = None
                    cx, cy = int(x // reach), int(y // reach)
                    for ax in (cx - 1, cx, cx + 1):
                        for ay in (cy - 1, cy, cy + 1):
                            for m, other in grid.get((ax, ay), ()):
                                if m in used:
                                    continue
                                q = polys[m]
                                step = q[other] - pts[side]
                                gap = float(np.hypot(*step))
                                if gap > reach or len(q) < 2:
                                    continue
                                onward = q[1 if other == 0 else -2] - q[other]
                                run = float(np.hypot(*onward))
                                if run < 1e-6 or float(np.dot(u, onward / run)) < 0.985:
                                    continue
                                off = abs(u[0] * step[1] - u[1] * step[0])
                                if off <= max(1.0, 0.75 * stroke_px) and (best is None or gap < best[0]):
                                    best = (gap, m, other)
                    if best is None:
                        break
                    _gap, m, other = best
                    used.add(m)
                    q = polys[m] if other == 0 else polys[m][::-1]
                    pts = np.vstack([pts, q]) if side == -1 else np.vstack([q[::-1], pts])
                    changed = True
            merged.append(pts)
        polys = merged
        if not changed:
            break
    out = []
    for pts in polys:
        if len(pts) > 2:
            tolerance = max(1.0, 0.5 * stroke_px)
            pts = cv2.approxPolyDP(pts.astype(np.float32).reshape(-1, 1, 2), tolerance, False).reshape(-1, 2).astype(float)
        out.append(pts)
    return out


def tracer_engine():
    global _tracer
    if _tracer is None:
        import onnxruntime as ort
        options = ort.SessionOptions()
        if ORT_THREADS:
            options.intra_op_num_threads = ORT_THREADS
        options.log_severity_level = 3
        _tracer = ort.InferenceSession(str(FsPath(__file__).with_name("ocr_models") / TRACER_MODEL), options, providers=TRACER_PROVIDERS if USE_GPU else ["CPUExecutionProvider"])
    return _tracer


def fit_to_ink(a, b, ink_map, reach=2.0):
    """A straight piece moved onto the ridge of its ink: weighted through every pixel near it, not its jagged skeleton."""
    h, w = ink_map.shape
    x0, x1 = int(max(min(a[0], b[0]) - reach - 1, 0)), int(min(max(a[0], b[0]) + reach + 2, w))
    y0, y1 = int(max(min(a[1], b[1]) - reach - 1, 0)), int(min(max(a[1], b[1]) + reach + 2, h))
    if x1 <= x0 or y1 <= y0:
        return a, b
    yy, xx = np.mgrid[y0:y1, x0:x1]
    size = float(np.hypot(*(b - a)))
    u = (b - a) / max(size, 1e-6)
    off = (xx - a[0]) * -u[1] + (yy - a[1]) * u[0]
    along = (xx - a[0]) * u[0] + (yy - a[1]) * u[1]
    near = (np.abs(off) <= reach) & (along >= 0) & (along <= size)
    weight = ink_map[y0:y1, x0:x1][near]
    if weight.sum() < 3:
        return a, b
    px = np.column_stack([xx[near], yy[near]]).astype(np.float64)
    centre = (px * weight[:, None]).sum(axis=0) / weight.sum()
    d = px - centre
    cov = (d * weight[:, None]).T @ d / weight.sum()
    _vals, vecs = np.linalg.eigh(cov)
    v = vecs[:, 1] if float(vecs[:, 1] @ u) >= 0 else -vecs[:, 1]
    if float(v @ u) < 0.98:
        return a, b
    return centre + v * float((a - centre) @ v), centre + v * float((b - centre) @ v)


def trace_with_model(gray, tall, words, page, to_pt, sx):
    """Lines, circles, dashes and fills drawn from the model's answers; the rules only tidy the result."""
    k = float(np.clip(TRACER_LETTER_PX / tall, 0.5, 3.0))
    method = cv2.INTER_CUBIC if k > 1 else cv2.INTER_AREA
    source = cv2.resize(gray, None, fx=k, fy=k, interpolation=method) if k != 1 else gray
    maps = run_in_tiles(tracer_engine(), source, zoom=1)
    line, text, fill, centre, _ends, _joins, dashes = maps[:7]
    width = np.maximum(maps[9], 0.0) * TRACER_MAX_WIDTH_PX
    h, w = line.shape

    def to_model_pt(c, r):
        return to_pt((c + 0.5) / k - 0.5, (r + 0.5) / k - 0.5)

    fine_words = [(b * k, t) for b, t in words]
    core = centre > TRACER_CENTRE_HIGH
    n, labels = cv2.connectedComponents((centre > TRACER_CENTRE_LOW).astype(np.uint8), connectivity=8)
    keep = np.zeros(n, bool)
    keep[np.unique(labels[core])] = True
    keep[0] = False
    mask = keep[labels]
    # a pixel the model is sure is lettering and not line is lettering
    mask &= ~((text > 0.5) & (centre < 0.5))
    # a tiny hole in the answer is two sides of one line, which would trace as a loop
    holes, hole_labels, hole_stats, _c = cv2.connectedComponentsWithStats((~mask).astype(np.uint8), connectivity=4)
    small = hole_stats[:, cv2.CC_STAT_AREA] <= TRACER_MAX_HOLE_PX
    small[0] = False
    mask |= small[hole_labels]
    stroke_px = max(2.0 * float(np.median(width[mask])) / 2 if mask.any() else 2.0, 1.0)
    skel = skeletonize(mask)
    straight, circles, solids = [], [], []
    contours, _h = cv2.findContours((fill > 0.5).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for c in contours:
        if cv2.contourArea(c) >= READER_MIN_FILL_PX:
            poly = cv2.approxPolyDP(c, 0.75, True).reshape(-1, 2).astype(float)
            if len(poly) >= 3:
                solids.append(poly)
    for chain in join_through_junctions(trace(skel), skel, stroke_px):
        shape = fit_round(chain, stroke_px)
        if shape and shape[0] == "circle":
            circles.append((shape[1][0], shape[1][1], shape[2]))
            continue
        if shape:
            (cx, cy), r = shape[1], shape[2]
            a0, a1 = shape[3:]
            count = max(24, int(abs(a1 - a0) / (2 * math.pi) * 96))
            arc = [(cx + r * math.cos(a0 + (a1 - a0) * t / count), cy + r * math.sin(a0 + (a1 - a0) * t / count)) for t in range(count + 1)]
            p = [to_model_pt(c, q) for c, q in arc]
            page.paths.append(Path(p[0], [("l", q) for q in p[1:]], False, True, False, stroke_px * sx / k, (0, 0, 0), None))
            continue
        pts = simplify(chain).astype(float)
        if len(pts) < 2 or float(np.hypot(*np.diff(pts, axis=0).T).sum()) < TRACER_MIN_PIECE_PX:
            continue
        # every long piece goes onto its ink, then neighbours meet where their fitted lines cross
        fitted = [fit_to_ink(pts[i], pts[i + 1], line) if float(np.hypot(*(pts[i + 1] - pts[i]))) >= 8 else (pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
        out = [fitted[0][0]]
        for (a0, a1), (b0, b1) in zip(fitted, fitted[1:]):
            d1, d2 = a1 - a0, b1 - b0
            cross = d1[0] * d2[1] - d1[1] * d2[0]
            meet = (a1 + b0) / 2
            if abs(cross) > 1e-6:
                t = ((b0[0] - a0[0]) * d2[1] - (b0[1] - a0[1]) * d2[0]) / cross
                hit = a0 + d1 * t
                if float(np.hypot(*(hit - meet))) <= TRACER_CORNER_PX:
                    meet = hit
            out.append(meet)
        out.append(fitted[-1][1])
        straight.append(np.array(out, float))
    straight = drop_letter_bits(straight, fine_words, line.shape)
    # dashed lines come whole from their own answer; the pieces inside them are that line
    dashed = []
    n, labels, stats, _c = cv2.connectedComponentsWithStats((dashes > 0.5).astype(np.uint8), connectivity=8)
    taken = np.zeros(line.shape, np.uint8)
    for i in range(1, n):
        if stats[i, cv2.CC_STAT_AREA] < TRACER_MIN_DASH_PX:
            continue
        ys, xs = np.nonzero(labels[stats[i, 1]:stats[i, 1] + stats[i, 3], stats[i, 0]:stats[i, 0] + stats[i, 2]] == i)
        pts = np.column_stack([xs + stats[i, 0], ys + stats[i, 1]]).astype(np.float32)
        (cx, cy), (rw, rh), angle = cv2.minAreaRect(pts)
        long_, short = max(rw, rh), min(rw, rh)
        if long_ < TRACER_MIN_DASH_PX or long_ < 4 * max(short, 1.0):
            continue
        turn = math.radians(angle if rw >= rh else angle + 90)
        u = np.array([math.cos(turn), math.sin(turn)])
        a, b = np.array([cx, cy]) - u * long_ / 2, np.array([cx, cy]) + u * long_ / 2
        count = int(long_) + 1
        cols = np.clip(np.linspace(a[0], b[0], count).astype(int), 0, w - 1)
        rows = np.clip(np.linspace(a[1], b[1], count).astype(int), 0, h - 1)
        on = line[rows, cols] > 0.5
        edges = np.flatnonzero(np.diff(np.concatenate(([0], on.astype(np.int8), [0]))))
        inks = sorted(j - i2 for i2, j in zip(edges[0::2], edges[1::2]))
        gaps = sorted(i2 - j for i2, j in zip(edges[2::2], edges[1::2]))
        # a run with hardly any gaps was never dashed on the sheet
        if len(gaps) < 2:
            continue
        ink, gap = float(np.median(inks)), float(np.median(gaps))
        dashed.append((a, b, (ink, gap)))
        cv2.line(taken, tuple(np.round(a).astype(int).tolist()), tuple(np.round(b).astype(int).tolist()), 1, 5)
    left = []
    for pts in straight:
        mid = (pts[:-1] + pts[1:]) / 2
        if len(pts) == 2 and taken[int(np.clip(mid[0, 1], 0, h - 1)), int(np.clip(mid[0, 0], 0, w - 1))]:
            continue
        left.append(pts)
    straight = left
    square_up(straight, stroke_px)
    close_gaps(straight, stroke_px)
    straight = merge_straight(straight, stroke_px)
    close_gaps(straight, stroke_px)
    square_up(straight, stroke_px)
    straight = clear_text_rows(straight, fine_words)
    for poly in solids:
        p = [to_model_pt(c, r) for c, r in poly]
        page.paths.append(Path(p[0], [("l", q) for q in p[1:]], True, False, True, 0.0, None, (0, 0, 0)))
    for cx, cy, r in circles:
        count = max(24, int(2 * math.pi * r / 3))
        p = [to_model_pt(cx + r * math.cos(2 * math.pi * t / count), cy + r * math.sin(2 * math.pi * t / count)) for t in range(count)]
        page.paths.append(Path(p[0], [("l", q) for q in p[1:]], True, True, False, stroke_px * sx / k, (0, 0, 0), None))
    for a, b, pattern in dashed:
        page.paths.append(Path(to_model_pt(*a), [("l", to_model_pt(*b))], False, True, False, stroke_px * sx / k, (0, 0, 0), None,
                               tuple(round(v * sx / k * 2) / 2 or 0.5 for v in pattern)))
    for pts in straight:
        mid = ((pts[:-1] + pts[1:]) / 2).astype(int)
        wide = float(np.median(width[np.clip(mid[:, 1], 0, h - 1), np.clip(mid[:, 0], 0, w - 1)]))
        p = [to_model_pt(c, r) for c, r in pts]
        closed = len(p) > 3 and math.dist(p[0], p[-1]) < 1e-6
        page.paths.append(Path(p[0], [("l", q) for q in p[1:]], closed, True, False, float(np.clip(wide, 1.0, TRACER_THICKEST * stroke_px)) * sx / k, (0, 0, 0), None))
    return {"scan_solids": len(solids), "scan_round": len(circles), "scan_dashed": len(dashed), "scan_stroke_pt": round(stroke_px * sx / k, 3), "scan_enlarged": round(k, 3)}


def scan_to_page(pil, bounds, page):
    """Fill page.paths and page.texts from a scanned picture placed at bounds (page points)."""
    left, bottom, right, top = bounds
    from .markup import pen_comments, pen_mask, without_pen
    pen = pen_mask(pil) if READ_PEN else None
    if pen is not None:
        pil = without_pen(pil, pen)
    gray = to_gray(pil)
    h, w = gray.shape
    sx, sy = (right - left) / w, (top - bottom) / h

    def to_pt(c, r):
        return (left + (c + 0.5) * sx, top - (r + 0.5) * sy)

    tilt = deskew_angle(gray)
    if tilt:
        gray = rotate_gray(gray, tilt)
    if pen is not None:
        if tilt:
            pen = (rotate_gray(255 - pen, tilt) < 128).astype(np.uint8) * 255
        page.markup = pen_comments(pen, to_pt, read_text)
    gray = flatten_light(gray)
    ink = binarise(gray)
    scores = []
    words = read_text(gray, scores)
    corrected = 0  # ReDraft's second read with a local picture model is not part of FileFlow
    # small lettering means close lines: trace on an enlarged copy so they stay apart
    tall = letter_height(gray)

    def snug(box, angle):
        """The letters' own ink inside a reader's box, for a level or upright word: (start of the baseline, cap height) in pixels."""
        x0, y0 = np.floor(box.min(axis=0)).astype(int)
        x1, y1 = np.ceil(box.max(axis=0)).astype(int)
        part = ink[max(y0, 0):max(y1, 0), max(x0, 0):max(x1, 0)]
        if part.size == 0 or not part.any():
            return None
        # a table or leader line running through the box is not lettering: leave out rows and columns that are nearly all ink
        part = part & (part.mean(axis=1, keepdims=True) < 0.7) & (part.mean(axis=0, keepdims=True) < 0.7)
        if not part.any():
            return None
        turn = round(angle / 90.0) * 90 % 360
        if abs(angle - round(angle / 90.0) * 90) > SNUG_DEG:
            return None
        rows, cols = np.flatnonzero(part.any(axis=1)), np.flatnonzero(part.any(axis=0))
        top, bottom = rows[0], rows[-1] + 1
        left, right = cols[0], cols[-1] + 1
        if SNUG_LETTERS:
            # judged letter by letter: a neighbouring line of text or a dimension line caught in the box is left out
            across = (part if turn in (0, 180) else part.T).astype(np.uint8)
            # a dimension line or underline touching the letters would join them into one tall piece
            reach = max(int(1.5 * across.shape[0]), 8)
            if across.shape[1] > reach:
                across = across & ~cv2.morphologyEx(across, cv2.MORPH_OPEN, np.ones((1, reach), np.uint8))
            # a faded copy breaks letters across: close small gaps up and down so each letter is one piece
            across = cv2.morphologyEx(across, cv2.MORPH_CLOSE, np.ones((3, 1), np.uint8))
            n, _lab, stats, _c = cv2.connectedComponentsWithStats(across, connectivity=8)
            stats = stats[1:][stats[1:, cv2.CC_STAT_AREA] >= 3]
            tall_c = stats[:, cv2.CC_STAT_HEIGHT].astype(float)
            # specks and punctuation are far smaller than the box; letters fill most of its height
            big = tall_c[tall_c >= 0.4 * across.shape[0]]
            if len(big) >= 2:
                cap = float(np.median(big))
                full = stats[(tall_c >= 0.8 * cap) & (tall_c <= 1.4 * cap)]
                if len(full) >= 2:
                    lo = float(np.median(full[:, cv2.CC_STAT_TOP]))
                    hi = float(np.median(full[:, cv2.CC_STAT_TOP] + full[:, cv2.CC_STAT_HEIGHT]))
                    mid = stats[:, cv2.CC_STAT_TOP] + stats[:, cv2.CC_STAT_HEIGHT] / 2
                    kept = stats[(mid >= lo) & (mid <= hi) & (tall_c <= 1.4 * cap)]
                    if not len(kept):
                        kept = full
                    a = int(kept[:, cv2.CC_STAT_LEFT].min())
                    b = int((kept[:, cv2.CC_STAT_LEFT] + kept[:, cv2.CC_STAT_WIDTH]).max())
                    lo, hi = int(round(lo)), int(round(hi))
                    if turn in (0, 180):
                        top, bottom, left, right = lo, hi, a, b
                    else:
                        left, right, top, bottom = lo, hi, a, b
        top, bottom = max(y0, 0) + top, max(y0, 0) + bottom
        left, right = max(x0, 0) + left, max(x0, 0) + right
        if turn == 0:
            return (left, bottom), bottom - top, right - left
        if turn == 90:
            return (right, bottom), right - left, bottom - top
        if turn == 270:
            return (left, top), right - left, bottom - top
        return None

    def add_words():
        for i, (box, txt) in enumerate(words):
            bl, br, tl = box[3], box[2], box[0]
            angle = -math.degrees(math.atan2(br[1] - bl[1], br[0] - bl[0]))
            fit = snug(box, angle) if SNUG_TEXT else None
            length = float(np.linalg.norm(br - bl)) * sx
            if fit is not None:
                (cx, cy), tall_px, long_px = fit
                # the writer turns a size into a capital height with the usual 0.716; the ink here is that capital height
                x, y = to_pt(cx - 0.5, cy - 0.5)
                size_pt = tall_px * sy / SNUG_CAP
                # the reader's box runs past the letters: the ink gives the true length
                if SNUG_LENGTH:
                    length = long_px * sx
            else:
                x, y = to_pt(*bl)
                size_pt = np.linalg.norm(tl - bl) * sy * 0.85
            page.texts.append(Text(txt, x, y, size_pt, angle, None, "ocr", length,
                                   score=float(scores[i]) if i < len(scores) else 1.0))

    if TRACER_MODEL and tall and TRACER_DRAWS:
        stats = trace_with_model(gray, tall, words, page, to_pt, sx)
        add_words()
        return {"scan_words": len(words), "scan_tilt": round(tilt, 2), **stats}
    big = int(min(max(round(TRACE_LETTER_PX / tall), 1), 3)) if tall else 1
    # lines trace best from a sharpened copy, but it changes small letters, so text is always read from the scan itself
    sharpened = bool(tall) and tall < SHARPEN_BELOW_LETTER_PX
    source = gray
    if tall and SHRINK_LARGE_SCANS and tall > SHARPEN_TARGET_LETTER_PX:
        # at full size tracing follows every rough edge of the paper; a smaller copy keeps the drawing and drops the roughness
        shrink = SHARPEN_TARGET_LETTER_PX / tall
        source = cv2.resize(gray, None, fx=shrink, fy=shrink, interpolation=cv2.INTER_AREA)
        sharpened = True
        big = 2 * shrink
    elif sharpened:
        big = 2

    def to_big_pt(c, r):
        return to_pt((c + 0.5) / big - 0.5, (r + 0.5) / big - 0.5)

    answers = None
    if TRACER_MODEL and tall and not TRACER_DRAWS and not TRACER_JUDGES:
        # the model's answers take the place of the picture: the rules read lines from what it says is line work
        big = float(np.clip(TRACER_LETTER_PX / tall, 0.5, 3.0))
        method = cv2.INTER_CUBIC if big > 1 else cv2.INTER_AREA
        answers = run_in_tiles(tracer_engine(), cv2.resize(gray, None, fx=big, fy=big, interpolation=method), zoom=1)
        fine = (255 - np.clip(np.maximum(answers[0], answers[2]), 0, 1) * 255).astype(np.uint8)
    elif sharpened:
        fine = sharpen_small_scan(source)
    else:
        fine = cv2.resize(gray, None, fx=big, fy=big, interpolation=cv2.INTER_CUBIC) if big > 1 else gray
    if answers is not None:
        dark = (np.maximum(answers[0], answers[2]) > 0.5).astype(np.uint8)
    else:
        dark = binarise(fine, MIN_SPECK_PX * big * big) if big != 1 or fine.shape != ink.shape else ink
    # the enhanced copy is already crisp: looking at it through a wide blur only swells the lines
    fine_words = [(b * big, t) for b, t in words]
    maps = run_in_tiles(reader_engine(), source) if READER_MODEL and sharpened and answers is None else None
    judge = None
    ring_maps = None
    if TRACER_JUDGES and sharpened and answers is None:
        said = run_in_tiles(tracer_engine(), cv2.resize(source, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC), zoom=1)
        judge = cv2.dilate(np.maximum(said[3], said[2]), np.ones((5, 5), np.uint8))
        judge_fill = cv2.dilate(said[2], np.ones((3, 3), np.uint8))
        maps = None
    if maps is not None and READER_JUDGES:
        # the rules trace as before; the reader then says which of their results are really on the sheet
        judge = cv2.dilate(np.maximum(maps[0], maps[3]), np.ones((5, 5), np.uint8))
        judge_fill = cv2.dilate(maps[3], np.ones((3, 3), np.uint8))
        ring_maps = (cv2.dilate(maps[0], np.ones((3, 3), np.uint8)), cv2.dilate(maps[2], np.ones((3, 3), np.uint8)))
        maps = None
    if answers is not None:
        lines_ink = ((answers[0] > TRACER_LINE) & ~((answers[1] > 0.5) & (answers[0] < 0.8))).astype(np.uint8)
        lines_ink = remove_text(lines_ink, fine_words)
    elif maps is not None:
        lines_ink = (maps[0] > READER_LINE).astype(np.uint8)
        # small marks the reader passed over, such as parts of a valve, are taken from the clean picture,
        # but nothing it called lettering and nothing that would only thicken a line it found
        ridge = ridge_ink(fine, dark, RIDGE_SIGMA_PX, RIDGE_SIGMA_PX * big * 1.5)
        letters = cv2.dilate((maps[2] > READER_TEXT).astype(np.uint8), np.ones((3, 3), np.uint8))
        found = cv2.dilate(lines_ink, np.ones((5, 5), np.uint8))
        extra = (ridge & (1 - letters) & (1 - found)).astype(np.uint8)
        # the edges of a wide pipe run on through a valve and would tie it to the whole line
        run = max(int(READER_MARK_LETTERS * (tall or 10.0) * big), 12)
        along = cv2.morphologyEx(extra, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (run, 1)))
        down = cv2.morphologyEx(extra, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, run)))
        extra = (extra & (1 - (along | down))).astype(np.uint8)
        n, labels, stats, _c = cv2.connectedComponentsWithStats(extra, connectivity=8)
        limit = READER_MARK_LETTERS * (tall or 10.0) * big
        small = (np.maximum(stats[:, cv2.CC_STAT_WIDTH], stats[:, cv2.CC_STAT_HEIGHT]) <= limit) & (stats[:, cv2.CC_STAT_AREA] >= READER_MIN_MARK_PX)
        small[0] = False
        lines_ink = lines_ink | small[labels].astype(np.uint8)
        lines_ink = remove_text(lines_ink, fine_words)
    else:
        lines_ink = ridge_ink(fine, dark, RIDGE_SIGMA_PX * (1 if sharpened else big), RIDGE_SIGMA_PX * big * 1.5 if sharpened else None)
        lines_ink = remove_text(lines_ink, fine_words)
    width_px = cv2.distanceTransform(lines_ink if maps is None else remove_text(dark, fine_words), cv2.DIST_L2, 3)
    skel = skeletonize(lines_ink.astype(bool))
    stroke_px = 2 * float(np.median(width_px[skel])) if skel.any() else 1.0
    min_run = max(int(round(AXIS_MIN_LETTERS * tall * big)) if tall else 30, 12)
    row_dashed, lines_ink = row_dashes(lines_ink, stroke_px, max(DASH_MAX_PX * big, int(DASH_MAX_LETTERS * tall * big)))
    circles, lines_ink = find_circles(cv2.medianBlur(fine, 3), lines_ink, stroke_px, max(2.0 * stroke_px, 4.0),
                                    min(min(lines_ink.shape) // 3, int(CIRCLE_MAX_LETTERS * tall * big) if tall else 1000), judge)
    if ring_maps is not None:
        # on a low resolution sheet the enlarged copy shows small rings the scan itself runs together
        ring_ink, ring_scale = (remove_text(dark, fine_words), 1.0) if big >= 1 else (remove_text(ink, words), big)
        ring_stroke = stroke_px / ring_scale
        for cx, cy, r in small_rings(ring_ink, ring_stroke, RING_MAX_LETTERS * (tall or 10.0) * max(big, 1.0), ring_maps[0], ring_maps[1], ring_scale):
            cx, cy, r = cx * ring_scale, cy * ring_scale, r * ring_scale
            if not any(math.hypot(cx - c[0], cy - c[1]) < 0.5 * max(r, c[2]) and abs(r - c[2]) < 2 * stroke_px for c in circles):
                circles.append((cx, cy, r))
                cv2.circle(lines_ink, (int(round(cx)), int(round(cy))), int(round(r)), 0, max(int(round(2 * stroke_px)), 3))
    axis, taken = axis_lines(fine, lines_ink, min_run, stroke_px)
    rest = lines_ink & (1 - cv2.dilate(taken, np.ones((3, 3), np.uint8)))
    # filled shapes keep their insides in the plain ink, where line finding has hollowed them out
    plain_ink = remove_text(dark, fine_words)
    long_level = cv2.morphologyEx(plain_ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (min_run, 1)))
    long_upright = cv2.morphologyEx(plain_ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, min_run)))
    plain_width = cv2.distanceTransform(plain_ink, cv2.DIST_L2, 3)
    on_lines = plain_width[skel & (plain_ink > 0)]
    plain_stroke = 2 * float(np.median(on_lines)) if on_lines.size else stroke_px
    if maps is not None or answers is not None:
        filled_map = ((answers[2] if answers is not None else maps[3]) > READER_FILLED).astype(np.uint8)
        contours, _h = cv2.findContours(filled_map, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        shapes = []
        for c in contours:
            area = cv2.contourArea(c)
            x, y, bw, bh = cv2.boundingRect(c)
            # a thin net of faint marks has a big outline with nothing inside it: only real patches count
            if area >= READER_MIN_FILL_PX and max(bw, bh) <= READER_MAX_FILL_LETTERS * (tall or 10.0) * big \
                    and filled_map[y:y + bh, x:x + bw].sum() >= READER_FILL_SOLID * area:
                poly = cv2.approxPolyDP(c, SIMPLIFY_PX, True).reshape(-1, 2).astype(float)
                if len(poly) >= 3:
                    shapes.append(poly)
    else:
        if source is not gray:
            # arrowheads and small fills need the full size picture: the smaller copy has rounded them away
            full_ink = remove_text(ink, words)
            full_width = cv2.distanceTransform(full_ink, cv2.DIST_L2, 3)
            full_skel = skeletonize(full_ink.astype(bool))
            full_stroke = 2 * float(np.median(full_width[full_skel])) if full_skel.any() else plain_stroke
            _hollow, shapes = split_solids(full_ink, full_stroke / 2)
            shapes = [poly * big for poly in shapes]
        else:
            _hollow, shapes = split_solids(plain_ink, plain_stroke / 2)
    on_long = long_level | long_upright
    solids = []

    def stamp(poly):
        corners = np.round(poly).astype(np.int32)
        x0, y0 = np.maximum(corners.min(axis=0), 0)
        x1, y1 = corners.max(axis=0) + 1
        one = np.zeros((y1 - y0, x1 - x0), np.uint8)
        cv2.fillPoly(one, [corners - (x0, y0)], 1)
        return x0, y0, x1, y1, one

    filled = np.zeros(rest.shape, np.uint8)
    over_lines = np.zeros(rest.shape, np.uint8)

    def share(sheet, x0, y0, one):
        part = sheet[y0:y0 + one.shape[0], x0:x0 + one.shape[1]]
        mark = one[:part.shape[0], :part.shape[1]] == 1
        return float(part[mark].mean()) if mark.any() else 1.0

    # the fill model gives the true outline of an arrowhead or valve; the ink rule below only adds what it left out
    if FILL_MODEL and tall and answers is None:
        for poly in model_fills(gray, tall, big):
            x0, y0, _x1, _y1, one = stamp(poly)
            # a sliver no wider than a line is a piece of that line, and big letters the text reader missed are not shapes
            if min(cv2.minAreaRect(poly.astype(np.float32))[1]) < FILL_MIN_WIDE * stroke_px or looks_like_line_piece(one):
                continue
            if ring_maps is not None and share(ring_maps[1], x0, y0, one) > FILL_MAX_TEXT:
                continue
            on_line = share(on_long, x0, y0, one)
            if share(plain_ink, x0, y0, one) >= FILL_MIN_INK and on_line <= FILL_MAX_ON_LINES and share(filled, x0, y0, one) < 0.5:
                solids.append(poly)
                cv2.fillPoly(filled, [np.round(poly).astype(np.int32)], 1)
                # an arrow lying on its line is drawn over the line, so the line stays whole under it
                if on_line > FILL_CUT_ON_LINES:
                    cv2.fillPoly(over_lines, [np.round(poly).astype(np.int32)], 1)
    for poly in shapes:
        x0, y0, _x1, _y1, one = stamp(poly)
        # a shape that is nearly all long lines is only where they cross; a valve or arrowhead stands off the line
        if share(on_long, x0, y0, one) < SOLID_MAX_ON_LINES and share(filled, x0, y0, one) < 0.3 and (judge is None or share(judge_fill, x0, y0, one) >= READER_KEEP_FILL):
            solids.append(poly)
            cv2.fillPoly(filled, [np.round(poly).astype(np.int32)], 1)
    rest = (rest & (1 - cv2.dilate(filled & (1 - over_lines), np.ones((3, 3), np.uint8)))).astype(np.uint8)
    text_boxes = np.zeros(lines_ink.shape, np.uint8)
    for box, _t in fine_words:
        cv2.fillPoly(text_boxes, [np.round(box).astype(np.int32)], 1)
    slanted, rest = slanted_lines(rest, lines_ink, int(min_run * 1.5), stroke_px, text_boxes, (tall or 0.0) * big)
    near_ink = []

    def solid_run(pts):
        size = float(np.hypot(*np.diff(pts, axis=0).T).sum())
        if size < SURE_LINE_LETTERS * (tall or 10.0) * big:
            return False
        rows, cols = [], []
        for a, b in zip(pts, pts[1:]):
            n = max(int(np.hypot(*(b - a))), 2)
            t = np.linspace(0.0, 1.0, n)
            rows.append(np.clip((a[1] + (b[1] - a[1]) * t).astype(int), 0, lines_ink.shape[0] - 1))
            cols.append(np.clip((a[0] + (b[0] - a[0]) * t).astype(int), 0, lines_ink.shape[1] - 1))
        if not near_ink:
            # a traced line can sit a little off its ink where lettering crowds it
            r = max(int(round(stroke_px)), 1)
            near_ink.append(cv2.dilate(lines_ink, np.ones((2 * r + 1, 2 * r + 1), np.uint8)))
        rows, cols = np.concatenate(rows), np.concatenate(cols)
        if float(near_ink[0][rows, cols].mean()) < SURE_LINE_INK:
            return False
        # a row of lettering is unbroken ink too, but with letters standing above and below it all along
        d = pts[-1] - pts[0]
        n = np.array([-d[1], d[0]]) / max(float(np.hypot(*d)), 1e-6) * SURE_LINE_REACH * (tall or 10.0) * big
        sides = []
        for sign in (1, -1):
            r = np.clip((rows + sign * n[1]).astype(int), 0, lines_ink.shape[0] - 1)
            c = np.clip((cols + sign * n[0]).astype(int), 0, lines_ink.shape[1] - 1)
            sides.append(float(near_ink[0][r, c].mean()))
        return min(sides) <= SURE_LINE_SIDES

    def believed(pts):
        """How sure the reader is of a traced line, along its length."""
        chunks = []
        for a, b in zip(pts, pts[1:]):
            n = max(int(np.hypot(*(b - a))), 2)
            t = np.linspace(0.0, 1.0, n)
            chunks.append(judge[np.clip((a[1] + (b[1] - a[1]) * t).astype(int), 0, judge.shape[0] - 1),
                                np.clip((a[0] + (b[0] - a[0]) * t).astype(int), 0, judge.shape[1] - 1)])
        return float(np.concatenate(chunks).mean())

    for poly in solids:
        p = [to_big_pt(c, r) for c, r in poly]
        page.paths.append(Path(p[0], [("l", q) for q in p[1:]], True, False, True, 0.0, None, (0, 0, 0)))
    skel = skeletonize(rest.astype(bool))
    rounds = 0
    paper, ink_tone = float(np.percentile(gray, 90)), float(np.percentile(gray[gray < 128], WEIGHT_INK_SHARE)) if (gray < 128).any() else 0.0

    def weigh(pix):
        if not MEASURE_WEIGHTS:
            return stroke_px * sx / big
        q = (np.asarray(pix, float) + 0.5) / big - 0.5
        wide = ink_width(gray, q, paper, ink_tone, stroke_px / big)
        # a short piece measured heavy is usually a dash or a scrap lying against a heavier line beside it
        if wide > stroke_px / big and float(np.hypot(*np.diff(q, axis=0).T).sum()) < WEIGHT_MIN_LONG * wide:
            wide = stroke_px / big
        return standard_weight(wide * sx)

    straight = [np.array([(x0, y0), (x1, y1)], float) for x0, y0, x1, y1 in axis] + slanted
    firm = list(straight)
    rounds += len(circles)
    traced = []
    h, w = lines_ink.shape
    def put_round(shape):
        (cx, cy), r = shape[1], shape[2]
        a0, a1 = (0.0, 2 * math.pi) if shape[0] == "circle" else shape[3:]
        n = max(24, int(abs(a1 - a0) / (2 * math.pi) * 96))
        pix = [(cx + r * math.cos(a0 + (a1 - a0) * k / n), cy + r * math.sin(a0 + (a1 - a0) * k / n))
               for k in range(n + 1)]
        p = [to_big_pt(c, rr) for c, rr in pix]
        closed = shape[0] == "circle"
        if closed:
            p = p[:-1]
        page.paths.append(Path(p[0], [("l", q) for q in p[1:]], closed, True, False,
                               weigh(pix), (0, 0, 0), None))

    cut_arcs = []
    lettering = np.zeros(lines_ink.shape, np.float32)
    if SPLIT_ARCS:
        for box, _t in sorted(fine_words, key=lambda b: float(np.linalg.norm(b[0][3] - b[0][0]))):
            cv2.fillPoly(lettering, [np.round(box).astype(np.int32)], float(np.linalg.norm(box[3] - box[0])))
        lettering = cv2.dilate(lettering, np.ones((5, 5), np.uint8))

    def real_arc(arc, line):
        q = np.array([(x, y) for y, x in line], float)
        rows = np.clip(q[:, 1].astype(int), 0, h - 1)
        cols = np.clip(q[:, 0].astype(int), 0, w - 1)
        # a curve no bigger than the lettering it touches is part of a letter, and a short one may be a letter the reader missed
        return arc[2] >= ARC_LETTER_R * float(lettering[rows, cols].max()) and             arc[2] * abs(arc[4] - arc[3]) >= SQUIGGLE_LETTERS * (tall or 10.0) * big

    for whole in join_through_junctions(trace(skel), skel, stroke_px):
        shape = fit_round(whole, stroke_px)
        if shape:
            put_round(shape)
            rounds += 1
            continue
        outline = simplify(whole)
        # a short wandering scrap is dropped whole below; cutting it first would keep its straight bits
        long_enough = float(np.hypot(*np.diff(outline, axis=0).T).sum()) >= SQUIGGLE_LETTERS * (tall or 10.0) * big
        pieces = []
        for arc, line in (split_round(whole, stroke_px) if SPLIT_ARCS and long_enough else [(None, whole)]):
            if arc and real_arc(arc, line):
                pieces.append((arc, line))
            elif pieces and pieces[-1][0] is None:
                pieces[-1] = (None, list(pieces[-1][1]) + list(line[1:]))
            else:
                pieces.append((None, line))
        for arc, line in pieces:
            if arc:
                cut_arcs.append((arc, np.array([(x, y) for y, x in line], float)))
                continue
            pts = simplify(line)
            if len(pts) < 2 or (len(pts) == 2 and math.dist(pts[0], pts[1]) < 1.5 * big):
                continue
            traced.append(pts.astype(float))
    joined, traced = arcs_to_circles(traced, stroke_px)
    if judge is not None:
        joined = [c for c in joined if ring_believed(judge, *c)]
    circles += joined
    rounds += len(joined)
    for cx, cy, r in circles:
        n = max(24, int(2 * math.pi * r / 3))
        pix = [(cx + r * math.cos(2 * math.pi * k / n), cy + r * math.sin(2 * math.pi * k / n)) for k in range(n)]
        p = [to_big_pt(c, rr) for c, rr in pix]
        page.paths.append(Path(p[0], [("l", q) for q in p[1:]], True, True, False, weigh(pix + pix[:1]), (0, 0, 0), None))
    reach = max(int(round(SOLID_ZONE_LETTERS * (tall or 10.0) * big)), 3)
    traced = drop_squiggles(traced, (tall or 10.0) * big, cv2.dilate(filled, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * reach + 1, 2 * reach + 1))))
    straight += drop_shadow_pieces(traced, firm, lines_ink.shape, stroke_px)
    straight = drop_letter_bits(straight, fine_words, lines_ink.shape)
    if answers is None:
        straight += [np.array(run, float) * big for run in faint_runs(gray, ink)]
    square_up(straight, stroke_px)
    straight, dashed = join_dashes(straight, stroke_px, big)
    dashed += row_dashed
    for start, end, pattern in dashed:
        page.paths.append(Path(to_big_pt(*start), [("l", to_big_pt(*end))], False, True, False, weigh([start, end]), (0, 0, 0), None,
                               tuple(round(v * sx / big * 2) / 2 or 0.5 for v in pattern)))
    close_gaps(straight, stroke_px)
    square_up(straight, stroke_px)
    straight = merge_straight(straight, stroke_px)
    close_gaps(straight, stroke_px)
    square_up(straight, stroke_px)
    straight = bridge_runs(straight, lines_ink, stroke_px)
    straight = clear_text_rows(straight, fine_words)
    if judge is not None:
        # a long run of unbroken ink is a line whatever the reader thinks of what lies beside it
        straight = [pts for pts in straight if believed(pts) >= READER_KEEP_LINE or solid_run(pts)]
    if maps is not None:
        # the reader says outright which lines are dashed
        kept = []
        for pts in straight:
            if len(pts) == 2 and float(np.hypot(*(pts[1] - pts[0]))) >= 6 * stroke_px:
                t = np.linspace(0.0, 1.0, max(int(np.hypot(*(pts[1] - pts[0]))), 4))
                rows = np.clip((pts[0, 1] + (pts[1, 1] - pts[0, 1]) * t).astype(int), 0, h - 1)
                cols = np.clip((pts[0, 0] + (pts[1, 0] - pts[0, 0]) * t).astype(int), 0, w - 1)
                if float(maps[1][rows, cols].mean()) >= READER_DASHED:
                    page.paths.append(Path(to_big_pt(*pts[0]), [("l", to_big_pt(*pts[1]))], False, True, False, stroke_px * sx / big, (0, 0, 0), None,
                                           READER_DASH_PATTERN))
                    continue
            kept.append(pts)
        straight = kept
    straight, beats = split_dashed(straight, gray, big, stroke_px, fine_words)
    dashed += beats
    for start, end, pattern in beats:
        page.paths.append(Path(to_big_pt(*start), [("l", to_big_pt(*end))], False, True, False, weigh([start, end]), (0, 0, 0), None,
                               tuple(round(v * sx / big * 2) / 2 or 0.5 for v in pattern)))
    # arcs cut from traced lines pass the same letter checks as the lines
    for arc, q in cut_arcs:
        if judge is None or believed(q) >= READER_KEEP_LINE:
            put_round(("arc", arc[:2], arc[2], arc[3], arc[4]))
            rounds += 1
    heads = 0
    if END_ARROWS:
        for pts in straight:
            if len(pts) != 2:
                continue
            q = (pts + 0.5) / big - 0.5
            if float(np.hypot(*(q[1] - q[0]))) < ARROW_MIN_LINE_PX:
                continue
            for tip, back, half in line_arrows(gray, q[0], q[1], paper, ink_tone):
                d = (tip - back) / max(float(np.hypot(*(tip - back))), 1e-6)
                side = np.array([-d[1], d[0]]) * half
                tb = [(c + 0.5) * big - 0.5 for c in (tip, back + side, back - side)]
                cx, cy = np.mean(tb, axis=0).astype(int)
                if 0 <= cy < filled.shape[0] and 0 <= cx < filled.shape[1] and (filled[cy, cx] or text_boxes[cy, cx]):
                    continue
                p = [to_big_pt(c, r) for c, r in tb]
                page.paths.append(Path(p[0], [("l", v) for v in p[1:]], True, False, True, 0.0, None, (0, 0, 0)))
                heads += 1
    for pts in straight:
        if MEASURE_WEIGHTS:
            weight_pt = weigh(pts)
        else:
            middle = (pts[:-1] + pts[1:]) / 2
            wide = width_px[np.clip(middle[:, 1].astype(int), 0, h - 1), np.clip(middle[:, 0].astype(int), 0, w - 1)]
            weight_pt = (HEAVY_RATIO * stroke_px if 2 * float(np.median(wide)) >= HEAVY_RATIO * stroke_px else stroke_px) * sx / big
        p = [to_big_pt(c, r) for c, r in pts]
        closed = len(p) > 3 and math.dist(p[0], p[-1]) < 1e-6
        page.paths.append(Path(p[0], [("l", q) for q in p[1:]], closed, True, False,
                               weight_pt, (0, 0, 0), None))
    add_words()
    return {"scan_words": len(words), "scan_corrected": corrected, "scan_solids": len(solids), "scan_round": rounds, "scan_dashed": len(dashed),
            "scan_tilt": round(tilt, 2),
            "scan_stroke_pt": round(stroke_px * sx / big, 3), "scan_enlarged": big}
