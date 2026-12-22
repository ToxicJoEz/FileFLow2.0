"""Admin diagnostics: closed vocabulary, never document/user-supplied strings."""
import platform
import os
import re
from datetime import datetime, timezone
from importlib.metadata import version, PackageNotFoundError

FORMATS = frozenset('pdf txt docx doc rtf xlsx xls xlsm xlsb ods csv pptx epub eml msg zip json xml html htm md css py js jsx ts tsx java c cpp cs go rs php rb sh other'.split())
SEMANTIC_BACKENDS = frozenset(('onnx', 'onnx-int8', 'torch'))
# Must match `metrics` in fileflow-backend/src/validations/adminLog.validation.js. The server
# rejects a whole batch for one unknown key, so anything else is dropped before saving.
METRIC_KEYS = frozenset('''durationMs engineMs discoveryMs processingMs prefilterMs firstResultMs cancelResponseMs
    filesDiscovered filesEligible filesProcessed filesSkipped filesPending filesFailed filesMatched passages
    cacheHits cacheMisses workerCount warmStart errorGroupsOmitted foldersSkipped
    modelLoadMs prepareMs scoringMs passagesPrepared passagesScored
    pagesIn pagesOut pagesChanged matches itemsAdded itemsChanged overlaps itemsFitted itemsSkipped
    filesChanged filesWritten
    filesPartial imageFiles pagesFailed pagesScanned textsOut shapesOut unsureWords'''.split())


def known_metrics(metrics):
    return {key: value for key, value in (metrics or {}).items() if key in METRIC_KEYS}
CODES = frozenset('PERMISSION_DENIED FILE_MISSING DOCUMENT_ENCRYPTED DOCUMENT_CORRUPT UNSUPPORTED_FORMAT ENCODING_ERROR MEMORY_EXHAUSTED WORKER_CRASH PARSER_FAILURE SEARCH_FAILURE PREVIEW_FAILURE EXPORT_FAILURE INTERRUPTED SEMANTIC_NOT_INSTALLED SEMANTIC_TIMEOUT SEMANTIC_WORKER_FAILED INVALID_INPUT EDIT_FAILURE SAVE_FAILURE FONT_MISSING CONVERT_FAILURE FILE_TOO_LARGE'.split())
STAGES = frozenset('discovery metadata prefilter extraction matching worker search preview export edit save convert'.split())
# PDF editing records (kind pdf_edit = one file saved in the PDF Editor, pdf_bulk = a Bulk Edit run or check).
# Only these names and numbers are sent: never file names, paths, words found or typed, or colours.
KINDS = frozenset(('search', 'preview', 'export', 'pdf_edit', 'pdf_bulk', 'pdf_cad'))
PDF_KINDS = frozenset(('pdf_edit', 'pdf_bulk'))
# PDF to CAD conversions (kind pdf_cad = one run turning PDFs and pictures into DXF files) are their
# own family: only the settings below (fixed names) and numbers, never names, folders or drawing text.
CAD_KINDS = frozenset(('pdf_cad',))
CAD_COLOURS = frozenset(('smart', 'black', 'white', 'pdf'))
CAD_SCALES = frozenset(('paper', 'drawing', 'factor'))
CAD_OPTIONS = frozenset('readScans plottedLettering notesAsParagraphs dimensionObjects symbolBlocks smallFiles readPen'.split())
EDIT_TYPES = frozenset('addText addImage addShape whiteout highlight underline strike editText moveItem resizeItem restyleItem deleteItem rotatePages deletePages addPages reorderPages'.split())
RULE_TYPES = frozenset('find replace format move delete'.split())
STEP_TYPES = frozenset('text pageNumbers watermark stamp rotate deletePages metadata'.split())
EXCEPTIONS = frozenset('PermissionError FileNotFoundError UnicodeDecodeError MemoryError BrokenProcessPool ValueError OSError BadZipFile RuntimeError OtherError ArrowInvalid CalamineError FileDataError PackageNotFoundError'.split())


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def file_format(path):
    from pathlib import Path
    try:
        value = Path(path).suffix.lower().lstrip('.')
    except (ValueError, TypeError):
        return 'other'
    return value if value in FORMATS else 'other'


def safe_error(exc, stage, fmt='other'):
    # Inspect messages locally for classification; never return or persist them.
    seen = set()
    while id(exc) not in seen:
        seen.add(id(exc))
        nested = exc.__cause__ or exc.__context__
        if nested is None or len(seen) >= 8:
            break
        exc = nested
    text = str(exc).lower()
    kind = type(exc).__name__
    if isinstance(exc, PermissionError) or 'permission denied' in text or 'access is denied' in text:
        code = 'PERMISSION_DENIED'
    elif isinstance(exc, FileNotFoundError) or 'no such file' in text:
        code = 'FILE_MISSING'
    elif isinstance(exc, MemoryError):
        code = 'MEMORY_EXHAUSTED'
    elif kind == 'BrokenProcessPool':
        code = 'WORKER_CRASH'
    elif any(phrase in text for phrase in ('document closed or encrypted', 'document is encrypted', 'password required', 'requires a password', 'need password')):
        code = 'DOCUMENT_ENCRYPTED'
    elif kind in ('BadZipFile', 'FileDataError', 'PackageNotFoundError') or any(word in text for word in ('not a zip', 'corrupt', 'broken document', 'badzip', 'cannot detect file format')):
        code = 'DOCUMENT_CORRUPT'
    elif isinstance(exc, UnicodeDecodeError):
        code = 'ENCODING_ERROR'
    elif 'unsupported file type' in text:
        code = 'UNSUPPORTED_FORMAT'
    elif 'semantic search is not installed' in text:
        code = 'SEMANTIC_NOT_INSTALLED'
    elif 'semantic component timed out' in text:
        code = 'SEMANTIC_TIMEOUT'
    elif any(phrase in text for phrase in ('semantic component stopped', 'semantic component is unavailable', 'semantic model failed')):
        code = 'SEMANTIC_WORKER_FAILED'
    elif 'enter a description' in text or 'enter at least one' in text:
        code = 'INVALID_INPUT'
    else:
        code = {'preview': 'PREVIEW_FAILURE', 'export': 'EXPORT_FAILURE', 'extraction': 'PARSER_FAILURE'}.get(stage, 'SEARCH_FAILURE')
    return {'code': code, 'stage': stage if stage in STAGES else 'search',
            'format': fmt if fmt in FORMATS else 'other',
            'exception': kind if kind in EXCEPTIONS else 'OtherError', 'count': 1}


def environment():
    parsers = {}
    for package in ('pypdfium2', 'python-docx', 'python-calamine', 'pyarrow', 'python-pptx', 'regex', 'XlsxWriter'):
        try:
            value = version(package)
            if re.fullmatch(r'[0-9][0-9A-Za-z.+-]{0,39}', value):
                parsers[package] = value
        except PackageNotFoundError:
            pass
    release = platform.release()
    app_version = os.environ.get('FILEFLOW_VERSION', '0.0.0')
    if not re.fullmatch(r'[0-9][0-9A-Za-z.+-]{0,39}', app_version):
        app_version = '0.0.0'
    return {'appVersion': app_version, 'engineVersion': '1.0.0', 'pythonVersion': platform.python_version(),
            'os': 'windows' if platform.system() == 'Windows' else 'other',
            'osRelease': release if re.fullmatch(r'[0-9.]{1,30}', release) else 'unknown', 'parsers': parsers}


def term_count(values):
    """Count supplied non-empty search terms; never retain the terms themselves."""
    if not isinstance(values, (list, tuple)):
        values = [values]
    return min(1_000_000_000, sum(isinstance(value, str) and bool(value.strip()) for value in values))


def configuration(options, extensions, keywords=None):
    options = options if isinstance(options, dict) else {}
    extensions = extensions if isinstance(extensions, (list, tuple)) else []
    return {'keywordCount': term_count(keywords),
            'excludedKeywordCount': term_count(options.get('exclude_keywords')),
            'mode': options.get('search_type') if options.get('search_type') in ('standard', 'fuzzy', 'semantic') else 'standard',
            'scope': 'name' if options.get('search_scope') == 'name' else 'content',
            'caseSensitive': bool(options.get('case_sensitive')),
            'wholeWord': bool(options.get('whole_word')), 'matchAll': bool(options.get('match_all')),
            'hasExclusions': bool(options.get('exclude_keywords')),
            'fuzzyTolerance': options.get('fuzzy_tolerance') if options.get('fuzzy_tolerance') in (1, 2, 3) else 2,
            'dateFilter': options.get('date_filter') if options.get('date_filter') in ('24h', 'week', 'month', 'year') else 'any',
            'sizeFilter': options.get('size_filter') if options.get('size_filter') in ('small', 'medium', 'large', 'huge') else 'any',
            'formats': sorted({str(ext).lower().lstrip('.') for ext in (extensions or [])} & FORMATS),
            **({'resultLimit': max(1, min(100, int(options.get('semantic_limit', 20))))}
               if options.get('search_type') == 'semantic' and _is_int(options.get('semantic_limit', 20)) else {})}


def _is_int(value):
    try:
        int(value)
        return not isinstance(value, bool)
    except (TypeError, ValueError):
        return False


def semantic_runtime(worker):
    """Which model runtime served a semantic search. Closed vocabulary only."""
    worker = worker if isinstance(worker, dict) else {}
    backend = worker.get('backend')
    if backend == 'onnx' and 'qint8' in str(worker.get('model', '')):
        backend = 'onnx-int8'
    return {'semanticBackend': backend if backend in SEMANTIC_BACKENDS else 'other',
            'semanticDevice': 'gpu' if worker.get('device') == 'gpu' else 'cpu',
            'semanticFallback': bool(worker.get('fallback'))}
