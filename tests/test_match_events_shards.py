"""One shard per match, the shards add up to the source, and a missing shard is named rather than answered empty.

Owner 2026-12-18 (parent 10:22 Cairo): «match_events/<key>.json لكل ماتش، وكل شظية تحت 100 كيلوبايت ... حارس: مجموع
الأحداث في الشظايا = عدد الأحداث في match_events.json بالظبط ... وماتش ليه صف في match_center وملهوش شظية يتقال
بالاسم، مش يرجع events: []».
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import split_match_events_by_key as S  # noqa: E402

SCRIPT = os.path.join(ROOT, 'scripts', 'split_match_events_by_key.py')
KEY = '2026-12-18|19:00|ys:1|ys:2'


def a_source(events=2):
    return {'generated_utc': '2026-12-18T00:00:00Z',
            'matches': [{'match_key': KEY, 'events': [{'minute': i, 'text': 'x' * 50} for i in range(events)]}]}


class TheShards(unittest.TestCase):
    def run_it(self, source, *args, root=None):
        if root is None:
            root = tempfile.mkdtemp()
            self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        json.dump(source, open(os.path.join(root, 'match_events.json'), 'w', encoding='utf-8'))
        done = subprocess.run([sys.executable, SCRIPT, '--root', root] + list(args), capture_output=True, text=True)
        return done, root

    def test_a_shard_carries_its_key_and_its_events(self):
        done, root = self.run_it(a_source(), '--write')
        self.assertEqual(0, done.returncode, done.stdout)
        name = S.shard_name(KEY)
        body = json.load(open(os.path.join(root, 'match_events', name), encoding='utf-8'))
        self.assertEqual(KEY, body['key'])
        self.assertEqual(2, len(body['events']))
        self.assertEqual('2026-12-18T00:00:00Z', body['generated_utc'])

    def test_the_shards_add_up_to_the_source(self):
        done, root = self.run_it(a_source(3), '--write')
        self.assertEqual(0, done.returncode, done.stdout)
        self.assertEqual(0, self.run_it(a_source(3), '--check', root=root)[0].returncode)

    def test_a_missing_shard_is_named_not_answered_empty(self):
        done, root = self.run_it(a_source(), '--write')
        os.unlink(os.path.join(root, 'match_events', S.shard_name(KEY)))
        check, _ = self.run_it(a_source(), '--check', root=root)
        self.assertEqual(1, check.returncode)
        self.assertIn('have no shard', check.stdout)

    def test_a_lost_event_fails_the_count(self):
        done, root = self.run_it(a_source(3), '--write')
        path = os.path.join(root, 'match_events', S.shard_name(KEY))
        body = json.load(open(path, encoding='utf-8'))
        body['events'] = body['events'][:2]
        json.dump(body, open(path, 'w', encoding='utf-8'))
        check, _ = self.run_it(a_source(3), '--check', root=root)
        self.assertEqual(1, check.returncode)
        self.assertIn('in no shard', check.stdout)

    def test_a_shard_over_the_budget_is_refused_by_name(self):
        done, root = self.run_it(a_source(4000), '--write')
        self.assertEqual(1, done.returncode)
        self.assertIn('over the', done.stdout)

    def test_a_source_that_cannot_be_read_is_not_a_pass(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        done = subprocess.run([sys.executable, SCRIPT, '--root', root, '--check'], capture_output=True, text=True)
        self.assertEqual(3, done.returncode)
        self.assertIn('::error::', done.stdout)


if __name__ == '__main__':
    unittest.main()
