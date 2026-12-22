"""Arabic text from PDFs: the letters a PDF gives back are display forms in screen order. When the PDF names every
letter, the text is put back into reading order from the PDF itself, which is exact. When it hides letters (unnamed
glyphs, or vowel marks whose place cannot be told), the piece is read again from the drawn page with the Arabic
reading model, and the Latin words beside it are kept as the PDF gives them."""
from __future__ import annotations

import re
import unicodedata

ARABIC = re.compile(r"[؀-ۿݐ-ݿﭐ-﷿ﹰ-﻿]")
UNNAMED = re.compile(r"\(cid:\d+\)")
DPI = 300
_engine = None


def has_arabic(text):
    return bool(ARABIC.search(text))


ARABIC_DIGITS = re.compile(r"[٠-٩۰-۹]")


def _arabic_word(word):
    """A word the Arabic reader gave that belongs in the Arabic part: it has Arabic letters, or it is a number written
    in Arabic-Indic digits only. A number with Latin digits comes from the PDF itself, so a reading that mixes the two
    kinds of digit (1:1١00 for 1:100) is a misreading of the Latin number and is left out."""
    if any(ARABIC.match(c) and unicodedata.category(c).startswith("L") for c in word):
        return True
    return bool(ARABIC_DIGITS.search(word)) and not re.search(r"[0-9]", word)


def _reader():
    global _engine
    if _engine is None:
        from pathlib import Path

        from rapidocr import RapidOCR
        from rapidocr.utils.typings import LangRec, ModelType, OCRVersion
        _use_own_bidi()
        # the model ships with FileFlow, so the reader never downloads it
        # finding text uses the same model as the drawing reader, from FileFlow's own folder, never a download
        folder = Path(__file__).with_name("ocr_models")
        _engine = RapidOCR(params={"Rec.lang_type": LangRec.ARABIC, "Rec.model_type": ModelType.MOBILE,
                                   "Rec.ocr_version": OCRVersion.PPOCRV5, "Rec.model_path": str(folder / ARABIC_MODEL),
                                   "Global.model_root_dir": str(folder),
                                   "Det.ocr_version": OCRVersion.PPOCRV6, "Det.model_type": ModelType.MEDIUM,
                                   "Global.log_level": "error", **_threads()})
    return _engine


ARABIC_MODEL = "arabic_PP-OCRv5_rec_mobile.onnx"


def _threads():
    from .scan import ORT_THREADS
    return {"EngineConfig.onnxruntime.intra_op_num_threads": ORT_THREADS} if ORT_THREADS else {}


def _use_own_bidi():
    """The reader puts right-to-left lines into reading order with python-bidi (LGPL); FileFlow's own
    bidi_order gives the same order (checked against it on 50,000 mixed lines), so that library is not needed."""
    from rapidocr.ch_ppocr_rec import main as rec_main

    from .bidi_order import get_display
    rec_main.validate_rtl_dependency = lambda: None
    rec_main.reorder_bidi_for_display = lambda texts: tuple(get_display(t) for t in texts)


def plain(text):
    """Without the reader: display forms turned back into letters and each Arabic run put back in reading order."""
    text = UNNAMED.sub("", text)
    text = unicodedata.normalize("NFKC", text)
    words = text.split(" ")
    out, run = [], []
    for w in words:
        if has_arabic(w):
            run.append(w[::-1])
        else:
            if run:
                out.extend(reversed(run))
                run = []
            out.append(w)
    if run:
        out.extend(reversed(run))
    return " ".join(x for x in out if x)


def _latin(text):
    """The words of a mixed line that carry no Arabic, as the PDF gives them."""
    text = UNNAMED.sub(" ", text)
    words = [w for w in text.split() if not has_arabic(w) and w.strip("/|-–") ]
    if not words:
        return ""
    # display order puts the full stop of a right-to-left line at the start of the first word
    if words[0].startswith(".") and not words[0].startswith(".."):
        words[0] = words[0][1:]
        words[-1] += "."
    return " ".join(w for w in words if w).strip()


# Many fonts name their Arabic letters with the Persian code points of the same shape (Farsi yeh, heh doachashmee,
# keheh). In Arabic text these are the Arabic letters.
_PERSIAN_FORMS = str.maketrans({
    "\ufbfe": "\ufef3", "\ufbff": "\ufef4",           # yeh, first and middle forms
    "\ufbfc": "\ufeef", "\ufbfd": "\ufef0",           # yeh with no dots at the end: alef maksura
    "\ufbaa": "\ufeeb", "\ufbab": "\ufeec", "\ufbac": "\ufeeb", "\ufbad": "\ufeec",   # heh
    "\ufb8e": "\ufed9", "\ufb8f": "\ufeda", "\ufb90": "\ufedb", "\ufb91": "\ufedc",   # kaf
    "\u06cc": "\u064a", "\u06be": "\u0647", "\u06a9": "\u0643",
})


def _named(text):
    """Every letter of the piece is named, and none is a mark whose place among the letters cannot be told."""
    for c in text:
        if c.isspace() or (" " <= c <= "~"):
            continue
        if not ARABIC.match(c) and not ARABIC_DIGITS.match(c) or unicodedata.category(c) in ("Mn", "Co", "Cn", "So"):
            return False
    return not UNNAMED.search(text) and "\ufffd" not in text


def from_pdf(text):
    """The PDF's own letters in reading order, or None when it hides some of them."""
    if not _named(text):
        return None
    from .bidi_order import get_display
    logical = get_display(text.translate(_PERSIAN_FORMS), base_dir="R")
    return " ".join(unicodedata.normalize("NFKC", logical).split()) or None


def fix_page(page, pdf_path, page_number):
    """Arabic text on one page put into reading order, from the PDF or read again from the drawn page.
    Returns how many pieces were changed."""
    targets = [t for t in page.texts if has_arabic(t.text) or (UNNAMED.search(t.text) and has_arabic(t.text))]
    if not targets:
        return 0
    img = None
    changed = 0
    for t in targets:
        new = from_pdf(t.text)
        if new is None and abs(t.angle) < 1:
            if img is None:
                try:
                    img = _render(pdf_path, page_number) or False
                except Exception:
                    img = False
            if img:
                new = _read_again(img, page, t)
        t.text = new or plain(t.text)
        changed += 1
    return changed


def _render(pdf_path, page_number):
    import pypdfium2 as pdfium
    try:
        from .convert import SCAN_LOCK
    except Exception:
        SCAN_LOCK = None
    if SCAN_LOCK is not None:
        with SCAN_LOCK:
            return _draw(pdfium, pdf_path, page_number)
    return _draw(pdfium, pdf_path, page_number)


def _draw(pdfium, pdf_path, page_number):
    doc = pdfium.PdfDocument(str(pdf_path))
    try:
        page = doc[page_number]
        if page.get_rotation():
            return None
        x0, y0, _x1, _y1 = page.get_mediabox()
        img = page.render(scale=DPI / 72).to_pil()
        return img, x0, y0
    finally:
        doc.close()


def _read_again(drawn, page, t):
    img, x0, y0 = drawn
    k = DPI / 72
    H = img.size[1]
    length = t.length or 0.6 * t.size * len(t.text)
    left, right = (t.x - x0 - 0.3 * t.size) * k, (t.x - x0 + length + 0.3 * t.size) * k
    top, bottom = H - (t.y - y0 + 1.15 * t.size) * k, H - (t.y - y0 - 0.35 * t.size) * k
    box = tuple(int(round(v)) for v in (max(left, 0), max(top, 0), min(right, img.size[0]), min(bottom, H)))
    if box[2] - box[0] < 4 or box[3] - box[1] < 4:
        return None
    import numpy as np
    from PIL import ImageOps
    # letters the PDF holds for this text, the unnamed ones counted as one letter each
    expected = len(ARABIC.findall(t.text)) + len(UNNAMED.findall(t.text))
    best = None
    for pad in (0.0, 0.4, 0.8, 2.5):
        # the reader finds some words better with white space round them and some without
        piece = ImageOps.expand(img.crop(box).convert("RGB"), border=int(pad * t.size * k), fill="white")
        res = _reader()(np.array(piece), use_det=True, use_cls=False, use_rec=True)
        if not res or not res.txts:
            continue
        pieces = sorted(zip(res.boxes, res.txts, res.scores), key=lambda p: -float(p[0][:, 0].mean()))
        score = min(float(sc) for _b, _t, sc in pieces)
        arabic = " ".join(" ".join(w for w in txt.split() if _arabic_word(w)) for _b, txt, _sc in pieces).strip()
        got = len(ARABIC.findall(arabic))
        if not got or score < 0.6:
            continue
        fit = score * min(got, expected) / max(got, expected, 1)
        if best is None or fit > best[0]:
            best = (fit, arabic)
    if best is None or best[0] < 0.5:
        return None
    arabic = best[1]
    latin = _latin(t.text)
    if not latin:
        return arabic
    sep = " / " if "/" in t.text else " "
    return f"{arabic}{sep}{latin}"
