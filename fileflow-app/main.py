import os
import sys
import time
import urllib.request
import webview
from engine.api import AppAPI

def wait_for_dev_server(url='http://localhost:5173', timeout=15):
    """Wait until Vite dev server is accepting connections."""
    start_time = time.time()
    while time.time() - start_time < timeout:
        try:
            with urllib.request.urlopen(url, timeout=1) as response:
                if response.status == 200:
                    return True
        except Exception:
            time.sleep(0.5)
    return False

def resource_path(relative_path):
    """Get absolute path to resource, works for dev, PyInstaller, and Nuitka bundles."""
    if hasattr(sys, '_MEIPASS'):
        base_path = sys._MEIPASS
    elif "__compiled__" in globals():
        base_path = os.path.dirname(os.path.abspath(__file__))
    else:
        base_path = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base_path, relative_path)

def get_entry_url():
    """
    Check if we should load the local Vite dev server or production dist/index.html.
    """
    is_compiled = hasattr(sys, '_MEIPASS') or "__compiled__" in globals()
    dev_mode = os.environ.get('FILEFLOW_DEV', 'false').lower() in ('true', '1', 'yes')
    
    dev_url = os.environ.get('FILEFLOW_DEV_URL', 'http://127.0.0.1:5173').rstrip('/')

    if not is_compiled and dev_mode:
        print("[PyWebView] Dev mode detected. Connecting to Vite dev server...")
        if not wait_for_dev_server(dev_url):
            raise RuntimeError(f'FileFlow frontend did not become ready at {dev_url}')
        return dev_url
    
    dist_index = resource_path(os.path.join('ui', 'dist', 'index.html'))
    if os.path.exists(dist_index):
        return dist_index
        
    print(f"[PyWebView] WARNING: Could not find embedded UI at {dist_index}")
    # Fallback to dev server if not compiled
    if not is_compiled:
        if not wait_for_dev_server(dev_url):
            raise RuntimeError(f'FileFlow frontend did not become ready at {dev_url}')
        return dev_url
    return dist_index

def webview_storage_path():
    """Folder for the web view's own data (local storage, cache) under the user's app data."""
    base = os.environ.get('LOCALAPPDATA') or os.path.join(os.path.expanduser('~'), '.local', 'share')
    path = os.path.join(base, 'FileFlow', 'WebView')
    try:
        os.makedirs(path, exist_ok=True)
    except OSError:
        return None
    return path


def free_fixed_port(port):
    """Return port if nothing else is using it on this PC, otherwise None (pywebview then picks one)."""
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        try:
            probe.bind(('127.0.0.1', port))
            return port
        except OSError:
            return None


def deliver_dropped_paths(window, paths, dropped):
    """Send dropped file/folder paths to the search screen (window.__fileflowDrop)."""
    import json
    existing = [p for p in dict.fromkeys(paths) if isinstance(p, str) and os.path.exists(p)]
    payload = {'paths': existing}
    if dropped and not existing:
        payload['error'] = "FileFlow couldn't read where the dropped items are. Use the Folder or Files button instead."
    try:
        window.evaluate_js(f"window.__fileflowDrop && window.__fileflowDrop({json.dumps(payload)})")
    except Exception:
        pass


def bind_file_drop(window):
    """Accept files and folders dropped anywhere on the window.

    pywebview gives full paths only to a drop handler registered from Python
    (the 'pywebviewFullPath' of each dropped file). The page itself decides what
    to do with them; only the search screen listens.
    """
    try:
        from webview.dom import DOMEventHandler
    except Exception:
        return
    last = {'key': None, 'at': 0.0}

    def on_drop(event):
        files = (event.get('dataTransfer') or {}).get('files') or []
        paths = [f.get('pywebviewFullPath') for f in files if isinstance(f, dict) and f.get('pywebviewFullPath')]
        key = tuple(paths) or len(files)
        now = time.monotonic()
        if key == last['key'] and now - last['at'] < 0.5:
            return   # The same drop seen twice after a page reload re-bound the handler.
        last.update(key=key, at=now)
        deliver_dropped_paths(window, paths, len(files))

    def bind():
        try:
            window.dom.document.events.drop += DOMEventHandler(on_drop, prevent_default=True)
        except Exception as exc:
            print(f"[PyWebView] Drag and drop is unavailable: {exc}")

    window.events.loaded += bind


def main():
    api = AppAPI()
    api.start_background_services()
    url = get_entry_url()
    is_compiled = hasattr(sys, '_MEIPASS') or "__compiled__" in globals()
    dev_mode = not is_compiled and os.environ.get('FILEFLOW_DEV', 'false').lower() in ('true', '1', 'yes')

    window = webview.create_window(
        title='FileFlow',
        url=url,
        js_api=api,
        width=1100,
        height=720,
        min_size=(800, 600),
        background_color='#0B0713',
        maximized=True
    )
    window.events.closed += api.cancel_search
    window.events.closed += api.shutdown_cad
    bind_file_drop(window)

    # Keep the web view's storage between launches (pywebview forgets it by default), so
    # settings such as the accent colour, shortcuts and the last signed-in profile survive a
    # restart. The session token itself stays in Windows Credential Manager, not in here.
    start_options = {'debug': dev_mode, 'private_mode': False, 'storage_path': webview_storage_path()}
    if is_compiled:
        start_options.update(http_server=True, http_port=5173)
    elif not url.startswith('http'):
        # Built UI files: serve them on a fixed port so the stored data (kept per address) is found again.
        port = free_fixed_port(5173)
        if port:
            start_options.update(http_server=True, http_port=port)
    webview.start(**start_options)

if __name__ == '__main__':
    import multiprocessing
    multiprocessing.freeze_support()
    main()
