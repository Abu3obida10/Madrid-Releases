"""A reason is not its own state, a fixture in the future was not «not played», and a backfill entry is a promise.

Owner 2026-12-18 (parent 09:11 Cairo). Measured on the served match_stats.json at 2026-12-18T07:06:56Z: 43 empty
rows, and three of them carried the fallback reason «no stats for this fixture and the row records no reason beyond
its state» - a reason that points at itself. Two were `ys_only`, one was `not_played` on a kickoff a month away.

And five of the six finished matches with no stats row sit in data/stats_backfill.json, added 2026-12-07T23:50:00Z -
inside the 24-hour window once, then never eligible again - with no row to show for it. The list said the gap was
covered; the file said it was not.

Owner 2026-12-18 (parent 09:16 Cairo): the fix is not a longer window, it is that every entry records its outcome -
`row_written` / `rejected:<why>` / `source_has_no_statistics` / `never_attempted`. Measured on 365 for all six
fixtures (2026-12-18T07:16Z): every one of their game documents carries no `statistics` key at all, so those six are
`source_has_no_statistics` - a final answer, and green whatever their age. The other twenty are `never_attempted`,
which is red, and stays red until somebody reads them.
"""
import datetime as dt
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))
import build_match_stats as B
import guard_a_backfill_entry_that_never_became_a_row as G

NOW = dt.datetime(2026, 12, 18, 7, 0, tzinfo=dt.timezone.utc)


class AReasonIsNotItsOwnState(unittest.TestCase):
    def test_every_state_that_can_ship_empty_has_a_reason_of_its_own(self):
        for state in ('ys_only', 'not_played', 'not_started', 'no_fotmob_id', 'not_read',
                      'outside_read_window', 'fotmob_unreadable', 'finished'):
            self.assertIn(state, B.EMPTY_STATS_REASON, '%s would fall through to the fallback string' % state)
            self.assertNotIn('no reason beyond its state', B.EMPTY_STATS_REASON[state])

    def test_the_fallback_string_is_not_reachable_for_a_known_state(self):
        self.assertIsNone(B.EMPTY_STATS_REASON.get('a_state_the_lane_never_writes'))


class AFutureFixtureIsNotNotPlayed(unittest.TestCase):
    def test_a_fixture_a_month_away_becomes_not_started_and_keeps_what_it_was(self):
        rows = [{'match_key': '2027-01-07|20:00|ys:10260|ys:10261', 'state': 'not_played',
                 'stats': None, 'kickoff_utc': '2027-01-07T20:00:00Z'}]
        got = B.rewrite_not_played_on_a_future_kickoff(rows, NOW)
        self.assertEqual(got, ['2027-01-07|20:00|ys:10260|ys:10261'])
        self.assertEqual(rows[0]['state'], 'not_started')
        self.assertEqual(rows[0]['state_was'], 'not_played')
        self.assertIn('has not started', rows[0]['stats_absent']['reason'])

    def test_a_fixture_that_was_due_stays_not_played(self):
        rows = [{'match_key': 'past', 'state': 'not_played', 'stats': None,
                 'kickoff_utc': '2026-12-01T20:00:00Z'}]
        self.assertEqual(B.rewrite_not_played_on_a_future_kickoff(rows, NOW), [])
        self.assertEqual(rows[0]['state'], 'not_played')


class ABackfillEntryIsAPromise(unittest.TestCase):
    def _bf(self, key, added, outcome=None):
        e = {'reason': 'why', 'added_at': added}
        if outcome is not None:
            e['outcome'] = outcome
        return {'added_at': added, 'matches': {key: e}}

    def test_an_entry_that_says_nothing_about_what_happened_is_red(self):
        r = G.measure(self._bf('k1', '2026-12-18T06:00:00Z'), {'matches': []}, now=NOW, days=2)
        self.assertEqual(r['verdict'], 'red')
        self.assertEqual(r['without_an_outcome'][0]['match_key'], 'k1')

    def test_a_promise_nobody_tried_to_keep_is_red(self):
        r = G.measure(self._bf('k1', '2026-12-07T23:50:00Z', 'never_attempted'), {'matches': []}, now=NOW, days=2)
        self.assertEqual(r['verdict'], 'red')
        self.assertEqual(r['over_the_line'][0]['outcome'], 'never_attempted')

    def test_the_source_saying_it_has_none_is_an_answer_not_a_failure(self):
        r = G.measure(self._bf('k1', '2026-12-07T23:50:00Z', 'source_has_no_statistics'),
                      {'matches': []}, now=NOW, days=2)
        self.assertEqual(r['verdict'], 'green', 'a final answer must never be red for its age')

    def test_a_written_row_and_a_recorded_refusal_are_green(self):
        for outcome in ('row_written', 'rejected:page_judged_another_match'):
            r = G.measure(self._bf('k1', '2026-12-07T23:50:00Z', outcome), {'matches': []}, now=NOW, days=2)
            self.assertEqual(r['verdict'], 'green', outcome)

    def test_an_entry_whose_row_has_stats_is_green_whatever_it_says(self):
        r = G.measure(self._bf('k1', '2026-12-07T23:50:00Z', 'never_attempted'),
                      {'matches': [{'match_key': 'k1', 'stats': [{'x': 1}]}]}, now=NOW, days=2)
        self.assertEqual(r['verdict'], 'green')

    def test_the_real_list_is_measured_and_every_entry_records_its_outcome(self):
        with open(os.path.join(HERE, '..', 'data', 'stats_backfill.json'), encoding='utf-8') as fh:
            bf = json.load(fh)
        r = G.measure(bf, {'matches': [], 'generated_utc': '2026-12-18T07:14:00Z'}, now=NOW, days=2)
        self.assertEqual(r['stats_stamp'], '2026-12-18T07:14:00Z')
        self.assertEqual(r['without_an_outcome'], [], 'every entry states what happened to it')
        outcomes = {e.get('outcome') for e in bf['matches'].values()}
        self.assertIn('source_has_no_statistics', outcomes)
        self.assertIn('never_attempted', outcomes)


if __name__ == '__main__':
    unittest.main()
