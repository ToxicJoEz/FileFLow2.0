"""Bulk PDF editing (engine/pdf_bulk.py): rules that find and change text, page actions,
many-file runs and previews. Builds its own PDFs with pypdf, so it needs no test files."""
import base64
import io
import time
from pathlib import Path

import pypdf
import pypdfium2 as pdfium
import pytest
from pypdf.generic import DictionaryObject, NameObject, StreamObject

from engine import pdf_bulk as pb


# ------------------------------------------------------------------ test PDFs

def _font(writer, base):
    return writer._add_object(DictionaryObject({
        NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'),
        NameObject('/BaseFont'): NameObject('/' + base), NameObject('/Encoding'): NameObject('/WinAnsiEncoding'),
    }))


def make_report(path, pages=3, title='Quarterly report'):
    """Pages with a 12 pt bold heading, 10 pt body lines, a grey footer and a red note."""
    writer = pypdf.PdfWriter()
    regular, bold = _font(writer, 'Helvetica'), _font(writer, 'Helvetica-Bold')
    for number in range(1, pages + 1):
        page = writer.add_blank_page(612, 792)
        page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({
            NameObject('/F1'): regular, NameObject('/F2'): bold})})
        body = [
            b'BT /F2 12 Tf 72 720 Td (%s %d) Tj ET' % (title.encode(), number),
            b'BT /F1 10 Tf 72 690 Td (Sales went up in every region this quarter.) Tj ET',
            b'BT /F1 10 Tf 72 676 Td (The north office opened two new shops.) Tj ET',
            b'BT /F2 12 Tf 72 640 Td (Costs) Tj ET',
            b'BT /F1 10 Tf 72 610 Td (Costs stayed flat. Contact: old@example.com) Tj ET',
            b'BT 0.8 0 0 rg /F1 10 Tf 72 580 Td (CONFIDENTIAL draft) Tj ET',
            b'BT 0.5 0.5 0.5 rg /F1 8 Tf 280 30 Td (Acme Ltd - internal) Tj ET',
        ]
        stream = StreamObject()
        stream._data = b'\n'.join(body)
        page[NameObject('/Contents')] = writer._add_object(stream)
    writer.add_metadata({'/Title': 'Secret title', '/Author': 'Somebody'})
    with open(path, 'wb') as handle:
        writer.write(handle)
    return Path(path)


def text_of(data, index=0):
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


def page_count(data):
    doc = pdfium.PdfDocument(data)
    try:
        return len(doc)
    finally:
        doc.close()


def sizes_of(data, needle, index=0):
    """Font sizes of the characters of `needle` on a page (PDFium's own reading)."""
    doc = pdfium.PdfDocument(data)
    try:
        page = doc[index]
        textpage = page.get_textpage()
        text = textpage.get_text_range()
        at = text.index(needle)
        out = {round(pdfium.raw.FPDFText_GetFontSize(textpage.raw, at + i), 1) for i in range(len(needle)) if not needle[i].isspace()}
        textpage.close()
        page.close()
        return out
    finally:
        doc.close()


def recipe(rules=(), actions=()):
    return pb.normalise_recipe({'rules': list(rules), 'actions': list(actions)})


@pytest.fixture
def report_pdf(tmp_path):
    return make_report(tmp_path / 'report.pdf')


# ------------------------------------------------------------------ page ranges

def test_page_ranges():
    assert pb.parse_pages('', 5) == [0, 1, 2, 3, 4]
    assert pb.parse_pages('1-2, 4', 5) == [0, 1, 3]
    assert pb.parse_pages('3-', 5) == [2, 3, 4]
    assert pb.parse_pages('odd', 5) == [0, 2, 4]
    assert pb.parse_pages('even', 5) == [1, 3]
    assert pb.parse_pages('first, last', 5) == [0, 4]
    assert pb.parse_pages('last-1', 5) == [3]
    assert pb.parse_pages('2-9', 3) == [1, 2]          # past the end is fine
    assert pb.parse_pages('7', 3) == []
    with pytest.raises(pb.BulkError):
        pb.parse_pages('banana', 5)
    with pytest.raises(pb.BulkError):
        pb.parse_pages('0', 5)


# ------------------------------------------------------------------ rules

def test_headings_12_to_16_only_changes_the_headings(report_pdf):
    data = report_pdf.read_bytes()
    r = recipe([{'find': {'size': {'op': 'eq', 'value': 12}, 'bold': True}, 'act': {'size': {'mode': 'set', 'value': 16}}}])
    new, report = pb.process_bytes(data, r, 'report.pdf')
    assert report['blocks'] == 6 and report['pagesChanged'] == 3
    for page in range(3):
        assert sizes_of(new, 'Quarterly report', page) == {16.0}
        assert sizes_of(new, 'Costs', page) == {16.0}
        assert sizes_of(new, 'Sales went up', page) == {10.0}
        assert 'Sales went up in every region this quarter.' in text_of(new, page)
    assert report['overlaps'] == 0


def test_size_change_by_percent_and_points(report_pdf):
    data = report_pdf.read_bytes()
    new, _ = pb.process_bytes(data, recipe([{'find': {'size': {'op': 'eq', 'value': 10}}, 'act': {'size': {'mode': 'scale', 'value': 110}}}]), 'r.pdf')
    assert sizes_of(new, 'Sales went up') == {11.0}
    new, _ = pb.process_bytes(data, recipe([{'find': {'size': {'op': 'eq', 'value': 8}}, 'act': {'size': {'mode': 'add', 'value': 1}}}]), 'r.pdf')
    assert sizes_of(new, 'Acme Ltd') == {9.0}


def test_find_and_replace_text_everywhere(report_pdf):
    data = report_pdf.read_bytes()
    r = recipe([{'find': {'text': 'old@example.com'}, 'act': {'replace': 'new@example.com', 'replaceOn': True}}])
    new, report = pb.process_bytes(data, r, 'r.pdf')
    assert report['matches'] == 3
    for page in range(3):
        text = text_of(new, page)
        assert 'new@example.com' in text and 'old@example.com' not in text
        assert 'Costs stayed flat.' in text


def test_empty_replace_never_deletes(report_pdf):
    # Tarek: typing words to find with an empty Replace box must not remove them.
    with pytest.raises(pb.BulkError, match='choose what to change'):
        pb.normalise_recipe({'rules': [{'find': {'text': 'old@example.com'}, 'act': {'replace': '', 'replaceOn': True}}]})


def test_find_only_rule_marks_but_changes_nothing(report_pdf):
    data = report_pdf.read_bytes()
    r = pb.normalise_recipe({'rules': [{'find': {'text': 'old@example.com'}, 'act': {'replace': 'x', 'replaceOn': True}, 'findOnly': True}]})
    new, report = pb.process_bytes(data, r, 'r.pdf')
    assert new == data
    assert report['matches'] == 3 and report['pagesChanged'] == 0 and report['pagesFound'] == 3
    shown = pb.preview(str(report_pdf), {'rules': [{'find': {'text': 'old@example.com'}, 'act': {}, 'findOnly': True}]}, 0)
    assert len(shown['matches']) == 1 and shown['report']['pagesChanged'] == 0


def test_regex_replace_with_groups(report_pdf):
    data = report_pdf.read_bytes()
    r = recipe([{'find': {'text': r'Quarterly report (\d)', 'textMode': 'regex'},
                 'act': {'replace': r'Report no. \1', 'replaceOn': True}}])
    new, _ = pb.process_bytes(data, r, 'r.pdf')
    assert 'Report no. 2' in text_of(new, 1)


def test_match_case_and_whole_word(report_pdf):
    data = report_pdf.read_bytes()
    base = {'act': {'color': '#2563eb'}}
    _, rep = pb.process_bytes(data, recipe([{**base, 'find': {'text': 'costs', 'matchCase': True}}]), 'r.pdf')
    assert rep['matches'] == 0
    _, rep = pb.process_bytes(data, recipe([{**base, 'find': {'text': 'costs'}}]), 'r.pdf')
    assert rep['matches'] == 6   # heading "Costs" and "Costs stayed flat" on 3 pages
    _, rep = pb.process_bytes(data, recipe([{**base, 'find': {'text': 'cost', 'wholeWord': True}}]), 'r.pdf')
    assert rep['matches'] == 0


def test_colour_find_and_delete(report_pdf):
    data = report_pdf.read_bytes()
    r = recipe([{'find': {'color': '#cc0000'}, 'act': {'delete': True}}])
    new, report = pb.process_bytes(data, r, 'r.pdf')
    assert report['blocks'] == 3
    assert 'CONFIDENTIAL' not in text_of(new, 0)
    assert 'Costs stayed flat' in text_of(new, 0)


def test_delete_only_the_found_words(report_pdf):
    data = report_pdf.read_bytes()
    new, _ = pb.process_bytes(data, recipe([{'find': {'text': ' draft'}, 'act': {'delete': True}}]), 'r.pdf')
    text = text_of(new, 0)
    assert 'CONFIDENTIAL' in text and 'draft' not in text


def test_area_filter_footer_strip(report_pdf):
    data = report_pdf.read_bytes()
    r = recipe([{'find': {'area': 'bottom', 'areaSize': 2}, 'act': {'color': '#000000', 'size': {'mode': 'set', 'value': 9}}}])
    new, report = pb.process_bytes(data, r, 'r.pdf')
    assert report['blocks'] == 3
    assert sizes_of(new, 'Acme Ltd') == {9.0}
    assert sizes_of(new, 'Sales went up') == {10.0}


def test_page_range_and_single_line_filters(report_pdf):
    data = report_pdf.read_bytes()
    r = recipe([{'find': {'size': {'op': 'gte', 'value': 12}, 'pages': '2', 'lines': 'single'}, 'act': {'italic': True}}])
    new, report = pb.process_bytes(data, r, 'r.pdf')
    assert report['pagesChanged'] == 1
    assert report['blocks'] == 2


def test_font_filter_and_font_change(report_pdf):
    data = report_pdf.read_bytes()
    _, rep = pb.process_bytes(data, recipe([{'find': {'font': 'helvetica', 'bold': True}, 'act': {'color': '#111111'}}]), 'r.pdf')
    assert rep['blocks'] == 6
    _, rep = pb.process_bytes(data, recipe([{'find': {'font': 'times'}, 'act': {'color': '#111111'}}]), 'r.pdf')
    assert rep['blocks'] == 0
    new, rep = pb.process_bytes(data, recipe([{'find': {'size': {'op': 'eq', 'value': 12}}, 'act': {'bold': False}}]), 'r.pdf')
    assert rep['blocks'] == 6
    assert 'Quarterly report 1' in text_of(new, 0)


def test_rules_chain_in_order(report_pdf):
    data = report_pdf.read_bytes()
    r = recipe([
        {'find': {'text': 'Costs', 'textMode': 'exact'}, 'act': {'replace': 'Spending', 'replaceOn': True}},
        {'find': {'text': 'Spending'}, 'act': {'size': {'mode': 'set', 'value': 14}}},
    ])
    new, _ = pb.process_bytes(data, r, 'r.pdf')
    assert sizes_of(new, 'Spending') == {14.0}


def test_overlap_is_flagged_when_text_grows_into_text(report_pdf):
    data = report_pdf.read_bytes()
    rule = {'find': {'size': {'op': 'eq', 'value': 10}, 'text': 'Sales'}, 'act': {'size': {'mode': 'set', 'value': 30}}}
    _, report = pb.process_bytes(data, pb.normalise_recipe({'rules': [rule], 'overlap': 'keep'}), 'r.pdf')
    assert report['overlaps'] >= 1 and report['overlapPages']
    # Default: items that would overlap are left as they were, and counted.
    new, report = pb.process_bytes(data, recipe([rule]), 'r.pdf')
    assert report['overlaps'] == 0 and report['skipped'] == 3
    assert sizes_of(new, 'Sales went up') == {10.0}


def test_growing_heading_moves_up_into_free_space(tmp_path):
    """A heading right above its paragraph grows upward instead of onto the paragraph."""
    writer = pypdf.PdfWriter()
    bold = _font(writer, 'Helvetica-Bold')
    regular = _font(writer, 'Helvetica')
    page = writer.add_blank_page(612, 792)
    page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({
        NameObject('/F1'): regular, NameObject('/F2'): bold})})
    stream = StreamObject()
    stream._data = (b'BT /F2 12 Tf 72 700 Td (Heading) Tj ET\n'
                    b'BT /F1 10 Tf 72 688 Td (Paragraph text right below the heading.) Tj ET')
    page[NameObject('/Contents')] = writer._add_object(stream)
    path = tmp_path / 'tight.pdf'
    with open(path, 'wb') as handle:
        writer.write(handle)
    data = path.read_bytes()
    rule = {'find': {'size': {'op': 'eq', 'value': 12}}, 'act': {'size': {'mode': 'set', 'value': 20}}}
    new, report = pb.process_bytes(data, recipe([rule]), 'tight.pdf')
    assert report['fitted'] == 1 and report['skipped'] == 0 and report['overlaps'] == 0
    assert sizes_of(new, 'Heading') == {20.0}


def test_recipe_errors_are_readable():
    with pytest.raises(pb.BulkError, match='choose what to change'):
        pb.normalise_recipe({'rules': [{'find': {'text': 'x'}, 'act': {}}]})
    with pytest.raises(pb.BulkError, match='type the words'):
        pb.normalise_recipe({'rules': [{'find': {}, 'act': {'replace': 'y', 'replaceOn': True}}]})
    with pytest.raises(pb.BulkError, match='not valid'):
        pb.normalise_recipe({'rules': [{'find': {'text': '(', 'textMode': 'regex'}, 'act': {'delete': True}}]})
    with pytest.raises(pb.BulkError, match='at least one'):
        pb.normalise_recipe({})


# ------------------------------------------------------------------ page actions

def test_header_footer_and_page_numbers(report_pdf):
    data = report_pdf.read_bytes()
    r = recipe(actions=[
        {'kind': 'pageNumbers', 'text': 'Page {page} of {pages}', 'position': 'bottom-right'},
        {'kind': 'text', 'text': '{file} - {date}', 'position': 'top-left', 'pages': '2-'},
    ])
    new, _ = pb.process_bytes(data, r, 'report.pdf')
    assert 'Page 1 of 3' in text_of(new, 0)
    assert 'Page 3 of 3' in text_of(new, 2)
    assert 'report - ' not in text_of(new, 0)
    assert 'report - ' in text_of(new, 1)


def test_page_numbers_start_and_position(report_pdf):
    data = report_pdf.read_bytes()
    new, _ = pb.process_bytes(data, recipe(actions=[{'kind': 'pageNumbers', 'text': '{page}', 'start': 5, 'position': 'top-center'}]), 'r.pdf')
    doc = pdfium.PdfDocument(new)
    page = doc[1]
    textpage = page.get_textpage()
    text = textpage.get_text_range()
    at = text.rindex('6')
    left, bottom, right, top = textpage.get_charbox(at)
    assert top > 792 - 60 and 280 < left < 330
    textpage.close(); page.close(); doc.close()


def test_watermark_over_and_under(report_pdf):
    data = report_pdf.read_bytes()
    for layer in ('over', 'under'):
        new, _ = pb.process_bytes(data, recipe(actions=[{'kind': 'watermark', 'text': 'DRAFT', 'layer': layer}]), 'r.pdf')
        assert 'DRAFT' in text_of(new, 0)
        assert 'Sales went up' in text_of(new, 0)
        # The page picture really changed (the watermark is visible).
        before = pdfium.PdfDocument(data)[0].render(scale=0.5).to_numpy()
        after = pdfium.PdfDocument(new)[0].render(scale=0.5).to_numpy()
        assert (before != after).any()


def test_stamp_picture_is_shared_once(report_pdf):
    data = report_pdf.read_bytes()
    pixels = bytes([255, 0, 0, 255, 0, 255, 0, 128] * 8)   # 4 x 4 RGBA, half transparent
    image = pb.put_image(base64.b64encode(pixels).decode(), 4, 4)
    new, _ = pb.process_bytes(data, recipe(actions=[{'kind': 'stamp', 'image': image['image'], 'position': 'top-right', 'width': 60}]), 'r.pdf')
    reader = pypdf.PdfReader(io.BytesIO(new))
    refs = set()
    for page in reader.pages:
        xobjects = page['/Resources']['/XObject']
        for name, ref in xobjects.items():
            if name.startswith('/FFStamp'):
                refs.add(ref.idnum)
    assert len(refs) == 1               # one picture shared by the three pages
    assert 'Sales went up' in text_of(new, 0)


def test_rotate_and_delete_pages(report_pdf):
    data = report_pdf.read_bytes()
    new, _ = pb.process_bytes(data, recipe(actions=[
        {'kind': 'rotate', 'angle': 90, 'pages': 'odd'},
        {'kind': 'deletePages', 'pages': 'last'},
    ]), 'r.pdf')
    doc = pdfium.PdfDocument(new)
    assert len(doc) == 2
    assert doc[0].get_rotation() == 90 and doc[1].get_rotation() == 0
    doc.close()


def test_header_after_rotation_is_upright(report_pdf):
    data = report_pdf.read_bytes()
    new, _ = pb.process_bytes(data, recipe(actions=[
        {'kind': 'rotate', 'angle': 90, 'pages': '1'},
        {'kind': 'text', 'text': 'HEADER', 'position': 'top-center'},
    ]), 'r.pdf')
    doc = pdfium.PdfDocument(new)
    page = doc[0]
    image = page.render(scale=1).to_numpy()   # rendered as displayed: 792 wide, 612 tall
    assert image.shape[1] > image.shape[0]
    doc.close()
    assert 'HEADER' in text_of(new, 0)


def test_never_deletes_every_page(report_pdf):
    data = report_pdf.read_bytes()
    new, rep = pb.process_bytes(data, recipe(actions=[{'kind': 'deletePages', 'pages': 'all'}]), 'r.pdf')
    assert page_count(new) == 1
    assert rep['notes']


def test_metadata_clean_and_set(report_pdf):
    data = report_pdf.read_bytes()
    new, _ = pb.process_bytes(data, recipe(actions=[{'kind': 'metadata', 'mode': 'clean'}]), 'r.pdf')
    meta = pypdf.PdfReader(io.BytesIO(new)).metadata or {}
    assert '/Title' not in meta and '/Author' not in meta
    new, _ = pb.process_bytes(data, recipe(actions=[{'kind': 'metadata', 'mode': 'set', 'title': 'Hello', 'author': 'Tarek'}]), 'r.pdf')
    meta = pypdf.PdfReader(io.BytesIO(new)).metadata
    assert meta['/Title'] == 'Hello' and meta['/Author'] == 'Tarek'


def test_rules_and_actions_together(report_pdf):
    data = report_pdf.read_bytes()
    r = recipe(
        [{'find': {'size': {'op': 'eq', 'value': 12}}, 'act': {'size': {'mode': 'set', 'value': 16}, 'color': '#1d4ed8'}}],
        [{'kind': 'deletePages', 'pages': '2'}, {'kind': 'pageNumbers', 'text': '{page}/{pages}'}],
    )
    new, rep = pb.process_bytes(data, r, 'r.pdf')
    assert page_count(new) == 2
    assert sizes_of(new, 'Quarterly report 3', 1) == {16.0}
    assert '2/2' in text_of(new, 1)


# ------------------------------------------------------------------ files, jobs, preview

def _wait(job_id):
    for _ in range(400):
        status = pb.job_status(job_id)
        if status['state'] != 'running':
            return status
        time.sleep(0.02)
    raise AssertionError('job did not finish')


def test_folder_run_writes_copies_and_never_overwrites(tmp_path):
    source = tmp_path / 'in'
    (source / 'sub').mkdir(parents=True)
    make_report(source / 'a.pdf')
    make_report(source / 'sub' / 'b.pdf')
    (source / 'notes.txt').write_text('not a pdf')
    (source / 'broken.pdf').write_bytes(b'%PDF-1.4 garbage')
    listed = pb.list_pdfs([str(source)])
    assert [f['name'] for f in listed['files']] == ['a.pdf', 'broken.pdf', 'b.pdf']
    out = tmp_path / 'out'
    r = {'rules': [{'find': {'size': {'op': 'eq', 'value': 12}}, 'act': {'size': {'mode': 'set', 'value': 16}}}]}
    originals = {p: p.read_bytes() for p in source.rglob('*.pdf')}
    status = _wait(pb.start_job('run', listed['files'], r, {'folder': str(out), 'pattern': '{name} (edited)'})['job'])
    assert status['state'] == 'done'
    assert status['totals']['written'] == 2 and status['totals']['failed'] == 1
    assert (out / 'a (edited).pdf').exists() and (out / 'sub' / 'b (edited).pdf').exists()
    for path, data in originals.items():
        assert path.read_bytes() == data       # originals untouched
    # A second run never overwrites the first copies.
    status = _wait(pb.start_job('run', listed['files'], r, {'folder': str(out)})['job'])
    assert (out / 'a (edited) (2).pdf').exists()
    failed = [x for x in status['results'] if x['status'] == 'failed']
    assert failed and 'readable' in failed[0]['error']


def test_dry_run_counts_without_writing(tmp_path):
    make_report(tmp_path / 'a.pdf')
    make_report(tmp_path / 'b.pdf', pages=1)
    files = pb.list_pdfs([str(tmp_path)])['files']
    status = _wait(pb.start_job('scan', files, {'rules': [{'find': {'text': 'Costs'}, 'act': {'color': '#ff0000'}}]})['job'])
    assert status['totals']['matches'] == 8
    assert sorted(p.name for p in tmp_path.iterdir()) == ['a.pdf', 'b.pdf']


def test_cancel_stops_a_run(tmp_path):
    for n in range(6):
        make_report(tmp_path / f'f{n}.pdf', pages=4)
    files = pb.list_pdfs([str(tmp_path)])['files']
    job = pb.start_job('scan', files, {'rules': [{'find': {'size': {'op': 'eq', 'value': 10}}, 'act': {'color': '#ff0000'}}]})
    pb.cancel_job(job['job'])
    status = _wait(job['job'])
    assert status['state'] == 'cancelled'


def test_preview_before_after(report_pdf):
    r = {'rules': [{'find': {'size': {'op': 'eq', 'value': 12}}, 'act': {'size': {'mode': 'set', 'value': 16}}}],
         'actions': [{'kind': 'deletePages', 'pages': '1'}]}
    result = pb.preview(str(report_pdf), r, page=1, scale=0.5)
    assert result['before']['url'].startswith('data:image/')
    assert result['after']['url'].startswith('data:image/')
    assert len(result['matches']) == 2
    assert result['afterPage'] == 0
    deleted = pb.preview(str(report_pdf), r, page=0, scale=0.5)
    assert deleted['deleted'] and deleted['after'] is None


def test_inventory_lists_styles(report_pdf):
    result = pb.inventory([str(report_pdf)])
    sizes = {(s['size'], s['bold']) for s in result['styles']}
    assert (12.0, True) in sizes and (10.0, False) in sizes
    footer = next(s for s in result['styles'] if s['size'] == 8.0)
    assert footer['role'] == 'page footer'
    heading = next(s for s in result['styles'] if s['size'] == 12.0)
    assert heading['role'] == 'heading'
    assert 'Helvetica' in result['fonts']


def test_password_pdf_is_reported(tmp_path):
    writer = pypdf.PdfWriter()
    writer.add_blank_page(200, 200)
    writer.encrypt(user_password='secret', owner_password='o', algorithm='AES-128')
    path = tmp_path / 'locked.pdf'
    with open(path, 'wb') as handle:
        writer.write(handle)
    files = pb.list_pdfs([str(path)])['files']
    status = _wait(pb.start_job('scan', files, {'actions': [{'kind': 'rotate', 'angle': 90}]})['job'])
    assert status['results'][0]['status'] == 'failed'
    assert 'password' in status['results'][0]['error']


# ------------------------------------------------------------------ PDF Editor "select similar"

def test_select_similar_in_editor(report_pdf):
    from engine import pdf_editor as pe
    opened = pe.open_document(str(report_pdf))
    session = opened['session']
    try:
        elements = pe.page_elements(session, 0)['elements']
        heading = next(e for e in elements if e.get('text', '').startswith('Quarterly'))
        found = pb.similar(session, 0, heading['id'])
        assert found['count'] == 6 and found['pages'] == 3
        applied = pb.similar_apply(session, found['find'], {'size': {'mode': 'set', 'value': 16}})
        assert applied['count'] == 6
        edits = applied['edits']
        assert set(edits) == {'0', '1', '2'}
        # The edits go straight into the editor's normal save.
        out = report_pdf.parent / 'saved.pdf'
        pages = [{'key': str(i), 'rotate': 0} for i in range(3)]
        pe.save_document(session, {'pages': pages, 'items': [], 'existing': edits}, str(out))
        assert sizes_of(out.read_bytes(), 'Costs', 2) == {16.0}
        # A change the user already made by hand is kept.
        hand = {'0': {heading['id']: {'id': heading['id'], 'spans': [dict(heading['spans'][0], text='My title')]}}}
        again = pb.similar_apply(session, found['find'], {'size': {'mode': 'set', 'value': 18}}, hand)
        mine = next(e for e in again['edits']['0'] if e['id'] == heading['id'])
        assert mine['spans'][0]['text'] == 'My title' and mine['spans'][0]['size'] == 18
    finally:
        pe.close_document(session)


def test_preview_highlights_only_the_latest_change(report_pdf):
    # Tarek: the preview should make the latest change easy to see, not every change.
    r = {'rules': [
        {'find': {'size': {'op': 'eq', 'value': 12}}, 'act': {'size': {'mode': 'set', 'value': 14}}},
        {'find': {'text': 'old@example.com'}, 'act': {'replace': 'new@example.com', 'replaceOn': True}, 'latest': True},
    ]}
    shown = pb.preview(str(report_pdf), r, 0, scale=0.5)
    assert [kind for kind, _box in shown['latest']] == ['changed']
    assert shown['report']['latestPages'] == [1, 2, 3]
    removed = pb.preview(str(report_pdf), {'rules': [{'find': {'text': 'old@example.com'}, 'act': {'delete': True}, 'latest': True}]}, 0, scale=0.5)
    assert [kind for kind, _box in removed['latest']] == ['removed']
    plain = pb.preview(str(report_pdf), {'rules': [r['rules'][1] | {'latest': False}]}, 0, scale=0.5)
    assert plain['latest'] == []


def test_stamp_at_a_custom_spot(report_pdf):
    data = report_pdf.read_bytes()
    pixels = bytes([0, 0, 0, 255] * 16)
    image = pb.put_image(base64.b64encode(pixels).decode(), 4, 4)
    new, _ = pb.process_bytes(data, recipe(actions=[{'kind': 'stamp', 'image': image['image'], 'position': 'custom', 'x': 25, 'y': 75, 'width': 40}]), 'r.pdf')
    page = pdfium.PdfDocument(new)[0]
    w, h = page.get_size()
    bitmap = page.render(scale=1).to_pil().convert('L')
    assert bitmap.getpixel((int(w * 0.25), int(h * 0.75))) < 40      # the stamp sits where it was dropped
    assert bitmap.getpixel((int(w * 0.75), int(h * 0.25))) > 200
