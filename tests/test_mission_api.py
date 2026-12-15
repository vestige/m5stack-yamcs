"""機器や YAMCS に接続せず、受付・発行と再起動後の二重発行防止を確認する。"""
import importlib.util
import pathlib
import tempfile
from concurrent.futures import ThreadPoolExecutor
import unittest
import urllib.error
from types import SimpleNamespace
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("mission_api", pathlib.Path(__file__).parents[1] / "tools/mission_api.py")
api = importlib.util.module_from_spec(spec)
spec.loader.exec_module(api)


class MissionRequestsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.log = patch.object(api, 'LOG', pathlib.Path(self.temp.name) / 'requests.jsonl')
        self.log.start()
        self.addCleanup(self.log.stop)
        self.args = SimpleNamespace(instance='gnss')
        self.body = dict(color='CYAN', duration=60, requester='test')
        self.calls = []
        self.mode = 'NOMINAL'
        self.acquired = True
        self.power = True
        self.fail = False
        self.mock = patch.object(api, 'yamcs', side_effect=self.yamcs)
        self.mock.start()
        self.addCleanup(self.mock.stop)

    def yamcs(self, args, path, body=None):
        self.calls.append((path, body))
        if path.endswith('/Mode'):
            return dict(acquisitionStatus='ACQUIRED' if self.acquired else 'EXPIRED', engValue=dict(stringValue=self.mode))
        if path.endswith('/PayloadPower'):
            return dict(acquisitionStatus='ACQUIRED', engValue=dict(booleanValue=self.power))
        if body is not None:
            if self.fail:
                raise urllib.error.URLError('response lost')
            return {'id': 'command-1'}
        if '/archive/' in path:
            return {'attr': []}
        return {'items': []}

    def test_off_pass_accepts_even_stale_safe_and_persists(self):
        self.acquired = False
        self.mode = 'SAFE'
        record = api.submit(self.args, self.body)
        self.assertEqual(api.load_requests(), [record])
        self.assertEqual(api.status_of(self.args, record)[0], '計画済み')
        self.assertFalse(any(body is not None for _, body in self.calls))

    def test_known_unsafe_rejected(self):
        self.mode = 'SAFE'
        with self.assertRaises(api.Rejected):
            api.submit(self.args, self.body)
        self.mode = 'NOMINAL'
        self.power = False
        with self.assertRaises(api.Rejected):
            api.submit(self.args, self.body)
        self.assertEqual(api.load_requests(), [])

    def test_release_one_fifo_and_blocks_outstanding(self):
        api.submit(self.args, self.body)
        api.submit(self.args, self.body)
        self.assertEqual(api.release(self.args)['id'], 1)
        records = api.load_requests()
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0]['commandId'], 'command-1')
        self.assertEqual(records[1]['state'], 'PLANNED')
        with self.assertRaises(api.Rejected):
            api.release(self.args)
        self.assertEqual(sum(body is not None for _, body in self.calls), 1)

    def test_release_rechecks_satellite(self):
        api.submit(self.args, self.body)
        self.acquired = False
        with self.assertRaises(api.Rejected):
            api.release(self.args)
        self.assertEqual(api.load_requests()[0]['state'], 'PLANNED')

    def test_unknown_result_is_not_reissued(self):
        api.submit(self.args, self.body)
        self.fail = True
        with self.assertRaises(api.Rejected):
            api.release(self.args)
        record = api.load_requests()[0]
        self.assertEqual(api.status_of(self.args, record)[0], '要確認')
        self.fail = False
        with self.assertRaises(api.Rejected):
            api.release(self.args)
        self.assertEqual(sum(body is not None for _, body in self.calls), 1)

    def test_concurrent_release_only_issues_once(self):
        api.submit(self.args, self.body)
        def attempt():
            try:
                return api.release(self.args)['released']
            except api.Rejected:
                return 0
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sum(pool.map(lambda _: attempt(), range(2))), 1)
        self.assertEqual(sum(body is not None for _, body in self.calls), 1)

    def test_empty_release_does_not_query_satellite(self):
        self.assertEqual(api.release(self.args)['released'], 0)
        self.assertEqual(self.calls, [])

    def test_invalid_request_not_saved(self):
        for body in ({**self.body, 'color': 'BLACK'}, {**self.body, 'duration': 0}):
            with self.assertRaises(api.Rejected):
                api.submit(self.args, body)
        self.assertEqual(api.load_requests(), [])

    def test_legacy_record_keeps_command_history_status(self):
        self.assertEqual(api.status_of(self.args, {'id': 1, 'commandId': 'old'})[0], '承認待ち')

    def test_next_pass_filters_and_orders(self):
        with patch.object(api, 'yamcs', return_value={'items': [
            {'start': '2099-01-02T00:00:00Z', 'tags': ['pass-plan', 'pass']},
            {'start': '2099-01-01T00:00:00Z', 'tags': ['pass-plan', 'pass']},
            {'start': '2098-01-01T00:00:00Z', 'tags': ['pass-plan', 'link']},
        ]}):
            self.assertEqual(api.next_pass(self.args), '2099-01-01T00:00:00.000Z')


if __name__ == '__main__':
    unittest.main()
