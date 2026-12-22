"""Applies edits of existing PDF content to the file (via pypdf, BSD licence).

DocEditor keeps one parsed copy of the original PDF per open document.
- elements(): what can be edited on a page.
- page_preview(): a one-page PDF with the page's edits, for the live picture.
- apply(): the whole document with all edits, written as an incremental
  update (the original bytes stay untouched; only changed pages are added).
"""

from __future__ import annotations

import io
import zlib

import pypdf
from pypdf.generic import ArrayObject, DictionaryObject, NameObject, NumberObject, StreamObject

from .pdf_blocks import EditError, FontPool, PageEditor
from .pdf_existing import FontCache, read_page


class DocEditor:
    def __init__(self, data: bytes):
        self.data = data
        self.problem = ''
        self.restricted = False
        try:
            self.reader = pypdf.PdfReader(io.BytesIO(data), strict=False)
            if self.reader.is_encrypted:
                try:
                    ok = self.reader.decrypt('')
                except Exception:
                    ok = 0
                if not ok:
                    self.problem = 'This PDF is password protected, so its existing content cannot be edited.'
                else:
                    # Only editing restrictions (no password to open it): the
                    # saved copy is written without them.
                    self.restricted = True
        except Exception as exc:  # pragma: no cover - pdfium already opened it
            self.reader = None
            self.problem = f'This PDF could not be read for editing ({type(exc).__name__}).'
        self.fonts = FontCache()
        self._editors: dict[int, PageEditor] = {}

    def editor(self, index: int, page_box=None) -> PageEditor:
        if self.problem:
            raise EditError(self.problem)
        editor = self._editors.get(index)
        if editor is None:
            page = self.reader.pages[index]
            scan = read_page(page, self.fonts)
            editor = PageEditor(scan, page_box)
            self._editors[index] = editor
        return editor

    def elements(self, index: int, to_display, page_box=None) -> dict:
        if self.problem:
            return {'elements': [], 'fonts': {}, 'problem': self.problem}
        editor = self.editor(index, page_box)
        result = editor.elements(to_display)
        if editor.scan.problem:
            result['problem'] = editor.scan.problem
        return result

    # -- building content
    def _page_content(self, index, edits, frame, pool) -> tuple[bytes, dict]:
        editor = self.editor(index, frame.page_box)
        editor.pool = pool
        editor.new_resources = {}
        body = editor.apply(edits, frame.vec_to_page, frame.box_to_page)
        return body, dict(editor.new_resources)

    def page_preview(self, index: int, edits: list[dict], frame) -> bytes:
        """A one-page PDF of this page with its edits applied (boxes: see last_boxes)."""
        pool = FontPool()
        body, resources = self._page_content(index, edits, frame, pool)
        self.last_boxes = dict(self.editor(index).result_boxes)
        writer = pypdf.PdfWriter()
        writer.add_page(self.reader.pages[index])
        page = writer.pages[0]
        _install(writer, page, body, resources, pool)
        out = io.BytesIO()
        writer.write(out)
        return out.getvalue()

    def apply(self, edits_by_page: dict[int, list[dict]], frames: dict) -> bytes:
        """The whole PDF with every page's edits (incremental update)."""
        pending = {i: e for i, e in edits_by_page.items() if e}
        if not pending:
            return self.data
        pool = FontPool()
        contents = {}
        for index, edits in pending.items():
            contents[index] = self._page_content(index, edits, frames[index], pool)
        return self.write(contents, pool)

    def build_page(self, index: int, edits: list[dict], frame, pool: FontPool) -> tuple[bytes, dict]:
        """New drawing instructions for one page (boxes after the edit: editor(index).result_boxes)."""
        return self._page_content(index, edits, frame, pool)

    def write(self, contents: dict, pool: FontPool) -> bytes:
        """The whole PDF with pages replaced by build_page results (incremental update)."""
        if not contents:
            return self.data
        if self.restricted:
            writer = pypdf.PdfWriter(clone_from=self.reader)
        else:
            writer = pypdf.PdfWriter(io.BytesIO(self.data), incremental=True)
        font_refs = {}
        for index, (body, resources) in contents.items():
            page = writer.pages[index]
            _install(writer, page, body, resources, pool, font_refs)
        out = io.BytesIO()
        writer.write(out)
        return out.getvalue()


def _install(writer, page, body: bytes, resources: dict, pool: FontPool, font_refs=None):
    """Puts new content and any added fonts on a page (copy-on-write resources)."""
    if font_refs is None:
        font_refs = {}
    stream = StreamObject()
    stream.set_data(zlib.compress(body, 6))
    stream[NameObject('/Filter')] = NameObject('/FlateDecode')
    page[NameObject('/Contents')] = writer._add_object(stream)
    if not resources:
        return
    old = page.get('/Resources')
    old = old.get_object() if old is not None else DictionaryObject()
    new_res = DictionaryObject()
    for key, value in old.items():
        new_res[NameObject(key)] = value
    fonts_old = old.get('/Font')
    fonts_old = fonts_old.get_object() if fonts_old is not None else DictionaryObject()
    fonts_new = DictionaryObject()
    for key, value in fonts_old.items():
        fonts_new[NameObject(key)] = value
    for name, (kind, value) in resources.items():
        if kind != 'font':
            continue
        key = id(value)
        if key not in font_refs:
            font_refs[key] = value.pdf_objects(writer)
        fonts_new[NameObject('/' + name)] = font_refs[key]
    new_res[NameObject('/Font')] = fonts_new
    page[NameObject('/Resources')] = new_res
