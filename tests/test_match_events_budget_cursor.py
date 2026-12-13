import datetime as dt
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import build_match_events as E


class BudgetCursor(unittest.TestCase):
    def test_next_run_starts_after_last_attempt_not_after_the_budget_tail(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            now = dt.datetime.now(dt.timezone.utc)
            rows = [dict(match_key='m%d' % n, followed=True, status='finished',
                         kickoff_utc=(now-dt.timedelta(hours=n+1)).strftime('%Y-%m-%dT%H:%M:%SZ'))
                    for n in range(3)]
            (root/'center.json').write_text(json.dumps({'matches': rows}), encoding='utf-8')
            # the cards file is an output of this run like the others: without `--cards-out` it lands on the
            # repository's match_cards.json and the run leaves the tree changed
            args = ['--center', str(root/'center.json'), '--existing', str(root/'old.json'),
                    '--state', str(root/'cache/state.json'), '--out', str(root/'new.json'),
                    '--report', str(root/'report.json'), '--cards-out', str(root/'cards.json'),
                    '--budget-seconds', '1']
            for first, last in (('m0', 'm0'), ('m1', 'm1'), (None, 'm1')):
                clock = [0, 0, 2, 2] if first else [0, 2, 2, 2]
                with patch.object(E.time, 'time', side_effect=clock), \
                     patch.object(E, 'find_game', side_effect=RuntimeError('no matching game')) as find:
                    self.assertEqual(E.main(args), 0)
                if first:
                    self.assertEqual(find.call_args.args[0]['match_key'], first)
                    self.assertEqual(find.call_count, 1)
                else:
                    find.assert_not_called()
                read = lambda name: json.loads((root/name).read_text(encoding='utf-8'))
                self.assertEqual(read('cache/state.json')['cursor'], last)
                counts = read('new.json')['counts']
                self.assertEqual((counts['candidates'], counts['built_this_run'], counts['skipped_budget']),
                                 (3, 0, 2 if first else 3))
                self.assertEqual(read('report.json')['skipped_budget'], counts['skipped_budget'])
                gate = subprocess.run([sys.executable, str(ROOT/'scripts/check_match_events_cycle.py'),
                                       str(root/'new.json')], capture_output=True, text=True)
                self.assertEqual(gate.returncode, 1)
                self.assertIn('no event row built', gate.stdout)

    def test_a_published_build_with_consistent_counters_passes(self):
        from check_match_events_cycle import check
        doc = dict(counts=dict(candidates=3, built_this_run=1, skipped_budget=2), built=1, read_this_run=['m0'])
        self.assertIsNone(check(doc))
        doc['counts']['skipped_budget'] = 3
        self.assertEqual(check(doc), 'cycle counters disagree with the rows this run read')
