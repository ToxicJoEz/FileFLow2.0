"""PDF to CAD activity: what a finished conversion leaves behind, in two shapes that never mix.

- `cad_config` and `cad_diagnostics`: closed vocabulary only (names from log_contract and numbers).
  This is what may go to the admin logs in the cloud: never file names, paths, folder names,
  text read from the drawings or the messages shown to the user.
- `cad_history`: the details the user would want to look back on (which files, where the DXF
  files went, what failed and why). It only ever goes into the encrypted local history.

Both read the snapshot engine/pdf_cad.py gives for a finished run. Nothing here reads files or
touches the network.
"""
import re

from .log_contract import CAD_COLOURS, CAD_OPTIONS, CAD_SCALES, EXCEPTIONS

MAX_FILES = 50          # files listed per conversion (local history only); problem files are kept first
MAX_OUTPUTS = 20        # DXF paths kept per file; the count of all of them is kept as well
MAX_FAILURES = 10       # failed pages listed per file
MAX_PATH = 2000
MAX_MESSAGE = 200


def _count(value):
    try:
        return max(0, min(1_000_000_000, int(value)))
    except (TypeError, ValueError, OverflowError):
        return 0


def _seconds(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    return round(number, 1) if 0 <= number < 1e9 else 0.0


def _milliseconds(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0
    return round(number) if 0 <= number < 1e12 else 0


def _short(text, limit=MAX_MESSAGE):
    text = ' '.join(str(text or '').split())
    return text if len(text) <= limit else text[:limit - 1] + '…'


def _path(value):
    return str(value or '')[:MAX_PATH]


def _dict(value):
    return value if isinstance(value, dict) else {}


def _choice(value, allowed, default):
    return value if isinstance(value, str) and value in allowed else default


def _files(snapshot):
    return [f for f in snapshot.get('files') or [] if isinstance(f, dict)]


def _details(file):
    return [d for d in file.get('details') or [] if isinstance(d, dict)]


# ------------------------------------------------------------------ diagnostics (closed vocabulary)

def cad_config(snapshot):
    """The settings of a run, as fixed names only (no folder, no scale number)."""
    snapshot = _dict(snapshot)
    options = _dict(snapshot.get('options'))
    output = _dict(snapshot.get('output'))
    folder_mode = output.get('mode') == 'folder'
    config = {
        'outputMode': 'folder' if folder_mode else 'beside',
        'colours': _choice(options.get('colours'), CAD_COLOURS, 'smart'),
        'cadScale': _choice(options.get('scale'), CAD_SCALES, 'paper'),
        'cadOptions': sorted(name for name in CAD_OPTIONS if options.get(name) is True),
    }
    if folder_mode:
        config['keepFolders'] = output.get('keepFolders', True) is not False
    return config


# Messages from engine/pdf_cad.py friendly_error() (and the reasons it gives for a file it will not
# convert), turned into a code. The message itself never leaves this function.
def cad_error_code(message):
    """(code, stage, exception) for one failure message."""
    text = str(message or '')
    low = text.lower()
    if 'could not be found' in low or 'moved or deleted' in low or 'no such file' in low:
        return 'FILE_MISSING', 'convert', 'FileNotFoundError'
    if 'permission' in low or 'access is denied' in low:
        return 'PERMISSION_DENIED', 'convert', 'PermissionError'
    if 'password' in low or 'encrypted' in low:
        return 'DOCUMENT_ENCRYPTED', 'convert', 'OtherError'
    if 'memory' in low:
        return 'MEMORY_EXHAUSTED', 'convert', 'MemoryError'
    if 'helper process' in low or 'brokenprocesspool' in low:
        return 'WORKER_CRASH', 'worker', 'BrokenProcessPool'
    if 'damaged' in low or 'corrupt' in low or 'not a pdf' in low or 'has no pages' in low:
        return 'DOCUMENT_CORRUPT', 'convert', 'OtherError'
    if 'disk is full' in low or 'no space left' in low:
        return 'SAVE_FAILURE', 'save', 'OSError'
    if 'over 500 mb' in low or 'more than fileflow converts' in low:
        return 'FILE_TOO_LARGE', 'convert', 'OtherError'
    # "The page could not be converted (ValueError)." names the exception type: keep it when known.
    named = re.search(r'\(([A-Za-z_][A-Za-z0-9_]{0,60})\)\.?\s*$', text)
    exception = named.group(1) if named and named.group(1) in EXCEPTIONS else 'OtherError'
    return 'CONVERT_FAILURE', 'convert', exception


def _failure_messages(file):
    """Every failure of one file: one per failed page, or the file's own reason when it never started."""
    pages = [f.get('error') for f in file.get('failures') or [] if isinstance(f, dict)]
    if pages:
        return pages
    if file.get('status') == 'failed':
        return [file.get('error') or '']
    return []


def _status(snapshot, files):
    state = snapshot.get('state')
    counts = _dict(snapshot.get('counts'))
    failed = _count(counts.get('failed')) if counts else sum(1 for f in files if f.get('status') == 'failed')
    partial = _count(counts.get('partial')) if counts else sum(1 for f in files if f.get('status') == 'partial')
    if state == 'cancelled':
        return 'cancelled'
    if state == 'failed':
        return 'failed'
    if files and failed == len(files):
        return 'failed'
    if failed or partial or _count(snapshot.get('pagesFailed')):
        return 'partial_failure'
    return 'success'


def cad_diagnostics(snapshot, duration_ms):
    """(status, stats, errors) of a finished conversion: numbers and closed names only."""
    snapshot = _dict(snapshot)
    files = _files(snapshot)
    status = _status(snapshot, files)
    by_status = {}
    for f in files:
        by_status[str(f.get('status'))] = by_status.get(str(f.get('status')), 0) + 1
    ended = [f for f in files if f.get('status') in ('done', 'partial', 'failed')]
    details = [d for f in files for d in _details(f)]
    total = _count(snapshot.get('total')) or len(files)
    metrics = {
        'filesDiscovered': total,
        'filesProcessed': len(ended),
        'filesFailed': by_status.get('failed', 0),
        'filesPartial': by_status.get('partial', 0),
        'filesPending': max(0, total - len(ended)),
        'filesWritten': sum(1 for f in files if f.get('outputs') or _count(f.get('pagesDone'))),
        'imageFiles': sum(1 for f in files if f.get('kind') == 'picture'),
        'pagesIn': _count(snapshot.get('pagesTotal')) or sum(_count(f.get('pages')) for f in files),
        'pagesOut': _count(snapshot.get('dxfs')) if snapshot.get('dxfs') is not None else _count(snapshot.get('pagesDone')),
        'pagesFailed': _count(snapshot.get('pagesFailed')) if snapshot.get('pagesFailed') is not None
        else sum(_count(f.get('pagesFailed')) for f in files),
        'pagesScanned': sum(1 for d in details if d.get('scan') is True),
        'textsOut': sum(_count(d.get('texts')) for d in details),
        'shapesOut': sum(_count(d.get(key)) for d in details for key in ('polylines', 'circles', 'arcs', 'hatches')),
        'unsureWords': sum(_count(d.get('unsure')) for d in details),
        'workerCount': max(1, min(256, _count(snapshot.get('workers')) or 1)),
        'processingMs': round(sum(_seconds(d.get('seconds')) for d in details) * 1000),
    }

    groups = {}
    for f in files:
        fmt = 'other' if f.get('kind') == 'picture' else 'pdf'
        for message in _failure_messages(f):
            code, stage, exception = cad_error_code(message)
            entry = groups.setdefault((code, stage, fmt), {'code': code, 'stage': stage, 'format': fmt,
                                                           'exception': exception, 'count': 0})
            entry['count'] += 1
    errors = list(groups.values())
    if snapshot.get('state') == 'failed':
        code, stage, exception = cad_error_code(snapshot.get('error'))
        if not any(e['code'] == code for e in errors):
            errors.append({'code': code, 'stage': stage, 'format': 'pdf', 'exception': exception, 'count': 1})

    formats = []
    for fmt, kind in (('pdf', 'pdf'), ('other', 'picture')):
        own = [f for f in files if (f.get('kind') == 'picture') == (kind == 'picture')]
        if not own:
            continue
        formats.append({'format': fmt, 'processed': sum(1 for f in own if f.get('status') in ('done', 'partial', 'failed')),
                        'failed': sum(1 for f in own if f.get('status') == 'failed'),
                        'matched': sum(1 for f in own if f.get('outputs') or _count(f.get('pagesDone'))), 'passages': 0,
                        'processingMs': round(sum(_seconds(d.get('seconds')) for f in own for d in _details(f)) * 1000)})
    return status, {'config': cad_config(snapshot), 'metrics': metrics, 'formats': formats}, errors[:64]


# ------------------------------------------------------------------ local history (private details)

def _file_entry(file):
    details = _details(file)
    outputs = [_path(p) for p in file.get('outputs') or [] if p]
    entry = {
        'path': _path(file.get('path')),
        'kind': 'picture' if file.get('kind') == 'picture' else 'pdf',
        'status': _choice(file.get('status'), ('done', 'partial', 'failed', 'stopped'), 'stopped'),
        'pages': _count(file.get('pages')), 'pagesDone': _count(file.get('pagesDone')),
        'pagesFailed': _count(file.get('pagesFailed')),
        'scanned': sum(1 for d in details if d.get('scan') is True),
        'texts': sum(_count(d.get('texts')) for d in details),
        'unsure': sum(_count(d.get('unsure')) for d in details),
        'outputs': outputs[:MAX_OUTPUTS], 'outputCount': len(outputs),
        'seconds': _seconds(file.get('seconds')),
    }
    if file.get('folder'):
        entry['folder'] = _path(file.get('folder'))
    if file.get('renamed'):
        entry['renamed'] = True
    if file.get('error'):
        entry['error'] = _short(file.get('error'))
    failures = [{'page': _count(f.get('page')), 'error': _short(f.get('error'), 160)}
                for f in file.get('failures') or [] if isinstance(f, dict)]
    if failures:
        entry['failures'] = failures[:MAX_FAILURES]
    return entry


def _kept_files(files):
    """At most MAX_FILES files, in their order, keeping the ones with a problem first when there are more."""
    if len(files) <= MAX_FILES:
        return files
    trouble = [i for i, f in enumerate(files) if f.get('status') in ('failed', 'partial', 'stopped')]
    rest = [i for i, f in enumerate(files) if f.get('status') not in ('failed', 'partial', 'stopped')]
    keep = sorted((trouble + rest)[:MAX_FILES])
    return [files[i] for i in keep]


def _output_folder(snapshot, files):
    """The folder the DXF files went to: the chosen one, or the single folder beside the originals."""
    output = _dict(snapshot.get('output'))
    if output.get('mode') == 'folder' and output.get('folder'):
        return _path(output.get('folder'))
    folders = {str(f.get('folder')) for f in files if f.get('folder') and (f.get('outputs') or _count(f.get('pagesDone')))}
    return _path(folders.pop()) if len(folders) == 1 else ''


def _options(snapshot):
    options = _dict(snapshot.get('options'))
    out = {'colours': _choice(options.get('colours'), CAD_COLOURS, 'smart'),
           'scale': _choice(options.get('scale'), CAD_SCALES, 'paper')}
    if out['scale'] == 'factor':
        try:
            factor = float(options.get('scaleFactor'))
            if 0 < factor < 1e9:
                out['scaleFactor'] = round(factor, 6)
        except (TypeError, ValueError):
            pass
    for name in sorted(CAD_OPTIONS):
        out[name] = options.get(name) is True
    return out


def cad_history(snapshot, duration_ms):
    """Everything the user may want to see again about a conversion (local only)."""
    snapshot = _dict(snapshot)
    files = _files(snapshot)
    status = _status(snapshot, files)
    details = [d for f in files for d in _details(f)]
    by_status = {}
    for f in files:
        by_status[str(f.get('status'))] = by_status.get(str(f.get('status')), 0) + 1
    output = _dict(snapshot.get('output'))
    data = {
        'status': status,
        'state': _choice(snapshot.get('state'), ('done', 'cancelled', 'failed'), 'done'),
        'fileCount': _count(snapshot.get('total')) or len(files),
        'files': [_file_entry(f) for f in _kept_files(files)],
        'totals': {
            'files': _count(snapshot.get('total')) or len(files),
            'done': by_status.get('done', 0), 'partial': by_status.get('partial', 0),
            'failed': by_status.get('failed', 0), 'stopped': by_status.get('stopped', 0) + by_status.get('waiting', 0),
            'pictures': sum(1 for f in files if f.get('kind') == 'picture'),
            'pages': _count(snapshot.get('pagesTotal')) or sum(_count(f.get('pages')) for f in files),
            'dxfs': _count(snapshot.get('dxfs')) if snapshot.get('dxfs') is not None else _count(snapshot.get('pagesDone')),
            'pagesFailed': _count(snapshot.get('pagesFailed')),
            'scanned': sum(1 for d in details if d.get('scan') is True),
            'texts': sum(_count(d.get('texts')) for d in details),
            'unsure': sum(_count(d.get('unsure')) for d in details),
        },
        'output': {'mode': 'folder' if output.get('mode') == 'folder' else 'beside',
                   'folder': _output_folder(snapshot, files),
                   'keepFolders': output.get('keepFolders', True) is not False},
        'options': _options(snapshot),
        'workers': max(1, min(256, _count(snapshot.get('workers')) or 1)),
        'elapsed': _seconds(snapshot.get('elapsed')),
        'durationMs': _milliseconds(duration_ms),
    }
    if snapshot.get('error'):
        data['error'] = _short(snapshot.get('error'), 300)
    return data
