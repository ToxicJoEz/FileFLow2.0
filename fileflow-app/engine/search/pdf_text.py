"""PDF reading with pypdfium2 (Google's PDFium; Apache-2.0 / BSD-3-Clause).

Replaces PyMuPDF, whose AGPL licence does not allow a closed, paid app without a
commercial licence. Everything PDF-related in the engine goes through here.

PDFium is not thread-safe, so every call into it holds PDFIUM_LOCK. Search runs in
worker processes (one lock each); the app process also reads PDFs from several
threads (preview, semantic read-ahead, index), and the lock keeps those apart.
The lock is never held across a `yield`, so an unfinished reader cannot block others.
"""
import re
import threading

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

PDFIUM_LOCK = threading.RLock()

# Characters PDFium can put in extracted text that are not real content.
_JUNK = dict.fromkeys(map(ord, '\x00\x02\x03￾￿'), None)
_JUNK[0xAD] = None        # Soft hyphen.
BLOCK_MAX_CHARS = 4000    # Very long runs of lines are split so a hit's snippet stays readable.


# Runs of Arabic-script letters and marks (base letters and presentation forms).
_ARABIC_RUN = re.compile('[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]{2,}')
_ARABIC_DIGITS = re.compile('[\u0660-\u0669\u06F0-\u06F9]+')


class PdfPasswordError(ValueError):
    """The PDF needs a password to open."""


def open_pdf(path):
    """Open a PDF; raises PdfPasswordError when it is locked with a password."""
    with PDFIUM_LOCK:
        try:
            return pdfium.PdfDocument(str(path))
        except pdfium.PdfiumError as exc:
            if getattr(exc, 'err_code', None) == pdfium_c.FPDF_ERR_PASSWORD:
                raise PdfPasswordError('password') from exc
            raise


def close_quietly(*objects):
    with PDFIUM_LOCK:
        for obj in objects:
            try:
                if obj is not None:
                    obj.close()
            except Exception:
                pass


def _clean(text):
    return text.translate(_JUNK)


def _center_x(textpage, index):
    try:
        left, _bottom, right, _top = textpage.get_charbox(index)
    except Exception:
        return None
    return (left + right) / 2 if right > left else None


def page_text(textpage):
    """The page text in reading order, with Arabic words the right way round.

    Some PDFs (for example ones printed from a browser) store each Arabic word's
    letters left to right as drawn, and PDFium then returns the word reversed.
    In correct reading order an Arabic word's letters move right to left on the
    page, so a run whose first letter sits left of its last letter is flipped.
    Only Arabic runs are touched and the length never changes, so each character
    keeps its PDFium index (highlights rely on that).
    """
    text = textpage.get_text_range()
    if not text or len(text) != textpage.count_chars() or not _ARABIC_RUN.search(text):
        return text
    chars = list(text)
    for match in _ARABIC_RUN.finditer(text):
        start, end = match.span()
        if _ARABIC_DIGITS.fullmatch(match.group()):
            continue
        first, last = _center_x(textpage, start), _center_x(textpage, end - 1)
        if first is not None and last is not None and first < last - 0.5:
            chars[start:end] = chars[start:end][::-1]
    return ''.join(chars)


def _line_boxes(textpage, text):
    """(line text, top, bottom, height) for each non-empty line of a page.

    PDFium separates lines with generated "\\r\\n" characters that count as characters,
    so the position of a line in the string is the index of its first character.
    """
    lines = []
    offset = 0
    count = textpage.count_chars()
    for raw in text.split('\r\n'):
        start = offset
        offset += len(raw) + 2
        line = raw.strip()
        if not line:
            continue
        index = start + (len(raw) - len(raw.lstrip()))
        box = None
        if 0 <= index < count:
            try:
                left, bottom, right, top = textpage.get_charbox(index, loose=True)
                if top > bottom:
                    box = (top, bottom, top - bottom)
            except Exception:
                box = None
        lines.append((line, box))
    return lines


def page_blocks(textpage):
    """Paragraph-like text blocks of one page (lines joined with spaces).

    A new block starts where the gap above a line is clearly bigger than a normal
    line gap, or where the text jumps back up the page (a new column or a table cell).
    """
    text = page_text(textpage)
    if not text or not text.strip():
        return []
    blocks = []
    current = []
    size = 0
    previous = None
    for line, box in _line_boxes(textpage, text):
        new_block = False
        if previous is not None and box is not None:
            prev_top, prev_bottom, prev_height = previous
            top, bottom, height = box
            gap = prev_bottom - top                 # PDF y grows upwards.
            line_height = max(prev_height, height, 1.0)
            if gap > 0.55 * line_height or top > prev_top + 0.5 * line_height:
                new_block = True
        if current and (new_block or size + len(line) > BLOCK_MAX_CHARS):
            blocks.append(' '.join(current))
            current, size = [], 0
        current.append(line)
        size += len(line) + 1
        if box is not None:
            previous = box
    if current:
        blocks.append(' '.join(current))
    return [_clean(block).strip() for block in blocks if _clean(block).strip()]


def _has_images(page):
    try:
        for _ in page.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_IMAGE], max_depth=4):
            return True
    except Exception:
        pass
    return False


def iter_pages(path):
    """Yield (page number, blocks, page has images) for each page.

    Images are only looked for on pages without text, which is all the scanned-PDF
    check needs; text pages skip that walk to stay fast.
    """
    document = open_pdf(path)
    try:
        with PDFIUM_LOCK:
            total = len(document)
        for number in range(total):
            page = textpage = None
            with PDFIUM_LOCK:
                try:
                    page = document[number]
                    textpage = page.get_textpage()
                    blocks = page_blocks(textpage)
                    images = False if blocks else _has_images(page)
                finally:
                    close_quietly(textpage, page)
            yield number + 1, blocks, images
    finally:
        close_quietly(document)
