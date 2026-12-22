import time
from pathlib import Path
from .models import KeywordEntry
from .quick_check import quick_check_file
from .extractors import extract_text_from_file
from .matcher import search_in_text
from .extractors import FILE_CACHE
from engine.log_contract import safe_error, file_format

_cancel_event = None
_index = {}   # Index folder -> this process's read connection (None when unusable).


def failure_reason(error):
    """A short category for the Failed tab; the full message stays in 'error'."""
    text = str(error).lower()
    if 'no text layer' in text:
        return 'scan'
    if 'password' in text or 'encrypted' in text:
        return 'password'
    if isinstance(error, PermissionError) or 'permission denied' in text or 'access is denied' in text:
        return 'access'
    if isinstance(error, FileNotFoundError) or 'no such file' in text or 'cannot find' in text:
        return 'missing'
    if 'corrupt' in text or 'damaged' in text or 'not a zip' in text or 'badzip' in text or 'cannot open broken' in text:
        return 'damaged'
    if 'unsupported file type' in text:
        return 'unsupported'
    if 'stopped the reader' in text:
        return 'crash'
    return 'unreadable'


def initialize_worker(cancel_event):
    global _cancel_event
    _cancel_event = cancel_event


def _cancelled():
    return _cancel_event is not None and _cancel_event.is_set()


def _cancellable_texts(texts, diagnostic=None, fmt="other"):
    try:
        for index, item in enumerate(texts):
            # Event.is_set uses an OS lock. Poll in batches rather than serializing
            # every text block across all worker processes.
            if index % 128 == 0 and _cancelled():
                return
            yield item
    except Exception as exc:
        if diagnostic is not None:
            diagnostic['error'] = safe_error(exc, 'extraction', fmt)
        raise
    finally:
        texts.close()


def _index_connection(folder):
    if folder not in _index:
        try:
            from engine import text_index
            _index[folder] = text_index.connect(folder)
        except Exception:
            _index[folder] = None
    return _index[folder]


def process_file_worker(args):
    file_path_str, keywords_data, options = args[:3]
    index_folder = args[3] if len(args) > 3 else None
    path = Path(file_path_str)
    started = time.perf_counter()
    diagnostic = {'skipped': False, 'cancelled': False, 'cacheHit': None, 'prefilterMs': 0}
    stage = 'metadata'

    def result(matches=None, error=None, skipped=False):
        diagnostic['skipped'] = skipped
        diagnostic['cancelled'] = _cancelled()
        diagnostic['processingMs'] = round((time.perf_counter() - started) * 1000, 3)
        value = {'file': str(path), 'total_matches': len(matches or []), 'matches': matches or [], '_diagnostic': diagnostic}
        if error is not None:
            value['error'] = str(error)  # Existing local UI message; never sent to the DB.
            value['reason'] = failure_reason(error)
            if 'error' not in diagnostic:
                diagnostic['error'] = safe_error(error, stage, file_format(path))
        return value
    if _cancelled():
        return result()
    
    kw_strings = [kw['keyword'] for kw in keywords_data]
    
    # 0. Metadata Filters (Date & Size)
    try:
        stat = path.stat()
        
        # Size filter
        size_mb = stat.st_size / (1024 * 1024)
        size_f = options.get("size_filter", "any")
        if size_f == "small" and size_mb >= 1: return result(skipped=True)
        if size_f == "medium" and (size_mb < 1 or size_mb > 10): return result(skipped=True)
        if size_f == "large" and (size_mb <= 10 or size_mb > 100): return result(skipped=True)
        if size_f == "huge" and size_mb <= 100: return result(skipped=True)
        
        # Date filter
        age_seconds = time.time() - stat.st_mtime
        date_f = options.get("date_filter", "any")
        day = 86400
        if date_f == "24h" and age_seconds > day: return result(skipped=True)
        if date_f == "week" and age_seconds > day * 7: return result(skipped=True)
        if date_f == "month" and age_seconds > day * 30: return result(skipped=True)
        if date_f == "year" and age_seconds > day * 365: return result(skipped=True)
    except OSError as exc:
        return result(error=exc)

    # 1. Search Scope (Name vs Content)
    scope = options.get("search_scope", "content")
    if scope == "name":
        # Search the filename only, using the same powerful matcher
        stage = 'matching'
        try:
            return result(search_in_text([("Filename", path.name)], kw_strings, options))
        except Exception as exc:
            return result(error=exc)

    match_all = options.get("match_all", False)
    case_sensitive = options.get("case_sensitive", False)
    whole_word = options.get("whole_word", False)
    exclude_keywords = options.get("exclude_keywords", [])
    
    if index_folder:
        connection = _index_connection(index_folder)
        if connection is not None:
            return _search_with_index(path, stat, kw_strings, options, connection, diagnostic, result)

    try:
        search_type = options.get("search_type", "standard")
        
        # 2. Quick-Check (Pre-filter content)
        stage = 'prefilter'
        prefilter_start = time.perf_counter()
        if search_type != "fuzzy":
            if not quick_check_file(path, kw_strings, match_all, case_sensitive, exclude_keywords):
                diagnostic['prefilterMs'] = round((time.perf_counter() - prefilter_start) * 1000, 3)
                return result()
        diagnostic['prefilterMs'] = round((time.perf_counter() - prefilter_start) * 1000, 3)
            
        # 3. Extract & Match Content
        if _cancelled():
            return result()
        stage = 'extraction'
        cached = FILE_CACHE.get(str(path))
        diagnostic['cacheHit'] = bool(cached and cached[0] == (stat.st_mtime_ns, stat.st_size))
        texts = _cancellable_texts(extract_text_from_file(path, kw_strings), diagnostic, file_format(path))
        stage = 'matching'
        try:
            matches = search_in_text(texts, kw_strings, options)
        finally:
            texts.close()
        if _cancelled():
            matches = []
        
        return result(matches)
    except Exception as e:
        return result(error=e)


def _search_with_index(path, stat, kw_strings, options, connection, diagnostic, result):
    """Search one file from the persistent index; extract and hand back a new row on a miss.

    The parent process writes the returned row, so only one process writes the database.
    """
    from engine import text_index
    fmt = file_format(path)
    try:
        found = text_index.lookup(connection, path, stat)
    except Exception:
        found = None
    if found and found[0] != 'failed' and not found[1] and path.suffix.lower() == '.pdf':
        found = None   # Indexed before scans were detected: read again so the scan is reported.
    if found and found[0] == 'failed':
        # Parse failures are remembered until the file changes: report, do not re-parse.
        diagnostic['cacheHit'] = True
        diagnostic['indexHit'] = True
        failure = RuntimeError(found[1])
        diagnostic['error'] = found[2] or safe_error(failure, 'extraction', fmt)
        return result(error=failure)
    if found:
        diagnostic['cacheHit'] = True
        diagnostic['indexHit'] = True
        blocks = found[1]
    else:
        diagnostic['cacheHit'] = False
        if _cancelled():
            return result()
        texts = _cancellable_texts(extract_text_from_file(path, None), diagnostic, fmt)
        try:
            blocks = list(texts)
        except Exception as exc:
            value = result(error=exc)
            if not text_index.is_transient(exc):
                value['_index'] = text_index.entry(path, stat, error=exc, issue=diagnostic.get('error'))
            return value
        finally:
            texts.close()
        if _cancelled():
            return result()
    try:
        matches = search_in_text(iter(blocks), kw_strings, options)
    except Exception as exc:
        diagnostic['error'] = safe_error(exc, 'matching', fmt)
        return result(error=exc)
    if _cancelled():
        matches = []
    value = result(matches)
    if not found:
        value['_index'] = text_index.entry(path, stat, blocks)
    return value
