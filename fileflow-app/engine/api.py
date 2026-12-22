import sys
import os
import keyring
import webview
import threading
import urllib.parse
import urllib.request
import webbrowser
import json
import secrets
import time
from .admin_logs import AdminLogOutbox, token_owner
from .log_contract import configuration, safe_error, file_format
from .local_history import HistoryManager, HistoryUnavailable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

class AppAPI:
    """
    Bridge API exposed to the JavaScript context in PyWebView.
    Methods here can be called directly via:
      window.pywebview.api.<method_name>(...args)
    """

    def __init__(self):
        self._search_lock = threading.Lock()
        self._cancel_search = False
        self._diagnostics_token = None
        self._logs = None
        self._last_search_log_id = None
        self._log_lock = threading.Lock()
        self._background = None
        self._history = HistoryManager()

    def start_background_services(self):
        """Start idle-time semantic preparation. Called once by main.py, not by tests."""
        if self._background is None:
            from .semantic_background import BackgroundPreparer
            self._background = BackgroundPreparer(lambda: token_owner(self._diagnostics_token))
            self._background.start()

    def _pause_background(self):
        if self._background is not None:
            self._background.pause()

    def _resume_background(self):
        if self._background is not None:
            self._background.resume()

    def _semantic_owner(self):
        return token_owner(self._diagnostics_token) or 'local'

    def _log_store(self):
        with self._log_lock:
            if self._logs is None:
                self._logs = AdminLogOutbox(lambda: self._diagnostics_token)
            return self._logs

    def get_admin_log_delivery_status(self):
        return self._log_store().status()

    # ------------------------------------------------------------ local history
    # Detailed history (words, file names, paths, options) for the signed-in account only.
    # It stays on this PC, encrypted; see engine/local_history.py. Never passed to the outbox.

    def _history_store(self):
        return self._history.for_owner(token_owner(self._diagnostics_token))

    def _history_call(self, action):
        try:
            return action(self._history_store())
        except HistoryUnavailable as exc:
            return {'error': str(exc), 'unavailable': True}
        except Exception:
            return {'error': 'Your history could not be read on this PC.'}

    def _history_record(self, action):
        # Recording must never break or slow a search, preview, open or export.
        try:
            action(self._history_store())
        except Exception:
            pass

    def get_history_status(self):
        return self._history_call(lambda store: {'available': True, **store.counts()})

    def get_history_searches(self, limit=50):
        return self._history_call(lambda store: {'searches': store.searches(limit, check_paths=True)})

    def get_history_search(self, search_id):
        def read(store):
            item = store.search(search_id)
            return {'search': item} if item else {'error': 'That search is no longer in your history.'}
        return self._history_call(read)

    def get_history_files(self, limit=50):
        return self._history_call(lambda store: {'files': store.files(limit, check_paths=True)})

    def get_history_activity(self, days=182):
        return self._history_call(lambda store: {'runs': store.activity(days)})





    def get_history_edits(self, limit=50):
        """PDF Editor saves and Bulk Edit runs/checks, newest first (kept apart from searches)."""
        return self._history_call(lambda store: {'edits': store.edits(limit, check_paths=True)})

    def get_history_edit(self, edit_id):
        def read(store):
            item = store.edit(edit_id)
            return {'edit': item} if item else {'error': 'That edit is no longer in your history.'}
        return self._history_call(read)

    def get_history_edit_activity(self, days=182):
        return self._history_call(lambda store: {'runs': store.edit_activity(days)})

    # ------------------------------------------------------------ PDF editing activity
    # Same split as searching: closed-vocabulary numbers go to the diagnostics outbox
    # (engine/edit_activity.py decides what), the details only to the local history.

    def _begin_edit_log(self, kind, config):
        owner = token_owner(self._diagnostics_token)
        if not owner:
            return None
        try:
            return (owner, self._log_store().begin(owner, kind, None, config or {}))
        except Exception:
            return (owner, None)

    def _finish_edit_log(self, log, status, duration, stats, errors=None):
        if not log or log[1] is None:
            return
        try:
            self._log_store().finish(log[0], log[1], status, duration, stats, errors if errors is not None else [])
        except Exception:
            pass  # Logging never breaks or slows editing.

    def _record_edit(self, owner, kind, data):
        # The account that started the edit; skipped if someone else signed in meanwhile.
        if not owner or token_owner(self._diagnostics_token) != owner:
            return
        self._history_record(lambda store: store.record_edit(kind, data))

    def _begin_single_edit(self, session, edits):
        from .edit_activity import describe_single
        try:
            from . import pdf_editor
            with pdf_editor._sessions_lock:
                opened = pdf_editor._sessions.get(session)
            source = str(opened.path) if opened else ''
            pages_in = len(opened.document) if opened else 0
            summary = describe_single(edits, pages_in)
        except Exception:
            source, summary = '', None
        config = {'editTypes': sorted(summary['counts'])} if summary else {}
        return {'owner': token_owner(self._diagnostics_token), 'source': source, 'summary': summary,
                'log': self._begin_edit_log('pdf_edit', config)}

    def _finish_single_edit(self, activity, result, out_path, duration, exception=None):
        from .edit_activity import bulk_error_code, single_diagnostics
        from .log_contract import EXCEPTIONS
        try:
            result = result if isinstance(result, dict) else {}
            saved = result.get('status') == 'success'
            summary = activity['summary'] or {'counts': {}, 'texts': [], 'pagesIn': 0, 'pagesOut': 0, 'pagesChanged': 0, 'pages': {}}
            config, metrics = single_diagnostics(summary, result)
            errors = []
            if not saved:
                code, stage, kind = bulk_error_code(result.get('error') or exception or '')
                if isinstance(exception, FileNotFoundError):
                    code, kind = 'FILE_MISSING', 'FileNotFoundError'
                name = type(exception).__name__ if exception is not None else kind
                errors = [{'code': code, 'stage': stage, 'format': 'pdf', 'count': 1,
                           'exception': name if name in EXCEPTIONS else kind}]
            stats = {'config': config, 'metrics': metrics,
                     'formats': [{'format': 'pdf', 'processed': 1, 'failed': int(not saved), 'matched': int(saved),
                                  'passages': 0, 'processingMs': round(duration, 3)}]}
            self._finish_edit_log(activity['log'], 'success' if saved else 'failed', duration, stats, errors)
            data = {'source': activity['source'], 'output': str(result.get('path') or out_path or ''),
                    'status': 'saved' if saved else 'failed', 'pagesIn': summary['pagesIn'],
                    'pagesOut': result.get('pages') or summary['pagesOut'], 'pagesChanged': summary['pagesChanged'],
                    'bytes': result.get('bytes'), 'counts': summary['counts'], 'texts': summary['texts'],
                    'pages': summary['pages'], 'durationMs': round(duration)}
            if not saved:
                data['error'] = str(result.get('error') or 'The PDF could not be saved.')[:300]
            self._record_edit(activity['owner'], 'single', data)
        except Exception:
            pass

    def _watch_bulk_job(self, job_id, kind, recipe, output, started):
        from .edit_activity import bulk_config, bulk_diagnostics, bulk_history
        owner = token_owner(self._diagnostics_token)
        try:
            config = bulk_config(recipe, kind, output)
        except Exception:
            config = {}
        log = self._begin_edit_log('pdf_bulk', config)

        def watch():
            from . import pdf_bulk
            snapshot = None
            while True:
                time.sleep(0.5)
                try:
                    snapshot = pdf_bulk.job_status(job_id, 0)
                except Exception:
                    return  # The run disappeared; the outbox marks it interrupted on the next start.
                if snapshot.get('state') != 'running':
                    break
            duration = (time.perf_counter() - started) * 1000
            try:
                status, stats, errors = bulk_diagnostics(snapshot, kind)
            except Exception:
                status, stats, errors = 'failed', {}, None
            self._finish_edit_log(log, status, duration, stats, errors)
            try:
                folder = snapshot.get('output') if kind == 'run' else None
                data = bulk_history(recipe, snapshot, kind, {**(output or {}), 'folder': folder} if folder else None)
                data['durationMs'] = round(duration)
            except Exception:
                return
            self._record_edit(owner, 'bulk', data)
        threading.Thread(target=watch, daemon=True, name='FileFlow bulk edit activity').start()

    def _begin_log(self, kind='search', options=None, extensions=None, keywords=None):
        owner = token_owner(self._diagnostics_token)
        if not owner:
            return None
        try:
            store = self._log_store()
            event = store.begin(owner, kind, self._last_search_log_id if kind != 'search' else None,
                                configuration(options, extensions, keywords) if kind == 'search' else {})
            return (owner, event)
        except Exception:
            return (owner, None)

    def _finish_log(self, log, response, duration, kind='search', exception=None, fmt='other'):
        if log is None:
            return response
        owner, event = log
        if event is None:
            response['diagnostics_warning'] = 'Diagnostic logging could not be initialized. Your search results are unaffected.'
            return response
        stats = response.get('diagnostics', {}) if kind == 'search' else {}
        if exception is not None or response.get('error'):
            status = 'failed'
            errors = [response.pop('_diagnostic_error', None) or safe_error(exception or RuntimeError(response.get('error', '')), kind, fmt)]
        elif response.get('cancelled'):
            status, errors = 'cancelled', None
        elif stats.get('metrics', {}).get('filesFailed'):
            processed = stats['metrics'].get('filesProcessed', 0)
            status = 'failed' if processed == stats['metrics']['filesFailed'] else 'partial_failure'
            errors = None
        else:
            status, errors = 'success', None
        if kind != 'search':
            failed = int(status == 'failed')
            stats = {'metrics': {'filesProcessed': 1, 'filesFailed': failed},
                     'formats': [{'format': fmt, 'processed': 1, 'failed': failed, 'matched': 0, 'passages': 0, 'processingMs': round(duration, 3)}]}
        try:
            store = self._log_store()
            store.finish(owner, event, status, duration, stats, errors)
            if store.last_error == 'LOCAL_STORAGE_UNAVAILABLE':
                response['diagnostics_warning'] = 'Diagnostic logging is waiting for local storage to become available.'
        except Exception:
            response['diagnostics_warning'] = 'Diagnostic logging could not be saved. Your search results are unaffected.'
        response['diagnostic_event_id'] = event['eventId']
        return response

    def test_connection(self):
        """Simple ping-pong test to verify Python <-> React bridge."""
        return {
            "status": "ok",
            "message": "Hello from Python Engine! Connection verified.",
            "python_version": sys.version.split()[0],
            "os": sys.platform
        }

    def close_app(self):
        """Closes the main pywebview window."""
        try:
            if webview.windows:
                webview.windows[0].destroy()
            return True
        except Exception as e:
            print(f"Error closing app: {e}")
            return False

    def save_auth_token(self, token):
        if token_owner(token) != token_owner(self._diagnostics_token):
            self._last_search_log_id = None
        self._diagnostics_token = token
        try:
            self._log_store().wake()
        except Exception:
            pass
        try:
            keyring.set_password("FileFlow", "auth_token", token)
            return True
        except Exception as e:
            print(f"Error saving token: {e}")
            return False

    def get_auth_token(self):
        try:
            token = keyring.get_password("FileFlow", "auth_token")
            if token_owner(token) != token_owner(self._diagnostics_token):
                self._last_search_log_id = None
            self._diagnostics_token = token
            if token:
                try:
                    self._log_store().wake()
                except Exception:
                    pass
            return token
        except Exception as e:
            print(f"Error getting token: {e}")
            return None

    def delete_auth_token(self):
        self._diagnostics_token = None
        self._last_search_log_id = None
        self._history.close()  # Signed out: nobody's history stays open.
        try:
            keyring.delete_password("FileFlow", "auth_token")
            return True
        except Exception as e:
            return False

    def save_ui_timing(self, report):
        """Write the UI's frame-timing report (startup and screen changes) to logs/ui-timing.json.

        Only frame durations and screen names, no file or account data. Used to find stutters
        on the real PC; the newest report replaces the old one.
        """
        try:
            import json as _json
            if getattr(sys, 'frozen', False) or "__compiled__" in globals():
                base = os.path.join(os.environ.get('LOCALAPPDATA') or os.path.expanduser('~'), 'FileFlow')
            else:
                base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            folder = os.path.join(base, 'logs')
            os.makedirs(folder, exist_ok=True)
            with open(os.path.join(folder, 'ui-timing.json'), 'w', encoding='utf-8') as handle:
                _json.dump(report, handle, indent=1)
            return True
        except Exception as exc:
            print(f"Could not save UI timing: {exc}")
            return False

    def get_semantic_progress(self):
        from .semantic_client import progress_status
        return progress_status()

    def get_semantic_settings(self):
        try:
            from . import semantic_client, semantic_settings
            settings = semantic_settings.get(self._semantic_owner())
            background = self._background.status() if self._background is not None else {'state': 'off'}
            return {**settings, 'worker': semantic_client.worker_info(), 'background': background}
        except Exception:
            return {'error': 'Semantic settings are unavailable.'}

    def set_semantic_device(self, device):
        try:
            from . import semantic_settings
            semantic_settings.set_device(device)
            if self._background is not None:
                self._background.poke()
            return self.get_semantic_settings()
        except Exception:
            return {'error': 'Unable to save this setting. Please try again.'}

    def set_semantic_background(self, enabled):
        return self._update_background(enabled=bool(enabled))

    def add_semantic_folder(self):
        folder = self.select_folder()
        if not folder:
            return self.get_semantic_settings()
        if isinstance(folder, dict):
            return folder
        return self._update_background(add=folder)

    def remove_semantic_folder(self, folder):
        return self._update_background(remove=str(folder))

    def _update_background(self, **changes):
        try:
            from . import semantic_settings
            semantic_settings.update_background(self._semantic_owner(), **changes)
            if self._background is not None:
                self._background.poke()
            return self.get_semantic_settings()
        except ValueError as exc:
            return {'error': str(exc)}
        except Exception:
            return {'error': 'Unable to save this setting. Please try again.'}

    def get_semantic_cache_info(self):
        return self._semantic_cache_action(False)

    def clear_semantic_cache(self):
        return self._semantic_cache_action(True)

    def _semantic_cache_action(self, clear):
        if not self._search_lock.acquire(blocking=False):
            return {'error': 'Wait for the current search to finish.'}
        self._pause_background()
        try:
            from . import semantic_cache, semantic_client
            owner = token_owner(self._diagnostics_token)
            if not owner:
                return {'error': 'Sign in to manage your semantic cache.'}
            # Wait for background preparation to let go of the cache files.
            with semantic_client._lock:
                return semantic_cache.clear(owner) if clear else semantic_cache.info(owner)
        except Exception:
            return {'error': 'Unable to manage the semantic cache. Please try again.'}
        finally:
            self._resume_background()
            self._search_lock.release()

    def get_text_index_info(self):
        try:
            from . import text_index
            return text_index.info()
        except Exception:
            return {'error': 'Search index information is unavailable.'}

    def set_text_index_limit(self, limit_bytes):
        try:
            from . import text_index
            text_index.set_limit(limit_bytes)
            return text_index.info()
        except ValueError as exc:
            return {'error': str(exc)}
        except Exception:
            return {'error': 'Unable to save this setting. Please try again.'}

    def clear_text_index(self):
        if not self._search_lock.acquire(blocking=False):
            return {'error': 'Wait for the current search to finish.'}
        try:
            from . import text_index
            return text_index.clear()
        except Exception:
            return {'error': 'Unable to clear the search index. Please try again.'}
        finally:
            self._search_lock.release()

    def get_semantic_status(self):
        from .semantic_client import status
        return status()

    def cancel_search(self):
        self._cancel_search = True
        return True

    def open_file(self, path):
        """Opens the file in the default OS application."""
        import os
        try:
            # os.startfile is Windows specific, perfect for FileFlow
            os.startfile(path)
            self._history_record(lambda store: store.record_file(path, 'opened'))
            return True
        except Exception as e:
            return {"error": str(e)}

    def show_in_explorer(self, path):
        """Reveals the file in Windows Explorer."""
        import subprocess
        try:
            subprocess.Popen(rf'explorer /select,"{path}"')
            return True
        except Exception as e:
            return {"error": str(e)}

    def get_pdf_preview_url(self, path, terms=None):
        started = time.perf_counter()
        log = self._begin_log('preview')
        try:
            response = self._get_pdf_preview_url(path, terms)
            if isinstance(response, dict) and not response.get('error'):
                self._history_record(lambda store: store.record_file(path, 'previewed'))
            return self._finish_log(log, response, (time.perf_counter() - started) * 1000, 'preview', fmt='pdf')
        except Exception as exc:
            return self._finish_log(log, {'error': str(exc)}, (time.perf_counter() - started) * 1000, 'preview', exception=exc, fmt='pdf')

    def _get_pdf_preview_url(self, path, terms=None):
        from .preview import get_pdf_preview_url
        try:
            return get_pdf_preview_url(path, terms)
        except Exception as e:
            return {"error": str(e), "_diagnostic_error": safe_error(e, "preview", "pdf")}

    def run_search(self, paths, keywords, extensions=None, options=None, search_id=None):
        if not self._search_lock.acquire(blocking=False):
            return {"error": "The previous search is still finishing. Please try again.", "files": []}
        self._pause_background()
        started = time.perf_counter()
        log = self._begin_log(options=options, extensions=extensions, keywords=keywords)
        if log and log[1]:
            self._last_search_log_id = log[1]['eventId']
        try:
            response = self._run_search(paths, keywords, extensions, options, search_id)
            self._history_record(lambda store: store.record_search(paths, keywords, extensions, options, response))
            return self._finish_log(log, response, (time.perf_counter() - started) * 1000)
        except Exception as exc:
            return self._finish_log(log, {'error': str(exc), 'files': []}, (time.perf_counter() - started) * 1000, exception=exc)
        finally:
            self._resume_background()
            self._search_lock.release()

    def _run_search(self, paths, keywords, extensions=None, options=None, search_id=None):
        """Runs the real Python search engine across the given paths and keywords."""
        from .search import search_keywords_in_files
        self._cancel_search = False
        
        # Ensure paths and keywords are lists
        if not isinstance(paths, list):
            paths = [paths]
        if not isinstance(keywords, list):
            keywords = [keywords]
            
        search_id_json = json.dumps(search_id)
        buffered_results = []
        import time
        
        def progress_callback(percent, new_result=None, snapshot=None):
            if webview.windows:
                try:
                    if snapshot is not None:
                        # Semantic search: the best passages so far replace the shown results.
                        import base64
                        payload = base64.b64encode(json.dumps(snapshot).encode('utf-8')).decode('ascii')
                        webview.windows[0].evaluate_js(f"if(window.replaceSearchResults) window.replaceSearchResults('{payload}', {search_id_json});")
                    if new_result:
                        buffered_results.append(new_result)
                        
                    current_time = time.time()
                    time_elapsed = current_time - getattr(progress_callback, 'last_flush_time', 0)
                    
                    # ONLY flush every 2 seconds, OR when the search completely finishes. 
                    if (time_elapsed >= 2.0 and len(buffered_results) > 0) or (percent == 100 and len(buffered_results) > 0):
                        import threading
                        
                        def send_payload(results_copy):
                            try:
                                import base64, json
                                res_json = json.dumps(results_copy)
                                b64_json = base64.b64encode(res_json.encode('utf-8')).decode('utf-8')
                                webview.windows[0].evaluate_js(f"if(window.addSearchResult) window.addSearchResult('{b64_json}', true, {search_id_json});")
                            except Exception:
                                pass
                                
                        # Fire and forget the payload on a background thread so it doesn't block the progress bar!
                        t = threading.Thread(target=send_payload, args=(list(buffered_results),), daemon=True)
                        t.start()
                        
                        if not hasattr(progress_callback, 'delivery_threads'):
                            progress_callback.delivery_threads = []
                        progress_callback.delivery_threads.append(t)
                        
                        buffered_results.clear()
                        progress_callback.last_flush_time = current_time
                        
                    # CRITICAL: If the search is 100% finished, mathematically guarantee that ALL background deliveries have arrived at the UI before we close the search!
                    if percent == 100 and hasattr(progress_callback, 'delivery_threads'):
                        for t in progress_callback.delivery_threads:
                            t.join()
                        progress_callback.delivery_threads.clear()
                        
                    if not new_result:
                        if not hasattr(progress_callback, 'last_percent') or progress_callback.last_percent != percent:
                            webview.windows[0].evaluate_js(f"if(window.updateSearchProgress) window.updateSearchProgress({percent}, {search_id_json});")
                            progress_callback.last_percent = percent
                except Exception:
                    pass
                
        def cancel_check():
            return self._cancel_search
            
        if (options or {}).get('search_type') == 'semantic':
            from . import semantic_settings
            from .semantic_client import configure, search
            owner = self._semantic_owner()
            configure(semantic_settings.get(owner)['device'])
            return search(paths, keywords, extensions, options or {}, progress_callback, cancel_check, owner)
        return search_keywords_in_files(paths, keywords, extensions=extensions, options=options, progress_callback=progress_callback, cancel_check=cancel_check)

    def select_export_path(self, default_filename='FileFlow_Search_Report.xlsx'):
        """Opens a native save dialog and returns the selected path."""
        if not webview.windows:
            return None
            
        window = webview.windows[0]
        file_path = window.create_file_dialog(
            webview.SAVE_DIALOG, 
            directory='', 
            save_filename=default_filename,
            file_types=('Excel Files (*.xlsx)', 'All files (*.*)')
        )
        
        if not file_path or len(file_path) == 0:
            return None
            
        return file_path[0]

    def generate_excel(self, save_path, results):
        started = time.perf_counter()
        log = self._begin_log('export')
        try:
            response = self._generate_excel(save_path, results)
            if isinstance(response, dict) and not response.get('error'):
                self._history_record(lambda store: store.record_file(save_path, 'exported'))
            return self._finish_log(log, response, (time.perf_counter() - started) * 1000, 'export', fmt='xlsx')
        except Exception as exc:
            return self._finish_log(log, {'error': str(exc)}, (time.perf_counter() - started) * 1000, 'export', exception=exc, fmt='xlsx')

    def _generate_excel(self, save_path, results):
        """Generates the Excel file at the given path with the results."""
        if not save_path:
            return {"error": "No save path provided"}
        
        try:
            import xlsxwriter
            import re
            
            # Helper: Truncate context tightly around keyword
            def truncate_context(context, keyword, max_words=7):
                if not context:
                    return context
                
                import re
                tag_pattern = re.compile(r'\[(?:FUZZY_)?HIGHLIGHT\](.*?)\[/(?:FUZZY_)?HIGHLIGHT\]', re.IGNORECASE)
                match = tag_pattern.search(context)
                
                if not match:
                    return context
                    
                start_idx = match.start()
                end_idx = match.end()
                matched_word = match.group(1)
                
                before_text = context[:start_idx].split()
                after_text = context[end_idx:].split()
                
                before_snippet = " ".join(before_text[-max_words:])
                after_snippet = " ".join(after_text[:max_words])
                
                prefix = "... " if len(before_text) > max_words else ""
                suffix = " ..." if len(after_text) > max_words else ""
                
                return f"{prefix}{before_snippet} {matched_word} {after_snippet}{suffix}".strip()

            # 2. Build the Excel File
            workbook = xlsxwriter.Workbook(save_path, {'strings_to_formulas': False, 'strings_to_urls': False})
            
            # Formats
            header_format = workbook.add_format({
                'bold': True, 'bg_color': '#1e1b2e', 'font_color': 'white',
                'border': 1, 'valign': 'vcenter'
            })
            cell_format = workbook.add_format({'valign': 'vcenter', 'text_wrap': False})
            
            # Group all matches by keyword so we can make separate sheets
            keyword_data = {}
            for file_res in results:
                file_name = file_res.get('name', '')
                file_path_str = file_res.get('path', '')
                for match in file_res.get('allMatches', []):
                    kw = match.get('keyword', 'Unknown')
                    if kw not in keyword_data:
                        keyword_data[kw] = []
                    keyword_data[kw].append({
                        'File Name': file_name,
                        'Location': str(match.get('location', match.get('page', 'Unknown'))),
                        'Context': truncate_context(match.get('context', ''), kw),
                        'Absolute Path': file_path_str
                    })
                    
            # 3. Write Sheets
            used_sheet_names = {"history"}
            for kw, matches in keyword_data.items():
                # Sheet names can't exceed 31 chars or contain certain characters
                base_name = re.sub(r"[\\/*?:\[\]\x00-\x1f]", '', kw).strip("'")[:31].rstrip("'") or "Matches"
                safe_sheet_name = base_name
                suffix_index = 2
                while safe_sheet_name.casefold() in used_sheet_names:
                    suffix = f" ({suffix_index})"
                    safe_sheet_name = base_name[:31-len(suffix)].rstrip("'") + suffix
                    suffix_index += 1
                used_sheet_names.add(safe_sheet_name.casefold())

                sheet = workbook.add_worksheet(safe_sheet_name)
                
                # Headers
                headers = ['File Name', 'Location', 'Context Snippet', 'Absolute Path']
                for col, header in enumerate(headers):
                    sheet.write(0, col, header, header_format)
                
                # Data
                for row, data in enumerate(matches, 1):
                    sheet.write(row, 0, data['File Name'], cell_format)
                    sheet.write(row, 1, data['Location'], cell_format)
                    sheet.write(row, 2, data['Context'], cell_format)
                    sheet.write(row, 3, data['Absolute Path'], cell_format)
                    
                # Auto-size columns (approximate for simplicity)
                sheet.set_column(0, 0, 30) # File Name
                sheet.set_column(1, 1, 15) # Location
                sheet.set_column(2, 2, 70) # Context Snippet
                sheet.set_column(3, 3, 50) # Absolute Path
                
                # Add auto-filter
                sheet.autofilter(0, 0, len(matches), len(headers) - 1)
                
            workbook.close()
            return {"status": "success", "path": save_path}
            
        except Exception as e:
            import traceback
            tb = traceback.format_exc()
            return {"error": str(e), "traceback": tb, "_diagnostic_error": safe_error(e, "export", "xlsx")}

    def get_document_preview(self, path):
        started = time.perf_counter()
        log = self._begin_log('preview')
        try:
            response = self._get_document_preview(path)
            if isinstance(response, dict) and not response.get('error'):
                self._history_record(lambda store: store.record_file(path, 'previewed'))
            return self._finish_log(log, response, (time.perf_counter() - started) * 1000, 'preview', fmt=file_format(path))
        except Exception as exc:
            return self._finish_log(log, {'error': str(exc)}, (time.perf_counter() - started) * 1000, 'preview', exception=exc, fmt=file_format(path))

    def _get_document_preview(self, path):
        """Fetches the raw text blocks of a document for the React previewer (Word/TXT)."""
        from .text_index import get_blocks
        try:
            # Served from the local text index when the file was searched before.
            blocks = [text for loc, text in get_blocks(path)]
            return {"blocks": blocks}
        except Exception as e:
            return {"error": str(e), "_diagnostic_error": safe_error(e, "preview", file_format(path))}

    def select_folder(self):
        """Opens a native dialog to select a folder."""
        try:
            result = webview.windows[0].create_file_dialog(webview.FOLDER_DIALOG)
            if result and len(result) > 0:
                return result[0]
            return None
        except Exception as e:
            return {"error": str(e)}

    # ---------------------------------------------------------------- PDF Editor

    def _pdf_editor_call(self, action):
        from .pdf_editor import EditorError
        try:
            return action()
        except (EditorError, FileNotFoundError) as e:
            message = str(e) if isinstance(e, EditorError) else 'That file could not be found. It may have been moved or deleted.'
            return {"error": message}
        except Exception as e:
            return {"error": "Something went wrong in the PDF editor: " + str(e)}

    def select_pdf_file(self):
        """Native open dialog for one PDF."""
        try:
            result = webview.windows[0].create_file_dialog(
                webview.OPEN_DIALOG, allow_multiple=False, file_types=('PDF files (*.pdf)', 'All files (*.*)'))
            return result[0] if result else None
        except Exception as e:
            return {"error": str(e)}

    def select_pdf_save_path(self, source_path, suggested_name=None):
        """Native save dialog, starting next to the original file."""
        try:
            folder = os.path.dirname(source_path or '') or ''
            name = suggested_name or 'edited.pdf'
            result = webview.windows[0].create_file_dialog(
                webview.SAVE_DIALOG, directory=folder, save_filename=name,
                file_types=('PDF files (*.pdf)',))
            if not result:
                return None
            path = result if isinstance(result, str) else result[0]
            return path if path.lower().endswith('.pdf') else path + '.pdf'
        except Exception as e:
            return {"error": str(e)}

    def pdf_editor_open(self, path):
        from . import pdf_editor
        return self._pdf_editor_call(lambda: pdf_editor.open_document(path))

    def pdf_editor_page(self, session, index, scale=1.0):
        from . import pdf_editor
        return self._pdf_editor_call(lambda: pdf_editor.render_page(session, index, scale))

    def pdf_editor_words(self, session, index):
        from . import pdf_editor
        return self._pdf_editor_call(lambda: pdf_editor.page_words(session, index))

    def pdf_editor_elements(self, session, index):
        from . import pdf_editor
        return self._pdf_editor_call(lambda: pdf_editor.page_elements(session, index))

    def pdf_editor_preview(self, session, index, edits):
        from . import pdf_editor
        return self._pdf_editor_call(lambda: pdf_editor.preview_page(session, index, edits))

    def pdf_editor_fonts(self):
        from . import pdf_editor
        return self._pdf_editor_call(lambda: pdf_editor.system_fonts())

    def pdf_editor_save(self, session, edits, out_path):
        from . import pdf_editor
        started = time.perf_counter()
        activity = self._begin_single_edit(session, edits)
        caught = []

        def save():
            try:
                return pdf_editor.save_document(session, edits, out_path)
            except Exception as exc:
                caught.append(exc)
                raise
        result = self._pdf_editor_call(save)
        self._finish_single_edit(activity, result, out_path, (time.perf_counter() - started) * 1000,
                                 caught[0] if caught else None)
        return result

    def pdf_editor_close(self, session):
        from . import pdf_editor
        return self._pdf_editor_call(lambda: pdf_editor.close_document(session))

    # ---------------------------------------------------------------- Bulk PDF editing

    def _pdf_bulk_call(self, action):
        from .pdf_editor import EditorError
        try:
            return action()
        except (EditorError, FileNotFoundError) as e:
            message = str(e) if isinstance(e, EditorError) else 'That file could not be found. It may have been moved or deleted.'
            return {"error": message}
        except Exception as e:
            return {"error": "Something went wrong in bulk editing: " + str(e)}

    def select_pdf_files(self):
        """Native open dialog for one or more PDFs."""
        try:
            result = webview.windows[0].create_file_dialog(
                webview.OPEN_DIALOG, allow_multiple=True, file_types=('PDF files (*.pdf)', 'All files (*.*)'))
            return list(result) if result else None
        except Exception as e:
            return {"error": str(e)}

    def pdf_bulk_list(self, paths, recursive=True):
        from . import pdf_bulk
        return self._pdf_bulk_call(lambda: pdf_bulk.list_pdfs(paths, recursive))

    def pdf_bulk_inventory(self, paths):
        from . import pdf_bulk
        return self._pdf_bulk_call(lambda: pdf_bulk.inventory(paths))

    def pdf_bulk_check(self, recipe):
        """Checks a recipe without running it (errors come back as {error})."""
        from . import pdf_bulk
        return self._pdf_bulk_call(lambda: {'ok': True, 'recipe': pdf_bulk.normalise_recipe(recipe)})

    def pdf_bulk_preview(self, path, recipe, page=0, scale=1.0):
        from . import pdf_bulk
        return self._pdf_bulk_call(lambda: pdf_bulk.preview(path, recipe, page, scale))

    def pdf_bulk_preview_status(self):
        from . import pdf_bulk
        return self._pdf_bulk_call(pdf_bulk.preview_status)

    def pdf_bulk_start(self, kind, files, recipe, output=None):
        from . import pdf_bulk
        kind = 'run' if kind == 'run' else 'scan'
        started = time.perf_counter()
        result = self._pdf_bulk_call(lambda: pdf_bulk.start_job(kind, files, recipe, output))
        if isinstance(result, dict) and result.get('job') and not result.get('error'):
            self._watch_bulk_job(result['job'], kind, recipe, output, started)
        return result

    def pdf_bulk_status(self, job, since=0):
        from . import pdf_bulk
        return self._pdf_bulk_call(lambda: pdf_bulk.job_status(job, since))

    def pdf_bulk_cancel(self, job):
        from . import pdf_bulk
        return self._pdf_bulk_call(lambda: pdf_bulk.cancel_job(job))

    def pdf_bulk_put_image(self, rgba, pw, ph, name=''):
        from . import pdf_bulk
        return self._pdf_bulk_call(lambda: pdf_bulk.put_image(rgba, pw, ph, name))

    def pdf_editor_similar(self, session, index, element_id, keys=None, existing=None):
        from . import pdf_bulk
        return self._pdf_bulk_call(lambda: pdf_bulk.similar(session, index, element_id, keys, existing))

    def pdf_editor_similar_apply(self, session, find, act, existing=None):
        from . import pdf_bulk
        return self._pdf_bulk_call(lambda: pdf_bulk.similar_apply(session, find, act, existing))

    # ---------------------------------------------------------------- PDF to CAD

    def _pdf_cad_call(self, action):
        from .pdf_cad import CadError
        try:
            return action()
        except CadError as e:
            return {"error": str(e)}
        except FileNotFoundError:
            return {"error": 'That file could not be found. It may have been moved or deleted.'}
        except Exception as e:
            return {"error": "Something went wrong in PDF to CAD: " + str(e)}

    def select_cad_files(self):
        """Native open dialog for PDFs, scans and photos of drawings."""
        try:
            result = webview.windows[0].create_file_dialog(
                webview.OPEN_DIALOG, allow_multiple=True,
                file_types=('Drawings (*.pdf;*.png;*.jpg;*.jpeg;*.tif;*.tiff;*.bmp;*.webp)', 'PDF files (*.pdf)',
                            'Pictures (*.png;*.jpg;*.jpeg;*.tif;*.tiff;*.bmp;*.webp)', 'All files (*.*)'))
            return list(result) if result else None
        except Exception as e:
            return {"error": str(e)}

    def pdf_cad_list(self, paths, recursive=True):
        from . import pdf_cad
        return self._pdf_cad_call(lambda: pdf_cad.list_inputs(paths, recursive))

    def pdf_cad_inspect(self, paths):
        from . import pdf_cad
        return self._pdf_cad_call(lambda: {'files': pdf_cad.inspect(paths)})

    def pdf_cad_warm(self):
        from . import pdf_cad
        return self._pdf_cad_call(pdf_cad.warm_up)

    def pdf_cad_start(self, files, options=None):
        from . import pdf_cad
        started = time.perf_counter()
        result = self._pdf_cad_call(lambda: pdf_cad.start_job(files, options or {}))
        if isinstance(result, dict) and result.get('job') and not result.get('error'):
            self._pause_background()
            self._watch_cad_job(result['job'], started)
        return result

    def pdf_cad_status(self, job, since=None):
        """since: the version of the last snapshot the page has; then only files changed after it come back."""
        from . import pdf_cad
        return self._pdf_cad_call(lambda: pdf_cad.job_status(job, since))

    def pdf_cad_cancel(self, job):
        from . import pdf_cad
        return self._pdf_cad_call(lambda: pdf_cad.cancel_job(job))

    def pdf_cad_dismiss(self, job):
        """The user put a finished run away: it is not shown again when the page opens."""
        from . import pdf_cad
        return self._pdf_cad_call(lambda: pdf_cad.dismiss_job(job))

    def pdf_cad_active(self):
        """The run in progress or last finished, so the page shows it again after moving away."""
        from . import pdf_cad
        return self._pdf_cad_call(lambda: {'job': pdf_cad.active_job()})

    def pdf_cad_preview(self, dxf_path):
        """A finished DXF drawn as SVG: {svg, width, height}. Slow the first time on big drawings (a few seconds)."""
        from . import pdf_cad
        return self._pdf_cad_call(lambda: pdf_cad.preview_dxf(dxf_path))

    def pdf_cad_page_image(self, path, page=1):
        """The original page or picture as a PNG data URL: {image, width, height}."""
        from . import pdf_cad
        return self._pdf_cad_call(lambda: pdf_cad.page_image(path, page))

    def shutdown_cad(self):
        """FileFlow is closing: stop a conversion and end its helper processes."""
        try:
            from . import pdf_cad
            pdf_cad.shutdown()
        except Exception:
            pass

    def _watch_cad_job(self, job_id, started):
        """When a conversion ends: a local history entry with the details, and closed-vocabulary numbers for diagnostics."""
        owner = token_owner(self._diagnostics_token)

        def watch():
            from . import pdf_cad
            snapshot = None
            config = None
            log = None
            while True:
                time.sleep(0.5)
                try:
                    snapshot = pdf_cad.job_status(job_id)
                except Exception:
                    self._resume_background()
                    return
                if config is None and snapshot.get('phase') != 'reading':
                    try:
                        from .cad_activity import cad_config
                        config = cad_config(snapshot)
                    except Exception:
                        config = {}
                    log = self._begin_edit_log('pdf_cad', config)
                if snapshot.get('state') not in ('running', 'stopping'):
                    break
            self._resume_background()
            duration = (time.perf_counter() - started) * 1000
            if log is None:
                log = self._begin_edit_log('pdf_cad', config or {})
            try:
                from .cad_activity import cad_diagnostics
                status, stats, errors = cad_diagnostics(snapshot, duration)
            except Exception:
                status, stats, errors = 'failed', {}, None
            self._finish_edit_log(log, status, duration, stats, errors)
            try:
                from .cad_activity import cad_history
                data = cad_history(snapshot, duration)
            except Exception:
                return
            self._record_edit(owner, 'cad', data)
        threading.Thread(target=watch, daemon=True, name='FileFlow PDF to CAD activity').start()

    def select_files(self):
        """Opens a native dialog to select multiple files."""
        try:
            result = webview.windows[0].create_file_dialog(webview.OPEN_DIALOG, allow_multiple=True)
            if result and len(result) > 0:
                return list(result)
            return None
        except Exception as e:
            return {"error": str(e)}

# The port where our temporary server will listen
REDIRECT_PORT = 54321
REDIRECT_URI = f"http://127.0.0.1:{REDIRECT_PORT}/callback"

# How long we wait for the user to finish signing in with Google in the browser.
GOOGLE_LOGIN_TIMEOUT_SECONDS = 180

_GOOGLE_ERROR_MESSAGES = {
    "access_denied": "Google sign-in was cancelled in the browser. You can try again.",
    "timeout": "Google sign-in took too long, so we stopped waiting. Please try again.",
    "cancelled": "Google sign-in was cancelled.",
    "missing_token": "Google didn't send back a sign-in token. Please try again.",
}


class _GoogleLoginAttempt:
    """State for one 'Continue with Google' attempt, shared by the callback server and the UI's Cancel."""

    def __init__(self):
        self.state = secrets.token_urlsafe(32)
        self.done = threading.Event()
        self.access_token = None
        self.error = None
        self.cancelled = False

    def cancel(self):
        self.cancelled = True
        self.done.set()


class _OAuthCallbackServer(ThreadingHTTPServer):
    # Each browser connection gets its own short-lived thread, so a connection that
    # never sends a request (browsers pre-connect speculatively) can't block the wait loop.
    daemon_threads = True


class OAuthCallbackHandler(BaseHTTPRequestHandler):
    # Drop idle browser connections instead of waiting on them forever.
    timeout = 10

    def do_GET(self):
        if self.path.startswith("/callback"):
            self.send_response(200)
            self.send_header("Content-type", "text/html")
            self.end_headers()
            html = """
            <!DOCTYPE html>
            <html>
            <head>
                <title>FileFlow Authentication</title>
                <style>
                    body { background: #0B0713; color: white; font-family: sans-serif; display: flex; align-items: center; justify-content: center; height: 100vh; margin: 0; }
                    .card { background: rgba(255,255,255,0.05); padding: 40px; border-radius: 16px; border: 1px solid rgba(255,255,255,0.1); text-align: center; }
                    h2 { font-weight: 500; margin-bottom: 10px; }
                    p { color: rgba(255,255,255,0.5); font-size: 14px; }
                </style>
            </head>
            <body>
            <div class="card">
                <h2 id="status">Securely logging you in...</h2>
                <p>Please wait a moment while we redirect you back to the app.</p>
            </div>
            <script>
                // Google sends the token (or an error) in the URL fragment (#access_token=... / #error=...).
                const params = new URLSearchParams(window.location.hash.substring(1));
                const query = new URLSearchParams(window.location.search);
                const token = params.get('access_token');
                const state = params.get('state') || query.get('state');
                const error = params.get('error') || query.get('error');

                // Instantly erase the messy token from the user's address bar for cleaner UX
                if (window.history && window.history.replaceState) {
                    window.history.replaceState(null, null, window.location.pathname);
                }

                const status = document.getElementById('status');
                const detail = document.querySelector('p');

                // Always report back to FileFlow, so the app never sits waiting after a failure.
                fetch('/token', {
                    method: 'POST',
                    body: JSON.stringify(token ? {access_token: token, state} : {error: error || 'missing_token', state})
                }).then(response => {
                    if (!response.ok) throw new Error('Authentication callback rejected');
                    if (token) {
                        status.innerText = "Login Successful!";
                        detail.innerText = "You can now close this tab and return to FileFlow.";
                        setTimeout(() => window.close(), 1500);
                    } else {
                        status.innerText = "Sign-in didn't finish";
                        detail.innerText = "You can close this tab and try again from FileFlow.";
                    }
                }).catch(() => {
                    status.innerText = "Connection Error";
                    detail.innerText = "FileFlow is no longer waiting for this sign-in. Close this tab and try again from the app.";
                });
            </script>
            </body>
            </html>
            """
            self.wfile.write(html.encode("utf-8"))
        else:
            self.send_error(404)

    def do_POST(self):
        if self.path != "/token":
            self.send_error(404)
            return
        attempt = getattr(self.server, "attempt", None)
        try:
            content_length = int(self.headers.get('Content-Length', '0'))
            if not 0 < content_length <= 16384:
                raise ValueError('Invalid callback size')
            payload = json.loads(self.rfile.read(content_length).decode('utf-8'))
            state = payload.get('state')
            if attempt is None or attempt.done.is_set():
                raise ValueError('No sign-in in progress')
            if not isinstance(state, str) or not secrets.compare_digest(state, attempt.state):
                raise ValueError('Invalid OAuth state')
            token = payload.get('access_token')
            error = payload.get('error')
            if isinstance(token, str) and token:
                attempt.access_token = token
            elif isinstance(error, str) and error:
                attempt.error = error[:100]
            else:
                raise ValueError('Missing access token')
        except (ValueError, AttributeError, TypeError):
            self.send_error(400, 'Invalid authentication callback')
            return

        self.send_response(200)
        self.send_header("Content-type", "text/plain")
        self.end_headers()
        self.wfile.write(b"OK")
        # Wake the waiting login call; it closes the server itself.
        attempt.done.set()

    def log_message(self, format, *args):
        pass # Suppress logging to keep console clean


def _bind_callback_server(attempts=10):
    """Bind the local callback port, giving a just-cancelled attempt a moment to release it."""
    for i in range(attempts):
        try:
            return _OAuthCallbackServer(('127.0.0.1', REDIRECT_PORT), OAuthCallbackHandler)
        except OSError:
            if i == attempts - 1:
                return None
            time.sleep(0.2)


def _set_AppAPI_google_login(cls):
    def _focus_window():
        # Bring the FileFlow window back to the front!
        try:
            if webview.windows:
                window = webview.windows[0]
                window.restore()   # Un-minimize if it was hidden
                window.maximize()  # Force it back to full screen/maximized
                window.show()      # Request OS to bring to foreground
        except Exception as e:
            print("Could not focus window:", e)

    def _google_lock(self):
        lock = getattr(self, "_google_login_lock", None)
        if lock is None:
            lock = self._google_login_lock = threading.Lock()
        return lock

    def cancel_google_login(self):
        """
        Stops the Google sign-in that is waiting for the browser, if any.
        The pending login_with_google call returns {"cancelled": True} within half a second
        and frees the local callback port, so the user can start again straight away.
        """
        with _google_lock(self):
            attempt = getattr(self, "_google_attempt", None)
        if attempt is not None:
            attempt.cancel()
        return {"success": True}

    def login_with_google(self, client_id):
        """
        Spins up a local server, opens Google Auth, waits for the token,
        then forwards it to Railway backend to get the FileFlow JWT.
        Ends on success, a Google error, cancel_google_login(), or after
        GOOGLE_LOGIN_TIMEOUT_SECONDS, and always closes the local server.
        """
        attempt = _GoogleLoginAttempt()
        with _google_lock(self):
            previous = getattr(self, "_google_attempt", None)
            self._google_attempt = attempt
        if previous is not None:
            # A new click replaces any attempt that is still waiting.
            previous.cancel()

        def finish(result):
            with _google_lock(self):
                if getattr(self, "_google_attempt", None) is attempt:
                    self._google_attempt = None
            return result

        def cancelled():
            return finish({"success": False, "cancelled": True, "message": _GOOGLE_ERROR_MESSAGES["cancelled"]})

        server = _bind_callback_server()
        if server is None:
            return finish({"success": False, "message": "Google sign-in could not start because its local callback port is in use. Close the other sign-in window and try again."})
        server.attempt = attempt
        server.timeout = 0.5  # handle_request() returns at least every half second

        # Open default system browser to Google OAuth
        auth_url = (
            f"https://accounts.google.com/o/oauth2/v2/auth"
            f"?client_id={urllib.parse.quote(str(client_id))}"
            f"&redirect_uri={urllib.parse.quote(REDIRECT_URI)}"
            f"&response_type=token"
            f"&state={attempt.state}"
            f"&scope={urllib.parse.quote('email profile')}"
            f"&prompt=select_account"
        )

        timed_out = False
        try:
            if not webbrowser.open(auth_url):
                return finish({"success": False, "message": "FileFlow couldn't open your web browser for Google sign-in. Please check you have a default browser set and try again."})
            deadline = time.monotonic() + GOOGLE_LOGIN_TIMEOUT_SECONDS
            while not attempt.done.is_set():
                if time.monotonic() >= deadline:
                    timed_out = True
                    break
                server.handle_request()
        except Exception as e:
            print("Google sign-in callback server failed:", e)
            return finish({"success": False, "message": "Google sign-in stopped unexpectedly. Please try again."})
        finally:
            server.server_close()

        if attempt.cancelled:
            return cancelled()

        _focus_window()

        if timed_out:
            return finish({"success": False, "timedOut": True, "message": _GOOGLE_ERROR_MESSAGES["timeout"]})
        if attempt.error:
            message = _GOOGLE_ERROR_MESSAGES.get(attempt.error) or f"Google couldn't complete the sign-in ({attempt.error}). Please try again."
            return finish({"success": False, "message": message})
        if not attempt.access_token:
            return finish({"success": False, "message": _GOOGLE_ERROR_MESSAGES["missing_token"]})

        # Call the Railway backend to exchange the Google token for our JWT
        try:
            backend_url = os.environ.get("FILEFLOW_API_URL", "https://fileflow20-production.up.railway.app/api").rstrip("/") + "/auth/google"
            data = json.dumps({"accessToken": attempt.access_token}).encode('utf-8')
            req = urllib.request.Request(backend_url, data=data, headers={'Content-Type': 'application/json'})

            with urllib.request.urlopen(req, timeout=15) as response:
                res_body = response.read().decode('utf-8')
                res_json = json.loads(res_body)

            if attempt.cancelled:
                # The user pressed Cancel while we were talking to the server: don't sign them in.
                return cancelled()
            if res_json.get("success"):
                # Save token locally via keyring so next app launch keeps them logged in
                self.save_auth_token(res_json.get("token"))
                return finish({"success": True, "user": res_json.get("user"), "token": res_json.get("token")})
            return finish({"success": False, "message": "Backend authentication failed."})
        except urllib.error.HTTPError as e:
            if attempt.cancelled:
                return cancelled()
            # Try to read the error response from the backend
            try:
                err_body = e.read().decode('utf-8')
                err_json = json.loads(err_body)
                return finish({"success": False, "message": err_json.get("message", str(e))})
            except Exception:
                return finish({"success": False, "message": f"HTTP Error {e.code}"})
        except Exception as e:
            if attempt.cancelled:
                return cancelled()
            return finish({"success": False, "message": f"Couldn't reach the FileFlow server to finish signing in. Check your connection and try again. ({e})"})

    cls.login_with_google = login_with_google
    cls.cancel_google_login = cancel_google_login

_set_AppAPI_google_login(AppAPI)
