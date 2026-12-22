"""PDF to CAD: PDFs, scans and photos of drawings turned into DXF files, one per page.

The drawing engine is ReDraft's (engine/cad, copied in). This module is FileFlow's side of it:
which files to convert, where the DXF files go, a run in the background with progress per page,
a time estimate, stopping, and a result for every file.

- Pages drawn by CAD software go to helper processes side by side.
- Scanned pages and photos go to their own helper, which keeps the text reader loaded on the
  graphics card.
- No file is ever replaced: when a name is taken, the new DXF gets (2), (3)...
- Original files are only read, never changed.
"""
from __future__ import annotations

import math
import os
import shutil
import tempfile
import re
import secrets
import threading
import time
from collections import deque
from concurrent.futures import FIRST_COMPLETED, wait
from pathlib import Path

PDF_SUFFIX = '.pdf'
PICTURE_SUFFIXES = frozenset({'.jpg', '.jpeg', '.png', '.tif', '.tiff', '.bmp', '.webp'})
MAX_FILES = 2000
MAX_FILE_BYTES = 500 * 1024 * 1024
COLOURS = ('smart', 'black', 'white', 'pdf')
SCALES = ('paper', 'drawing', 'factor')
# First guesses at seconds per unit of planned work, before this PC's own speed is measured on the run.
DRAWN_SECONDS_PER_WORK = 18.0   # a typical drawn page plans at 0.06-0.2 units: one to four seconds
SCAN_SECONDS_PER_WORK = 9.0     # a scan plans at 1 + letters/1500 units: about 13 seconds with a graphics card
SCAN_HELPERS = int(os.environ.get('FILEFLOW_CAD_SCAN_HELPERS') or 1)   # scans and photos read side by side
STOP_GRACE = 8.0               # seconds Stop waits for pages already being converted
PICTURE_PIXELS = 400_000_000    # largest picture read: an A0 sheet scanned at about 500 dpi
CRASH_TRIES = 2                # a page whose helper stops unexpectedly is tried once more, on its own
DRAWN_THREADS = 2              # processor threads for each drawn-page helper (they read lettering on the processor)
PAGE_KEYS = ('polylines', 'circles', 'arcs', 'hatches', 'texts', 'pictures', 'unsure', 'comments', 'pen_marks',
             'scan_words', 'drawing_scale', 'title_data')


class CadError(Exception):
    """A problem to show to the user as it is."""


# ------------------------------------------------------------------ choosing files

def _entry(path: Path, root: Path | None):
    stat = path.stat()
    relative = str(path.relative_to(root).parent) if root else ''
    return {'path': str(path), 'name': path.name, 'folder': str(path.parent), 'bytes': stat.st_size,
            'root': str(root) if root else '', 'relative': '' if relative == '.' else relative,
            'kind': 'pdf' if path.suffix.lower() == PDF_SUFFIX else 'picture'}


def _wanted(path: Path) -> bool:
    suffix = path.suffix.lower()
    return suffix == PDF_SUFFIX or suffix in PICTURE_SUFFIXES


_DXF_PICTURE = re.compile(r'picture \d+\.png', re.IGNORECASE)


def _dxf_picture(path: Path) -> bool:
    folder = path.parent
    return (bool(_DXF_PICTURE.fullmatch(path.name)) and folder.name.endswith(' images')
            and (folder.parent / (folder.name[:-len(' images')] + '.dxf')).is_file())


def list_inputs(paths, recursive=True):
    """PDFs and pictures from the files and folders the user picked: {files, skipped, capped}."""
    seen, out, skipped = set(), [], 0
    for raw in paths or []:
        try:
            item = Path(str(raw)).resolve(strict=True)
        except (OSError, RuntimeError):
            skipped += 1
            continue
        if item.is_dir():
            walker = item.rglob('*') if recursive else item.glob('*')
            for child in walker:
                if len(out) >= MAX_FILES:
                    break
                try:
                    if not _wanted(child) or not child.is_file():
                        continue
                    parts = child.relative_to(item).parts[:-1]
                    if any(part.startswith('.') or part in ('$RECYCLE.BIN', 'node_modules') for part in parts):
                        continue
                    # pictures an earlier run wrote for a DXF ("<name> images/picture 1.png") are not drawings
                    if _dxf_picture(child):
                        continue
                    key = os.path.normcase(str(child))
                    if key not in seen:
                        seen.add(key)
                        out.append(_entry(child, item))
                except OSError:
                    skipped += 1
        elif _wanted(item):
            key = os.path.normcase(str(item))
            if key not in seen:
                seen.add(key)
                out.append(_entry(item, None))
        else:
            skipped += 1
    out.sort(key=lambda f: (f['root'] or '', f['path'].lower()))
    return {'files': out[:MAX_FILES], 'skipped': skipped, 'capped': len(out) >= MAX_FILES}


def friendly_error(exc) -> str:
    """What went wrong, in words a person can act on."""
    text = str(exc)
    low = text.lower()
    name = type(exc).__name__
    if isinstance(exc, CadError):
        return text
    if isinstance(exc, FileExistsError):
        return 'A file with this DXF\'s name appeared while it was being made, so nothing was replaced. Try the page again.'
    if isinstance(exc, FileNotFoundError) or 'no such file' in low:
        if len(str(getattr(exc, 'filename', '') or '')) >= 250:
            return 'The file\'s full path is too long for Windows. Move it to a shorter folder path and try again.'
        return 'The file could not be found. It may have been moved or deleted.'
    if isinstance(exc, PermissionError) or 'permission denied' in low or 'access is denied' in low:
        return 'FileFlow has no permission to read the file or to write the DXF there.'
    if 'password' in low or name in ('PDFPasswordIncorrect', 'PDFEncryptionError', 'PDFEncryptionWarning'):
        return 'The PDF is password-protected. Remove the password and try again.'
    if isinstance(exc, MemoryError):
        return 'The page is too large for the memory available. Close other programs and try again.'
    if name == 'BrokenProcessPool':
        return 'A helper process stopped unexpectedly. Try the file again.'
    if name in ('PDFSyntaxError', 'PdfiumError', 'UnidentifiedImageError') or 'damaged' in low or 'corrupt' in low:
        return 'The file is damaged or is not a PDF or picture FileFlow can read.'
    if 'no space left' in low or 'disk full' in low:
        return 'The disk is full. Free some space and try again.'
    return f'The page could not be converted ({name}).'


# ------------------------------------------------------------------ looking at files before a run

def inspect(paths):
    """Pages in each file and which of them are scans, for the file list and the time estimate."""
    from .cad import convert as cv
    out = {}
    for raw in paths or []:
        path = Path(str(raw))
        try:
            if not path.is_file():
                raise FileNotFoundError(str(path))
            with _pdf_lock():
                works, scans = cv.page_plan(path)
            out[str(path)] = {'pages': len(works), 'scanned': sum(1 for s in scans if s),
                              'estimate': round(_estimate(works, scans, cv.worker_count()), 1)}
        except Exception as exc:  # noqa: BLE001 - every failure becomes a message on that file
            out[str(path)] = {'error': friendly_error(exc)}
    return out


def _estimate(works, scans, workers):
    drawn = sum(w for w, s in zip(works, scans) if not s) * DRAWN_SECONDS_PER_WORK / max(workers, 1)
    scanned = sum(w for w, s in zip(works, scans) if s) * SCAN_SECONDS_PER_WORK
    return max(drawn, scanned) + min(drawn, scanned) * 0.15


# ------------------------------------------------------------------ names that are free

_UNSAFE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def _taken(folder: Path, base: str, pages, reserved: set) -> bool:
    for page in pages:
        stem = base.replace('{page}', str(page))
        for candidate in (folder / f'{stem}.dxf', folder / f'{stem} images'):
            if candidate.exists() or os.path.normcase(str(candidate)) in reserved:
                return True
    return False


def free_name(folder: Path, stem: str, pages: int, reserved: set, only=None):
    """A name pattern ({page} for the page number) whose DXF files and picture folders are all free.
    One page: '<name>.dxf'. More: '<name> - 1.dxf', '<name> - 2.dxf'... A taken name gets (2), (3)...
    only: the page numbers being made (all of them when None). reserved: names this run has given out
    already, and the folders its other files write into."""
    stem = _UNSAFE.sub('_', stem).strip(' .') or 'drawing'
    wanted = list(only) if only else list(range(1, pages + 1))
    number = 1
    while True:
        label = stem if number == 1 else f'{stem} ({number})'
        base = label if pages == 1 else f'{label} - {{page}}'
        if not _taken(folder, base, wanted, reserved):
            for page in wanted:
                page_stem = base.replace('{page}', str(page))
                reserved.add(os.path.normcase(str(folder / f'{page_stem}.dxf')))
                reserved.add(os.path.normcase(str(folder / f'{page_stem} images')))
            return base, number > 1
        number += 1


# ------------------------------------------------------------------ options

def normalise_options(options):
    options = dict(options or {})
    output = dict(options.get('output') or {})
    mode = 'folder' if output.get('mode') == 'folder' else 'beside'
    folder = str(output.get('folder') or '').strip()
    if mode == 'folder':
        if not folder:
            raise CadError('Choose the folder where the DXF files go.')
        target = Path(folder)
        try:
            target.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise CadError('That folder cannot be created. Pick another one.') from exc
        if not target.is_dir():
            raise CadError('Choose a folder for the DXF files.')
        folder = str(target.resolve())
    colours = options.get('colours') if options.get('colours') in COLOURS else 'smart'
    scale = options.get('scale') if options.get('scale') in SCALES else 'paper'
    factor = 1.0
    if scale == 'factor':
        try:
            factor = float(options.get('scaleFactor'))
        except (TypeError, ValueError):
            factor = float('nan')
        if not math.isfinite(factor) or not (1e-6 <= factor <= 1e6):
            raise CadError('Enter a scale number above 0, for example 100 for a 1:100 drawing.')
    return {
        'output': {'mode': mode, 'folder': folder if mode == 'folder' else '',
                   'keepFolders': output.get('keepFolders', True) is not False},
        'colours': colours, 'scale': scale, 'scaleFactor': factor,
        'readScans': options.get('readScans', True) is not False,
        'plottedLettering': options.get('plottedLettering', True) is not False,
        'notesAsParagraphs': bool(options.get('notesAsParagraphs')),
        'dimensionObjects': bool(options.get('dimensionObjects')),
        'symbolBlocks': bool(options.get('symbolBlocks')),
        'smallFiles': bool(options.get('smallFiles')),
        'readPen': bool(options.get('readPen')),
    }


def _apply_switches(opts):
    """The engine reads its switches from module settings; a run sets them once at its start."""
    from .cad import convert as cv
    from .cad import ocr_text, scan
    cv.LAYER_PROFILE = None
    cv.SYMBOL_BLOCKS = opts['symbolBlocks']
    cv.SMALL_FILES = opts['smallFiles']
    cv.NOTE_PARAGRAPHS = opts['notesAsParagraphs']
    cv.DIMENSION_OBJECTS = opts['dimensionObjects']
    ocr_text.STROKE_TEXT = opts['plottedLettering']
    scan.READ_PEN = opts['readPen']
    scan.CAREFUL_READ = False
    return cv._settings()


def _page_summary(stats):
    out = {key: stats[key] for key in PAGE_KEYS if isinstance(stats.get(key), (int, float, str)) and not isinstance(stats.get(key), bool)}
    out['page'] = int(stats.get('page') or 0)
    out['dxf'] = str(stats.get('dxf') or '')
    out['seconds'] = float(stats.get('seconds') or 0)
    out['scan'] = 'scan_words' in stats
    if isinstance(stats.get('layers'), dict):
        out['layers'] = len(stats['layers'])
    return out


# ------------------------------------------------------------------ runs

_jobs = {}
_jobs_lock = threading.Lock()
_active = {'job': None}


class _File:
    def __init__(self, index, entry):
        self.index = index
        self.path = Path(entry['path'])
        self.name = entry.get('name') or self.path.name
        self.relative = entry.get('relative') or ''
        self.kind = 'pdf' if self.path.suffix.lower() == PDF_SUFFIX else 'picture'
        # only these pages (a file tried again after some of its pages failed); all of them when empty
        self.only = sorted({int(n) for n in (entry.get('pages') or []) if str(n).isdigit() and int(n) > 0})
        self.numbers = []    # the page numbers this run makes
        self.pages = 0       # how many: len(numbers)
        self.works = []
        self.scans = []
        self.done = {}       # page number -> summary
        self.failed = {}     # page number -> message
        self.status = 'waiting'   # waiting, reading, converting, done, partial, failed, stopped
        self.error = ''
        self.folder = ''
        self.base = ''
        self.renamed = False
        self.started = None
        self.finished = None
        self.stamp = 0

    def view(self):
        outputs = [self.done[n]['dxf'] for n in sorted(self.done)]
        return {'index': self.index, 'path': str(self.path), 'name': self.name, 'kind': self.kind,
                'relative': self.relative, 'only': list(self.numbers) if self.only else [],
                'status': self.status, 'pages': self.pages, 'pagesDone': len(self.done), 'pagesFailed': len(self.failed),
                'scanned': sum(1 for s in self.scans if s), 'outputs': outputs, 'folder': self.folder,
                'renamed': self.renamed, 'error': self.error,
                'failures': [{'page': n, 'error': m} for n, m in sorted(self.failed.items())],
                'details': [self.done[n] for n in sorted(self.done)],
                'seconds': round(((self.finished or time.time()) - self.started), 1) if self.started else 0}


class _Job:
    def __init__(self, files, options):
        self.id = secrets.token_urlsafe(10)
        self.files = [_File(i, f) for i, f in enumerate(files)]
        self.options = options
        self.state = 'running'      # running, stopping, done, cancelled, failed
        self.phase = 'reading'      # reading, converting, finishing
        self.cancel = threading.Event()
        self.lock = threading.Lock()
        self.started = time.time()
        self.finished = None
        self.error = ''
        self.workers = 1
        self.version = 0
        # measured speed, seconds per unit of planned work
        self.rate = {'drawn': DRAWN_SECONDS_PER_WORK, 'scan': SCAN_SECONDS_PER_WORK}
        self.measured = {'drawn': [0.0, 0.0], 'scan': [0.0, 0.0]}
        self.current = None

    def touch(self, *files):
        """Something changed: the run's version goes up, and with it the stamp of each file that changed."""
        self.version += 1
        for f in files:
            f.stamp = self.version

    def _remaining(self):
        drawn = scan = 0.0
        for f in self.files:
            if f.status in ('failed', 'stopped'):
                continue
            for number in f.numbers:
                work, is_scan = f.works[number - 1], f.scans[number - 1]
                if number in f.done or number in f.failed:
                    continue
                if is_scan and self.options['readScans'] or f.kind == 'picture':
                    scan += work
                else:
                    drawn += work
        return drawn, scan

    def eta(self):
        if self.phase == 'reading':
            return None
        drawn, scan = self._remaining()
        a = drawn * self.rate['drawn'] / max(self.workers, 1)
        b = scan * self.rate['scan']
        return round(max(a, b) + min(a, b) * 0.15, 1)

    def learn(self, kind, work, seconds):
        total = self.measured[kind]
        total[0] += max(work, 1e-3)
        total[1] += max(seconds, 0.0)
        if total[0] >= 0.05:
            self.rate[kind] = total[1] / total[0]

    def snapshot(self, since=None):
        """The run as it stands. With since (a version seen before), files lists only the files changed after it."""
        with self.lock:
            if since is not None and since > self.version:
                since = None   # a version from another run
            files = [f.view() for f in self.files if since is None or f.stamp > since]
            pages_total = sum(f.pages for f in self.files)
            pages_done = sum(len(f.done) for f in self.files)
            pages_failed = sum(len(f.failed) for f in self.files)
            counts = {s: sum(1 for f in self.files if f.status == s) for s in ('done', 'partial', 'failed', 'stopped', 'waiting')}
            work_total = sum(f.works[n - 1] for f in self.files for n in f.numbers) or 1.0
            work_done = sum(f.works[n - 1] for f in self.files for n in f.numbers if n in f.done or n in f.failed)
            return {
                'job': self.id, 'state': self.state, 'phase': self.phase, 'version': self.version,
                'files': files, 'changedOnly': since is not None, 'total': len(self.files),
                'filesRead': sum(1 for f in self.files if f.pages or f.status == 'failed'), 'pagesTotal': pages_total, 'pagesDone': pages_done,
                'pagesFailed': pages_failed, 'counts': counts,
                'progress': round(min(1.0, work_done / work_total) if self.phase != 'reading' else 0.0, 4),
                'eta': self.eta() if self.state in ('running', 'stopping') else None,
                'elapsed': round((self.finished or time.time()) - self.started, 1),
                'current': self.current, 'workers': self.workers, 'error': self.error,
                'output': self.options['output'],
                'options': {k: v for k, v in self.options.items() if k != 'output'},
                'dxfs': sum(len(f.done) for f in self.files),
            }


def start_job(files, options):
    files = [f for f in (files or []) if isinstance(f, dict) and f.get('path')]
    if not files:
        raise CadError('Add some PDFs or pictures first.')
    if len(files) > MAX_FILES:
        raise CadError(f'Please convert at most {MAX_FILES} files at a time.')
    opts = normalise_options(options)
    with _jobs_lock:
        running = _active['job']
        if running is not None and running.state in ('running', 'stopping'):
            raise CadError('A conversion is already running. Wait for it to finish or stop it first.')
        job = _Job(files, opts)
        _jobs[job.id] = job
        _active['job'] = job
        for old in [k for k, v in _jobs.items() if v.state not in ('running', 'stopping') and time.time() - (v.finished or 0) > 3600]:
            _jobs.pop(old, None)
    threading.Thread(target=_run_job, args=(job,), daemon=True, name='pdf-cad').start()
    return job.snapshot()


def job_status(job_id, since=None):
    """since: the version of the last snapshot seen; then only files that changed after it are listed."""
    with _jobs_lock:
        job = _jobs.get(job_id)
    if job is None:
        raise CadError('That conversion is no longer available.')
    try:
        since = int(since) if since is not None else None
    except (TypeError, ValueError):
        since = None
    return job.snapshot(since)


def cancel_job(job_id):
    with _jobs_lock:
        job = _jobs.get(job_id)
    if job is not None:
        with job.lock:
            # checked and changed together: the run may be ending at this very moment
            if job.state == 'running':
                job.cancel.set()
                job.state = 'stopping'
                job.touch()
    return True


def dismiss_job(job_id):
    """The user put a finished run away ("Convert more"): it is no longer offered when the page opens."""
    with _jobs_lock:
        job = _active['job']
        if job is not None and job.id == job_id and job.state not in ('running', 'stopping'):
            _active['job'] = None
    return True


def active_job():
    with _jobs_lock:
        job = _active['job']
    return job.snapshot() if job is not None else None


def _out_folder(job, f: _File) -> Path:
    out = job.options['output']
    if out['mode'] == 'folder':
        folder = Path(out['folder'])
        if out['keepFolders'] and f.relative:
            folder = folder / f.relative
        return folder
    return f.path.parent


def _pdf_lock():
    """FileFlow's lock for the PDF library in this process (search, previews and the PDF Editor share it)."""
    from .search.pdf_text import PDFIUM_LOCK
    return PDFIUM_LOCK


def _plan(job):
    """Pages and their kind for every file, and a free name for its DXF files."""
    from .cad import convert as cv
    # the folders this run writes into count as taken names: a picture folder ("<name> images")
    # must never be the folder another file's DXF goes to
    reserved = {os.path.normcase(str(_out_folder(job, f))) for f in job.files}
    for f in job.files:
        if job.cancel.is_set():
            break
        with job.lock:
            f.status = 'reading'
            job.current = {'file': f.index, 'name': f.name}
            job.touch(f)
        try:
            if not f.path.is_file():
                raise FileNotFoundError(str(f.path))
            if f.path.stat().st_size > MAX_FILE_BYTES:
                raise CadError('The file is over 500 MB, which is more than FileFlow converts.')
            with _pdf_lock():
                works, scans = cv.page_plan(f.path)
                pages = cv.page_count(f.path)
            if len(works) != pages:
                works, scans = [0.1] * pages, [False] * pages
            if not pages:
                raise CadError('The file has no pages.')
            numbers = [n for n in f.only if n <= pages] if f.only else list(range(1, pages + 1))
            if not numbers:
                raise CadError('The file no longer has the pages to convert again.')
            folder = _out_folder(job, f)
            folder.mkdir(parents=True, exist_ok=True)
            base, renamed = free_name(folder, f.path.stem, pages, reserved, only=numbers if f.only else None)
            with job.lock:
                f.numbers, f.pages, f.works, f.scans = numbers, len(numbers), list(works), list(scans)
                f.folder, f.base, f.renamed = str(folder), base, renamed
                f.status = 'waiting'
                job.touch(f)
        except Exception as exc:  # noqa: BLE001
            with job.lock:
                f.status, f.error = 'failed', friendly_error(exc)
                f.finished = time.time()
                job.touch(f)


# ------------------------------------------------------------------ helper processes

_pools = {'drawn': None, 'drawn_size': 0, 'scan': None}
_pools_lock = threading.Lock()


def _helper_temp() -> Path:
    """This FileFlow's own folder for the helpers' temporary files (a mended copy of a damaged PDF), so what an
    ended helper leaves there can be removed without touching anything else's temporary files."""
    return Path(tempfile.gettempdir()) / 'FileFlow CAD' / str(os.getpid())


def _helper_setup(threads, gpu=True, temp=None):
    """Runs first in every helper process, before the drawing libraries load: each helper uses only its share of
    the processor (many helpers that each start a thread per core only slow each other down), and runs below
    normal priority so FileFlow's window stays smooth during a big conversion."""
    threads = str(max(1, int(threads)))
    for name in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS', 'FILEFLOW_CAD_THREADS'):
        os.environ[name] = threads
    os.environ['FILEFLOW_CAD_GPU'] = '1' if gpu else '0'
    if temp:
        try:
            os.makedirs(temp, exist_ok=True)
            os.environ['TMP'] = os.environ['TEMP'] = temp
            tempfile.tempdir = temp
        except OSError:
            pass
    try:
        from PIL import Image
        Image.MAX_IMAGE_PIXELS = PICTURE_PIXELS   # big scans (A0 at 400 dpi) are drawings, not decompression bombs
    except Exception:  # noqa: BLE001
        pass
    try:
        import cv2
        cv2.setNumThreads(int(threads))
    except Exception:  # noqa: BLE001
        pass
    if os.name == 'nt':
        try:
            import ctypes
            BELOW_NORMAL_PRIORITY_CLASS = 0x4000
            ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), BELOW_NORMAL_PRIORITY_CLASS)
        except Exception:  # noqa: BLE001
            pass


def scan_threads():
    """Processor threads for the scan helper, which shares the PC with the drawn-page helpers."""
    return max(2, min(6, (os.cpu_count() or 4) // 2))


def _warm_up():
    """Run in a helper: load the engine once, so the first page does not wait for it."""
    from .cad import convert  # noqa: F401
    return os.getpid()


def _usable(pool):
    return pool is not None and not getattr(pool, '_broken', False) and not getattr(pool, '_shutdown_thread', False)


def _pool(kind, size=1):
    """The helper processes for drawn pages or for scans; a pool whose helper stopped is replaced."""
    from concurrent.futures import ProcessPoolExecutor
    with _pools_lock:
        if not _pools['drawn'] and not _pools['scan']:
            _sweep_temp()
        temp = str(_helper_temp())
        if kind == 'drawn':
            if not _usable(_pools['drawn']) or _pools['drawn_size'] != size:
                if _pools['drawn'] is not None:
                    _pools['drawn'].shutdown(wait=False, cancel_futures=True)
                _pools['drawn'] = ProcessPoolExecutor(max_workers=size, initializer=_helper_setup,
                                                      initargs=(DRAWN_THREADS, False, temp))
                _pools['drawn_size'] = size
            return _pools['drawn']
        # scans and photos: their own helper, which keeps the text reader loaded on the graphics card between pages
        if not _usable(_pools['scan']):
            if _pools['scan'] is not None:
                _pools['scan'].shutdown(wait=False, cancel_futures=True)
            _pools['scan'] = ProcessPoolExecutor(max_workers=SCAN_HELPERS, initializer=_helper_setup,
                                                 initargs=(scan_threads(), True, temp))
        return _pools['scan']


def _submit(kind, size, fn, *args):
    """Hands a task to a helper pool; a pool that broke while idle is replaced once."""
    from concurrent.futures.process import BrokenProcessPool
    for attempt in (1, 2):
        pool = _pool(kind, size)
        try:
            return pool.submit(fn, *args), pool
        except (BrokenProcessPool, RuntimeError):
            if attempt == 2:
                raise
            _broken(kind, pool)


def warm_up():
    """Start the helper processes in the background when the PDF to CAD page opens."""
    from .cad import convert as cv
    try:
        size = cv.worker_count()
        for _ in range(size):
            _submit('drawn', size, _warm_up)
    except Exception:  # noqa: BLE001 - warming up is only a head start
        pass
    return {'workers': cv.worker_count()}


def _broken(pool_kind, pool=None):
    """A helper stopped unexpectedly: that pool is put away and the next task starts a fresh one."""
    with _pools_lock:
        current = _pools[pool_kind]
        if current is None or (pool is not None and current is not pool):
            return   # already replaced
        processes = list((getattr(current, '_processes', None) or {}).values())
        current.shutdown(wait=False, cancel_futures=True)
        _pools[pool_kind] = None
        if pool_kind == 'drawn':
            _pools['drawn_size'] = 0
    for process in processes:
        try:
            process.terminate()
        except Exception:  # noqa: BLE001
            pass


def shutdown():
    """Stops a run and ends the helper processes (FileFlow is closing). What the ended pages leave behind is removed."""
    with _jobs_lock:
        job = _active['job']
    if job is not None and job.state in ('running', 'stopping'):
        job.cancel.set()
    _end_helpers()
    if job is not None:
        _tidy_unfinished(job)


def _end_helpers():
    """Ends every helper process now; the next run starts fresh ones."""
    with _pools_lock:
        pools = [p for p in (_pools['drawn'], _pools['scan']) if p is not None]
        _pools.update(drawn=None, drawn_size=0, scan=None)
    ended = []
    for pool in pools:
        processes = list((getattr(pool, '_processes', None) or {}).values())
        pool.shutdown(wait=False, cancel_futures=True)
        for process in processes:
            try:
                process.terminate()
                ended.append(process)
            except Exception:  # noqa: BLE001
                pass
    for process in ended:
        try:
            process.join(timeout=3)
        except Exception:  # noqa: BLE001
            pass
    shutil.rmtree(_helper_temp(), ignore_errors=True)


def _sweep_temp():
    """Temporary folders a FileFlow that closed without tidying up left behind (a day old or more)."""
    root = _helper_temp().parent
    try:
        for folder in root.iterdir():
            if folder.name != str(os.getpid()) and time.time() - folder.stat().st_mtime > 86400:
                shutil.rmtree(folder, ignore_errors=True)
    except OSError:
        pass


_PICTURE_FILE = re.compile(r'picture \d+\.png', re.IGNORECASE)


def _remove_unfinished(f, number):
    """What a page ended in the middle leaves behind: the half-written DXF, and the pictures written for it.
    Both names were free when the run started; only files this run writes are removed."""
    from .cad import convert as cv
    try:
        out = Path(f.folder) / cv.output_name(f.path, number, f.base)
        part = Path(str(out) + '.part')
        if part.exists():
            part.unlink()
        pictures = out.with_name(out.stem + ' images')
        if not out.exists() and pictures.is_dir():
            for item in pictures.iterdir():
                if item.is_file() and _PICTURE_FILE.fullmatch(item.name):
                    item.unlink()
            try:
                pictures.rmdir()   # only when nothing else is in it
            except OSError:
                pass
    except Exception:  # noqa: BLE001 - tidying up is best effort
        pass


def _tidy_unfinished(job):
    """Every page of the run that did not finish: its leftovers are removed."""
    with job.lock:
        pages = [(f, n) for f in job.files if f.folder and f.base
                 for n in f.numbers if n not in f.done]
    for f, number in pages:
        _remove_unfinished(f, number)


# ------------------------------------------------------------------ the run

def _record(job, f: _File, stats, work, kind):
    summary = _page_summary(stats)
    with job.lock:
        f.done[summary['page']] = summary
        f.failed.pop(summary['page'], None)
        job.learn(kind, work, summary['seconds'])
        _close_file(f)
        job.touch(f)


def _fail(job, f: _File, number, exc):
    with job.lock:
        f.failed[number] = friendly_error(exc)
        _close_file(f)
        job.touch(f)


def _close_file(f: _File):
    if len(f.done) + len(f.failed) >= f.pages and f.status not in ('failed', 'stopped'):
        f.status = 'done' if not f.failed else ('partial' if f.done else 'failed')
        if f.status == 'failed' and not f.error:
            f.error = next(iter(f.failed.values()), 'The file could not be converted.')
        f.finished = time.time()


class _Lanes:
    """Pages waiting for a helper. Only a few more than there are helpers are handed out at a time, so when a
    helper stops unexpectedly only the pages it was working on are affected. Those are tried once more, each on
    its own at the end, so the page that caused it is found and the others still convert."""

    def __init__(self, tasks, sizes):
        self.waiting = {'drawn': deque(), 'scan': deque()}
        self.again = {'drawn': deque(), 'scan': deque()}
        self.sizes = sizes
        self.tries = {}
        self.unstarted = {}
        for task in tasks:
            self.waiting[task[2]].append(task)

    def empty(self):
        return not any(self.waiting.values()) and not any(self.again.values())

    def clear(self):
        for lane in (*self.waiting.values(), *self.again.values()):
            lane.clear()

    def feed(self, futures, submit):
        for kind in ('drawn', 'scan'):
            busy = sum(1 for _f, _n, k, _p in futures.values() if k == kind)
            limit = self.sizes[kind] + 2
            while self.waiting[kind] and busy < limit:
                submit(self.waiting[kind].popleft())
                busy += 1
            if not self.waiting[kind] and not busy and self.again[kind]:
                submit(self.again[kind].popleft())   # alone, so a page that crashes again is the one to blame

    def crashed(self, task, started):
        """A page whose helper stopped: back in line, or failed when it already crashed on its own."""
        key = (task[0].index, task[1])
        if not started:
            # it had not begun: nothing against it, unless helpers keep stopping before any page starts
            self.unstarted[key] = self.unstarted.get(key, 0) + 1
            if self.unstarted[key] > 3:
                return False
            self.waiting[task[2]].appendleft(task)
            return True
        self.tries[key] = self.tries.get(key, 0) + 1
        if self.tries[key] >= CRASH_TRIES:
            return False
        self.again[task[2]].append(task)
        return True


def _run_job(job):
    from .cad import convert as cv
    futures = {}    # future -> (file, page, 'drawn' or 'scan', pool)
    failure = None
    try:
        settings = _apply_switches(job.options)
        _plan(job)
        with job.lock:
            job.phase = 'converting'
            job.current = None
            job.touch()
        base = {'read_scans': job.options['readScans'], 'colours': job.options['colours'],
                'scale': job.options['scale'], 'scale_factor': job.options['scaleFactor']}
        tasks = []   # (file, page, 'drawn' or 'scan')
        for f in job.files:
            if f.status == 'failed' or not f.pages:
                continue
            for number in f.numbers:
                scanned = f.kind == 'picture' or (f.scans[number - 1] and job.options['readScans'])
                tasks.append((f, number, 'scan' if scanned else 'drawn'))
        # the heaviest drawn pages start first, so one big sheet does not leave the other helpers idle at the end
        tasks.sort(key=lambda t: -(t[0].works[t[1] - 1] if t[2] == 'drawn' and t[1] - 1 < len(t[0].works) else 0))
        drawn = sum(1 for t in tasks if t[2] == 'drawn')
        size = cv.worker_count()
        job.workers = max(1, min(size, drawn))
        lanes = _Lanes(tasks, {'drawn': job.workers, 'scan': SCAN_HELPERS})
        started = set()

        def submit(task):
            f, number, kind = task
            future, pool = _submit(kind, size, cv._page_job, str(f.path), f.folder, number,
                                   {**base, 'name': f.base}, settings)
            futures[future] = (f, number, kind, pool)

        stop_asked = None
        while True:
            if job.cancel.is_set():
                lanes.clear()
                stop_asked = stop_asked or time.monotonic()
                for future in list(futures):
                    if future.cancel():
                        futures.pop(future)
                # pages already being converted get a few seconds to finish; then their helpers are ended,
                # so Stop never keeps someone waiting for a long page (a half-written DXF is never left behind)
                if futures and time.monotonic() - stop_asked > STOP_GRACE:
                    _end_helpers()
                    _settle_ended(job, futures)
                    futures.clear()
            else:
                lanes.feed(futures, submit)
            if not futures:
                if job.cancel.is_set() or lanes.empty():
                    break
                continue
            _collect(job, futures, lanes, started)
    except Exception as exc:  # noqa: BLE001 - safety net: the run ends with a message, never silently
        failure = exc
        job.cancel.set()
        for future in list(futures):
            future.cancel()
        if any(not future.done() for future in futures):
            _end_helpers()
        _settle_ended(job, futures)
    finally:
        with job.lock:
            job.phase = 'finishing'
            for f in job.files:
                if f.status in ('waiting', 'reading', 'converting'):
                    if f.pages and len(f.done) + len(f.failed) >= f.pages:
                        _close_file(f)
                    else:
                        f.status = 'stopped'
                        f.finished = f.finished or time.time()
            if failure is not None:
                job.state = 'failed'
                job.error = f'The conversion stopped: {friendly_error(failure)}'
            else:
                job.state = 'cancelled' if job.cancel.is_set() else 'done'
            job.current = None
            job.finished = time.time()
            job.touch(*job.files)


def _settle_ended(job, futures):
    """Pages whose helpers were just ended: one that finished in the meantime is counted (its DXF is there),
    the rest leave nothing behind."""
    for future, (f, number, kind, _pool) in list(futures.items()):
        stats = None
        if future.done() and not future.cancelled():
            try:
                stats = future.result(timeout=0)
            except Exception:  # noqa: BLE001
                stats = None
        if not stats:
            out = Path(f.folder) / _output_name(f, number)
            if out.is_file():
                stats = {'page': number, 'dxf': str(out), 'seconds': 0.0}
        if stats:
            _record(job, f, stats, f.works[number - 1] if number - 1 < len(f.works) else 0.1, kind)
        else:
            _remove_unfinished(f, number)


def _output_name(f, number):
    from .cad import convert as cv
    return cv.output_name(f.path, number, f.base)


def _collect(job, futures, lanes, started):
    from concurrent.futures.process import BrokenProcessPool
    ready, _pending = wait(list(futures), timeout=0.25, return_when=FIRST_COMPLETED)
    with job.lock:
        # A helper pool hands out one task more than it has helpers, and that task already counts as
        # running: only the first ones in line (as many as there are helpers) are really being converted.
        room = {'drawn': max(1, job.workers), 'scan': SCAN_HELPERS}
        for future in futures:
            if future in ready or not future.running():
                continue
            f, _number, kind, _pool = futures[future]
            room[kind] -= 1
            if room[kind] >= 0:
                started.add(future)
                if f.status == 'waiting':
                    f.status = 'converting'
                    f.started = f.started or time.time()
                    job.touch(f)
    for future in ready:
        f, number, kind, pool = futures.pop(future)
        if future.cancelled():
            continue
        work = f.works[number - 1] if number - 1 < len(f.works) else 0.1
        try:
            stats = future.result()
            if not stats:
                raise CadError('The page gave no drawing.')
            with job.lock:
                f.started = f.started or time.time()
            _record(job, f, stats, work, kind)
        except BrokenProcessPool as exc:
            _broken(kind, pool)
            out = Path(f.folder) / _output_name(f, number)
            if out.is_file():
                # the helper stopped after the DXF was saved: the page is done
                _record(job, f, {'page': number, 'dxf': str(out), 'seconds': 0.0}, work, kind)
            else:
                _remove_unfinished(f, number)
                if job.cancel.is_set() or not lanes.crashed((f, number, kind), future in started):
                    _fail(job, f, number, exc)
        except Exception as exc:  # noqa: BLE001
            _fail(job, f, number, exc)
        started.discard(future)


# ------------------------------------------------------------------ previews

PREVIEW_PAGE_PX = 2600   # long side of the original page in the preview: sharp to about 400% zoom


def _preview_cache():
    base = os.environ.get('LOCALAPPDATA') or os.path.join(os.path.expanduser('~'), '.cache')
    folder = Path(base) / 'FileFlow' / 'DXF previews'
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def preview_dxf(path):
    """A finished DXF drawn as SVG for the result preview: {svg, width, height} (width/height in drawing units)."""
    import hashlib

    import ezdxf
    from ezdxf import bbox
    from ezdxf.addons.drawing import Frontend, RenderContext, config, layout, svg
    from ezdxf.math import BoundingBox2d

    from .cad.images import svg_images
    src = Path(str(path))
    if src.suffix.lower() != '.dxf' or not src.is_file():
        raise CadError('That DXF file could not be found. It may have been moved or deleted.')
    stat = src.stat()
    key = hashlib.sha1(f'5|{src.resolve()}|{stat.st_mtime_ns}|{stat.st_size}'.encode()).hexdigest()
    cache = _preview_cache()
    cached = cache / f'{key}.svg'
    meta = cache / f'{key}.txt'
    try:
        width, height = (float(v) for v in meta.read_text().split())
        return {'svg': cached.read_text(encoding='utf-8'), 'width': width, 'height': height}
    except (OSError, ValueError):
        pass   # not drawn yet, being drawn by another call, or a cache file that went missing: draw it
    doc = ezdxf.readfile(src)
    msp = doc.modelspace()
    backend = svg.SVGBackend()
    ext = bbox.extents(msp, fast=True)
    sheet = _sheet_box(doc, ext)
    if sheet is not None:
        # the whole sheet, exactly as the original page is shown, so the two sides line up when zoomed
        x0, y0, x1, y1 = sheet
        margin = 0
    elif ext.has_data:
        x0, y0, x1, y1 = ext.extmin.x, ext.extmin.y, ext.extmax.x, ext.extmax.y
        margin = 4
    else:
        x0, y0, x1, y1, margin = 0.0, 0.0, 1.0, 1.0, 4
    w, h = max(x1 - x0, 1e-9), max(y1 - y0, 1e-9)
    cfg = config.Configuration(background_policy=config.BackgroundPolicy.WHITE,
                               color_policy=config.ColorPolicy.BLACK,
                               lineweight_scaling=1000 / w)
    Frontend(RenderContext(doc), backend, config=cfg).draw_layout(msp)
    page = layout.Page(1000, max(1000 * h / w, 1), layout.Units.mm, margins=layout.Margins.all(margin))
    text = backend.get_string(page, settings=layout.Settings(fit_page=True),
                              render_box=BoundingBox2d([(x0, y0), (x1, y1)]))
    place = backend.transformation_matrix

    def to_page(x, y):
        q = place.transform((x, y, 0))
        return q.x, q.y

    text = _screen_lines(text)
    pictures = svg_images(doc, to_page)
    if pictures:
        cut = text.find('/>', text.find('<rect')) + 2
        text = text[:cut] + pictures + text[cut:]
    # the picture first, then its size: a cache entry counts once its size file is there. Each call writes
    # under its own temporary name, so two previews of one DXF at the same moment never clash
    try:
        _write_atomic(cached, text)
        _write_atomic(meta, f'{w!r} {h!r}')
        _trim_cache(cache)
    except OSError:
        pass   # a preview that cannot be cached is still shown
    return {'svg': text, 'width': w, 'height': h}


PREVIEW_CACHE_ENTRIES = 200


def _write_atomic(target: Path, text: str):
    handle, temp = tempfile.mkstemp(dir=target.parent, prefix=target.stem[:12] + '.', suffix='.tmp')
    try:
        with os.fdopen(handle, 'w', encoding='utf-8') as out:
            out.write(text)
        os.replace(temp, target)
    except OSError:
        try:
            os.unlink(temp)
        except OSError:
            pass
        raise


def _trim_cache(cache: Path):
    """Keeps the newest previews; temporary files a closed FileFlow left behind go too."""
    def age(p):
        try:
            return p.stat().st_mtime
        except OSError:
            return 0.0
    entries = sorted(cache.glob('*.svg'), key=age, reverse=True)
    for old in entries[PREVIEW_CACHE_ENTRIES:]:
        for leftover in (old.with_suffix('.txt'), old):
            try:
                leftover.unlink()
            except OSError:
                pass
    for temp in cache.glob('*.tmp'):
        if time.time() - age(temp) > 3600:
            try:
                temp.unlink()
            except OSError:
                pass


def _sheet_box(doc, ext):
    """The sheet the page was drawn on, in drawing units, from what the conversion wrote into the DXF
    (page size in points and the size factor), when the drawing sits on it. None otherwise."""
    try:
        value = next((v for k, v in doc.header.custom_vars if k == 'REDRAFT_PAGE'), None)
        if value is None or not ext.has_data:
            return None
        width, height, _rotation, factor = (float(n) for n in value.split()[:4])
        unit = 25.4 / 72 * (factor or 1.0)
        for w, h in ((width * unit, height * unit), (height * unit, width * unit)):
            inside_x = min(ext.extmax.x, w) - max(ext.extmin.x, 0)
            inside_y = min(ext.extmax.y, h) - max(ext.extmin.y, 0)
            if w > 0 and h > 0 and inside_x > 0.9 * ext.size.x and inside_y > 0.9 * ext.size.y:
                return 0.0, 0.0, w, h
    except (StopIteration, ValueError, TypeError):
        return None
    return None


def _screen_lines(text):
    """Lines keep the same thickness on screen at every zoom, as in a CAD program: the thinnest pen is drawn
    a little under a screen pixel wide and heavier pens up to about one and a half. Drawn at paper thickness
    they would be a fraction of a pixel when the whole sheet is in view, and look broken or dotted."""
    found = [float(n) for n in re.findall(r'stroke-width: ([0-9.]+);', text)]
    found = [n for n in found if n > 0]
    if not found:
        return text
    thinnest = min(found)

    def screen(match):
        pixels = min(1.4, 0.6 + 0.25 * math.log2(max(float(match.group(1)), thinnest) / thinnest))
        return f'stroke-width: {pixels:.2f}px; vector-effect: non-scaling-stroke;'
    return re.sub(r'stroke-width: ([0-9.]+);', screen, text)


def page_image(path, page=1):
    """The original page (PDF) or picture as a PNG data URL, for comparing with the DXF."""
    import base64
    import io

    from PIL import Image
    src = Path(str(path))
    if not src.is_file():
        raise CadError('The original file could not be found. It may have been moved or deleted.')
    page = max(1, int(page or 1))
    if src.suffix.lower() in PICTURE_SUFFIXES:
        limit, Image.MAX_IMAGE_PIXELS = Image.MAX_IMAGE_PIXELS, max(Image.MAX_IMAGE_PIXELS or 0, PICTURE_PIXELS)
        try:
            frame = _picture_frame(src, page)
        finally:
            Image.MAX_IMAGE_PIXELS = limit
        if frame is None:
            raise CadError('That picture has no such page.')
        frame.thumbnail((PREVIEW_PAGE_PX, PREVIEW_PAGE_PX))
        pil = frame
    else:
        pil = _pdf_page_image(src, page)
    buffer = io.BytesIO()
    pil.save(buffer, format='PNG', optimize=False)
    return {'image': 'data:image/png;base64,' + base64.b64encode(buffer.getvalue()).decode('ascii'),
            'width': pil.width, 'height': pil.height}


def _picture_frame(src, page):
    from PIL import Image, ImageSequence
    with Image.open(src) as im:
        for number, frame in enumerate(ImageSequence.Iterator(im), 1):
            if number == page:
                frame.draft('RGB', (PREVIEW_PAGE_PX, PREVIEW_PAGE_PX))   # JPEGs decode at a smaller size: faster
                return frame.convert('RGB')
    return None


def _pdf_page_image(src, page):
    import pypdfium2 as pdfium

    from .cad import convert as cv

    def render(path):
        with _pdf_lock():
            doc = pdfium.PdfDocument(str(path))
            try:
                if page > len(doc):
                    raise CadError('That PDF has no such page.')
                p = doc[page - 1]
                w, h = p.get_size()
                pil = p.render(scale=PREVIEW_PAGE_PX / max(w, h, 1), draw_annots=True).to_pil().convert('RGB')
                p.close()
                return pil
            finally:
                doc.close()
    try:
        return render(src)
    except pdfium.PdfiumError:
        # the same mended copy the conversion reads: web-upload junk around the PDF, or a damaged file
        with cv.readable(src) as mended:
            return render(mended)
