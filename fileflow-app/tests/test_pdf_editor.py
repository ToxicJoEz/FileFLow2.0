"""PDF Editor engine (engine/pdf_editor.py): open, page pictures, word boxes and save.

Builds its own small PDFs with pypdfium2, so it needs no test files.
"""
import base64
import ctypes

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
import pytest

from engine import pdf_editor as pe


def _make_pdf(path, pages=((612, 792, 0), (612, 792, 90), (500, 400, 0))):
    doc = pdfium.PdfDocument.new()
    for index, (width, height, rotation) in enumerate(pages):
        page = pdfium_c.FPDFPage_New(doc, index, width, height)
        text = pdfium_c.FPDFPageObj_NewTextObj(doc, b'Helvetica', ctypes.c_float(20))
        data = (f'Hello page {index + 1} sample text\x00').encode('utf-16-le')
        pdfium_c.FPDFText_SetText(text, ctypes.cast(ctypes.create_string_buffer(data, len(data)), ctypes.POINTER(ctypes.c_ushort)))
        pdfium_c.FPDFPageObj_Transform(text, 1, 0, 0, 1, 72, height - 100)
        pdfium_c.FPDFPage_InsertObject(page, text)
        pdfium_c.FPDFPage_GenerateContent(page)
        if rotation:
            pdfium_c.FPDFPage_SetRotation(page, rotation // 90)
        pdfium_c.FPDF_ClosePage(page)
    doc.save(str(path))
    doc.close()
    return path


def _texts(path):
    doc = pdfium.PdfDocument(str(path))
    try:
        out = []
        for index in range(len(doc)):
            page = doc[index]
            textpage = page.get_textpage()
            out.append((page.get_rotation(), textpage.get_text_range()))
            textpage.close()
            page.close()
        return out
    finally:
        doc.close()


@pytest.fixture
def opened(tmp_path):
    source = _make_pdf(tmp_path / 'in.pdf')
    info = pe.open_document(source)
    yield info, tmp_path
    pe.close_document(info['session'])


def test_open_describes_pages(opened):
    info, _ = opened
    assert [p['rotation'] for p in info['pages']] == [0, 90, 0]
    # Sizes are as displayed, so the turned page reports landscape.
    assert (info['pages'][1]['width'], info['pages'][1]['height']) == (792, 612)
    assert info['signed'] is False


def test_page_picture_is_png(opened):
    info, _ = opened
    result = pe.render_page(info['session'], 0, 0.5)
    data = base64.b64decode(result['url'].split(',', 1)[1])
    assert data.startswith(b'\x89PNG')
    assert (result['width'], result['height']) == (306, 396)


def test_words_are_in_display_points(opened):
    info, _ = opened
    words = pe.page_words(info['session'], 0)['words']
    x, y, w, h = words[0]
    assert 70 <= x <= 74 and 70 < y < 100 and w > 20 and h > 10


def test_save_applies_items_pages_and_order(opened):
    info, folder = opened
    pixels = base64.b64encode(bytes([255, 0, 0, 255]) * 4).decode()
    edits = {
        'pages': [{'key': '1', 'rotate': 90}, {'key': 'blank-a', 'width': 300, 'height': 300}, {'key': '0'}],
        'items': [
            {'page': '0', 'type': 'text', 'x': 72, 'y': 200, 'text': 'Added line\nSecond line', 'size': 14, 'color': '#2255ff', 'bold': True},
            {'page': '0', 'type': 'rect', 'x': 300, 'y': 200, 'w': 100, 'h': 50, 'fill': '#ffcc00', 'stroke': '#000000', 'strokeWidth': 1},
            {'page': '0', 'type': 'ellipse', 'x': 300, 'y': 300, 'w': 100, 'h': 50, 'stroke': '#00aa00', 'strokeWidth': 2},
            {'page': '0', 'type': 'whiteout', 'x': 60, 'y': 600, 'w': 100, 'h': 30},
            {'page': '0', 'type': 'image', 'x': 72, 'y': 400, 'w': 40, 'h': 40, 'pw': 2, 'ph': 2, 'rgba': pixels},
            {'page': '0', 'type': 'highlight', 'rects': [[72, 75, 60, 24]]},
            {'page': '1', 'type': 'text', 'x': 100, 'y': 100, 'text': 'Upright on turned page', 'size': 12, 'turn': 90},
            {'page': 'blank-a', 'type': 'text', 'x': 20, 'y': 20, 'text': 'On the blank page', 'size': 12},
            {'page': '2', 'type': 'text', 'x': 20, 'y': 20, 'text': 'Deleted page text', 'size': 12},
        ],
    }
    result = pe.save_document(info['session'], edits, folder / 'out.pdf')
    assert result['pages'] == 3
    pages = _texts(folder / 'out.pdf')
    assert pages[0][0] == 180 and 'Hello page 2' in pages[0][1] and 'Upright on turned page' in pages[0][1]
    assert 'On the blank page' in pages[1][1]
    assert 'Hello page 1' in pages[2][1] and 'Added line' in pages[2][1] and 'Second line' in pages[2][1]
    assert not any('Deleted page text' in text for _, text in pages)
    doc = pdfium.PdfDocument(str(folder / 'out.pdf'))
    try:
        page = doc[2]
        assert pdfium_c.FPDFPage_GetAnnotCount(page.raw) == 1
        page.close()
    finally:
        doc.close()


def test_save_over_original_is_safe(opened):
    info, folder = opened
    target = folder / 'in.pdf'
    pe.save_document(info['session'], {'pages': [{'key': '0'}], 'items': []}, target)
    assert len(_texts(target)) == 1
    assert not [p for p in folder.iterdir() if p.name.startswith('.fileflow-')]


def test_rtl_text_is_refused(opened):
    info, folder = opened
    edits = {'pages': [{'key': '0'}], 'items': [{'page': '0', 'type': 'text', 'x': 1, 'y': 1, 'text': 'مرحبا', 'size': 12}]}
    with pytest.raises(pe.EditorError):
        pe.save_document(info['session'], edits, folder / 'x.pdf')


def test_needs_a_page_and_pdf_name(opened):
    info, folder = opened
    with pytest.raises(pe.EditorError):
        pe.save_document(info['session'], {'pages': [], 'items': []}, folder / 'x.pdf')
    with pytest.raises(pe.EditorError):
        pe.save_document(info['session'], {'pages': [{'key': '0'}], 'items': []}, folder / 'x.txt')


def test_pictures_are_served_locally_with_a_key(opened):
    import urllib.error
    import urllib.request
    info, _ = opened
    assert info['pageUrl'].startswith('http://127.0.0.1:')
    with urllib.request.urlopen(info['pageUrl'] + '&i=0&scale=0.5', timeout=10) as response:
        assert response.headers['Content-Type'] in ('image/png', 'image/bmp')
        assert len(response.read()) > 100
    wrong = info['pageUrl'].split('&k=')[0] + '&k=nope&i=0'
    with pytest.raises(urllib.error.HTTPError):
        urllib.request.urlopen(wrong, timeout=10)


def test_photo_pages_use_fast_bitmap():
    import numpy as np
    noisy = (np.random.default_rng(1).random((40, 60 * 3)) * 255).astype(np.uint8)
    flat = np.full((40, 60 * 3), 255, dtype=np.uint8)

    class Fake:
        def __init__(self, rows):
            self.width, self.height, self.stride = 60, 40, 180
            self.buffer = rows.tobytes()

    assert pe._picture(Fake(noisy))[0] == 'image/bmp'
    assert pe._picture(Fake(flat))[0] == 'image/png'
