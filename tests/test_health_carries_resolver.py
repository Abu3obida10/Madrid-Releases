"""health.json says how the resolver ended, and says so honestly when it has no record.

Owner 2026-12-09 (parent 10:19): the resolver's exit code landed in a run annotation nobody opens, and
data/fotmob_id_fixes.json sat at its 2026-12-06 stamp through at least two cycles with nothing on disk saying why.
The lane writes data/resolver_last_run.json; this reads it into health.json.

The one case that must never look like success is the one with no file at all: `present: false` and a null code,
never a zero.
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'feed_gate'))

import validate_feeds as V  # noqa: E402


def _tree(record=None):
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, 'data'))
    if record is not None:
        with open(os.path.join(d, 'data', 'resolver_last_run.json'), 'w', encoding='utf-8') as fh:
            json.dump(record, fh, ensure_ascii=False)
    return d


class TheBlockSaysWhatHappened(unittest.TestCase):
    def test_a_failed_run_carries_its_code(self):
        d = _tree({'exit_code': 1, 'ran_at': '2026-12-09T10:40:00Z',
                   'fixes_updated_at': '2026-12-06T21:32:17Z', 'fixes_matches': 206,
                   'log_tail': ['a', 'b', 'c', '429 too many requests']})
        b = V.resolver_block(d)
        self.assertTrue(b['present'])
        self.assertEqual(b['exit_code'], 1)
        self.assertFalse(b['ok'])
        self.assertEqual(b['fixes_updated_at'], '2026-12-06T21:32:17Z')
        self.assertEqual(b['log_tail'], ['b', 'c', '429 too many requests'])

    def test_a_clean_run_is_ok(self):
        b = V.resolver_block(_tree({'exit_code': 0, 'ran_at': '2026-12-09T10:40:00Z'}))
        self.assertEqual(b['exit_code'], 0)
        self.assertTrue(b['ok'])

    def test_no_record_is_not_a_zero(self):
        b = V.resolver_block(_tree())
        self.assertFalse(b['present'])
        self.assertIsNone(b['exit_code'])
        self.assertIsNone(b['ok'])
        self.assertIn('no resolver run recorded', b['note'])

    def test_the_age_of_the_fixes_file_is_a_number(self):
        # Owner 2026-12-09 (parent 10:21): the fixes file stood still from 2026-12-06 and nobody noticed.
        b = V.resolver_block(_tree({'exit_code': 0, 'fixes_updated_at': '2026-12-06T21:32:17Z'}))
        self.assertIsInstance(b['fixes_age_hours'], float)
        self.assertGreater(b['fixes_age_hours'], 24)

    def test_no_stamp_is_a_null_age_not_a_zero(self):
        b = V.resolver_block(_tree({'exit_code': 0}))
        self.assertIsNone(b['fixes_age_hours'])

    def test_a_broken_record_does_not_raise(self):
        d = _tree()
        with open(os.path.join(d, 'data', 'resolver_last_run.json'), 'w', encoding='utf-8') as fh:
            fh.write('{not json')
        b = V.resolver_block(d)
        self.assertFalse(b['present'])
        self.assertIsNone(b['exit_code'])


class TheHealthFileCarriesIt(unittest.TestCase):
    def test_the_written_health_file_has_the_resolver_block(self):
        d = _tree({'exit_code': 1, 'ran_at': '2026-12-09T10:40:00Z',
                   'fixes_updated_at': '2026-12-06T21:32:17Z', 'fixes_matches': 206, 'log_tail': ['429']})
        health = os.path.join(d, 'health.json')
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            V.main(['--dir', d, '--health', health, '--baseline', os.path.join(d, 'base.json'),
                    '--history', os.path.join(d, 'hist.json')])
        doc = json.load(open(health, encoding='utf-8'))
        self.assertIn('resolver', doc)
        self.assertEqual(doc['resolver']['exit_code'], 1)
        self.assertFalse(doc['resolver']['ok'])

    def test_a_missing_record_still_writes_a_block(self):
        d = _tree()
        health = os.path.join(d, 'health.json')
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            V.main(['--dir', d, '--health', health, '--baseline', os.path.join(d, 'base.json'),
                    '--history', os.path.join(d, 'hist.json')])
        doc = json.load(open(health, encoding='utf-8'))
        self.assertFalse(doc['resolver']['present'])
        self.assertIsNone(doc['resolver']['exit_code'])


if __name__ == '__main__':
    unittest.main()
