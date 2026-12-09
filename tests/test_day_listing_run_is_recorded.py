"""A failed day-listing run is recorded, and the lane fails loudly after it has published.

Owner 2026-12-09 (parent 11:41): the reader refused its layer from 06:00Z behind green runs.
"""
import json
import os
import re
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import record_day_listing_run as R  # noqa: E402


class RunIsRecorded(unittest.TestCase):
    def test_failure_is_written_with_code_and_tail(self):
        with tempfile.TemporaryDirectory() as d:
            log = os.path.join(d, 'l.log')
            open(log, 'w', encoding='utf-8').write('a\nREFUSED, nothing written:\n  ! no zone\n')
            out = os.path.join(d, 'o.json')
            src = open(R.__file__, encoding='utf-8').read()
            self.assertIn("OUT = os.path.join(ROOT, 'data', 'day_listing_last_run.json')", src)
            R.OUT = out
            R.LAYER = os.path.join(d, 'none.json')
            self.assertEqual(R.main(['--exit-code', '1', '--log', log, '--now', '2026-12-09T10:00:00Z']), 0)
            doc = json.load(open(out, encoding='utf-8'))
            self.assertEqual(doc['exit_code'], 1)
            self.assertFalse(doc['ok'])
            self.assertIsNone(doc['layer_source_read_at'])
            self.assertIn('  ! no zone', doc['log_tail'])
            self.assertEqual(doc['last_run_at'], '2026-12-09T10:00:00Z')

    def test_the_workflow_keeps_the_code(self):
        text = open(os.path.join(ROOT, '.github', 'workflows', 'refresh-channels-30.yml'), encoding='utf-8').read()
        self.assertIn('record_day_listing_run.py --exit-code "$DAYLIST_RC"', text)
        self.assertIsNone(re.search(r'if python3 scripts/ys_day_fixtures\.py', text))

    def test_a_last_step_fails_the_run_after_the_push_when_the_code_is_not_zero(self):
        with open(os.path.join(ROOT, '.github', 'workflows', 'refresh-channels-30.yml'), encoding='utf-8') as fh:
            text = fh.read()
        step = text.split('- name: The day listing must have succeeded')[1]
        self.assertIn('if: always()', step.split('run:')[0])
        self.assertIn("data/day_listing_last_run.json", step)
        self.assertIn('sys.exit(1)', step)
        self.assertLess(text.index('git push origin HEAD:main'), text.index('The day listing must have succeeded'))


if __name__ == '__main__':
    unittest.main()
