"""Every absent field says why it is absent.

Owner 2026-12-13 (parent): 394 of the 504 rows whose `referee_ar_absent` was set carried no reason at all, and all
111 rows whose `stadium_ar_absent` was set carried none. A blank reason made "the referee has not been appointed
yet" and "no source has it" the same blank, so a reader could not tell a fixture that is simply early from a
fixture whose referee was never found.

Owner 2026-12-14 (parent): the reason that was written for the early fixture, `not_appointed_yet`, was itself a
claim about the world that one page's silence cannot support - the FA had announced the crew the night before on a
fixture carrying it. A reason now states what the read did (`source_carried_nothing`), and a name the source prints
only in Latin says `arabic_name_not_published` rather than `no_source`.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_center as B


def row(**kw):
    base = {'match_key': '2026-12-20|20:00|ys:1|ys:2', 'status': 'not_started'}
    base.update(kw)
    return base


class AnAbsentRefereeSaysWhy(unittest.TestCase):

    def test_a_match_that_has_not_started_says_source_carried_nothing(self):
        rows = [row(referee_ar_absent='not_read', status='not_started')]
        B.settle_absent_reasons(rows, quiet=True)
        self.assertEqual(rows[0]['referee_ar_absent_reason'], 'source_carried_nothing')

    def test_no_reason_claims_the_appointment_does_not_exist(self):
        # the whole point of the 2026-12-14 change: a reason may say what was read, never what is true about the
        # appointment, because the lane reads one page and the appointment is announced somewhere else.
        states = [B.REFEREE_NOT_READ, B.REFEREE_LATIN_ONLY, 'sources_read_none_named_one',
                  'removed_unwitnessed', 'removed_generated']
        rows = [row(referee_ar_absent=s) for s in states]
        B.settle_absent_reasons(rows, quiet=True)
        for r in rows:
            self.assertNotIn('appoint', str(r['referee_ar_absent_reason']))

    def test_a_finished_match_says_no_source(self):
        rows = [row(referee_ar_absent='not_read', status='finished')]
        B.settle_absent_reasons(rows, quiet=True)
        self.assertEqual(rows[0]['referee_ar_absent_reason'], 'no_source')

    def test_a_state_that_already_names_a_reason_is_left_alone(self):
        rows = [row(referee_ar_absent='named_in_latin_only',
                    referee_ar_absent_reason='no_arabic_name_in_source')]
        B.settle_absent_reasons(rows, quiet=True)
        self.assertEqual(rows[0]['referee_ar_absent_reason'], 'no_arabic_name_in_source')

    def test_the_meaningful_states_are_not_flattened_into_one_reason(self):
        rows = [row(referee_ar_absent='named_in_latin_only'),
                row(referee_ar_absent='sources_read_none_named_one'),
                row(referee_ar_absent='removed_unwitnessed')]
        B.settle_absent_reasons(rows, quiet=True)
        self.assertEqual([r['referee_ar_absent_reason'] for r in rows],
                         ['arabic_name_not_published', 'no_source', 'name_not_witnessed'])

    def test_a_stadium_absent_field_gets_a_reason_too(self):
        rows = [row(stadium_ar_absent='not_read'),
                row(stadium_ar_absent='page_has_no_stadium'),
                row(stadium_ar_absent='named_in_latin_only')]
        B.settle_absent_reasons(rows, quiet=True)
        self.assertEqual([r['stadium_ar_absent_reason'] for r in rows],
                         ['no_source', 'source_has_no_name', 'arabic_name_not_published'])

    def test_a_present_field_gets_no_reason(self):
        rows = [row(referee_ar='ماثيو كورليت', stadium_ar='سانتياغو برنابيو')]
        B.settle_absent_reasons(rows, quiet=True)
        self.assertNotIn('referee_ar_absent_reason', rows[0])
        self.assertNotIn('stadium_ar_absent_reason', rows[0])

    def test_it_says_how_many_fields_it_looked_at(self):
        rows = [row(referee_ar_absent='not_read'), row(stadium_ar_absent='not_read'), row()]
        self.assertEqual(B.settle_absent_reasons(rows, quiet=True), 2)


if __name__ == '__main__':
    unittest.main()
