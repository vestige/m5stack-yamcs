"""通信確認の成功依存と、既存ダンプの独立性を検証する。"""
import contextlib
import importlib.util
import io
import pathlib
import unittest
from types import SimpleNamespace
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('plan_passes', pathlib.Path(__file__).parents[1] / 'tools/plan_passes.py')
plan = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plan)


class PassRequestsTest(unittest.TestCase):
    def test_release_and_dump_depend_on_successful_check(self):
        items = []
        def save(args, **item):
            item['id'] = str(len(items))
            items.append(item)
            return item
        args = SimpleNamespace(start=2, interval=10, duration=2, passes=2)
        with patch.object(plan, 'ensure_view'), patch.object(plan, 'save_item', side_effect=save):
            with contextlib.redirect_stdout(io.StringIO()):
                plan.create(args)
        for number in (1, 2):
            check = next(i for i in items if i['name'] == f'通信の確認 {number}')
            release = next(i for i in items if i['name'] == f'ミッション要求 {number}')
            dump = next(i for i in items if i['name'] == f'ダンプ {number}')
            expected = [{'itemId': check['id'], 'startCondition': 'ON_SUCCESS'}]
            self.assertEqual(release['predecessors'], expected)
            self.assertEqual(dump['predecessors'], expected)
            self.assertTrue(release['autoStart'])
            self.assertEqual(release['activityDefinition']['args']['script'], 'release_requests.py')


if __name__ == '__main__':
    unittest.main()
