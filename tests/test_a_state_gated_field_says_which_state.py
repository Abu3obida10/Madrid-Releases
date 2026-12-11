"""A blank state-gated field says which of three things it means, and the reason leaves when the value arrives.

Owner 2026-12-11 (parent): "does not apply yet", "does not apply" and "nobody knows" are three different facts about
a row, and one blank covering all three is the defect the THIN table printed for weeks without a verdict. Measured
on the served centre at 13:30Z: `score_home`, `score_away`, `score_read_before_end`, `score_read_minutes` and
`score_source_state` are populated on exactly the 336 finished rows and on nothing else, so their absence is the match
state and not a gap; `broadcast_scope` is empty on 491 rows, 445 of them with no channel at all and 46 with a channel
and no scope stated anywhere.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_center as B  # noqa: E402


def doc(*rows):
    return {'matches': list(rows)}


def finished(**extra):
    r = {'match_key': 'k1', 'status': 'finished', 'score_home': 2, 'score_away': 1,
         'score_read_before_end': '2026-12-11T10:00:00Z', 'score_read_minutes': 90,
         'score_source_state': 'sourced', 'kickoff_passed_s': 7200, 'broadcast_scope': 'arabic'}
    r.update(extra)
    return r


def upcoming(**extra):
    r = {'match_key': 'k2', 'status': 'not_started', 'channel_ar': 'بي إن سبورت 1'}
    r.update(extra)
    return r


class AStateGatedFieldSaysWhichState(unittest.TestCase):
    def test_a_match_that_has_not_ended_says_the_field_does_not_apply(self):
        d = doc(upcoming())
        B.mark_state_gated_absence(d)
        r = d['matches'][0]
        self.assertEqual(r['absent']['score_home'], B.NOT_ENDED)
        self.assertEqual(r['absent']['score_source_state'], B.NOT_ENDED)

    def test_a_match_that_has_not_started_says_not_yet(self):
        d = doc(upcoming())
        B.mark_state_gated_absence(d)
        self.assertEqual(d['matches'][0]['absent']['kickoff_passed_s'], B.NOT_STARTED)

    def test_no_channel_and_no_scope_are_two_different_reasons(self):
        d = doc(upcoming(broadcast_scope=None),
                upcoming(match_key='k3', broadcast_scope=None, channel_ar=None))
        B.mark_state_gated_absence(d)
        with_channel, without = d['matches']
        self.assertEqual(with_channel['absent']['broadcast_scope'], B.CHANNEL_NO_SCOPE)
        self.assertEqual(without['absent']['broadcast_scope'], B.NO_CHANNEL)

    def test_the_reason_leaves_when_the_value_arrives(self):
        r = upcoming(score_home=1, score_away=0, score_read_before_end='t', score_read_minutes=45,
                     score_source_state='sourced', kickoff_passed_s=60, broadcast_scope='arabic')
        r['status'] = 'finished'
        r['absent'] = {'score_home': B.NOT_ENDED, 'broadcast_scope': B.CHANNEL_NO_SCOPE}
        d = doc(r)
        B.mark_state_gated_absence(d)
        self.assertNotIn('score_home', d['matches'][0].get('absent') or {})
        self.assertNotIn('broadcast_scope', d['matches'][0].get('absent') or {})

    def test_a_reason_it_does_not_own_is_left_alone(self):
        r = upcoming(score_home=None)
        r['absent'] = {'score_home': 'some other reason entirely'}
        d = doc(r)
        B.mark_state_gated_absence(d)
        self.assertEqual(d['matches'][0]['absent']['score_home'], 'some other reason entirely')

    def test_a_row_with_no_status_gets_its_own_word_and_not_the_match_state(self):
        """Two such rows were served at 13:30Z: appended_by_mirror, kickoff hours past, no score. "Has not ended" is
        a claim nobody can make about them, and a live match with a blank score is the failure he would notice."""
        r = {'match_key': 'k4', 'status': None, 'state': 'appended_by_mirror', 'channel_ar': 'بي إن سبورت 1'}
        d = doc(r)
        B.mark_state_gated_absence(d)
        got = d['matches'][0]['absent']
        self.assertEqual(got['score_home'], B.NOBODY_KNOWS)
        self.assertEqual(got['kickoff_passed_s'], B.NOBODY_KNOWS)
        self.assertNotIn(B.NOT_ENDED, got.values())
        self.assertNotIn(B.NOT_STARTED, got.values())

    def test_a_finished_row_keeps_no_live_minute_and_says_so(self):
        """111 finished rows carried one on the served file at 13:30Z: 86, 92, 3, 93, beside a result that ended
        hours earlier. The note the source printed stays; the number does not."""
        r = finished(minute=92, status_note="90+2'")
        d = doc(r)
        self.assertEqual(B.clear_the_live_minute(d), 1)
        row = d['matches'][0]
        self.assertNotIn('minute', row)
        self.assertEqual(row['absent']['minute'], B.LIVE_MINUTE_GONE)
        self.assertEqual(row['status_note'], "90+2'", 'the source\'s own display text is not this build\'s to remove')

    def test_a_row_that_is_not_finished_keeps_its_minute(self):
        r = {'match_key': 'k5', 'status': 'live', 'minute': 63}
        d = doc(r)
        self.assertEqual(B.clear_the_live_minute(d), 0)
        self.assertEqual(d['matches'][0]['minute'], 63)

    def test_a_row_that_recorded_a_move_records_where_from(self):
        """83 rows on the served centre carried match_key_previous or rekeyed_from and no legacy_keys: the row said
        it had moved and not where it came from. Both keys are already on the row, so nothing is invented."""
        d = doc({'match_key': 'new', 'match_key_previous': 'old'}, {'match_key': 'k', 'rekeyed_from': ['a', 'b']})
        self.assertEqual(B.complete_legacy_keys(d), 2)
        self.assertEqual(d['matches'][0]['legacy_keys'], ['old'])
        self.assertEqual(d['matches'][1]['legacy_keys'], ['a', 'b'])

    def test_a_row_that_did_not_move_is_left_alone(self):
        d = doc({'match_key': 'k', 'legacy_keys': ['x']})
        self.assertEqual(B.complete_legacy_keys(d), 0)
        self.assertEqual(d['matches'][0]['legacy_keys'], ['x'])

    def test_a_finished_row_with_its_values_gets_no_reason(self):
        d = doc(finished())
        B.mark_state_gated_absence(d)
        self.assertNotIn('absent', d['matches'][0])


if __name__ == '__main__':
    unittest.main()
