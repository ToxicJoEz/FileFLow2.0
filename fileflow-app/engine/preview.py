"""Exact-file, expiring PDF capabilities; no arbitrary-path HTTP endpoint.

With search terms, the served copy carries highlight annotations on every hit
(exact matches yellow, fuzzy spellings amber, semantic passages blue), so the
built-in PDF viewer shows where the matches are. The original file is never changed.
"""
import re
import secrets
import threading
import time
import unicodedata
from itertools import islice
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

_server = None
_lock = threading.Lock()
_grants = {}

HIGHLIGHT_MAX_BYTES = 80 * 1024 * 1024   # Larger PDFs are served as they are.
HIGHLIGHT_MAX_PAGES = 1500
MAX_PHRASES = 400                        # Terms and short runs of the marked sentences.
HIGHLIGHT_SECONDS = 4.0                   # Stop adding highlights after this long.
OPACITY = 115                             # About 45%, like before.
COLORS = {'exact': (1.0, 0.86, 0.2), 'fuzzy': (1.0, 0.6, 0.15), 'semantic': (0.45, 0.7, 1.0)}


class PreviewServerHandler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_GET(self):
        parsed = urlparse(self.path)
        token = parse_qs(parsed.query).get('token', [''])[0]
        with _lock:
            grant = _grants.get(token)
        if parsed.path != '/preview' or not grant or grant[1] <= time.monotonic():
            self.send_error(404)
            return
        try:
            data = grant[2]
            self.send_response(200)
            self.send_header('Content-Type', 'application/pdf')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            if data is not None:
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            with grant[0].open('rb') as stream:
                self.end_headers()
                import shutil
                shutil.copyfileobj(stream, self.wfile)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except OSError:
            self.send_error(404)


def _phrases(text, size=5, limit=40):
    """Short word runs from a semantic passage or sentence; each is found on its own,
    so one unreadable character only loses its own run."""
    words = str(text).split()
    if len(words) <= size + 2:
        return [' '.join(words)] if words else []
    return [' '.join(words[i:i + size]) for i in range(0, len(words), size)][:limit]


def _wanted(terms):
    wanted = []
    for item in terms or []:
        if not isinstance(item, dict):
            continue
        kind = item.get('kind') if item.get('kind') in COLORS else 'exact'
        text = str(item.get('text') or '').strip()
        if not text:
            continue
        for phrase in (_phrases(text) if kind == 'semantic' else [text[:200]]):
            if len(phrase) >= 2 and (phrase, kind) not in wanted:
                wanted.append((phrase, kind))
    return wanted


_DROP = frozenset('\x00\x02\x03\xad\u200b\u200c\u200d\u200e\u200f\ufeff\ufffe\uffff')


def _normalized(text):
    """Text folded the way the semantic model's tokenizer folds it, with a map back.

    The model gives passages back NFKC-normalised: Arabic presentation forms become
    plain letters, ligatures split ("\ufb01" -> "fi"), runs of spaces shrink. The PDF
    page keeps the original characters, so both sides are folded the same way and
    every folded character remembers which page character it came from.
    """
    out = []
    origin = []
    space = True
    for index, char in enumerate(text):
        if char in _DROP:
            continue
        if char.isspace():
            if not space:
                out.append(' ')
                origin.append(index)
                space = True
            continue
        for folded in unicodedata.normalize('NFKC', char).casefold():
            if folded.isspace():
                if space:
                    continue
                folded, space = ' ', True
            else:
                space = False
            out.append(folded)
            origin.append(index)
    return ''.join(out), origin


def _fold(phrase):
    return ' '.join(unicodedata.normalize('NFKC', phrase).casefold().split())


def _find(textpage, text, phrase, kind='exact', folded=None, limit=200):
    """(first char, char count) of each case-insensitive hit of `phrase` on a page.

    Spaces in the phrase match any whitespace, including a line break, so a phrase
    that wraps onto the next line is still found. Semantic text is compared after
    folding both sides (see _normalized).
    """
    words = phrase.split()
    if not words:
        return []
    if text and len(text) == textpage.count_chars():
        if kind == 'semantic':
            haystack, origin = folded if folded is not None else _normalized(text)
            needle = _fold(phrase)
            hits = []
            start = haystack.find(needle) if needle else -1
            while start >= 0 and len(hits) < limit:
                first, last = origin[start], origin[start + len(needle) - 1]
                hits.append((first, last - first + 1))
                start = haystack.find(needle, start + len(needle))
            return hits
        # Character positions in the page text are PDFium's character indexes.
        pattern = re.compile(r'\s+'.join(re.escape(word) for word in words), re.IGNORECASE)
        return [(m.start(), m.end() - m.start()) for m in islice(pattern.finditer(text), limit)]
    hits = []
    searcher = textpage.search(' '.join(words), match_case=False)
    try:
        while len(hits) < limit:
            found = searcher.get_next()
            if not found:
                break
            hits.append(found)
    finally:
        searcher.close()
    return hits


def _add_highlight(page, rects, kind):
    """One highlight annotation covering every line box of a hit.

    PDFium (also inside the app's PDF viewer) draws the highlight from the
    quad points and colour when the file is shown.
    """
    import pypdfium2.raw as pdfium_c
    annot = pdfium_c.FPDFPage_CreateAnnot(page, pdfium_c.FPDF_ANNOT_HIGHLIGHT)
    if not annot:
        return False
    try:
        for left, bottom, right, top in rects:
            quad = pdfium_c.FS_QUADPOINTSF(left, top, right, top, left, bottom, right, bottom)
            pdfium_c.FPDFAnnot_AppendAttachmentPoints(annot, quad)
        box = pdfium_c.FS_RECTF(min(r[0] for r in rects), max(r[3] for r in rects),
                                max(r[2] for r in rects), min(r[1] for r in rects))
        pdfium_c.FPDFAnnot_SetRect(annot, box)
        red, green, blue = (round(value * 255) for value in COLORS[kind])
        pdfium_c.FPDFAnnot_SetColor(annot, pdfium_c.FPDFANNOT_COLORTYPE_Color, red, green, blue, OPACITY)
        pdfium_c.FPDFAnnot_SetFlags(annot, pdfium_c.FPDF_ANNOT_FLAG_PRINT)
        return True
    finally:
        pdfium_c.FPDFPage_CloseAnnot(annot)


def _save(document):
    import io
    import pypdfium2.raw as pdfium_c
    buffer = io.BytesIO()
    try:
        # Incremental: the original bytes plus the new annotations. Fast for big files.
        document.save(buffer, flags=pdfium_c.FPDF_INCREMENTAL)
    except Exception:
        buffer = io.BytesIO()
        document.save(buffer)
    return buffer.getvalue()


def highlighted_pdf(file, terms):
    """PDF bytes with highlight annotations, or None to serve the original."""
    from engine.search import pdf_text
    wanted = _wanted(terms)
    if not wanted or file.stat().st_size > HIGHLIGHT_MAX_BYTES:
        return None
    started = time.monotonic()
    with pdf_text.PDFIUM_LOCK:
        try:
            document = pdf_text.open_pdf(file)
        except pdf_text.PdfPasswordError:
            return None
        try:
            if len(document) > HIGHLIGHT_MAX_PAGES:
                return None
            added = 0
            for number in range(len(document)):
                page = textpage = None
                try:
                    page = document[number]
                    textpage = page.get_textpage()
                    text = pdf_text.page_text(textpage)
                    folded = _normalized(text) if text and any(kind == 'semantic' for _, kind in wanted) else None
                    for phrase, kind in wanted[:MAX_PHRASES]:
                        for index, count in _find(textpage, text, phrase, kind, folded):
                            rects = [textpage.get_rect(i) for i in range(textpage.count_rects(index, count))]
                            if rects and _add_highlight(page, rects, kind):
                                added += 1
                finally:
                    pdf_text.close_quietly(textpage, page)
                if time.monotonic() - started > HIGHLIGHT_SECONDS:
                    break
            if not added:
                return None
            return _save(document)
        finally:
            pdf_text.close_quietly(document)


def get_pdf_preview_url(path, terms=None):
    global _server
    file = Path(path).resolve(strict=True)
    if not file.is_file() or file.suffix.lower() != '.pdf':
        raise ValueError('Select a PDF file to preview.')
    try:
        data = highlighted_pdf(file, terms)
    except Exception:
        data = None   # Highlights are a convenience; the plain PDF still previews.
    with _lock:
        if _server is None:
            # An ephemeral port avoids conflicts between app instances/dev servers.
            _server = ThreadingHTTPServer(('127.0.0.1', 0), PreviewServerHandler)
            threading.Thread(target=_server.serve_forever, daemon=True).start()
        now = time.monotonic()
        for key in [key for key, grant in _grants.items() if grant[1] <= now]:
            del _grants[key]
        # Keep at most a few highlighted copies in memory.
        cached = [key for key, grant in _grants.items() if grant[2] is not None]
        for key in cached[:-3]:
            _grants[key] = (_grants[key][0], _grants[key][1], None)
        token = secrets.token_urlsafe(32)
        _grants[token] = (file, now + 3600, data)
        return {'url': f'http://127.0.0.1:{_server.server_port}/preview?token={token}', 'highlighted': data is not None}
