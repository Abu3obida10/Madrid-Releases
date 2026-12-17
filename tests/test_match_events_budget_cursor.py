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


class TheTailTheWindowDropped(unittest.TestCase):
    """Owner 2026-12-17 (parent): 95 rows, 231 goals without a player_id, every one 228-382 h old.

    A row that leaves `--hours-back` is not in the candidate list at all, so the cursor cannot order it and no run
    asks for it again. The backfill is the only path to those rows, and it is capped: ten a cycle, least recently
    read first.
    """

    def _args(self, **over):
        class A:
            validity_hours = 24
            reread_window_hours = 336
            reread_limit = 10
        for k, v in over.items():
            setattr(A, k, v)
        return A()

    def _centre(self, key, hours_old, status='finished'):
        now = dt.datetime.now(dt.timezone.utc)
        return {'match_key': key, 'status': status, 'score_home': 1, 'score_away': 0,
                'home_ar': 'أ', 'away_ar': 'ب',
                'kickoff_utc': (now - dt.timedelta(hours=hours_old)).strftime('%Y-%m-%dT%H:%M:%SZ')}

    def _old(self, key, hours_since_read, absent=None, player_id=None):
        now = dt.datetime.now(dt.timezone.utc)
        goal = {'type': 'goal', 'player_ar': 'لاعب'}
        if player_id:
            goal['player_id'] = player_id
        if absent:
            goal['player_id_absent'] = absent
        return {'match_key': key, 'read_at_utc': (now - dt.timedelta(hours=hours_since_read))
                .strftime('%Y-%m-%dT%H:%M:%SZ'), 'events': [goal]}

    def test_a_row_past_the_window_that_owes_an_id_is_offered(self):
        centre = [self._centre('old', 300)]
        old = {'old': self._old('old', 290, absent='no_player_on_event')}
        picked, unreachable = E.rows_past_the_window(centre, old, dt.datetime.now(dt.timezone.utc), self._args())
        self.assertEqual([m['match_key'] for m in picked], ['old'])
        self.assertEqual(unreachable, 0)

    def test_a_row_the_source_has_no_id_for_is_not_offered(self):
        """`no_source_id` is the source's own gap: a re-read costs a request and finds nothing."""
        centre = [self._centre('src', 300)]
        old = {'src': self._old('src', 290, absent='no_source_id')}
        picked, unreachable = E.rows_past_the_window(centre, old, dt.datetime.now(dt.timezone.utc), self._args())
        self.assertEqual(picked, [])
        self.assertEqual(unreachable, 0)

    def test_a_row_already_read_inside_the_validity_window_is_not_offered(self):
        centre = [self._centre('fresh', 300)]
        old = {'fresh': self._old('fresh', 2, absent='no_player_on_event')}
        picked, _ = E.rows_past_the_window(centre, old, dt.datetime.now(dt.timezone.utc), self._args())
        self.assertEqual(picked, [])

    def test_the_cap_is_ten_and_the_least_recently_read_go_first(self):
        centre = [self._centre('r%d' % n, 300) for n in range(25)]
        old = {'r%d' % n: self._old('r%d' % n, 100 + n, absent='no_player_on_event') for n in range(25)}
        picked, _ = E.rows_past_the_window(centre, old, dt.datetime.now(dt.timezone.utc), self._args())
        self.assertEqual(len(picked), 10)
        self.assertEqual(picked[0]['match_key'], 'r24', 'the least recently read row is not first: %r'
                         % [m['match_key'] for m in picked[:3]])

    def test_a_row_that_owes_an_id_and_left_the_centre_is_counted_not_dropped(self):
        picked, unreachable = E.rows_past_the_window(
            [], {'gone': self._old('gone', 300, absent='no_player_on_event')},
            dt.datetime.now(dt.timezone.utc), self._args())
        self.assertEqual(picked, [])
        self.assertEqual(unreachable, 1, 'a row nobody can re-read still owes an id, and the count must say so')

    def test_a_row_whose_goals_all_carry_an_id_is_not_offered(self):
        centre = [self._centre('done', 300)]
        old = {'done': self._old('done', 290, player_id='12345')}
        picked, _ = E.rows_past_the_window(centre, old, dt.datetime.now(dt.timezone.utc), self._args())
        self.assertEqual(picked, [])
