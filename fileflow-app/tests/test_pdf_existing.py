"""Editing what is already inside a PDF (engine/pdf_content, pdf_fonts, pdf_existing,
pdf_blocks, pdf_rewrite and the pdf_editor session calls).

Builds its own small PDFs with pypdf, so it needs no test files.
"""
import io

import pypdf
import pypdfium2 as pdfium
import pytest
from pypdf.generic import (
    ArrayObject, DecodedStreamObject, DictionaryObject, NameObject, NumberObject, StreamObject,
)

from engine import pdf_editor as pe
from engine import pdf_shaping as shaping
from engine.pdf_content import parse, splice
from engine.pdf_rewrite import DocEditor


# ------------------------------------------------------------------ test PDFs

PARAGRAPH = [
    'The quick brown fox jumps over the lazy',
    'dog while the cat watches from the warm',
    'window sill and thinks about its dinner.',
]


def _content(rows=True):
    lines = [b'BT /F1 22 Tf 72 720 Td (Report title) Tj ET']
    y = 680
    for line in PARAGRAPH:
        lines.append(b'BT /F1 12 Tf 72 %d Td (%s) Tj ET' % (y, line.encode()))
        y -= 14.4
    lines.append(b'q 0.9 0.1 0.1 rg 72 520 120 60 re f Q')                 # red box
    lines.append(b'q 0 0 1 RG 2 w 230 520 m 400 520 l S Q')                 # blue line
    lines.append(b'q 80 0 0 40 420 520 cm /Im1 Do Q')                       # picture
    if rows:
        # A small table drawn with borders: one cell wraps over two lines.
        lines.append(b'q 0 0 0 rg 72 470 300 0.5 re f 72 420 300 0.5 re f 72 380 300 0.5 re f Q')
        lines.append(b'BT /F1 10 Tf 76 455 Td (Ballots) Tj ET')
        lines.append(b'BT /F1 10 Tf 76 443 Td (Completed) Tj ET')
        lines.append(b'BT /F1 10 Tf 200 455 Td (Total) Tj ET')
        lines.append(b'BT /F1 10 Tf 76 405 Td (Row two) Tj ET')
        lines.append(b'BT /F1 10 Tf 200 405 Td (42) Tj ET')
    return b'\n'.join(lines)


def _make_pdf(path, encrypt=False):
    writer = pypdf.PdfWriter()
    page = writer.add_blank_page(612, 792)
    font = DictionaryObject({
        NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'),
        NameObject('/BaseFont'): NameObject('/Helvetica'), NameObject('/Encoding'): NameObject('/WinAnsiEncoding'),
    })
    image = DecodedStreamObject()
    image.set_data(bytes([0, 128, 255] * 4))
    image.update({
        NameObject('/Type'): NameObject('/XObject'), NameObject('/Subtype'): NameObject('/Image'),
        NameObject('/Width'): NumberObject(2), NameObject('/Height'): NumberObject(2),
        NameObject('/ColorSpace'): NameObject('/DeviceRGB'), NameObject('/BitsPerComponent'): NumberObject(8),
    })
    page[NameObject('/Resources')] = DictionaryObject({
        NameObject('/Font'): DictionaryObject({NameObject('/F1'): writer._add_object(font)}),
        NameObject('/XObject'): DictionaryObject({NameObject('/Im1'): writer._add_object(image)}),
    })
    stream = StreamObject()
    stream._data = _content()
    page[NameObject('/Contents')] = writer._add_object(stream)
    if encrypt:
        # Editing restrictions only: opens without a password.
        writer.encrypt(user_password='', owner_password='owner-secret', permissions_flag=0b1100, algorithm='AES-128')
    with open(path, 'wb') as handle:
        writer.write(handle)
    return path


def _text(data, index=0):
    doc = pdfium.PdfDocument(data)
    try:
        page = doc[index]
        textpage = page.get_textpage()
        try:
            return textpage.get_text_range()
        finally:
            textpage.close()
            page.close()
    finally:
        doc.close()


def _render(data, index=0, scale=1.0):
    doc = pdfium.PdfDocument(data)
    try:
        return doc[index].render(scale=scale).to_pil().convert('RGB')
    finally:
        doc.close()


def _find_text_box(data, needle, index=0):
    """Top-left box (x, y) of the first character of needle, in points from the top-left."""
    doc = pdfium.PdfDocument(data)
    try:
        page = doc[index]
        height = page.get_height()
        textpage = page.get_textpage()
        text = textpage.get_text_range()
        at = text.index(needle)
        left, _bottom, _right, top = textpage.get_charbox(at)
        textpage.close()
        return left, height - top
    finally:
        doc.close()


@pytest.fixture
def pdf(tmp_path):
    return _make_pdf(tmp_path / 'in.pdf')


@pytest.fixture
def session(pdf):
    result = pe.open_document(str(pdf))
    yield result['session']
    pe.close_document(result['session'])


def _elements(session_id, index=0):
    return pe.page_elements(session_id, index)['elements']


def _by_text(elements, start):
    return next(e for e in elements if e['type'] == 'text' and e['text'].startswith(start))


def _save(session_id, tmp_path, existing, name='out.pdf'):
    edits = {'pages': [{'key': '0', 'rotate': 0}], 'items': [], 'existing': {'0': existing}}
    out = tmp_path / name
    result = pe.save_document(session_id, edits, str(out))
    assert not (isinstance(result, dict) and result.get('error')), result
    return out.read_bytes()


# ------------------------------------------------------------------ content streams

def test_tokeniser_round_trip_and_splice():
    data = b'q 1 0 0 1 5 5 cm BT /F1 12 Tf [(a\\)b) -20 <0041>] TJ ET Q BI /W 1 /H 1 /CS /G /BPC 8 ID \x00 EI 0 g'
    ops = parse(data)
    names = [o.op for o in ops]
    assert names == ['q', 'cm', 'BT', 'Tf', 'TJ', 'ET', 'Q', 'BI', 'g']
    tj = ops[4]
    assert data[tj.start:tj.end].endswith(b'TJ')
    patched = splice(data, [(tj.start, tj.end, b'(x) Tj')])
    assert b'(x) Tj' in patched and b'TJ' not in patched


# ------------------------------------------------------------------ finding what is on a page

def test_elements_find_paragraphs_shapes_and_pictures(session):
    elements = _elements(session)
    texts = [e for e in elements if e['type'] == 'text']
    title = _by_text(elements, 'Report title')
    assert title['spans'][0]['size'] == pytest.approx(22, abs=0.1)
    paragraph = _by_text(elements, 'The quick')
    assert paragraph['lines'] == 3
    assert paragraph['text'] == ' '.join(PARAGRAPH)
    assert paragraph['box'][0] == pytest.approx(72, abs=1)
    shapes = [e for e in elements if e['type'] == 'shape']
    assert any(s['fill'] == '#e61a1a' and not s['thin'] for s in shapes)
    assert any(s['stroke'] == '#0000ff' and s['thin'] for s in shapes)
    pictures = [e for e in elements if e['type'] == 'image']
    assert len(pictures) == 1 and pictures[0]['box'] == pytest.approx([420, 792 - 560, 80, 40], abs=0.5)
    assert all(not e['locked'] for e in texts)


def test_table_cell_lines_join_but_rows_do_not(session):
    elements = _elements(session)
    cell = _by_text(elements, 'Ballots')
    assert cell['text'] == 'Ballots Completed' and cell['lines'] == 2
    assert _by_text(elements, 'Row two')['lines'] == 1
    assert _by_text(elements, 'Total')['lines'] == 1


# ------------------------------------------------------------------ editing text

def test_delete_text_really_removes_it(session, tmp_path):
    paragraph = _by_text(_elements(session), 'The quick')
    data = _save(session, tmp_path, [{'id': paragraph['id'], 'delete': True}])
    text = _text(data)
    assert 'quick brown fox' not in text
    assert 'Report title' in text and 'Ballots' in text
    # Not just covered up: the words are gone from the page's content.
    contents = pypdf.PdfReader(io.BytesIO(data)).pages[0]['/Contents']
    streams = contents if isinstance(contents, ArrayObject) else [contents]
    raw = b''.join(s.get_object().get_data() for s in streams)
    assert b'quick brown' not in raw


def test_retype_paragraph_rewraps(session, tmp_path):
    paragraph = _by_text(_elements(session), 'The quick')
    spans = [dict(paragraph['spans'][0], text='A brand new sentence that is long enough to wrap across more than one line of this paragraph box for sure.')]
    data = _save(session, tmp_path, [{'id': paragraph['id'], 'spans': spans}])
    text = _text(data)
    assert 'A brand new sentence' in text
    assert 'quick brown fox' not in text
    # Wrapped inside the old width: no line is wider than the original block.
    reopened = DocEditor(data)
    doc = pdfium.PdfDocument(data)
    frame = pe._Frame(doc[0])
    blocks = [e for e in reopened.elements(0, frame.to_display, frame.page_box)['elements'] if e['type'] == 'text' and e['text'].startswith('A brand')]
    doc.close()
    assert blocks and blocks[0]['lines'] >= 2
    assert blocks[0]['box'][2] <= paragraph['box'][2] + 2


def test_move_text(session, tmp_path, pdf):
    title = _by_text(_elements(session), 'Report title')
    before = _find_text_box(pdf.read_bytes(), 'Report')
    data = _save(session, tmp_path, [{'id': title['id'], 'dx': 40, 'dy': 100}])
    after = _find_text_box(data, 'Report')
    assert after[0] - before[0] == pytest.approx(40, abs=0.5)
    assert after[1] - before[1] == pytest.approx(100, abs=0.5)


def test_style_changes_bold_size_colour(session, tmp_path):
    title = _by_text(_elements(session), 'Report title')
    spans = [dict(title['spans'][0], bold=True, size=30, color='#00aa00')]
    data = _save(session, tmp_path, [{'id': title['id'], 'spans': spans}])
    reader = pypdf.PdfReader(io.BytesIO(data))
    fonts = [str(f.get_object()['/BaseFont']) for f in reader.pages[0]['/Resources']['/Font'].values()]
    assert any('Bold' in name for name in fonts)
    image = _render(data, scale=1)
    x, y = _find_text_box(data, 'Report')
    greens = [image.getpixel((int(x) + dx, int(y) + dy)) for dx in range(0, 120, 2) for dy in range(2, 26, 2)]
    assert any(g[1] > 120 and g[0] < 80 and g[2] < 80 for g in greens)


def test_unknown_letters_fall_back_to_another_font(session, tmp_path):
    title = _by_text(_elements(session), 'Report title')
    spans = [dict(title['spans'][0], text='Report Ω title')]   # Helvetica (WinAnsi) has no Omega
    try:
        data = _save(session, tmp_path, [{'id': title['id'], 'spans': spans}])
    except pe.EditorError as exc:   # a PC without any usable font file
        pytest.skip(str(exc))
    assert 'Ω' in _text(data)


# ------------------------------------------------------------------ shapes and pictures

def test_recolour_and_delete_shapes_and_pictures(session, tmp_path):
    elements = _elements(session)
    box = next(e for e in elements if e['type'] == 'shape' and e['fill'] == '#e61a1a')
    picture = next(e for e in elements if e['type'] == 'image')
    data = _save(session, tmp_path, [
        {'id': box['id'], 'fill': '#00ff00'},
        {'id': picture['id'], 'delete': True},
    ])
    image = _render(data)
    assert image.getpixel((130, 792 - 550)) == (0, 255, 0)
    assert image.getpixel((460, 792 - 540)) == (255, 255, 255)
    assert 'Report title' in _text(data)


def test_move_and_resize_picture(session, tmp_path):
    picture = next(e for e in _elements(session) if e['type'] == 'image')
    data = _save(session, tmp_path, [{'id': picture['id'], 'box': [100, 600, 160, 80]}])
    image = _render(data)
    assert image.getpixel((460, 792 - 540)) == (255, 255, 255)   # old place is empty
    assert image.getpixel((180, 640)) != (255, 255, 255)          # new place has the picture


# ------------------------------------------------------------------ previews and files

def test_preview_matches_saved_file(session, tmp_path):
    paragraph = _by_text(_elements(session), 'The quick')
    edits = [{'id': paragraph['id'], 'dx': 10, 'dy': 20}]
    preview = pe.preview_page(session, 0, edits)
    assert preview['version'] >= 1 and paragraph['id'] in preview['boxes']
    data = _save(session, tmp_path, edits)
    assert _find_text_box(data, 'The quick')[0] == pytest.approx(82, abs=0.5)


def test_untouched_pages_and_no_edits_keep_the_file(tmp_path, pdf):
    data = pdf.read_bytes()
    editor = DocEditor(data)
    assert editor.apply({}, {}) == data


def test_pdf_with_editing_restrictions_can_be_edited(tmp_path):
    path = _make_pdf(tmp_path / 'locked.pdf', encrypt=True)
    assert pypdf.PdfReader(str(path)).is_encrypted
    opened = pe.open_document(str(path))
    try:
        title = _by_text(_elements(opened['session']), 'Report title')
        data = _save(opened['session'], tmp_path, [{'id': title['id'], 'delete': True}])
    finally:
        pe.close_document(opened['session'])
    assert 'Report title' not in _text(data)
    assert not pypdf.PdfReader(io.BytesIO(data)).is_encrypted


# ------------------------------------------------------------------ Arabic

def test_arabic_shaping_and_order():
    assert shaping.shape('\u0644\u0627') == '\ufefb'          # lam-alef ligature
    shaped = shaping.shape('\u0628\u064a\u062a')
    assert shaped == '\ufe91\ufef4\ufe96'            # initial, medial, final forms
    visual = shaping.visual_order(shaping.shape('مرحبا 123'), 'rtl')
    assert visual.startswith('123')
    # Reading it back gives plain letters in reading order (for search and copy).
    assert shaping.logical_from_visual(visual, 'rtl') == '\u0645\u0631\u062d\u0628\u0627 123'
    assert shaping.has_rtl('abc مرحبا') and not shaping.has_rtl('abc')
