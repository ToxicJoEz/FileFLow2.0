"""Prepares the user's chosen folders for semantic search while the PC is idle.

It only runs when the user has not touched the keyboard or mouse for a while,
stops as soon as they return or a search starts, and lowers the worker's CPU
priority while it works. Searches over those folders then skip the slow step.
"""
import os
import threading
import time

IDLE_SECONDS = 120        # Start after two minutes without keyboard or mouse input.
ACTIVE_SECONDS = 15       # Stop when input happened more recently than this.
CHECK_SECONDS = 30
RESCAN_SECONDS = 600      # Look for new or changed files every ten minutes.
RELEASE_SECONDS = 300     # Free the model's memory after five unused minutes.


def user_idle_seconds():
    """Seconds since the last keyboard or mouse input (Windows); elsewhere, always idle."""
    if os.name != 'nt':
        return float('inf')
    try:
        import ctypes

        class LASTINPUTINFO(ctypes.Structure):
            _fields_ = [('cbSize', ctypes.c_uint), ('dwTime', ctypes.c_uint)]
        info = LASTINPUTINFO()
        info.cbSize = ctypes.sizeof(info)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return 0.0
        return ((ctypes.windll.kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000.0
    except Exception:
        return 0.0


class BackgroundPreparer:
    def __init__(self, owner_fn, idle_fn=user_idle_seconds, clock=time.monotonic, client=None, settings=None):
        if client is None:
            from . import semantic_client as client
        if settings is None:
            from . import semantic_settings as settings
        self._owner_fn = owner_fn
        self._idle = idle_fn
        self._clock = clock
        self._client = client
        self._settings = settings
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._interrupt = threading.Event()
        self._pauses = 0
        self._pause_lock = threading.Lock()
        self._thread = None
        self._last_pass = {}
        self._status = {'state': 'off', 'filesDone': 0, 'filesTotal': 0, 'lastFinished': None, 'lastPrepared': 0}

    def start(self):
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, name='semantic-background', daemon=True)
            self._thread.start()

    def close(self):
        self._stop.set(); self._interrupt.set(); self._wake.set()

    def poke(self):
        """Settings changed: re-check soon, and rescan the folders."""
        self._last_pass.clear(); self._wake.set()

    def pause(self):
        """A search or cache change is starting: stop after the current batch."""
        with self._pause_lock:
            self._pauses += 1
            self._interrupt.set()

    def resume(self):
        with self._pause_lock:
            self._pauses = max(0, self._pauses - 1)
            if not self._pauses:
                self._interrupt.clear()
        self._wake.set()

    def status(self):
        return dict(self._status)

    def _loop(self):
        while not self._stop.is_set():
            try:
                self.run_once()
            except Exception:
                self._status['state'] = 'error'
            self._wake.wait(CHECK_SECONDS)
            self._wake.clear()

    def _should_stop(self):
        return self._stop.is_set() or self._interrupt.is_set() or self._idle() < ACTIVE_SECONDS

    def run_once(self):
        """One scheduling step. Returns the resulting state, for tests and the UI."""
        owner = self._owner_fn() or 'local'
        settings = self._settings.get(owner)
        state = self._status
        if not settings['backgroundEnabled']:
            state['state'] = 'off'
        elif self._pauses:
            state['state'] = 'paused'
        elif not self._client.status()['installed']:
            state['state'] = 'unavailable'
        elif self._clock() - self._last_pass.get(owner, float('-inf')) < RESCAN_SECONDS:
            state['state'] = 'ready'
        elif self._idle() < IDLE_SECONDS:
            state['state'] = 'waiting'
        else:
            state.update(state='preparing', filesDone=0, filesTotal=0)
            self._client.configure(settings['device'])
            result = self._client.prepare(settings['folders'], owner, self._should_stop,
                                          lambda done, total: state.update(filesDone=done, filesTotal=total))
            if result['cancelled']:
                state['state'] = 'waiting'
            else:
                self._last_pass[owner] = self._clock()
                state.update(state='ready', lastFinished=time.time(), lastPrepared=result['prepared'])
        if state['state'] != 'preparing':
            self._client.stop_if_idle(RELEASE_SECONDS)
        return state['state']
