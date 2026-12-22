"""PDF to CAD: file choice, free names, options, and whole runs on small drawings made here."""
import ctypes
import hashlib
import time
from pathlib import Path

import ezdxf
import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
import pytest

from engine import pdf_cad

W, H = 842, 595   # A4 landscape, points


# ------------------------------------------------------------------ drawings for the tests

def _line(page, x0, y0, x1, y1, width=1.0):
    path = pdfium_c.FPDFPageObj_CreateNewPath(ctypes.c_float(x0), ctypes.c_float(y0))
    pdfium_c.FPDFPath_LineTo(path, ctypes.c_float(x1), ctypes.c_float(y1))
    pdfium_c.FPDFPageObj_SetStrokeColor(path, 0, 0, 0, 255)
    pdfium_c.FPDFPageObj_SetStrokeWidth(path, ctypes.c_float(width))
    pdfium_c.FPDFPath_SetDrawMode(path, pdfium_c.FPDF_FILLMODE_NONE, 1)
    pdfium_c.FPDFPage_InsertObject(page, path)


def _circle(page, cx, cy, r):
    k = 0.5523 * r
    path = pdfium_c.FPDFPageObj_CreateNewPath(ctypes.c_float(cx + r), ctypes.c_float(cy))
    f = ctypes.c_float
    pdfium_c.FPDFPath_BezierTo(path, f(cx + r), f(cy + k), f(cx + k), f(cy + r), f(cx), f(cy + r))
    pdfium_c.FPDFPath_BezierTo(path, f(cx - k), f(cy + r), f(cx - r), f(cy + k), f(cx - r), f(cy))
    pdfium_c.FPDFPath_BezierTo(path, f(cx - r), f(cy - k), f(cx - k), f(cy - r), f(cx), f(cy - r))
    pdfium_c.FPDFPath_BezierTo(path, f(cx + k), f(cy - r), f(cx + r), f(cy - k), f(cx + r), f(cy))
    pdfium_c.FPDFPath_Close(path)
    pdfium_c.FPDFPageObj_SetStrokeColor(path, 0, 0, 0, 255)
    pdfium_c.FPDFPageObj_SetStrokeWidth(path, f(1.0))
    pdfium_c.FPDFPath_SetDrawMode(path, pdfium_c.FPDF_FILLMODE_NONE, 1)
    pdfium_c.FPDFPage_InsertObject(page, path)


def _text(document, page, x, y, text, size=14):
    obj = pdfium_c.FPDFPageObj_NewTextObj(document, b'Helvetica', ctypes.c_float(size))
    encoded = (text + '\x00').encode('utf-16-le')
    pdfium_c.FPDFText_SetText(obj, ctypes.cast(encoded, ctypes.POINTER(ctypes.c_ushort)))
    pdfium_c.FPDFPageObj_Transform(obj, 1, 0, 0, 1, x, y)
    pdfium_c.FPDFPage_InsertObject(page, obj)


def make_drawing(path, pages=1, label='PUMP P-101'):
    document = pdfium.PdfDocument.new()
    try:
        for n in range(pages):
            page = document.new_page(W, H)
            raw = page.raw
            for x0, y0, x1, y1 in ((20, 20, W - 20, 20), (W - 20, 20, W - 20, H - 20), (W - 20, H - 20, 20, H - 20), (20, H - 20, 20, 20)):
                _line(raw, x0, y0, x1, y1, 1.5)
            _line(raw, 100, 300, 500, 300)
            _line(raw, 300, 150, 300, 450)
            _circle(raw, 600, 300, 60)
            _text(document, raw, 100, 100, f'{label} SHEET {n + 1}')
            page.gen_content()
            page.close()
        document.save(str(path))
    finally:
        document.close()
    return path


def dxf_texts(path):
    doc = ezdxf.readfile(path)
    return [e.dxf.text if e.dxftype() == 'TEXT' else e.text for e in doc.modelspace().query('TEXT MTEXT')]


def dxf_kinds(path):
    doc = ezdxf.readfile(path)
    kinds = {}
    for e in doc.modelspace():
        kinds[e.dxftype()] = kinds.get(e.dxftype(), 0) + 1
    return kinds


def run(files, options, timeout=600, cancel_after=None):
    snap = pdf_cad.start_job(files, options)
    started = time.time()
    while True:
        snap = pdf_cad.job_status(snap['job'])
        if cancel_after is not None and snap['pagesDone'] >= cancel_after and snap['state'] == 'running':
            pdf_cad.cancel_job(snap['job'])
        if snap['state'] not in ('running', 'stopping'):
            return snap
        assert time.time() - started < timeout, 'the run did not finish in time'
        time.sleep(0.2)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


@pytest.fixture(scope='module', autouse=True)
def _helpers():
    yield
    pdf_cad.shutdown()


# ------------------------------------------------------------------ choosing files

def test_list_inputs_takes_pdfs_and_pictures_only(tmp_path):
    (tmp_path / 'a.pdf').write_bytes(b'%PDF-1.4')
    (tmp_path / 'b.PNG').write_bytes(b'x')
    (tmp_path / 'notes.txt').write_text('x')
    sub = tmp_path / 'sub'
    sub.mkdir()
    (sub / 'c.tif').write_bytes(b'x')
    hidden = tmp_path / '.cache'
    hidden.mkdir()
    (hidden / 'd.pdf').write_bytes(b'x')
    earlier = tmp_path / 'a - 1 images'
    earlier.mkdir()
    (earlier / 'picture 1.png').write_bytes(b'x')   # written by an earlier run, not a drawing
    (tmp_path / 'a - 1.dxf').write_text('0\nEOF\n')
    site = tmp_path / 'Site images'
    site.mkdir()
    (site / 'plan.png').write_bytes(b'x')             # a folder of the user's own pictures: converted
    got = pdf_cad.list_inputs([str(tmp_path), str(tmp_path / 'a.pdf'), str(tmp_path / 'missing.pdf')])
    names = sorted(f['name'] for f in got['files'])
    assert names == ['a.pdf', 'b.PNG', 'c.tif', 'plan.png']
    assert got['skipped'] == 1
    kinds = {f['name']: f['kind'] for f in got['files']}
    assert kinds == {'a.pdf': 'pdf', 'b.PNG': 'picture', 'c.tif': 'picture', 'plan.png': 'picture'}
    assert next(f for f in got['files'] if f['name'] == 'c.tif')['relative'] == 'sub'
    flat = pdf_cad.list_inputs([str(tmp_path)], recursive=False)
    assert sorted(f['name'] for f in flat['files']) == ['a.pdf', 'b.PNG']


# ------------------------------------------------------------------ names

def test_free_name_one_page_and_many(tmp_path):
    reserved = set()
    assert pdf_cad.free_name(tmp_path, 'Plan', 1, reserved) == ('Plan', False)
    assert pdf_cad.free_name(tmp_path, 'Set', 3, reserved) == ('Set - {page}', False)


def test_free_name_never_takes_an_existing_file_or_picture_folder(tmp_path):
    (tmp_path / 'Plan.dxf').write_text('x')
    assert pdf_cad.free_name(tmp_path, 'Plan', 1, set()) == ('Plan (2)', True)
    (tmp_path / 'Set - 2 images').mkdir()
    assert pdf_cad.free_name(tmp_path, 'Set', 3, set()) == ('Set (2) - {page}', True)


def test_free_name_keeps_two_files_of_one_run_apart(tmp_path):
    reserved = set()
    first = pdf_cad.free_name(tmp_path, 'Plan', 1, reserved)
    second = pdf_cad.free_name(tmp_path, 'Plan', 1, reserved)   # plan.pdf and plan.jpg in one folder
    assert first == ('Plan', False) and second == ('Plan (2)', True)


def test_free_name_cleans_characters_windows_refuses(tmp_path):
    assert pdf_cad.free_name(tmp_path, 'a:b*c?', 1, set())[0] == 'a_b_c_'


# ------------------------------------------------------------------ options

def test_options_defaults():
    opts = pdf_cad.normalise_options({})
    assert opts['output'] == {'mode': 'beside', 'folder': '', 'keepFolders': True}
    assert (opts['colours'], opts['scale'], opts['scaleFactor']) == ('smart', 'paper', 1.0)
    assert opts['readScans'] and opts['plottedLettering']
    assert not any(opts[k] for k in ('notesAsParagraphs', 'dimensionObjects', 'symbolBlocks', 'smallFiles', 'readPen'))


def test_options_unknown_values_fall_back():
    opts = pdf_cad.normalise_options({'colours': 'pink', 'scale': 'huge'})
    assert opts['colours'] == 'smart' and opts['scale'] == 'paper'


@pytest.mark.parametrize('factor', [0, -2, 'abc', None, float('nan'), float('inf'), 1e9])
def test_options_refuse_a_bad_scale_number(factor):
    with pytest.raises(pdf_cad.CadError):
        pdf_cad.normalise_options({'scale': 'factor', 'scaleFactor': factor})


def test_options_folder_mode_needs_a_folder(tmp_path):
    with pytest.raises(pdf_cad.CadError):
        pdf_cad.normalise_options({'output': {'mode': 'folder'}})
    opts = pdf_cad.normalise_options({'output': {'mode': 'folder', 'folder': str(tmp_path / 'new')}})
    assert Path(opts['output']['folder']).is_dir()


# ------------------------------------------------------------------ messages

def test_friendly_errors():
    assert 'could not be found' in pdf_cad.friendly_error(FileNotFoundError('x'))
    assert 'permission' in pdf_cad.friendly_error(PermissionError('x'))
    assert 'password' in pdf_cad.friendly_error(RuntimeError('Incorrect password error'))
    assert 'memory' in pdf_cad.friendly_error(MemoryError())
    assert 'damaged' in pdf_cad.friendly_error(type('PDFSyntaxError', (Exception,), {})('bad'))
    assert pdf_cad.friendly_error(pdf_cad.CadError('Said as is.')) == 'Said as is.'


# ------------------------------------------------------------------ whole runs

def test_inspect_counts_pages(tmp_path):
    pdf = make_drawing(tmp_path / 'set.pdf', pages=3)
    got = pdf_cad.inspect([str(pdf), str(tmp_path / 'gone.pdf')])
    assert got[str(pdf)]['pages'] == 3 and got[str(pdf)]['scanned'] == 0
    assert 'could not be found' in got[str(tmp_path / 'gone.pdf')]['error']


def test_run_converts_every_page_next_to_the_file(tmp_path):
    single = make_drawing(tmp_path / 'Plan.pdf', pages=1)
    many = make_drawing(tmp_path / 'Set.pdf', pages=3)
    before = {p: digest(p) for p in (single, many)}
    files = pdf_cad.list_inputs([str(single), str(many)])['files']
    snap = run(files, {})
    assert snap['state'] == 'done' and snap['pagesDone'] == 4 and snap['pagesFailed'] == 0 and snap['dxfs'] == 4
    by_name = {f['name']: f for f in snap['files']}
    assert by_name['Plan.pdf']['outputs'] == [str(tmp_path / 'Plan.dxf')]
    assert by_name['Set.pdf']['outputs'] == [str(tmp_path / f'Set - {n}.dxf') for n in (1, 2, 3)]
    assert all(f['status'] == 'done' for f in snap['files'])
    for n in (1, 2, 3):
        texts = ' '.join(dxf_texts(tmp_path / f'Set - {n}.dxf'))
        assert f'PUMP P-101 SHEET {n}' in texts
    kinds = dxf_kinds(tmp_path / 'Plan.dxf')
    assert kinds.get('CIRCLE') == 1, kinds
    assert {p: digest(p) for p in (single, many)} == before, 'the original files must never change'
    assert not list(tmp_path.glob('*.part'))
    assert snap['progress'] == 1.0 and snap['eta'] is None
    # polling with the last version seen lists only what changed since: nothing, once finished
    again = pdf_cad.job_status(snap['job'], since=snap['version'])
    assert again['changedOnly'] is True and again['files'] == [] and again['pagesDone'] == 4
    assert len(pdf_cad.job_status(snap['job'], since=0)['files']) == 2
    assert snap['filesRead'] == 2


def test_second_run_never_replaces_the_first(tmp_path):
    pdf = make_drawing(tmp_path / 'Plan.pdf', label='FIRST')
    files = pdf_cad.list_inputs([str(pdf)])['files']
    run(files, {})
    first = digest(tmp_path / 'Plan.dxf')
    snap = run(files, {})
    item = snap['files'][0]
    assert item['renamed'] is True and item['outputs'] == [str(tmp_path / 'Plan (2).dxf')]
    assert digest(tmp_path / 'Plan.dxf') == first


def test_run_into_one_folder_keeps_subfolders(tmp_path):
    source = tmp_path / 'in'
    (source / 'area A').mkdir(parents=True)
    make_drawing(source / 'area A' / 'Plan.pdf')
    make_drawing(source / 'Plan.pdf')
    out = tmp_path / 'out'
    files = pdf_cad.list_inputs([str(source)])['files']
    snap = run(files, {'output': {'mode': 'folder', 'folder': str(out), 'keepFolders': True}})
    assert snap['state'] == 'done'
    assert (out / 'Plan.dxf').is_file() and (out / 'area A' / 'Plan.dxf').is_file()
    flat = tmp_path / 'flat'
    snap = run(files, {'output': {'mode': 'folder', 'folder': str(flat), 'keepFolders': False}})
    assert sorted(p.name for p in flat.glob('*.dxf')) == ['Plan (2).dxf', 'Plan.dxf']


def test_colour_and_scale_choices_reach_the_drawing(tmp_path):
    pdf = make_drawing(tmp_path / 'Plan.pdf')
    files = pdf_cad.list_inputs([str(pdf)])['files']
    out = tmp_path / 'scaled'
    run(files, {'output': {'mode': 'folder', 'folder': str(out)}, 'scale': 'factor', 'scaleFactor': 10, 'colours': 'black'})
    doc = ezdxf.readfile(out / 'Plan.dxf')
    circle = next(iter(doc.modelspace().query('CIRCLE')))
    # 60 pt radius is 21.17 mm on paper; ten times that at a factor of 10
    assert circle.dxf.radius == pytest.approx(60 * 25.4 / 72 * 10, rel=0.02)
    assert tuple(circle.rgb) == (0, 0, 0)


def test_files_that_cannot_be_read_fail_alone(tmp_path):
    good = make_drawing(tmp_path / 'good.pdf')
    broken = tmp_path / 'broken.pdf'
    broken.write_bytes(b'this is not a pdf at all' * 20)
    locked = tmp_path / 'locked.pdf'
    from pypdf import PdfReader, PdfWriter
    writer = PdfWriter(clone_from=PdfReader(str(good)))
    writer.encrypt(user_password='secret', owner_password='owner')
    with open(locked, 'wb') as out:
        writer.write(out)
    files = pdf_cad.list_inputs([str(good), str(broken), str(locked)])['files']
    snap = run(files, {})
    by_name = {f['name']: f for f in snap['files']}
    assert by_name['good.pdf']['status'] == 'done'
    assert by_name['broken.pdf']['status'] == 'failed' and by_name['broken.pdf']['error']
    assert by_name['locked.pdf']['status'] == 'failed' and 'password' in by_name['locked.pdf']['error'].lower()
    assert snap['state'] == 'done'


def test_a_file_that_vanished_before_the_run(tmp_path):
    pdf = make_drawing(tmp_path / 'Plan.pdf')
    files = pdf_cad.list_inputs([str(pdf)])['files']
    pdf.unlink()
    snap = run(files, {})
    assert snap['files'][0]['status'] == 'failed' and 'could not be found' in snap['files'][0]['error']


def test_only_one_run_at_a_time_and_stopping(tmp_path):
    pdf = make_drawing(tmp_path / 'Big.pdf', pages=40)
    files = pdf_cad.list_inputs([str(pdf)])['files']
    snap = pdf_cad.start_job(files, {})
    with pytest.raises(pdf_cad.CadError):
        pdf_cad.start_job(files, {})
    pdf_cad.cancel_job(snap['job'])
    while snap['state'] in ('running', 'stopping'):
        time.sleep(0.2)
        snap = pdf_cad.job_status(snap['job'])
    assert snap['state'] == 'cancelled'
    item = snap['files'][0]
    assert item['status'] in ('stopped', 'done')
    assert len(list(tmp_path.glob('*.dxf'))) == item['pagesDone']
    assert not list(tmp_path.glob('*.part'))
    assert pdf_cad.active_job()['job'] == snap['job']


def test_unknown_run():
    with pytest.raises(pdf_cad.CadError):
        pdf_cad.job_status('nope')


def test_stop_ends_a_long_page_quickly_and_leaves_nothing_half_made(tmp_path, monkeypatch):
    import numpy as np
    from PIL import Image
    # a big scanned-looking sheet: reading it takes far longer than Stop's grace
    sheet = np.full((3300, 4600), 255, np.uint8)
    for i in range(0, 4600, 37):
        sheet[200:3100, i:i + 3] = 0
    for j in range(0, 3300, 41):
        sheet[j:j + 3, 200:4400] = 0
    picture = tmp_path / 'Scan.png'
    Image.fromarray(sheet).save(picture)
    monkeypatch.setattr(pdf_cad, 'STOP_GRACE', 0.5)
    files = pdf_cad.list_inputs([str(picture)])['files']
    snap = pdf_cad.start_job(files, {})
    started = time.time()
    while snap['files'][0]['status'] != 'converting':
        assert time.time() - started < 120, 'the page never started'
        time.sleep(0.1)
        snap = pdf_cad.job_status(snap['job'])
    time.sleep(1.0)
    asked = time.time()
    pdf_cad.cancel_job(snap['job'])
    while snap['state'] in ('running', 'stopping'):
        time.sleep(0.1)
        snap = pdf_cad.job_status(snap['job'])
    assert time.time() - asked < 8, 'Stop waited for the whole page'
    assert snap['state'] == 'cancelled'
    assert snap['files'][0]['status'] == 'stopped'
    leftovers = [p.name for p in tmp_path.iterdir() if p.name != 'Scan.png']
    assert leftovers == []
    # the next run starts fresh helpers and works
    pdf = make_drawing(tmp_path / 'After.pdf', pages=1)
    snap = run(pdf_cad.list_inputs([str(pdf)])['files'], {})
    assert snap['state'] == 'done' and snap['files'][0]['status'] == 'done'


def test_preview_shows_the_whole_sheet_with_screen_thin_lines(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'appdata'))
    pdf = make_drawing(tmp_path / 'Sheet.pdf', pages=1)
    snap = run(pdf_cad.list_inputs([str(pdf)])['files'], {})
    dxf = snap['files'][0]['outputs'][0]
    shown = pdf_cad.preview_dxf(dxf)
    # the preview covers the page itself (not just the drawn lines), so it lines up with the original
    assert shown['width'] == pytest.approx(W * 25.4 / 72, rel=1e-3)
    assert shown['height'] == pytest.approx(H * 25.4 / 72, rel=1e-3)
    assert 'vector-effect: non-scaling-stroke' in shown['svg']
    again = pdf_cad.preview_dxf(dxf)   # second time from the cache
    assert again == shown
    page = pdf_cad.page_image(str(pdf), 1)
    assert page['image'].startswith('data:image/png;base64,')
    assert page['width'] / page['height'] == pytest.approx(W / H, rel=1e-2)


# ------------------------------------------------------------------ what the review found

def test_a_helper_that_stopped_while_idle_is_replaced(tmp_path):
    pdf_cad.warm_up()
    pool = pdf_cad._pools['drawn']
    time.sleep(2)
    for process in list(pool._processes.values()):
        process.terminate()
    deadline = time.time() + 20
    while not getattr(pool, '_broken', False) and time.time() < deadline:
        time.sleep(0.1)
    pdf = make_drawing(tmp_path / 'Plan.pdf', pages=2)
    snap = run(pdf_cad.list_inputs([str(pdf)])['files'], {})
    assert snap['state'] == 'done' and snap['pagesDone'] == 2 and snap['pagesFailed'] == 0


def test_a_helper_that_stops_mid_run_costs_no_pages(tmp_path):
    pdfs = [make_drawing(tmp_path / f'Sheet {n}.pdf', pages=3, label=f'S{n}') for n in range(4)]
    snap = pdf_cad.start_job(pdf_cad.list_inputs([str(p) for p in pdfs])['files'], {})
    started = time.time()
    while not any(f['status'] == 'converting' for f in snap['files']):
        assert time.time() - started < 120, 'no page started'
        time.sleep(0.05)
        snap = pdf_cad.job_status(snap['job'])
    victims = list(pdf_cad._pools['drawn']._processes.values())[:1]
    for process in victims:
        process.terminate()
    while snap['state'] in ('running', 'stopping'):
        assert time.time() - started < 300
        time.sleep(0.2)
        snap = pdf_cad.job_status(snap['job'])
    assert snap['state'] == 'done', snap['error']
    assert snap['pagesDone'] == 12 and snap['pagesFailed'] == 0
    assert not list(tmp_path.glob('*.part'))


def test_a_page_that_crashes_twice_on_its_own_is_the_one_that_fails():
    class F:
        def __init__(self, index):
            self.index = index
    bad, good = (F(0), 1, 'drawn'), (F(1), 1, 'drawn')
    lanes = pdf_cad._Lanes([], {'drawn': 2, 'scan': 1})
    assert lanes.crashed(bad, started=True) and lanes.crashed(good, started=True)
    handed = []
    lanes.feed({}, handed.append)
    assert handed == [bad], 'a page tried again runs alone'
    assert lanes.crashed(bad, started=True) is False, 'it crashed on its own: it is the one to blame'
    lanes.feed({}, handed.append)
    assert handed == [bad, good]
    # a page that never began is not blamed, but helpers that never start do not loop forever
    waiting = (F(2), 1, 'scan')
    assert all(lanes.crashed(waiting, started=False) for _ in range(3))
    assert lanes.crashed(waiting, started=False) is False


def test_stop_pressed_as_the_run_ends_does_not_leave_it_stopping(tmp_path):
    pdf = make_drawing(tmp_path / 'Plan.pdf')
    snap = run(pdf_cad.list_inputs([str(pdf)])['files'], {})
    assert snap['state'] == 'done'
    pdf_cad.cancel_job(snap['job'])
    assert pdf_cad.job_status(snap['job'])['state'] == 'done'


def test_a_picture_folder_never_lands_on_another_files_output_folder(tmp_path):
    from os.path import normcase
    reserved = {normcase(str(tmp_path / 'Plan images'))}
    assert pdf_cad.free_name(tmp_path, 'Plan', 1, reserved) == ('Plan (2)', True)
    # the case from the review: X/Plan.pdf, and Y/Plan images/detail.pdf, into one folder with subfolders kept
    (tmp_path / 'X').mkdir()
    (tmp_path / 'Y' / 'Plan images').mkdir(parents=True)
    make_drawing(tmp_path / 'X' / 'Plan.pdf')
    make_drawing(tmp_path / 'Y' / 'Plan images' / 'detail.pdf')
    out = tmp_path / 'out'
    files = pdf_cad.list_inputs([str(tmp_path / 'X' / 'Plan.pdf')])['files'] + \
        pdf_cad.list_inputs([str(tmp_path / 'Y')])['files']
    snap = run(files, {'output': {'mode': 'folder', 'folder': str(out), 'keepFolders': True}})
    outputs = sorted(o for f in snap['files'] for o in f['outputs'])
    assert outputs == sorted([str(out / 'Plan (2).dxf'), str(out / 'Plan images' / 'detail.dxf')])


def test_leftovers_of_unfinished_pages_go_and_the_users_files_stay(tmp_path):
    class F:
        folder, base, path = str(tmp_path), 'Plan', tmp_path / 'Plan.pdf'
    (tmp_path / 'Plan.dxf.part').write_text('half')
    pictures = tmp_path / 'Plan images'
    pictures.mkdir()
    (pictures / 'picture 1.png').write_bytes(b'x')
    pdf_cad._remove_unfinished(F, 1)
    assert not (tmp_path / 'Plan.dxf.part').exists() and not pictures.exists()
    pictures.mkdir()
    (pictures / 'picture 1.png').write_bytes(b'x')
    (pictures / 'my notes.txt').write_text('mine')
    pdf_cad._remove_unfinished(F, 1)
    assert (pictures / 'my notes.txt').is_file() and not (pictures / 'picture 1.png').exists()


def test_closing_mid_run_leaves_nothing_half_made(tmp_path):
    import numpy as np
    from PIL import Image
    sheet = np.full((3300, 4600), 255, np.uint8)
    for i in range(0, 4600, 37):
        sheet[200:3100, i:i + 3] = 0
    picture = tmp_path / 'Scan.png'
    Image.fromarray(sheet).save(picture)
    snap = pdf_cad.start_job(pdf_cad.list_inputs([str(picture)])['files'], {})
    started = time.time()
    while snap['files'][0]['status'] != 'converting':
        assert time.time() - started < 120
        time.sleep(0.1)
        snap = pdf_cad.job_status(snap['job'])
    time.sleep(1.0)
    pdf_cad.shutdown()
    assert [p.name for p in tmp_path.iterdir()] == ['Scan.png']
    assert not pdf_cad._helper_temp().exists()
    while pdf_cad.job_status(snap['job'])['state'] in ('running', 'stopping'):
        time.sleep(0.1)


def test_a_page_finished_just_before_stop_ended_its_helper_is_counted(tmp_path):
    from concurrent.futures import Future
    pdf = make_drawing(tmp_path / 'Plan.pdf', pages=2)
    job = pdf_cad._Job(pdf_cad.list_inputs([str(pdf)])['files'], pdf_cad.normalise_options({}))
    f = job.files[0]
    f.pages, f.works, f.scans, f.folder, f.base = 2, [0.1, 0.1], [False, False], str(tmp_path), 'Plan - {page}'
    finished, ended = Future(), Future()
    (tmp_path / 'Plan - 1.dxf').write_text('0\nEOF\n')
    finished.set_result({'page': 1, 'dxf': str(tmp_path / 'Plan - 1.dxf'), 'seconds': 1.0})
    (tmp_path / 'Plan - 2.dxf.part').write_text('half')
    pdf_cad._settle_ended(job, {finished: (f, 1, 'drawn', None), ended: (f, 2, 'drawn', None)})
    assert sorted(f.done) == [1]
    assert not (tmp_path / 'Plan - 2.dxf.part').exists()


def test_previews_of_one_drawing_at_the_same_moment_all_work(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'appdata'))
    pdf = make_drawing(tmp_path / 'Plan.pdf')
    run(pdf_cad.list_inputs([str(pdf)])['files'], {})
    with ThreadPoolExecutor(8) as pool:
        got = list(pool.map(lambda _: pdf_cad.preview_dxf(tmp_path / 'Plan.dxf'), range(16)))
    assert len({g['svg'] for g in got}) == 1
    cache = tmp_path / 'appdata' / 'FileFlow' / 'DXF previews'
    assert not list(cache.glob('*.tmp'))
    # a size file left empty by a crash is drawn again, not an error forever
    for meta in cache.glob('*.txt'):
        meta.write_text('')
    assert pdf_cad.preview_dxf(tmp_path / 'Plan.dxf')['svg'] == got[0]['svg']


def test_original_page_of_a_pdf_with_upload_junk_around_it(tmp_path):
    pdf = make_drawing(tmp_path / 'Plan.pdf')
    junk = tmp_path / 'Junk.pdf'
    junk.write_bytes(b'------WebKitFormBoundary\r\nContent-Type: application/pdf\r\n\r\n' + pdf.read_bytes()
                     + b'\r\n------WebKitFormBoundary--\r\n')
    got = pdf_cad.page_image(junk, 1)
    assert got['image'].startswith('data:image/png;base64,') and got['width'] > 100


def test_long_paths_get_their_own_message():
    exc = FileNotFoundError(2, 'No such file', 'C:\\' + 'x' * 260)
    assert 'too long' in pdf_cad.friendly_error(exc)
    assert 'appeared' in pdf_cad.friendly_error(FileExistsError(17, 'exists', 'a.dxf'))


def test_trying_again_makes_only_the_missing_pages_under_their_own_names(tmp_path):
    pdf = make_drawing(tmp_path / 'Set.pdf', pages=3)
    files = pdf_cad.list_inputs([str(pdf)])['files']
    run(files, {})
    (tmp_path / 'Set - 2.dxf').unlink()          # as if page 2 had failed
    kept = digest(tmp_path / 'Set - 1.dxf')
    snap = run([{**files[0], 'pages': [2]}], {})
    item = snap['files'][0]
    assert snap['state'] == 'done' and item['status'] == 'done' and item['pages'] == 1 and item['only'] == [2]
    assert item['outputs'] == [str(tmp_path / 'Set - 2.dxf')] and item['renamed'] is False
    assert digest(tmp_path / 'Set - 1.dxf') == kept
    assert snap['progress'] == 1.0 and snap['pagesTotal'] == 1


def test_a_run_put_away_is_not_offered_again(tmp_path):
    pdf = make_drawing(tmp_path / 'Plan.pdf')
    snap = run(pdf_cad.list_inputs([str(pdf)])['files'], {})
    assert pdf_cad.active_job()['job'] == snap['job']
    pdf_cad.dismiss_job('someone else')
    assert pdf_cad.active_job()['job'] == snap['job']
    pdf_cad.dismiss_job(snap['job'])
    assert pdf_cad.active_job() is None
    assert pdf_cad.job_status(snap['job'])['state'] == 'done'   # still there for anyone following it


def test_a_name_taken_during_the_run_is_never_replaced(tmp_path):
    from engine.cad import convert as cv
    part, out = tmp_path / 'Plan.dxf.part', tmp_path / 'Plan.dxf'
    part.write_text('new')
    out.write_text('someone else\'s')
    with pytest.raises(FileExistsError):
        cv._move_into_place(part, out)
    assert out.read_text() == 'someone else\'s'
    out.unlink()
    cv._move_into_place(part, out)
    assert out.read_text() == 'new' and not part.exists()


# ------------------------------------------------------------------ Arabic

ARABIC_SHEETS = Path(__file__).parent / 'fixtures' / 'cad'


@pytest.mark.parametrize('font', ['simplified', 'traditional'])
def test_arabic_title_block_comes_out_exactly_as_written(tmp_path, font):
    """A bilingual title block made with Edge from arabic_title_block_make.py: every Arabic and English line exact,
    in a font that kerns raa under alef (Simplified Arabic) and one that joins baa and alef into one glyph."""
    import json
    truth = json.loads((ARABIC_SHEETS / 'arabic_title_block_truth.json').read_text(encoding='utf-8'))
    pdf = ARABIC_SHEETS / f'arabic_title_block_{font}.pdf'
    snap = run(pdf_cad.list_inputs([str(pdf)])['files'], {'output': {'mode': 'folder', 'folder': str(tmp_path)}})
    texts = dxf_texts(snap['files'][0]['outputs'][0])
    assert sorted(texts) == sorted(truth)


def test_arabic_from_the_pdf_and_from_the_reader():
    from engine.cad import arabic
    # screen order with display forms (Persian-coded yeh, as many fonts name it) back to reading order
    assert arabic.from_pdf('٢٠٢٦/٠٣/١٥ ﺦﯾرﺎﺗﻟا') == 'التاريخ ٢٠٢٦/٠٣/١٥'
    assert arabic.from_pdf('CV-12 مﻛﺣﺗﻟا مﺎﻣﺻ') == 'صمام التحكم CV-12'
    assert arabic.from_pdf('(cid:12)ﺦﯾر') is None, 'hidden letters are read from the picture instead'
    # the reader's words: Arabic letters, or a number in Arabic digits; never a Latin number misread
    assert [arabic._arabic_word(w) for w in ('1:1١00', '١:١٠٠', 'مراجعة', '2', 'CV-12')] == [False, True, True, False, False]
