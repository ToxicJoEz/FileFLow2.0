"""PDF Editor engine: shows pages to the editor screen and writes the user's edits.

Uses only pypdfium2 (PDFium; Apache-2.0 / BSD-3-Clause). No AGPL/GPL code.

How it works (step one: "add-on" tools and page tools):
- The editor screen never changes the PDF itself. It keeps every change (new text,
  images, boxes, white-out, highlights, page order/rotation/deletes) as a list in
  memory and draws it on top of page pictures that this module renders.
- On Save, the whole list is sent here once. A fresh copy of the original file is
  opened, every change is written into it, and the result is saved as a full new
  file. The original stays untouched unless the user chose to save over it, and even
  then the new file is written to a temporary name first and swapped in at the end.

Coordinates from the screen are PDF points in the page *as displayed* (after the
page's own /Rotate), with the origin at the top-left. Each page gets an exact
display-to-PDF mapping from PDFium itself, so rotated pages and pages whose crop box
does not start at 0,0 are handled the same way as ordinary pages.
"""
import base64
import os
import secrets
import struct
import tempfile
import threading
import time
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
import ctypes

from .search.pdf_text import PDFIUM_LOCK, PdfPasswordError, close_quietly

MAX_FILE_BYTES = 300 * 1024 * 1024
MAX_SESSIONS = 3
MAX_RENDER_PIXELS = 12_000_000          # About 4000 x 3000; larger requests are scaled down.
MAX_IMAGE_SIDE = 4000
LINE_HEIGHT = 1.2                       # Must match the editor screen (line-height: 1.2).

# Where the first baseline sits below the top of a text box, in font sizes. Matches how
# the editor screen lays out Arial / Times New Roman / Courier New at line-height 1.2
# (half-leading + the font's ascent), so text lands where the user saw it.
BASELINE = {'helvetica': 0.9465, 'times': 0.9375, 'courier': 0.8665}

STANDARD_FONTS = {
    ('helvetica', False, False): 'Helvetica',
    ('helvetica', True, False): 'Helvetica-Bold',
    ('helvetica', False, True): 'Helvetica-Oblique',
    ('helvetica', True, True): 'Helvetica-BoldOblique',
    ('times', False, False): 'Times-Roman',
    ('times', True, False): 'Times-Bold',
    ('times', False, True): 'Times-Italic',
    ('times', True, True): 'Times-BoldItalic',
    ('courier', False, False): 'Courier',
    ('courier', True, False): 'Courier-Bold',
    ('courier', False, True): 'Courier-Oblique',
    ('courier', True, True): 'Courier-BoldOblique',
}

# Windows fonts used only when the text has characters the standard fonts cannot show
# (for example Greek, Cyrillic or Turkish letters). They are embedded in the saved file.
SYSTEM_FONT_FILES = {
    ('helvetica', False, False): 'arial.ttf', ('helvetica', True, False): 'arialbd.ttf',
    ('helvetica', False, True): 'ariali.ttf', ('helvetica', True, True): 'arialbi.ttf',
    ('times', False, False): 'times.ttf', ('times', True, False): 'timesbd.ttf',
    ('times', False, True): 'timesi.ttf', ('times', True, True): 'timesbi.ttf',
    ('courier', False, False): 'cour.ttf', ('courier', True, False): 'courbd.ttf',
    ('courier', False, True): 'couri.ttf', ('courier', True, True): 'courbi.ttf',
}

ANNOT_TYPES = {
    'highlight': pdfium_c.FPDF_ANNOT_HIGHLIGHT,
    'underline': pdfium_c.FPDF_ANNOT_UNDERLINE,
    'strike': pdfium_c.FPDF_ANNOT_STRIKEOUT,
}

# Right-to-left scripts need letter shaping that is not built yet (planned with step two).
_RTL_RANGES = ((0x0590, 0x08FF), (0xFB1D, 0xFDFF), (0xFE70, 0xFEFF))

_sessions = {}
_sessions_lock = threading.Lock()


class EditorError(ValueError):
    """A problem the user can understand and fix (shown as-is on screen)."""


# ---------------------------------------------------------------- sessions

class _Session:
    def __init__(self, path, data, document):
        self.path = path
        self.data = data
        self.document = document
        self.used = time.monotonic()
        self.key = secrets.token_urlsafe(24)
        self.editor = None          # pdf_rewrite.DocEditor, made when first needed
        self.edit_lock = threading.Lock()
        self.previews = {}          # page index -> (version, pdfium document of the edited page)
        self.version = 0


def _open_bytes(data, password=None):
    try:
        return pdfium.PdfDocument(data, password=password)
    except pdfium.PdfiumError as exc:
        if getattr(exc, 'err_code', None) == pdfium_c.FPDF_ERR_PASSWORD:
            raise PdfPasswordError('password') from exc
        raise EditorError('This file could not be opened as a PDF. It may be damaged.') from exc


def open_document(path):
    """Open a PDF for editing and describe its pages."""
    file = Path(str(path)).resolve(strict=True)
    if not file.is_file() or file.suffix.lower() != '.pdf':
        raise EditorError('Choose a PDF file to edit.')
    size = file.stat().st_size
    if size > MAX_FILE_BYTES:
        raise EditorError('This PDF is too large to edit here (over 300 MB).')
    # The whole file is read into memory, so the original is never kept open or locked
    # and the user can later save over it.
    data = file.read_bytes()
    with PDFIUM_LOCK:
        try:
            document = _open_bytes(data)
        except PdfPasswordError as exc:
            raise EditorError('This PDF is locked with a password. Password-protected PDFs '
                              'cannot be edited yet.') from exc
        try:
            pages = []
            for index in range(len(document)):
                page = document[index]
                try:
                    width, height = page.get_size()
                    pages.append({'index': index, 'width': round(width, 3), 'height': round(height, 3),
                                  'rotation': page.get_rotation()})
                finally:
                    close_quietly(page)
            signatures = pdfium_c.FPDF_GetSignatureCount(document)
            form_type = pdfium_c.FPDF_GetFormType(document)
        except Exception:
            close_quietly(document)
            raise
    session_id = secrets.token_urlsafe(16)
    session = _Session(file, data, document)
    with _sessions_lock:
        _sessions[session_id] = session
        # Keep only the most recent few open.
        for old in sorted(_sessions, key=lambda key: _sessions[key].used)[:-MAX_SESSIONS]:
            _drop(old)
    return {
        'session': session_id,
        'path': str(file),
        'name': file.name,
        'bytes': size,
        'pages': pages,
        'signed': signatures > 0,
        'hasForm': form_type not in (pdfium_c.FORMTYPE_NONE, -1),
        # The screen adds &i=<page>&scale=<zoom> to load a page picture.
        'pageUrl': f'http://127.0.0.1:{_picture_server_port()}/page?s={session_id}&k={session.key}',
    }


def _drop(session_id):
    session = _sessions.pop(session_id, None)
    if session is not None:
        close_quietly(session.document)
        for _version, document in session.previews.values():
            close_quietly(document)
        session.previews.clear()


def close_document(session_id):
    with _sessions_lock:
        _drop(session_id)
    return True


def _session(session_id):
    with _sessions_lock:
        session = _sessions.get(session_id)
    if session is None:
        raise EditorError('This PDF is no longer open. Please open it again.')
    session.used = time.monotonic()
    return session


# ---------------------------------------------------------------- page pictures

def _png(rgb_rows, width, height):
    """Encode RGB pixel rows (numpy, height x width*3) as PNG. No Pillow needed."""
    import numpy as np
    raw = np.zeros((height, width * 3 + 1), dtype=np.uint8)   # Column 0 = PNG filter byte "none".
    raw[:, 1:] = rgb_rows

    def chunk(kind, body):
        block = kind + body
        return struct.pack('>I', len(body)) + block + struct.pack('>I', zlib.crc32(block) & 0xFFFFFFFF)

    header = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header)
            + chunk(b'IDAT', zlib.compress(raw.tobytes(), 1)) + chunk(b'IEND', b''))


def _bmp(bgr_rows, width, height):
    """Uncompressed top-down 24-bit BMP. Instant to make and to show; used for photo-like
    pages (scans), where PNG would be both slow and huge."""
    import numpy as np
    stride = (width * 3 + 3) // 4 * 4
    rows = np.zeros((height, stride), dtype=np.uint8)
    rows[:, :width * 3] = bgr_rows
    header = struct.pack('<2sIHHI', b'BM', 54 + rows.nbytes, 0, 0, 54)
    info = struct.pack('<IiiHHIIiiII', 40, width, -height, 1, 24, 0, rows.nbytes, 2835, 2835, 0, 0)
    return header + info + rows.tobytes()


def _picture(bitmap):
    """(content type, bytes) for a rendered page: PNG for normal pages, BMP for scans/photos."""
    import numpy as np
    width, height, stride = bitmap.width, bitmap.height, bitmap.stride
    pixels = np.frombuffer(bitmap.buffer, dtype=np.uint8, count=stride * height).reshape(height, stride)[:, :width * 3]
    # Quick look at how well a slice compresses; photos barely compress at all.
    sample = pixels[::max(1, height // 48)].tobytes()
    if len(zlib.compress(sample, 1)) > len(sample) * 0.3:
        return 'image/bmp', _bmp(pixels, width, height)
    rgb = pixels.reshape(height, width, 3)[:, :, ::-1].reshape(height, width * 3)   # PDFium gives BGR.
    return 'image/png', _png(rgb, width, height)


def render_picture(session_id, index, scale):
    """Render one page (as it is in the original file) for the editor screen."""
    session = _session(session_id)
    scale = max(0.1, min(float(scale or 1), 6.0))
    with PDFIUM_LOCK:
        document = session.document
        if not 0 <= int(index) < len(document):
            raise EditorError('That page does not exist.')
        preview = session.previews.get(int(index))
        page = preview[1][0] if preview else document[int(index)]
        try:
            width, height = page.get_size()
            if width * height * scale * scale > MAX_RENDER_PIXELS:
                scale = (MAX_RENDER_PIXELS / (width * height)) ** 0.5
            bitmap = page.render(scale=scale, may_draw_forms=True)
            try:
                kind, data = _picture(bitmap)
                size = (bitmap.width, bitmap.height)
            finally:
                close_quietly(bitmap)
        finally:
            close_quietly(page)
    return kind, data, size, scale


def render_page(session_id, index, scale):
    """Same picture as a data URL (used by tests; the screen loads pictures over HTTP)."""
    kind, data, (width, height), scale = render_picture(session_id, index, scale)
    return {'url': f'data:{kind};base64,' + base64.b64encode(data).decode('ascii'),
            'width': width, 'height': height, 'scale': scale}


# ---------------------------------------------------------------- picture server
# Page pictures go to the screen through a small local web server instead of the Python
# bridge: the bridge copies every byte as text, which made big or scanned pages slow.
# Only this PC can reach it (127.0.0.1) and each open PDF has its own secret key.

_server = None
_server_lock = threading.Lock()


class _PictureHandler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_GET(self):
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        value = lambda key: (query.get(key) or [''])[0]
        with _sessions_lock:
            session = _sessions.get(value('s'))
        if parsed.path != '/page' or session is None or not secrets.compare_digest(session.key, value('k')):
            self.send_error(404)
            return
        try:
            kind, data, _size, _scale = render_picture(value('s'), int(value('i')), float(value('scale') or 1))
        except Exception:
            self.send_error(500)
            return
        try:
            self.send_response(200)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'private, max-age=3600')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass


def _picture_server_port():
    global _server
    with _server_lock:
        if _server is None:
            _server = ThreadingHTTPServer(('127.0.0.1', 0), _PictureHandler)
            _server.daemon_threads = True
            threading.Thread(target=_server.serve_forever, daemon=True, name='pdf-editor-pictures').start()
        return _server.server_address[1]


# ---------------------------------------------------------------- coordinates

class _Frame:
    """Maps the displayed page (points, top-left origin) to PDF page space and back."""

    def __init__(self, page):
        width, height = page.get_size()
        self.width, self.height = width, height
        k = 1000.0   # Large device size, so PDFium's whole-pixel answers are exact enough.
        sx, sy = max(1, round(width * k)), max(1, round(height * k))

        def to_page(dx, dy):
            px, py = ctypes.c_double(), ctypes.c_double()
            pdfium_c.FPDF_DeviceToPage(page.raw, 0, 0, sx, sy, 0, int(dx), int(dy),
                                       ctypes.byref(px), ctypes.byref(py))
            return px.value, py.value

        ox, oy = to_page(0, 0)
        ax, ay = to_page(sx, 0)
        bx, by = to_page(0, sy)
        # Display (x, y) -> PDF: origin + x * A + y * B   (A, B per display point).
        self.o = (ox, oy)
        self.a = ((ax - ox) / width, (ay - oy) / width)
        self.b = ((bx - ox) / height, (by - oy) / height)
        det = self.a[0] * self.b[1] - self.a[1] * self.b[0]
        self.det = det if abs(det) > 1e-9 else 1.0

    def to_pdf(self, x, y):
        return (self.o[0] + x * self.a[0] + y * self.b[0],
                self.o[1] + x * self.a[1] + y * self.b[1])

    @property
    def page_box(self):
        corners = [self.to_pdf(x, y) for x, y in ((0, 0), (self.width, 0), (0, self.height), (self.width, self.height))]
        xs = [c[0] for c in corners]
        ys = [c[1] for c in corners]
        return (min(xs), min(ys), max(xs), max(ys))

    def vec_to_page(self, dx, dy):
        dx, dy = float(dx or 0), float(dy or 0)
        return (dx * self.a[0] + dy * self.b[0], dx * self.a[1] + dy * self.b[1])

    def box_to_page(self, box):
        x, y, w, h = (float(v) for v in box[:4])
        corners = [self.to_pdf(px, py) for px, py in ((x, y), (x + w, y), (x, y + h), (x + w, y + h))]
        xs = [c[0] for c in corners]
        ys = [c[1] for c in corners]
        return (min(xs), min(ys), max(xs), max(ys))

    def to_display(self, px, py):
        rx, ry = px - self.o[0], py - self.o[1]
        x = (rx * self.b[1] - ry * self.b[0]) / self.det
        y = (self.a[0] * ry - self.a[1] * rx) / self.det
        return x, y

    def matrix(self, x, y, sx=1.0, sy=1.0, turn=0):
        """PDF matrix for an item whose local origin (bottom-left, y up) sits at display
        point (x, y), scaled by sx/sy. `turn` is how far the user had turned the page
        on screen when the item was added: the item is turned back by that much, so it
        looked upright on screen and stays upright relative to the page view."""
        u, v = _axes(turn)
        lin = lambda vx, vy: (self.a[0] * vx + self.b[0] * vy, self.a[1] * vx + self.b[1] * vy)
        ux, uy = lin(*u)
        vx, vy = lin(*v)
        ex, ey = self.to_pdf(x, y)
        return (ux * sx, uy * sx, -vx * sy, -vy * sy, ex, ey)


def _axes(turn):
    """The item's own right (u) and down (v) directions on the unturned page (display, y down)."""
    turn = int(turn or 0) % 360 // 90 * 90
    return {0: ((1, 0), (0, 1)), 90: ((0, -1), (1, 0)),
            180: ((-1, 0), (0, -1)), 270: ((0, 1), (-1, 0))}[turn]


def _along(x, y, turn, down):
    """Display point `down` points further along the item's own down direction."""
    _u, (vx, vy) = _axes(turn)
    return x + vx * down, y + vy * down


def page_words(session_id, index):
    """Word boxes on a page (display points) so highlights can snap to the text."""
    session = _session(session_id)
    with PDFIUM_LOCK:
        document = session.document
        if not 0 <= int(index) < len(document):
            raise EditorError('That page does not exist.')
        preview = session.previews.get(int(index))
        page = preview[1][0] if preview else document[int(index)]
        textpage = None
        try:
            frame = _Frame(page)
            textpage = page.get_textpage()
            count = textpage.count_chars()
            text = textpage.get_text_range(0, count) if count else ''
            words, current = [], None
            for i in range(min(count, 60000)):
                char = text[i] if i < len(text) else ' '
                if char.isspace() or char in '\x00\x02\ufffe':
                    current = _close_word(words, current)
                    continue
                try:
                    left, bottom, right, top = textpage.get_charbox(i, loose=True)
                except Exception:
                    continue
                if right <= left or top <= bottom:
                    continue
                xs, ys = [], []
                for px, py in ((left, bottom), (right, bottom), (left, top), (right, top)):
                    dx, dy = frame.to_display(px, py)
                    xs.append(dx)
                    ys.append(dy)
                box = [min(xs), min(ys), max(xs), max(ys)]
                if current is not None:
                    gap = box[0] - current[2]
                    same_line = abs((box[1] + box[3]) / 2 - (current[1] + current[3]) / 2) < (box[3] - box[1]) * 0.6
                    if not same_line or gap > (box[3] - box[1]) * 0.6 or gap < -(box[3] - box[1]) * 2:
                        current = _close_word(words, current)
                if current is None:
                    current = box
                else:
                    current = [min(current[0], box[0]), min(current[1], box[1]),
                               max(current[2], box[2]), max(current[3], box[3])]
            _close_word(words, current)
        finally:
            close_quietly(textpage, page)
    return {'words': words}


def _close_word(words, current):
    if current is not None:
        words.append([round(current[0], 2), round(current[1], 2),
                      round(current[2] - current[0], 2), round(current[3] - current[1], 2)])
    return None


# ---------------------------------------------------------------- writing edits

def _color(value, default=(0, 0, 0)):
    text = str(value or '').strip().lstrip('#')
    if len(text) == 3:
        text = ''.join(c * 2 for c in text)
    try:
        return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4))
    except (ValueError, IndexError):
        return default


def _num(item, key, default=0.0, low=None, high=None):
    try:
        value = float(item.get(key, default))
    except (TypeError, ValueError):
        value = default
    if value != value:   # NaN
        value = default
    if low is not None:
        value = max(low, value)
    if high is not None:
        value = min(high, value)
    return value


def _opacity(item):
    return round(_num(item, 'opacity', 1.0, 0.0, 1.0) * 255)


def _insert(page, obj):
    pdfium_c.FPDFPage_InsertObject(page, obj)


def _font_key(item):
    family = str(item.get('font') or 'helvetica').lower()
    if family not in BASELINE:
        family = 'helvetica'
    return family, bool(item.get('bold')), bool(item.get('italic'))


def _needs_system_font(text):
    try:
        text.encode('cp1252')
        return False
    except UnicodeEncodeError:
        return True


def _system_font(document, key, cache):
    if key in cache:
        return cache[key]
    folder = Path(os.environ.get('WINDIR', r'C:\Windows')) / 'Fonts'
    path = folder / SYSTEM_FONT_FILES[key]
    if not path.is_file():
        path = folder / SYSTEM_FONT_FILES[(key[0], False, False)]
    if not path.is_file():
        raise EditorError('Some letters in your text need a font that is not installed on this PC.')
    data = path.read_bytes()
    buffer = ctypes.create_string_buffer(data, len(data))
    font = pdfium_c.FPDFText_LoadFont(document, ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)),
                                      len(data), pdfium_c.FPDF_FONT_TRUETYPE, 1)
    if not font:
        raise EditorError('A font needed for your text could not be loaded.')
    cache[key] = (font, buffer)
    return cache[key]


def _widestring(text):
    encoded = (text + '\x00').encode('utf-16-le')
    return ctypes.cast(ctypes.create_string_buffer(encoded, len(encoded)), ctypes.POINTER(ctypes.c_ushort))


def _add_text(document, page, frame, item, fonts):
    text = str(item.get('text') or '').replace('\r\n', '\n').replace('\r', '\n').replace('\t', '    ')
    if not text.strip():
        return
    from . import pdf_shaping
    rtl = pdf_shaping.base_direction(text) == 'rtl'
    size = _num(item, 'size', 12, 1, 400)
    key = _font_key(item)
    red, green, blue = _color(item.get('color'))
    alpha = _opacity(item)
    x, top = _num(item, 'x'), _num(item, 'y')
    turn = _num(item, 'turn', 0)
    use_system = _needs_system_font(text)
    made = []
    for number, line in enumerate(text.split('\n')):
        if not line.strip():
            continue
        if pdf_shaping.has_rtl(line):
            # Arabic letters joined and the line put in drawing (left-to-right) order.
            line = pdf_shaping.prepare_line(line, 'rtl' if rtl else 'ltr')
        if use_system:
            font, _buffer = _system_font(document, key, fonts)
            obj = pdfium_c.FPDFPageObj_CreateTextObj(document, font, ctypes.c_float(size))
        else:
            obj = pdfium_c.FPDFPageObj_NewTextObj(document, STANDARD_FONTS[key].encode('ascii'), ctypes.c_float(size))
        if not obj:
            raise EditorError('Text could not be added.')
        if not pdfium_c.FPDFText_SetText(obj, _widestring(line)):
            pdfium_c.FPDFPageObj_Destroy(obj)
            raise EditorError('Text could not be added.')
        pdfium_c.FPDFPageObj_SetFillColor(obj, red, green, blue, alpha)
        left, bottom, right, top_ = (ctypes.c_float() for _ in range(4))
        width = 0.0
        if pdfium_c.FPDFPageObj_GetBounds(obj, left, bottom, right, top_):
            width = right.value
        made.append((number, obj, width))
    widest = max((w for _n, _o, w in made), default=0.0)
    for number, obj, width in made:
        shift = (widest - width) if rtl else 0.0   # right-to-left lines line up on the right
        u, _v = _axes(turn)
        bx, by = _along(x + u[0] * shift, top + u[1] * shift, turn, size * (BASELINE[key[0]] + LINE_HEIGHT * number))
        a, b, c, d, e, f = frame.matrix(bx, by, turn=turn)
        pdfium_c.FPDFPageObj_Transform(obj, a, b, c, d, e, f)
        _insert(page, obj)


def _shape_path(kind, width, height):
    if kind == 'ellipse':
        k = 0.5522848
        rx, ry, cx, cy = width / 2, height / 2, width / 2, height / 2
        path = pdfium_c.FPDFPageObj_CreateNewPath(ctypes.c_float(cx + rx), ctypes.c_float(cy))
        segments = (
            (cx + rx, cy + k * ry, cx + k * rx, cy + ry, cx, cy + ry),
            (cx - k * rx, cy + ry, cx - rx, cy + k * ry, cx - rx, cy),
            (cx - rx, cy - k * ry, cx - k * rx, cy - ry, cx, cy - ry),
            (cx + k * rx, cy - ry, cx + rx, cy - k * ry, cx + rx, cy),
        )
        for x1, y1, x2, y2, x3, y3 in segments:
            pdfium_c.FPDFPath_BezierTo(path, *(ctypes.c_float(v) for v in (x1, y1, x2, y2, x3, y3)))
        pdfium_c.FPDFPath_Close(path)
        return path
    return pdfium_c.FPDFPageObj_CreateNewRect(ctypes.c_float(0), ctypes.c_float(0),
                                              ctypes.c_float(width), ctypes.c_float(height))


def _add_shape(page, frame, item):
    kind = item.get('type')
    width, height = _num(item, 'w', 0, 0), _num(item, 'h', 0, 0)
    if width < 0.5 or height < 0.5:
        return
    x, y = _num(item, 'x'), _num(item, 'y')
    if kind == 'whiteout':
        fill, stroke, stroke_width = (255, 255, 255), None, 0
        fill_alpha = 255
    else:
        fill = _color(item.get('fill'), None) if item.get('fill') else None
        stroke = _color(item.get('stroke'), None) if item.get('stroke') else None
        stroke_width = _num(item, 'strokeWidth', 1, 0, 50)
        fill_alpha = _opacity(item)
        if not stroke_width:
            stroke = None
    if fill is None and stroke is None:
        return
    path = _shape_path('ellipse' if kind == 'ellipse' else 'rect', width, height)
    if not path:
        raise EditorError('A shape could not be added.')
    if fill is not None:
        pdfium_c.FPDFPageObj_SetFillColor(path, *fill, fill_alpha)
    if stroke is not None:
        pdfium_c.FPDFPageObj_SetStrokeColor(path, *stroke, _opacity(item))
        pdfium_c.FPDFPageObj_SetStrokeWidth(path, ctypes.c_float(stroke_width))
    pdfium_c.FPDFPath_SetDrawMode(path, pdfium_c.FPDF_FILLMODE_WINDING if fill is not None else 0,
                                  1 if stroke is not None else 0)
    turn = _num(item, 'turn', 0)
    ox, oy = _along(x, y, turn, height)
    a, b, c, d, e, f = frame.matrix(ox, oy, turn=turn)
    pdfium_c.FPDFPageObj_Transform(path, a, b, c, d, e, f)
    _insert(page, path)


def _add_image(document, page, frame, item):
    width, height = _num(item, 'w', 0, 0), _num(item, 'h', 0, 0)
    pixel_width, pixel_height = int(_num(item, 'pw', 0, 0)), int(_num(item, 'ph', 0, 0))
    if width < 0.5 or height < 0.5:
        return
    if not (0 < pixel_width <= MAX_IMAGE_SIDE and 0 < pixel_height <= MAX_IMAGE_SIDE):
        raise EditorError('An image is too large. Please use one under 4000 pixels on each side.')
    try:
        rgba = base64.b64decode(str(item.get('rgba') or ''), validate=True)
    except ValueError as exc:
        raise EditorError('An image could not be read.') from exc
    if len(rgba) != pixel_width * pixel_height * 4:
        raise EditorError('An image could not be read.')
    has_alpha = any(rgba[i] != 255 for i in range(3, len(rgba), 4))
    bitmap = pdfium_c.FPDFBitmap_Create(pixel_width, pixel_height, 1 if has_alpha else 0)
    if not bitmap:
        raise EditorError('An image could not be added (not enough memory).')
    try:
        stride = pdfium_c.FPDFBitmap_GetStride(bitmap)
        buffer = pdfium_c.FPDFBitmap_GetBuffer(bitmap)
        target = (ctypes.c_ubyte * (stride * pixel_height)).from_address(buffer if isinstance(buffer, int) else ctypes.addressof(buffer.contents))
        # RGBA from the screen -> PDFium's BGRA (or BGRx when there is no transparency).
        source = memoryview(rgba)
        row_bytes = pixel_width * 4
        for row in range(pixel_height):
            line = bytearray(source[row * row_bytes:(row + 1) * row_bytes])
            line[0::4], line[2::4] = line[2::4], line[0::4]
            if not has_alpha:
                line[3::4] = b'\xff' * pixel_width
            start = row * stride
            target[start:start + row_bytes] = line
        image = pdfium_c.FPDFPageObj_NewImageObj(document)
        if not image:
            raise EditorError('An image could not be added.')
        pages = (pdfium_c.FPDF_PAGE * 1)(page)
        if not pdfium_c.FPDFImageObj_SetBitmap(pages, 1, image, bitmap):
            pdfium_c.FPDFPageObj_Destroy(image)
            raise EditorError('An image could not be added.')
    finally:
        pdfium_c.FPDFBitmap_Destroy(bitmap)
    x, y = _num(item, 'x'), _num(item, 'y')
    turn = _num(item, 'turn', 0)
    ox, oy = _along(x, y, turn, height)
    a, b, c, d, e, f = frame.matrix(ox, oy, width, height, turn=turn)
    pdfium_c.FPDFImageObj_SetMatrix(image, a, b, c, d, e, f)
    _insert(page, image)


def _add_markup(page, frame, item):
    subtype = ANNOT_TYPES[item['type']]
    rects = [r for r in (item.get('rects') or []) if isinstance(r, (list, tuple)) and len(r) == 4]
    if not rects:
        return
    annot = pdfium_c.FPDFPage_CreateAnnot(page, subtype)
    if not annot:
        raise EditorError('A highlight could not be added.')
    try:
        xs, ys = [], []
        for x, y, w, h in rects:
            x, y, w, h = (float(v) for v in (x, y, w, h))
            tl, tr = frame.to_pdf(x, y), frame.to_pdf(x + w, y)
            bl, br = frame.to_pdf(x, y + h), frame.to_pdf(x + w, y + h)
            quad = pdfium_c.FS_QUADPOINTSF(*tl, *tr, *bl, *br)
            pdfium_c.FPDFAnnot_AppendAttachmentPoints(annot, quad)
            for px, py in (tl, tr, bl, br):
                xs.append(px)
                ys.append(py)
        pdfium_c.FPDFAnnot_SetRect(annot, pdfium_c.FS_RECTF(min(xs), max(ys), max(xs), min(ys)))
        default = {'highlight': (255, 221, 51), 'underline': (37, 99, 235), 'strike': (220, 38, 38)}[item['type']]
        red, green, blue = _color(item.get('color'), default)
        alpha = 115 if item['type'] == 'highlight' else 255
        pdfium_c.FPDFAnnot_SetColor(annot, pdfium_c.FPDFANNOT_COLORTYPE_Color, red, green, blue, alpha)
        pdfium_c.FPDFAnnot_SetFlags(annot, pdfium_c.FPDF_ANNOT_FLAG_PRINT)
    finally:
        pdfium_c.FPDFPage_CloseAnnot(annot)


def _apply_items(document, wrapper, items, fonts):
    frame = _Frame(wrapper)
    page = wrapper.raw
    changed = False
    # Paint order: white-out and shapes first, then images, then text on top.
    order = {'whiteout': 0, 'rect': 1, 'ellipse': 1, 'image': 2, 'text': 3}
    for item in sorted((i for i in items if i.get('type') in order), key=lambda i: order[i['type']]):
        kind = item['type']
        if kind == 'text':
            _add_text(document, page, frame, item, fonts)
        elif kind == 'image':
            _add_image(document, page, frame, item)
        else:
            _add_shape(page, frame, item)
        changed = True
    if changed and not pdfium_c.FPDFPage_GenerateContent(page):
        raise EditorError('The page could not be updated.')
    for item in items:
        if item.get('type') in ANNOT_TYPES:
            _add_markup(page, frame, item)


# ---------------------------------------------------------------- existing content

def _doc_editor(session):
    if session.editor is None:
        try:
            from .pdf_rewrite import DocEditor
        except ImportError as exc:  # pypdf not installed on this PC yet
            raise EditorError('Editing what is already in a PDF needs the pypdf package. '
                              'Run "pip install -r requirements.txt" in the fileflow-app folder.') from exc
        session.editor = DocEditor(session.data)
    return session.editor


def _frame_for(session, index):
    with PDFIUM_LOCK:
        document = session.document
        if not 0 <= int(index) < len(document):
            raise EditorError('That page does not exist.')
        page = document[int(index)]
        try:
            return _Frame(page)
        finally:
            close_quietly(page)


def page_elements(session_id, index):
    """Everything already on a page that can be selected and edited."""
    session = _session(session_id)
    frame = _frame_for(session, index)
    with session.edit_lock:
        editor = _doc_editor(session)
        try:
            result = editor.elements(int(index), frame.to_display, frame.page_box)
        except Exception as exc:  # a page we cannot read stays viewable, just not editable
            from .pdf_blocks import EditError
            message = str(exc) if isinstance(exc, EditError) else 'This page could not be read for editing.'
            result = {'elements': [], 'fonts': {}, 'problem': message}
        result['restricted'] = bool(editor.restricted)
    return result


def preview_page(session_id, index, edits):
    """Applies a page's edits to a scratch copy so the page picture shows the real result."""
    from .pdf_blocks import EditError
    session = _session(session_id)
    index = int(index)
    edits = [e for e in (edits or []) if isinstance(e, dict) and e.get('id')]
    if not edits:
        with PDFIUM_LOCK:
            old = session.previews.pop(index, None)
            if old:
                close_quietly(old[1])
        return {'version': 0}
    frame = _frame_for(session, index)
    with session.edit_lock:
        try:
            editor = _doc_editor(session)
            data = editor.page_preview(index, edits, frame)
            boxes = {}
            for key, (x0, y0, x1, y1) in getattr(editor, 'last_boxes', {}).items():
                corners = [frame.to_display(x, y) for x, y in ((x0, y0), (x1, y0), (x0, y1), (x1, y1))]
                xs = [c[0] for c in corners]
                ys = [c[1] for c in corners]
                boxes[key] = [round(min(xs), 2), round(min(ys), 2), round(max(xs) - min(xs), 2), round(max(ys) - min(ys), 2)]
        except EditError as exc:
            raise EditorError(str(exc)) from exc
    with PDFIUM_LOCK:
        document = _open_bytes(data)
        session.version += 1
        old = session.previews.get(index)
        session.previews[index] = (session.version, document)
        if old:
            close_quietly(old[1])
        version = session.version
    return {'version': version, 'boxes': boxes}


def system_fonts():
    from .pdf_fonts import SystemFonts
    return {'fonts': SystemFonts.available()}


def _apply_existing(session, existing):
    """Original bytes with every edit of existing content written in."""
    from .pdf_blocks import EditError
    by_page = {}
    for key, page_edits in (existing or {}).items():
        try:
            index = int(key)
        except (TypeError, ValueError):
            continue
        page_edits = [e for e in (page_edits or []) if isinstance(e, dict) and e.get('id')]
        if page_edits:
            by_page[index] = page_edits
    if not by_page:
        return session.data
    frames = {index: _frame_for(session, index) for index in by_page}
    with session.edit_lock:
        try:
            return _doc_editor(session).apply(by_page, frames)
        except EditError as exc:
            raise EditorError(str(exc)) from exc


def save_document(session_id, edits, out_path):
    """Write every edit into a new copy of the PDF at out_path."""
    session = _session(session_id)
    if not isinstance(edits, dict):
        raise EditorError('Nothing to save.')
    target = Path(str(out_path or ''))
    if not target.name or target.suffix.lower() != '.pdf':
        raise EditorError('Choose where to save the PDF (the name must end in .pdf).')
    target = target.resolve()
    if not target.parent.is_dir():
        raise EditorError('The folder you chose to save in does not exist.')
    plan = edits.get('pages') or []
    items = [i for i in (edits.get('items') or []) if isinstance(i, dict)]
    if not plan:
        raise EditorError('A PDF needs at least one page. Restore a page before saving.')

    source = _apply_existing(session, edits.get('existing'))
    with PDFIUM_LOCK:
        document = _open_bytes(source)
        fonts = {}
        try:
            original_count = len(document)
            by_page = {}
            for item in items:
                by_page.setdefault(str(item.get('page')), []).append(item)

            # 1. Blank pages are added at the end for now; the final order is set below.
            keys = [str(index) for index in range(original_count)]
            rotations = {}
            for entry in plan:
                key = str(entry.get('key'))
                if key.startswith('blank-') and key not in keys:
                    width = _num(entry, 'width', 595.28, 36, 14400)
                    height = _num(entry, 'height', 841.89, 36, 14400)
                    page = pdfium_c.FPDFPage_New(document, len(keys), width, height)
                    if not page:
                        raise EditorError('A blank page could not be added.')
                    pdfium_c.FPDF_ClosePage(page)
                    keys.append(key)

            # 2. Content on every page that is kept, in the page's original orientation.
            kept = {str(entry.get('key')) for entry in plan}
            for position, key in enumerate(keys):
                if key not in kept or key not in by_page:
                    continue
                page = document[position]
                try:
                    _apply_items(document, page, by_page[key], fonts)
                finally:
                    close_quietly(page)

            # 3. Rotation (added to each page's own rotation).
            for entry in plan:
                key = str(entry.get('key'))
                if key not in keys:
                    raise EditorError('The page list is out of date. Please reopen the PDF.')
                turn = int(_num(entry, 'rotate', 0)) % 360 // 90
                if turn:
                    page = document[keys.index(key)]
                    try:
                        page.set_rotation((page.get_rotation() + turn * 90) % 360)
                    finally:
                        close_quietly(page)
                rotations[key] = turn

            # 4. Delete pages that were removed (highest first), then put the rest in order.
            for position in range(len(keys) - 1, -1, -1):
                if keys[position] not in kept:
                    pdfium_c.FPDFPage_Delete(document, position)
                    del keys[position]
            wanted = [keys.index(str(entry.get('key'))) for entry in plan]
            if len(set(wanted)) != len(wanted) or len(wanted) != len(keys):
                raise EditorError('The page list is out of date. Please reopen the PDF.')
            if wanted != list(range(len(wanted))):
                order = (ctypes.c_int * len(wanted))(*wanted)
                if not pdfium_c.FPDF_MovePages(document, order, len(wanted), 0):
                    raise EditorError('The pages could not be put in the new order.')

            # 5. Save to a temporary file next to the target, then swap it in.
            handle, temp_name = tempfile.mkstemp(prefix='.fileflow-', suffix='.pdf', dir=str(target.parent))
            os.close(handle)
            try:
                document.save(temp_name)
                os.replace(temp_name, target)
            except PermissionError as exc:
                raise EditorError('The PDF could not be saved there. If it is open in another program, '
                                  'close it and try again.') from exc
            finally:
                if os.path.exists(temp_name):
                    try:
                        os.remove(temp_name)
                    except OSError:
                        pass
            page_count = len(document)
        finally:
            close_quietly(document)
            fonts.clear()
    return {'status': 'success', 'path': str(target), 'pages': page_count,
            'bytes': target.stat().st_size}
