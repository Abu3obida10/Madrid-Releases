"""`sources_no_sheet` names the source that was read and had no eleven, never the one that supplied it.

Owner 2026-12-09: two rows in the published export named SofaScore as having no sheet while SofaScore was the source
of their eleven. The field named the empty source backwards, which is worse than an absent field: a consumer reads
"365 published and SofaScore did not" when the truth is the other way round.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'scripts'))

import export_lineups  # noqa: E402


def fixture(ss_state, state='none', checked_at='2026-12-09T06:00:00Z'):
    return {'state': state, 'checked_at': checked_at, 'ss_state': ss_state}


SOFA_SIDES = {'home': {'source': 'sofascore', 'starters': [{}]},
              'away': {'source': 'sofascore', 'starters': [{}]}}


class TheEmptySourceIsTheOneWithoutTheEleven(unittest.TestCase):

    def test_a_source_that_supplied_the_eleven_is_never_named_as_empty(self):
        f = fixture('xi_available', state='none')
        read = export_lineups.sources_read(f, SOFA_SIDES)
        self.assertIn('sofascore', read)
        self.assertNotIn('sofascore', export_lineups.sources_no_sheet(f, SOFA_SIDES, read))

    def test_asked_and_nothing_yet_is_named(self):
        f = fixture('none_in_source')
        read = export_lineups.sources_read(f, SOFA_SIDES)
        self.assertIn('sofascore', export_lineups.sources_no_sheet(f, SOFA_SIDES, read))

    def test_the_fixture_not_being_in_the_source_is_named(self):
        f = fixture('not_in_source')
        read = export_lineups.sources_read(f, SOFA_SIDES)
        self.assertIn('sofascore', export_lineups.sources_no_sheet(f, SOFA_SIDES, read))

    def test_a_carried_sheet_is_not_a_read_and_not_a_no_sheet(self):
        f = fixture('carried_from_previous_read')
        read = export_lineups.sources_read(f, SOFA_SIDES)
        self.assertNotIn('sofascore', read)
        self.assertNotIn('sofascore', export_lineups.sources_no_sheet(f, SOFA_SIDES, read))

    def test_the_365_verdict_still_travels(self):
        f = fixture('', state='none')
        read = export_lineups.sources_read(f, {})
        self.assertEqual(read, ['365scores'])
        self.assertEqual(export_lineups.sources_no_sheet(f, {}, read), ['365scores'])

    def test_an_unread_source_is_absent_rather_than_empty(self):
        f = fixture('', state='unmapped')
        read = export_lineups.sources_read(f, {})
        self.assertEqual(export_lineups.sources_no_sheet(f, {}, read), [])


if __name__ == '__main__':
    unittest.main()
