"""A scorers run that failed writes why, and a failure never moves last_success_utc."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import write_match_scorers_status as w  # noqa: E402


class AFailedRunSaysWhy(unittest.TestCase):
    def test_a_failure_keeps_the_previous_success_and_records_the_reason(self):
        prev = {'last_success_utc': '2026-12-15T10:00:00Z', 'items': 40}
        doc = w.build(prev, ok=False, reason='line 34 exited 1', now='2026-12-15T18:00:00Z')
        self.assertFalse(doc['ok'])
        self.assertEqual(doc['last_success_utc'], '2026-12-15T10:00:00Z')
        self.assertEqual(doc['reason'], 'line 34 exited 1')
        self.assertEqual(doc['last_attempt_utc'], '2026-12-15T18:00:00Z')

    def test_a_published_run_moves_the_success(self):
        doc = w.build({'last_success_utc': '2026-12-15T10:00:00Z'}, ok=True, now='2026-12-15T18:00:00Z')
        self.assertTrue(doc['ok'])
        self.assertEqual(doc['last_success_utc'], '2026-12-15T18:00:00Z')
        self.assertEqual(doc['reason'], 'published')

    def test_the_reason_file_is_read_and_trimmed(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, 'reason.txt')
        open(p, 'w', encoding='utf-8').write('line 96 exited 1\n')
        out = os.path.join(d, 'status.json')
        w.main(['--write', '--reason-file', p, '--path', out])
        doc = json.load(open(out, encoding='utf-8'))
        self.assertEqual(doc['reason'], 'line 96 exited 1')
        self.assertFalse(doc['ok'])


if __name__ == '__main__':
    unittest.main()


class TheLaneCallsIt(unittest.TestCase):
    def test_the_workflow_writes_the_status_on_every_run(self):
        import io
        p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         '.github', 'workflows', 'refresh-match-scorers.yml')
        text = io.open(p, encoding='utf-8').read()
        self.assertIn('scripts/write_match_scorers_status.py --write', text)
        self.assertIn('if: always()', text)
        self.assertIn('health/match_scorers_status.json', text)
