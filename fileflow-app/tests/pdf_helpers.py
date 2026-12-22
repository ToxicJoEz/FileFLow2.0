"""Small PDFs for tests, made with pypdfium2 (the app's PDF library)."""
import ctypes

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

PAGE_WIDTH, PAGE_HEIGHT = 595, 842


def _add_text(document, page, font, x, y, text, size=12):
    """Text at (x, y) measured from the top-left corner, like most layout tools."""
    obj = pdfium_c.FPDFPageObj_NewTextObj(document, b'Helvetica', ctypes.c_float(size))
    encoded = (text + '\x00').encode('utf-16-le')
    pdfium_c.FPDFText_SetText(obj, ctypes.cast(encoded, ctypes.POINTER(ctypes.c_ushort)))
    pdfium_c.FPDFPageObj_Transform(obj, 1, 0, 0, 1, x, PAGE_HEIGHT - y)
    pdfium_c.FPDFPage_InsertObject(page, obj)


def _add_image(document, page):
    image = pdfium.PdfImage.new(document)
    bitmap = pdfium.PdfBitmap.new_native(40, 40, pdfium_c.FPDFBitmap_BGRA)
    bitmap.fill_rect((200, 200, 200, 255), 0, 0, 40, 40)
    image.set_bitmap(bitmap)
    image.set_matrix(pdfium.PdfMatrix().scale(250, 250).translate(50, PAGE_HEIGHT - 300))
    page.insert_obj(image)


def make_pdf(path, pages):
    """pages: one dict per page, e.g. {'text': [(72, 72, 'Hello')], 'image': True}."""
    document = pdfium.PdfDocument.new()
    try:
        for spec in pages:
            page = document.new_page(PAGE_WIDTH, PAGE_HEIGHT)
            if spec.get('image'):
                _add_image(document, page)
            for x, y, text in spec.get('text', []):
                _add_text(document, page, None, x, y, text)
            page.gen_content()
            page.close()
        document.save(str(path))
    finally:
        document.close()


def annotation_counts(data):
    """Number of annotations on each page of a PDF given as bytes."""
    document = pdfium.PdfDocument(data)
    try:
        return [pdfium_c.FPDFPage_GetAnnotCount(document[i]) for i in range(len(document))]
    finally:
        document.close()
