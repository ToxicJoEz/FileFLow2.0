"""Local semantic-search preferences: processor choice (auto, cpu or gpu) and folders kept prepared."""
import hashlib
import json
import os
import threading
from pathlib import Path

_lock = threading.Lock()
MAX_FOLDERS = 20


def _path():
    return Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'FileFlow' / 'semantic_settings.json'


def _owner_key(owner):
    # Same partitioning as the cache; folder lists are kept per account.
    return hashlib.sha256(str(owner).encode()).hexdigest()[:24]


def _load():
    try:
        data = json.loads(_path().read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(data):
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(data, indent=2), encoding='utf-8')
    os.replace(temporary, path)


def get(owner):
    with _lock:
        data = _load()
    entry = data.get('background', {}).get(_owner_key(owner), {})
    folders = [folder for folder in entry.get('folders', []) if isinstance(folder, str)]
    # 'auto' (default): the worker times the processor and graphics card once per PC and keeps the faster.
    device = data.get('device')
    return {'device': device if device in ('auto', 'cpu', 'gpu') else 'auto',
            'backgroundEnabled': bool(entry.get('enabled')) and bool(folders), 'folders': folders}


def set_device(device):
    with _lock:
        data = _load()
        data['device'] = device if device in ('auto', 'cpu', 'gpu') else 'auto'
        _save(data)


def update_background(owner, enabled=None, add=None, remove=None):
    with _lock:
        data = _load()
        entry = data.setdefault('background', {}).setdefault(_owner_key(owner), {'enabled': False, 'folders': []})
        folders = [folder for folder in entry.get('folders', []) if isinstance(folder, str)]
        if add:
            added = str(Path(add))
            if not Path(added).is_dir():
                raise ValueError('Choose an existing folder.')
            if added not in folders:
                if len(folders) >= MAX_FOLDERS:
                    raise ValueError(f'Up to {MAX_FOLDERS} folders can be kept prepared.')
                folders.append(added)
                entry['enabled'] = True if enabled is None and len(folders) == 1 else entry.get('enabled', False)
        if remove:
            folders = [folder for folder in folders if folder != remove]
        if enabled is not None:
            entry['enabled'] = bool(enabled)
        entry['folders'] = folders
        _save(data)
    return get(owner)
