"""status in match_center.json is one of the four words the app knows, or null with its reason named.

Owner 2026-12-07 (parent): the app lowercases status and knows exactly live, finished, not_started and postponed.
Anything else it treats as not_started, so a stray word does not fail loudly - it hides the fixture from an
upcoming list. The channels lane had been writing its kickoff-corroboration label into status, which is how
'single-source' and 'two-source' reached the served file and how today's fixtures dropped out of the list.

So this pins three things:
  * every served row's status is one of the four, or null with status_unresolved explaining why it cannot be told;
  * a corroboration label is not a state: it moves to kickoff_state, and status is derived from the match itself;
  * a match that has a result and is past its play window is finished, not not_started, whatever label it carried.
"""
import datetime as dt
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CENTER = os.path.join(ROOT, 'match_center.json')
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_center as bmc  # noqa: E402

NOW = dt.datetime(2026, 12, 7, 12, 0, 0)


def rec(**kw):
    base = {'match_key': '2026-12-07|18:00|ys:1|ys:2', 'kickoff_utc': '2026-12-07T18:00:00Z',
            'status': None, 'score': {}, 'home_ar': 'أ', 'away_ar': 'ب'}
    base.update(kw)
    return base


class ResolveStatus(unittest.TestCase):
    def test_a_kickoff_ahead_is_not_started_whatever_label_it_carried(self):
        for label, kept in (('single-source', 'single_source'), ('two-source', 'corroborated'), ('scheduled', None)):
            status, kickoff_state, why = bmc.resolve_status(rec(status=label, kickoff_utc='2026-12-07T18:00:00Z'), NOW)
            self.assertEqual(status, 'not_started', label)
            self.assertIsNone(why, label)
            if kept:
                self.assertEqual(kickoff_state, kept, label)

    def test_a_result_past_the_play_window_is_finished_not_the_label(self):
        status, kickoff_state, why = bmc.resolve_status(
            rec(status='scheduled', kickoff_utc='2026-12-06T13:30:00Z', score={'home': 2, 'away': 1}), NOW)
        self.assertEqual(status, 'finished')
        self.assertIsNone(why)

    def test_a_result_inside_the_play_window_is_live(self):
        status, _, _ = bmc.resolve_status(
            rec(status='single-source', kickoff_utc='2026-12-07T11:30:00Z', score={'home': 1, 'away': 0}), NOW)
        self.assertEqual(status, 'live')

    def test_a_past_kickoff_with_no_result_is_null_and_says_so(self):
        status, _, why = bmc.resolve_status(rec(status='scheduled', kickoff_utc='2026-12-06T13:30:00Z'), NOW)
        self.assertIsNone(status)
        self.assertIn('no result was read', why)

    def test_a_stored_not_started_on_a_kickoff_that_passed_is_not_believed(self):
        # Owner 2026-12-08 (parent 12:59Z): a preseeded row says not_started because the match had not started when
        # the row was written. Once the kickoff is behind us the time decides, not the stored word.
        status, _, why = bmc.resolve_status(rec(status='not_started', kickoff_utc='2026-12-07T11:30:00Z'), NOW)
        self.assertIsNone(status)
        self.assertIn('no result was read', why)

    def test_a_stored_not_started_with_a_result_inside_the_window_is_live(self):
        status, _, why = bmc.resolve_status(
            rec(status='not_started', kickoff_utc='2026-12-07T11:30:00Z', score={'home': 1, 'away': 0}), NOW)
        self.assertEqual(status, 'live')
        self.assertIsNone(why)

    def test_the_four_words_pass_through(self):
        # 2026-12-15 (owner): a stored word passes through, but `finished` now needs a kickoff behind it. A fixture
        # whose own kickoff is still ahead cannot have finished, and the word used to pass on that row untouched -
        # which is how the return leg of Raja v Al Ahly published as finished five weeks early.
        for word in bmc.APP_STATUSES:
            ko = '2026-12-07T06:00:00Z' if word == 'finished' else '2026-12-07T18:00:00Z'
            status, _, why = bmc.resolve_status(rec(status=word, kickoff_utc=ko), NOW)
            self.assertEqual(status, word)
            self.assertIsNone(why)

    def test_a_cancelled_match_is_not_drawn_as_postponed(self):
        status, _, why = bmc.resolve_status(rec(status='cancelled', kickoff_utc='2026-12-06T13:30:00Z'), NOW)
        self.assertIsNone(status)
        self.assertIn('cancelled', why)

    def test_a_row_with_no_kickoff_time_is_null_and_says_so(self):
        status, _, why = bmc.resolve_status(rec(status='single-source', kickoff_utc=None), NOW)
        self.assertIsNone(status)
        self.assertIn('no kickoff time', why)


class ServedFile(unittest.TestCase):
    def setUp(self):
        with open(CENTER, encoding='utf-8') as f:
            self.doc = json.load(f)

    def _bad(self, test):
        import centre_row_checks as C
        return [f['match_key'] for f in C.row_failures(self.doc, {'matches': []}, set()) if f['test'] == test]

    def test_every_row_speaks_the_app_vocabulary(self):
        bad = self._bad('status_vocabulary')
        self.assertEqual(bad, [], 'a status the app does not know hides the fixture: %r' % bad[:5])

    def test_no_corroboration_label_survives_in_status(self):
        bad = self._bad('status_label')
        self.assertEqual(bad, [], bad[:5])

    def test_an_unresolved_row_carries_no_state_and_names_its_reason(self):
        bad = self._bad('status_unresolved_reason')
        self.assertEqual(bad, [], bad[:5])


class TheNoteGoesWithTheStatusItDescribes(unittest.TestCase):
    """Owner 2026-12-09 (parent): a row that could not be settled kept the note `delayed` - the lane's word, folded
    into the status by apply_live - so the served card read "delayed" about a row whose own status_unresolved says it
    cannot tell in play from not started. apply_live already drops that note when a verified result restores
    `finished`; normalise_statuses is the second place a status can leave a row, and it did not.
    """

    def test_a_folded_status_word_leaves_with_the_status(self):
        row = rec(status='scheduled', status_note='delayed', kickoff_utc='2026-12-07T10:00:00Z')
        bmc.normalise_statuses([row], NOW)
        self.assertIsNone(row['status'])
        self.assertTrue(row['status_unresolved'])
        self.assertNotIn('status_note', row)

    def test_a_note_on_a_row_whose_status_stands_is_kept(self):
        row = rec(status='not_started', status_note='delayed', kickoff_utc='2026-12-07T18:00:00Z')
        bmc.normalise_statuses([row], NOW)
        self.assertEqual(row['status'], 'not_started')
        self.assertEqual(row['status_note'], 'delayed')

    def test_a_note_about_where_the_row_came_from_is_not_the_status_word(self):
        note = 'stub: صف قناة فقط، مفيش صف مركز/لايف قبل كده'
        row = rec(status='scheduled', status_note=note, kickoff_utc='2026-12-07T05:00:00Z')
        bmc.normalise_statuses([row], NOW)
        self.assertIsNone(row['status'])
        self.assertEqual(row['status_note'], note)


if __name__ == '__main__':
    unittest.main()
