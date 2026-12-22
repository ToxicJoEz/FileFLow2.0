"""Desktop dev launcher: use Vite's actual URL and clean up only our process tree."""
import json
import os
import subprocess
import sys
import threading
from pathlib import Path
from urllib.parse import urlparse

READY_PREFIX = '__FILEFLOW_READY__'


def read_server_output(stream, state, ready):
    try:
        for line in stream:
            if line.startswith(READY_PREFIX):
                try:
                    url = json.loads(line[len(READY_PREFIX):])['url']
                    parsed = urlparse(url)
                    if parsed.scheme != 'http' or parsed.hostname != '127.0.0.1' or not parsed.port:
                        raise ValueError('Unexpected dev server URL')
                    state['url'] = url.rstrip('/')
                    ready.set()
                except (ValueError, TypeError, KeyError):
                    print('Vite returned an invalid startup URL.', flush=True)
            else:
                print(line.rstrip(), flush=True)
    finally:
        ready.set()  # Startup failure/EOF must not leave the launcher waiting.


def stop_owned_server(server, hidden):
    if server.poll() is not None:
        return
    if os.name == 'nt':
        subprocess.run(['taskkill', '/PID', str(server.pid), '/T', '/F'],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       creationflags=hidden, check=False)
    else:
        server.terminate()
    server.wait()


def main():
    if hasattr(sys.stdout, 'reconfigure'):
        try:
            sys.stdout.reconfigure(errors='replace')
        except (OSError, ValueError):
            pass
    root = Path(__file__).resolve().parent
    vite = root / 'ui' / 'node_modules' / 'vite' / 'bin' / 'vite.js'
    if not vite.exists():
        print('Install the UI dependencies first: cd ui && npm install', flush=True)
        return 1
    env = {**os.environ, 'FILEFLOW_DEV': 'true'}
    hidden = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
    try:
        server = subprocess.Popen(['node', str(root / 'ui' / 'dev-server.mjs')],
                                  cwd=root / 'ui', env=env, creationflags=hidden,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  text=True, encoding='utf-8', errors='replace', bufsize=1)
    except OSError as exc:
        print(f'Could not start Node.js: {exc}', flush=True)
        return 1
    ready = threading.Event()
    state = {}
    reader = threading.Thread(target=read_server_output, args=(server.stdout, state, ready), daemon=True)
    reader.start()
    try:
        if not ready.wait(30) or not state.get('url') or server.poll() is not None:
            print('Vite could not start. See the error above; no existing server was stopped.', flush=True)
            return 1
        env['FILEFLOW_DEV_URL'] = state['url']
        print(f"Opening FileFlow at {state['url']}", flush=True)
        return subprocess.call([sys.executable, str(root / 'main.py')], cwd=root, env=env)
    except KeyboardInterrupt:
        return 130
    except OSError as exc:
        print(f'Could not open FileFlow: {exc}', flush=True)
        return 1
    finally:
        stop_owned_server(server, hidden)
        reader.join(timeout=2)
        if not reader.is_alive():
            server.stdout.close()


if __name__ == '__main__':
    raise SystemExit(main())
