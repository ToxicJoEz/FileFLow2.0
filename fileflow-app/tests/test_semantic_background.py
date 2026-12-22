import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from engine import semantic_background as background
from engine import semantic_settings as settings


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name)
        self.env = patch.dict(os.environ, {'LOCALAPPDATA': str(self.root)}); self.env.start()

    def tearDown(self):
        self.env.stop(); self.temp.cleanup()

    def test_defaults_and_device(self):
        # Automatic is the default: the worker picks the faster processor on each PC.
        self.assertEqual(settings.get('a'), {'device': 'auto', 'backgroundEnabled': False, 'folders': []})
        settings.set_device('gpu'); self.assertEqual(settings.get('a')['device'], 'gpu')
        settings.set_device('cpu'); self.assertEqual(settings.get('a')['device'], 'cpu')
        settings.set_device('nonsense'); self.assertEqual(settings.get('a')['device'], 'auto')

    def test_folders_are_per_account_and_validated(self):
        folder = self.root / 'docs'; folder.mkdir()
        result = settings.update_background('a', add=str(folder))
        self.assertEqual(result['folders'], [str(folder)])
        self.assertTrue(result['backgroundEnabled'], 'adding the first folder turns preparation on')
        settings.update_background('a', add=str(folder))
        self.assertEqual(settings.get('a')['folders'], [str(folder)], 'no duplicates')
        self.assertEqual(settings.get('b')['folders'], [])
        with self.assertRaises(ValueError): settings.update_background('a', add=str(self.root / 'missing'))
        self.assertFalse(settings.update_background('a', enabled=False)['backgroundEnabled'])
        self.assertEqual(settings.update_background('a', remove=str(folder))['folders'], [])

    def test_corrupt_file_falls_back_to_defaults(self):
        path = self.root / 'FileFlow' / 'semantic_settings.json'; path.parent.mkdir(parents=True)
        path.write_text('{not json')
        self.assertEqual(settings.get('a')['device'], 'auto')
        settings.set_device('gpu')
        self.assertEqual(json.loads(path.read_text())['device'], 'gpu')


class FakeClient:
    def __init__(self):
        self.prepared = []; self.devices = []; self.stopped = 0; self.cancel_seen = None; self.installed = True
        self.result = {'files': 2, 'prepared': 2, 'cached': 0, 'failed': 0, 'cancelled': False}
    def status(self): return {'installed': self.installed}
    def configure(self, device): self.devices.append(device)
    def stop_if_idle(self, seconds): self.stopped += 1
    def prepare(self, folders, owner, cancel, on_progress):
        self.prepared.append((tuple(folders), owner)); self.cancel_seen = cancel
        on_progress(2, 2)
        return self.result


class FakeSettings:
    def __init__(self, enabled=True, folders=('C:/docs',), device='cpu'):
        self.value = {'backgroundEnabled': enabled, 'folders': list(folders), 'device': device}
    def get(self, owner): return dict(self.value)


class BackgroundTests(unittest.TestCase):
    def make(self, idle=1000.0, **kwargs):
        self.idle = [idle]; self.now = [10_000.0]; self.client = FakeClient(); self.settings = FakeSettings(**kwargs)
        return background.BackgroundPreparer(lambda: 'acct', idle_fn=lambda: self.idle[0], clock=lambda: self.now[0],
                                             client=self.client, settings=self.settings)

    def test_prepares_when_idle_then_waits_for_rescan(self):
        worker = self.make(device='gpu')
        self.assertEqual(worker.run_once(), 'ready')
        self.assertEqual(self.client.prepared, [(('C:/docs',), 'acct')])
        self.assertEqual(self.client.devices, ['gpu'])
        self.assertEqual(worker.status()['lastPrepared'], 2)
        self.assertEqual(worker.run_once(), 'ready'); self.assertEqual(len(self.client.prepared), 1)
        self.now[0] += background.RESCAN_SECONDS + 1
        worker.run_once(); self.assertEqual(len(self.client.prepared), 2)

    def test_waits_while_user_is_active(self):
        worker = self.make(idle=5.0)
        self.assertEqual(worker.run_once(), 'waiting'); self.assertEqual(self.client.prepared, [])

    def test_stops_when_user_returns_or_search_starts(self):
        worker = self.make()
        worker.run_once(); cancel = self.client.cancel_seen
        self.assertFalse(cancel())
        self.idle[0] = 1.0; self.assertTrue(cancel(), 'keyboard or mouse use stops preparation')
        self.idle[0] = 1000.0; worker.pause(); self.assertTrue(cancel(), 'a search stops preparation')
        self.assertEqual(worker.run_once(), 'paused')
        worker.resume(); self.assertFalse(cancel())

    def test_cancelled_pass_is_retried(self):
        worker = self.make(); self.client.result = {**self.client.result, 'cancelled': True}
        self.assertEqual(worker.run_once(), 'waiting')
        self.client.result = {**self.client.result, 'cancelled': False}
        self.assertEqual(worker.run_once(), 'ready'); self.assertEqual(len(self.client.prepared), 2)

    def test_off_or_unavailable_does_nothing_and_releases_memory(self):
        worker = self.make(enabled=False)
        self.assertEqual(worker.run_once(), 'off'); self.assertEqual(self.client.prepared, [])
        self.assertEqual(self.client.stopped, 1)
        worker = self.make(); self.client.installed = False
        self.assertEqual(worker.run_once(), 'unavailable')

    def test_settings_change_triggers_rescan(self):
        worker = self.make(); worker.run_once()
        worker.poke(); worker.run_once()
        self.assertEqual(len(self.client.prepared), 2)

    def test_idle_seconds_is_safe_off_windows(self):
        self.assertGreaterEqual(background.user_idle_seconds(), 0)


if __name__ == '__main__':
    unittest.main()


class ApiIntegrationTests(unittest.TestCase):
    def test_search_pauses_background_and_applies_device_setting(self):
        from engine.api import AppAPI
        from engine import semantic_client
        events = []
        class Background:
            def pause(self): events.append('pause')
            def resume(self): events.append('resume')
            def poke(self): events.append('poke')
            def status(self): return {'state': 'ready'}
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {'LOCALAPPDATA': temp}):
            settings.set_device('gpu')
            api = AppAPI(); api._background = Background(); api._logs = None
            def fake_search(*args):
                events.append(('search', semantic_client._config['device'])); return {'files': [], 'cancelled': False}
            with patch.object(semantic_client, 'search', side_effect=fake_search), patch.object(semantic_client, 'stop'), \
                 patch.object(AppAPI, '_begin_log', return_value=None), patch.object(AppAPI, '_finish_log', side_effect=lambda log, response, *a, **k: response):
                api.run_search([temp], ['query'], None, {'search_type': 'semantic'}, 'id')
            semantic_client._config['device'] = 'cpu'
            self.assertEqual(events, ['pause', ('search', 'gpu'), 'resume'])
            result = api.set_semantic_device('cpu')
            self.assertEqual(result['device'], 'cpu'); self.assertEqual(events[-1], 'poke')
            self.assertEqual(api.get_semantic_settings()['background'], {'state': 'ready'})
