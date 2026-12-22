import os
import threading
import multiprocessing
import concurrent.futures
import queue
import time
from collections import deque
from concurrent.futures.process import BrokenProcessPool
from engine.log_contract import file_format, safe_error
from .models import KeywordManager
from .utils import validate_file_selection
from .worker import process_file_worker, initialize_worker, failure_reason

# Reuse warm processes; keep a bounded queue so cancel cannot leave a backlog.
_max_workers = max(4, os.cpu_count() or 4)
_cancel_event = multiprocessing.Event()
_search_lock = threading.Lock()
_has_searched = False
_global_executor = concurrent.futures.ProcessPoolExecutor(
    max_workers=_max_workers, initializer=initialize_worker, initargs=(_cancel_event,))
INDEX_FLUSH_ROWS = 32   # Write new index rows in small batches during a search.


def _new_executor():
    return concurrent.futures.ProcessPoolExecutor(
        max_workers=_max_workers, initializer=initialize_worker, initargs=(_cancel_event,))


def _open_index():
    """The app-side writer connection, or None to search without the index."""
    try:
        from engine import text_index
        return text_index, text_index.connect(), str(text_index.directory())
    except Exception:
        return None, None, None


def _replace_broken_executor():
    """A crashed worker breaks the whole pool; start a fresh one so the search goes on."""
    global _global_executor
    broken = _global_executor
    try:
        if not getattr(broken, '_broken', False):
            return
    except Exception:
        pass
    _global_executor = _new_executor()
    try:
        broken.shutdown(wait=False, cancel_futures=True)
    except Exception:
        pass


def search_keywords_in_files(file_paths, keywords, extensions=None, options=None,
                             progress_callback=None, cancel_check=None):
    with _search_lock:
        return _run_search(file_paths, keywords, extensions, options,
                           progress_callback, cancel_check)


def _run_search(file_paths, keywords, extensions, options, progress_callback, cancel_check):
    options = options or {}
    _cancel_event.clear()
    global _has_searched
    warm_start = _has_searched
    _has_searched = True
    started = time.perf_counter()
    metrics = {'filesDiscovered': 0, 'filesEligible': 0, 'filesProcessed': 0, 'filesSkipped': 0,
               'filesFailed': 0, 'filesMatched': 0, 'passages': 0, 'cacheHits': 0, 'cacheMisses': 0,
               'workerCount': _max_workers, 'warmStart': warm_start, 'firstResultMs': None, 'cancelResponseMs': None,
               'processingMs': 0, 'prefilterMs': 0}
    problems = []   # Folders that could not be opened; reported, the search continues.
    valid_paths = validate_file_selection(file_paths, extensions, metrics, problems,
                                          skip_junk=options.get('skip_junk', True) is not False)
    metrics['discoveryMs'] = round((time.perf_counter() - started) * 1000, 3)
    formats = {}
    errors = {}
    manager = KeywordManager()
    for keyword in dict.fromkeys(kw.strip() for kw in keywords if kw.strip()):
        manager.add_keyword(keyword)
    keywords_data = [kw.__dict__ for kw in manager.get_keywords()]
    results = []
    total = len(valid_paths)
    completed = 0
    cancelled = False
    pending = {}
    completed_queue = queue.SimpleQueue()
    paths = iter(valid_paths)
    index_module, index_connection, index_folder = _open_index() if options.get('search_scope') != 'name' else (None, None, None)
    index_rows = []
    index_hits = []
    suspects = deque()   # Files whose worker died with them; retried one at a time.
    isolated = set()

    def flush_index(force=False):
        if index_connection is None or not (index_rows if force else len(index_rows) >= INDEX_FLUSH_ROWS):
            return
        try:
            index_module.put_many(index_connection, list(index_rows))
        except Exception:
            pass  # The index is a speed-up; a write failure must not fail the search.
        index_rows.clear()

    def submit(path):
        future = _global_executor.submit(process_file_worker, (str(path), keywords_data, options, index_folder))
        pending[future] = str(path)
        future.add_done_callback(completed_queue.put)

    def fill_queue():
        while not cancelled and len(pending) < _max_workers * 2:
            if cancel_check and cancel_check():
                return
            if suspects:
                # A crashed worker takes every queued file down with it. Re-run those files
                # alone so only the file that really crashes it is marked as failed.
                if pending:
                    return
                path = suspects.popleft()
                isolated.add(path)
                submit(path)
                return
            path = next(paths, None)
            if path is None:
                return
            submit(path)

    fill_queue()
    while pending:
        if not cancelled and cancel_check and cancel_check():
            cancel_started = time.perf_counter()
            cancelled = True
            _cancel_event.set()
            for future in pending:
                future.cancel()
            # Finish cooperative cleanup before another search clears the event.
            concurrent.futures.wait(pending)
            metrics['cancelResponseMs'] = round((time.perf_counter() - cancel_started) * 1000, 3)
            # Drain completed futures as well: failures just before cancellation
            # still belong in diagnostics. Cancelled queued tasks are not failures.
        # A completion queue avoids repeatedly installing waiters on every Future.
        # This matters for small/quick files while retaining responsive cancellation.
        try:
            done = [completed_queue.get(timeout=0.05)]
        except queue.Empty:
            continue
        while True:
            try:
                done.append(completed_queue.get_nowait())
            except queue.Empty:
                break
        for future in done:
            path = pending.pop(future)
            if future.cancelled():
                continue
            try:
                result = future.result()
            except BrokenProcessPool as exc:
                _replace_broken_executor()
                if path not in isolated and not cancelled:
                    suspects.append(path)
                    continue
                result = {'file': path, 'error': 'This file stopped the reader process and was skipped.', 'reason': 'crash',
                          '_diagnostic': {'error': safe_error(exc, 'worker', file_format(path))}}
            except Exception as exc:
                result = {'file': path, 'error': str(exc), 'reason': failure_reason(exc), '_diagnostic': {'error': safe_error(exc, 'worker', file_format(path))}}
            completed += 1
            detail = result.pop('_diagnostic', {})
            row = result.pop('_index', None)
            if row is not None:
                index_rows.append(row)
                flush_index()
            if detail.get('indexHit'):
                index_hits.append(path)
            fmt = file_format(path)
            bucket = formats.setdefault(fmt, {'format': fmt, 'processed': 0, 'failed': 0, 'matched': 0, 'passages': 0, 'processingMs': 0})
            if detail.get('skipped'):
                metrics['filesSkipped'] += 1
            elif not detail.get('cancelled') or 'error' in result:
                metrics['filesProcessed'] += 1
                bucket['processed'] += 1
                bucket['processingMs'] += detail.get('processingMs', 0)
                if detail.get('cacheHit') is not None:
                    cache_key = 'cacheHits' if detail['cacheHit'] else 'cacheMisses'
                    metrics[cache_key] += 1
            if 'error' in result:
                metrics['filesFailed'] += 1
                bucket['failed'] += 1
                issue = detail.get('error') or safe_error(RuntimeError(), 'worker', fmt)
                key = (issue['code'], issue['stage'], issue['format'], issue['exception'])
                errors.setdefault(key, {**issue, 'count': 0})['count'] += 1
            count = result.get('total_matches', 0)
            if count:
                metrics['filesMatched'] += 1
                metrics['passages'] += count
                bucket['matched'] += 1
                bucket['passages'] += count
                if metrics['firstResultMs'] is None:
                    metrics['firstResultMs'] = round((time.perf_counter() - started) * 1000, 3)
            metrics['processingMs'] += detail.get('processingMs', 0)
            metrics['prefilterMs'] += detail.get('prefilterMs', 0)
            if 'error' in result or result.get('total_matches', 0) > 0:
                results.append(result)
                if progress_callback:
                    progress_callback(int(completed / total * 100), new_result=result)
            if progress_callback:
                progress_callback(int(completed / total * 100))
        fill_queue()
    flush_index(force=True)
    if index_connection is not None:
        try:
            index_module.touch(index_connection, index_hits)
        except Exception:
            pass
        index_connection.close()
    for problem in problems:
        issue = problem.pop('_diagnostic')
        key = (issue['code'], issue['stage'], issue['format'], issue['exception'])
        errors.setdefault(key, {**issue, 'count': 0})['count'] += 1
        results.append(problem)
        if progress_callback:
            progress_callback(int(completed / total * 100) if total else 100, new_result=problem)
    cancelled = cancelled or bool(cancel_check and cancel_check())
    if progress_callback:
        progress_callback(100)
    metrics['filesPending'] = max(0, total - metrics['filesProcessed'] - (metrics['filesSkipped'] - (metrics['filesDiscovered'] - total)))
    metrics['engineMs'] = round((time.perf_counter() - started) * 1000, 3)
    metrics['errorGroupsOmitted'] = max(0, len(errors) - 64)
    metrics['processingMs'] = round(metrics['processingMs'], 3)
    metrics['prefilterMs'] = round(metrics['prefilterMs'], 3)
    return {'diagnostics': {'metrics': metrics, 'formats': list(formats.values()), 'errors': list(errors.values())[:64]}, 'summary': f'Searched {completed} of {total} files for {len(keywords_data)} keywords',
            'files': results, 'cancelled': cancelled}
