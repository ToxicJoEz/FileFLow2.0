"""Local history: per account, encrypted, never in the diagnostics outbox."""
import base64
import hashlib
import hmac
import json
from contextlib import closing
import os
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path

from engine.admin_logs import AdminLogOutbox
from engine.api import AppAPI
from engine.local_history import HistoryManager, HistoryUnavailable, LocalHistory, account_folder


class FakeProtector:
    """Stand-in for DPAPI off Windows: keyed stream cipher + MAC, fails with the wrong entropy."""

    def _stream(self, entropy, nonce, size):
        out = b''
        counter = 0
        while len(out) < size:
            out += hashlib.sha256(entropy + nonce + counter.to_bytes(4, 'big')).digest()
            counter += 1
        return out[:size]

    def seal(self, data, entropy):
        nonce = os.urandom(16)
        body = bytes(a ^ b for a, b in zip(data, self._stream(entropy, nonce, len(data))))
        return nonce + hmac.new(entropy, nonce + body, hashlib.sha256).digest() + body

    def open(self, blob, entropy):
        nonce, tag, body = blob[:16], blob[16:48], blob[48:]
        if not hmac.compare_digest(tag, hmac.new(entropy, nonce + body, hashlib.sha256).digest()):
            raise HistoryUnavailable('wrong key')
        return bytes(a ^ b for a, b in zip(body, self._stream(entropy, nonce, len(body))))


def token(actor):
    payload = base64.urlsafe_b64encode(json.dumps({'id': actor}).encode()).decode().rstrip('=')
    return 'test.' + payload + '.sig'


A, B = 'a' * 24, 'b' * 24
RESPONSE = {'files': [{'file': 'C:/Secret/Contract_SECRET.pdf', 'matches': [{'keyword': 'x', 'context': ('word ' * 60) + '[HIGHLIGHT]invoice[/HIGHLIGHT] due ' + ('tail ' * 60)}] * 3},
                      {'file': 'C:/Secret/Other.docx', 'matches': []},
                      {'file': 'C:/Secret/Broken.pdf', 'matches': [], 'error': 'bad'}]}
OPTIONS = {'search_type': 'standard', 'match_all': True, 'exclude_keywords': ['draft'], 'fuzzy_tolerance': 2,
           'unknown_option': 'dropped'}


class LocalHistoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.stores = []

    def tearDown(self):
        for store in self.stores:
            store.close()
        self.temp.cleanup()

    def open(self, owner):
        store = LocalHistory.open(owner, self.base, FakeProtector())
        self.stores.append(store)
        return store

    def test_search_is_stored_with_full_settings_and_repeats_merge(self):
        store = self.open(A)
        first = store.record_search(['C:/Secret'], ['invoice SECRET'], ['.pdf'], OPTIONS, RESPONSE, at=1000)
        again = store.record_search(['C:/Secret'], ['invoice SECRET'], ['.pdf'], OPTIONS, RESPONSE, at=2000)
        other = store.record_search(['C:/Secret'], ['invoice SECRET'], ['.pdf'], {**OPTIONS, 'search_type': 'fuzzy'}, RESPONSE, at=3000)
        self.assertEqual(first, again)
        self.assertNotEqual(first, other)
        item = store.search(first)
        self.assertEqual(item['runs'], 2)
        self.assertEqual(item['keywords'], ['invoice SECRET'])
        self.assertEqual(item['paths'], ['C:/Secret'])
        self.assertEqual(item['extensions'], ['.pdf'])
        self.assertEqual(item['options']['exclude_keywords'], ['draft'])
        self.assertNotIn('unknown_option', item['options'])
        self.assertEqual(item['last']['matched'], 1)
        self.assertEqual(item['last']['failed'], 1)
        self.assertEqual(item['last']['found'][0]['path'], 'C:/Secret/Contract_SECRET.pdf')
        self.assertFalse(item['last']['found'][0]['exists'])
        snippet = item['last']['found'][0]['snippet']
        self.assertIn('[HIGHLIGHT]invoice[/HIGHLIGHT]', snippet)
        self.assertLessEqual(len(snippet), 200)
        self.assertEqual(item['pathStates'], {'C:/Secret': 'missing'})
        self.assertEqual([s['id'] for s in store.searches()], [other, first])
        self.assertEqual(len(store.activity(days=400 * 1000)), 0)  # Runs at t=1000 are far outside any window.
        self.assertEqual(store.counts()['runs'], 3)

    def test_nothing_readable_is_written_to_disk(self):
        store = self.open(A)
        store.record_search(['C:/Secret'], ['invoice SECRET'], None, OPTIONS, RESPONSE)
        store.record_file('C:/Secret/Opened_SECRET.xlsx', 'opened')
        store.close()
        folder = account_folder(A, self.base)
        for path in folder.iterdir():
            raw = path.read_bytes()
            self.assertNotIn(b'SECRET', raw, path.name)
            self.assertNotIn(b'Secret', raw, path.name)
            self.assertNotIn(b'invoice', raw, path.name)

    def test_accounts_are_separate_and_cannot_read_each_other(self):
        a = self.open(A)
        a.record_search(['C:/A'], ['alpha'], None, OPTIONS, RESPONSE)
        a.record_file('C:/A/a.pdf', 'opened')
        b = self.open(B)
        self.assertEqual(b.searches(), [])
        self.assertEqual(b.files(), [])
        self.assertNotEqual(account_folder(A, self.base), account_folder(B, self.base))
        # Another account's key cannot open these records even if pointed at the same folder.
        a.close()
        os.replace(account_folder(B, self.base) / 'key.bin', account_folder(A, self.base) / 'key.bin')
        with self.assertRaises(HistoryUnavailable):
            LocalHistory(A, account_folder(A, self.base), FakeProtector())

    def test_files_and_no_delete_or_pause(self):
        store = self.open(A)
        store.record_file('C:/A/one.pdf', 'previewed', at=10)
        store.record_file('C:/A/one.pdf', 'opened', at=20)
        store.record_file('C:/A/two.pdf', 'exported', at=30)
        files = store.files()
        self.assertEqual([f['path'] for f in files], ['C:/A/two.pdf', 'C:/A/one.pdf'])
        self.assertEqual(files[1]['counts'], {'previewed': 1, 'opened': 1})
        self.assertEqual(files[1]['action'], 'opened')
        for name in ('set_paused', 'clear', 'delete_search', 'delete_file'):
            self.assertFalse(hasattr(store, name))
        api = AppAPI()
        for name in ('clear_history', 'set_history_paused', 'delete_history_search', 'delete_history_file'):
            self.assertFalse(hasattr(api, name))

    def test_matches_with_context_are_kept(self):
        store = self.open(A)
        response = {'files': [{'file': f'C:/A/{n}.pdf', 'matches': [{'page': p, 'context': f'page {p} [HIGHLIGHT]term[/HIGHLIGHT] text'} for p in range(1, 30)]} for n in range(40)]}
        sid = store.record_search(['C:/A'], ['term'], None, OPTIONS, response)
        found = store.search(sid)['last']['found']
        self.assertEqual(len(found), 40)
        self.assertEqual(len(found[0]['hits']), 5)
        self.assertEqual(found[0]['hits'][1], {'page': 2, 'where': '', 'text': 'page 2 [HIGHLIGHT]term[/HIGHLIGHT] text'})
        self.assertTrue(all(len(item['hits']) == 5 for item in found))

    def test_semantic_keeps_the_best_scored_matches(self):
        store = self.open(A)
        matches = [{'location': f'Page {n}', 'context': f'passage {n}', 'score': n / 10} for n in range(8)]
        sid = store.record_search(['C:/A'], ['meaning'], None, {'search_type': 'semantic'}, {'files': [{'file': 'C:/A/x.pdf', 'matches': matches, 'score': .7}]})
        hits = store.search(sid)['last']['found'][0]['hits']
        self.assertEqual([hit['text'] for hit in hits], ['passage 7', 'passage 6', 'passage 5', 'passage 4', 'passage 3'])
        self.assertEqual(hits[0]['where'], 'Page 7')

    def test_signed_out_has_no_history(self):
        manager = HistoryManager(self.base, FakeProtector)
        with self.assertRaises(HistoryUnavailable):
            manager.for_owner(None)
        first = manager.for_owner(A)
        self.assertIs(manager.for_owner(A), first)
        second = manager.for_owner(B)
        self.assertIsNot(first, second)
        manager.close()


@unittest.skipUnless(os.name == 'nt', 'DPAPI exists only on Windows')
class WindowsProtectionTests(unittest.TestCase):
    def test_dpapi_round_trip_and_wrong_key_fails(self):
        from engine.local_history import DpapiProtector
        protector = DpapiProtector()
        sealed = protector.seal(b'invoice SECRET', b'key-one')
        self.assertNotIn(b'SECRET', sealed)
        self.assertEqual(protector.open(sealed, b'key-one'), b'invoice SECRET')
        with self.assertRaises(HistoryUnavailable):
            protector.open(sealed, b'key-two')

    def test_real_store_on_windows(self):
        with tempfile.TemporaryDirectory() as folder:
            store = LocalHistory.open(A, folder)
            sid = store.record_search(['C:/Secret'], ['invoice SECRET'], None, OPTIONS, RESPONSE)
            self.assertEqual(store.search(sid)['keywords'], ['invoice SECRET'])
            store.close()
            for path in account_folder(A, folder).iterdir():
                self.assertNotIn(b'SECRET', path.read_bytes())


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.api = AppAPI()
        self.api._history = HistoryManager(self.base / 'history', FakeProtector)
        self.api._diagnostics_token = token(A)
        self.api._logs = AdminLogOutbox(lambda: self.api._diagnostics_token, self.base / 'diag', start_worker=False)
        self.folder = self.base / 'docs'
        self.folder.mkdir()
        (self.folder / 'Notes_SECRET.txt').write_text('the invoice SECRETWORD is overdue', encoding='utf-8')

    def tearDown(self):
        self.api._logs.close()
        self.api._history.close()
        self.temp.cleanup()

    def test_search_goes_to_history_but_never_to_the_outbox(self):
        response = self.api.run_search([str(self.folder)], ['SECRETWORD'], None, {'search_type': 'standard'})
        self.assertEqual(len([f for f in response['files'] if f.get('matches')]), 1)
        searches = self.api.get_history_searches()['searches']
        self.assertEqual(searches[0]['keywords'], ['SECRETWORD'])
        self.assertEqual(searches[0]['pathStates'], {str(self.folder): 'folder'})
        self.assertEqual(searches[0]['last']['found'][0]['path'], str(self.folder / 'Notes_SECRET.txt'))
        self.assertTrue(searches[0]['last']['found'][0]['exists'])
        self.assertIn('SECRETWORD', searches[0]['last']['found'][0]['snippet'])
        self.assertEqual(len(searches[0]['last']['found'][0]['hits']), 1)
        self.assertTrue(self.api.get_history_files()['files'])
        with closing(sqlite3.connect(self.base / 'diag' / 'outbox.sqlite3')) as connection:
            rows = connection.execute('SELECT payload FROM outbox').fetchall()
        self.assertTrue(rows)
        for (payload,) in rows:
            self.assertNotIn('SECRET', payload)
            self.assertNotIn(str(self.folder), payload)

    def test_a_real_search_saves_its_top_five_matches(self):
        (self.folder / 'many.txt').write_text('\n'.join(f'line {n} has SECRETWORD inside' for n in range(9)), encoding='utf-8')
        self.api.run_search([str(self.folder)], ['SECRETWORD'], None, {'search_type': 'standard'})
        found = self.api.get_history_searches()['searches'][0]['last']['found']
        many = next(item for item in found if item['path'].endswith('many.txt'))
        self.assertEqual(many['matches'], 9)
        self.assertEqual([hit['where'] for hit in many['hits']], ['Line 1', 'Line 2', 'Line 3', 'Line 4', 'Line 5'])
        self.assertIn('[HIGHLIGHT]SECRETWORD[/HIGHLIGHT]', many['hits'][4]['text'])

    def test_switching_and_signing_out(self):
        self.api.run_search([str(self.folder)], ['SECRETWORD'], None, {'search_type': 'standard'})
        self.api._diagnostics_token = token(B)
        self.assertEqual(self.api.get_history_searches()['searches'], [])
        self.api._diagnostics_token = token(A)
        self.assertEqual(len(self.api.get_history_searches()['searches']), 1)
        self.api._diagnostics_token = None
        self.assertTrue(self.api.get_history_searches()['unavailable'])

    def test_history_failure_never_breaks_search(self):
        self.api._history = HistoryManager(self.base / 'history', lambda: (_ for _ in ()).throw(HistoryUnavailable('no dpapi')))
        response = self.api.run_search([str(self.folder)], ['SECRETWORD'], None, {'search_type': 'standard'})
        self.assertNotIn('error', response)
        self.assertTrue(self.api.get_history_status()['unavailable'])


if __name__ == '__main__':
    unittest.main()
