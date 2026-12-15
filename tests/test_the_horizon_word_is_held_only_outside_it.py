#!/usr/bin/env python3
"""The horizon word is held only while the fixture is still outside the horizon.

Owner 2026-12-15 06:57 Cairo (parent): six fixtures 5.4 to 6.5 days out - الأهلي المصري × الرجاء, أرسنال ×
مانشستر يونايتد, لاكورونيا × ريال مدريد, أتالانتا × نابولي, الرياض × الهلال, الاتحاد × الشباب - carried
`beyond_source_horizon` on the served centre at 04:45:50Z while their own pages had been read at 02:00:15Z and
printed «غير مدرج». `carry_forward_regressions` puts the previous word back whenever the build says
`not_listed`/`not_announced_yet`, and its own sentence says the word is "kept until the fixture is inside it" -
but nothing checked. So the wrong word came back on every build and nothing could ever take it off.

A hold that restores a value the build has just disproved is not a hold, it is a lock.
"""
import datetime as dt
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_center as m  # noqa: E402


def a_row(days_out, **kw):
    kick = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=days_out)).strftime('%Y-%m-%dT%H:%M:%SZ')
    rec = {'match_key': 'k|%s' % days_out, 'kickoff_utc': kick, 'commentator_state': 'not_listed',
           'channel_ar': 'قناة'}
    rec.update(kw)
    return rec


def before(days_out):
    return {'match_key': 'k|%s' % days_out, 'commentator_state': 'beyond_source_horizon'}


class TheHorizonWordIsHeldOnlyOutsideTheHorizon(unittest.TestCase):
    def test_a_fixture_inside_the_horizon_takes_the_word_the_build_derived(self):
        rec = a_row(5.5)
        m.carry_forward_regressions([before(5.5)], [rec])
        self.assertEqual(rec['commentator_state'], 'not_listed')
        self.assertNotIn('commentator_state_held', rec)

    def test_a_fixture_still_outside_the_horizon_keeps_the_word(self):
        rec = a_row(10)
        m.carry_forward_regressions([before(10)], [rec])
        self.assertEqual(rec['commentator_state'], 'beyond_source_horizon')
        self.assertIn('commentator_state_held', rec)

    def test_a_row_the_build_left_alone_is_not_touched(self):
        rec = a_row(5.5, commentator_state='announced', commentator_ar='حسن العيدروس')
        m.carry_forward_regressions([before(5.5)], [rec])
        self.assertEqual(rec['commentator_state'], 'announced')

    def test_a_stale_note_comes_off_when_the_hold_does_not_apply(self):
        rec = a_row(5.5, commentator_state_held='the horizon word is kept until the fixture is inside it')
        m.carry_forward_regressions([before(5.5)], [rec])
        self.assertEqual(rec['commentator_state'], 'not_listed')
        self.assertNotIn('commentator_state_held', rec)

    def test_no_row_carries_a_held_note_whose_condition_is_false(self):
        rows = [a_row(5.5, commentator_state_held='stale'), a_row(5.6, commentator_state_held='stale'),
                a_row(10, commentator_state_held='stale'), a_row(5.7)]
        m.carry_forward_regressions([before(5.5), before(5.6), before(10), before(5.7)], rows)
        false_notes = [r['match_key'] for r in rows
                       if r.get('commentator_state_held') and r.get('commentator_state') != 'beyond_source_horizon']
        self.assertEqual(false_notes, [])
        self.assertEqual(sum(1 for r in rows if r.get('commentator_state_held')), 1)

    def test_the_channel_hold_still_works_beside_it(self):
        rec = a_row(10, channel_ar='')
        held_channel, held_state = m.carry_forward_regressions([dict(before(10), channel_ar='شاهد')], [rec])
        self.assertEqual(rec['channel_ar'], 'شاهد')
        self.assertIn(rec['match_key'], held_channel)
        self.assertIn(rec['match_key'], held_state)


if __name__ == '__main__':
    unittest.main()
