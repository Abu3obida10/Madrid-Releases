"""A head-to-head block is published only when it carries a meeting.

Owner 2026-12-10 (parent relaying the voice note): "البلوك يظهر لما فيه مواجهات بس، ويختفي غير كده". The old rule
published an empty block with a sentence saying why it was empty; a sentence over `matches: []` still holds the space
of a fact that is not there, and a card with nothing in it is worse than no card. So an empty block is not published
at all, and the reason moves one level down to `absent.h2h` as a code:

  no_meetings       the two clubs have never met
  rows_unreadable   the source states meetings that name only one side, so no row can be printed
  not_read          the source counts finished meetings this build could not read a row from

The stop rule reads a vanished published path as a value lost and freezes the row, so a block that disappears on
purpose has to say why at `absent.h2h` - otherwise the next build serves the empty block back out of the previous
copy. `absent_says_why` is that exemption, and it is narrow on purpose: it covers `h2h.*` and nothing else.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'scripts'))
import build_match_details_feed as b  # noqa: E402


class AnEmptyH2HBlockIsNotPublished(unittest.TestCase):
    def test_no_meetings_publishes_no_block(self):
        self.assertIsNone(b.h2h_block_stated({'matches': [], 'finished_matches': 0, 'source': 'match_h2h.json'}))

    def test_a_stated_empty_block_is_not_published_either(self):
        # the shape the old rule produced: a sentence beside an empty list
        self.assertIsNone(b.h2h_block_stated({'matches': [], 'state': 'no_rows',
                                              'no_meetings_ar': 'مفيش مواجهات سابقة'}))

    def test_a_count_with_no_published_row_publishes_no_block(self):
        self.assertIsNone(b.h2h_block_stated({'matches': [], 'finished_matches': 4, 'source': 'match_h2h.json'}))

    def test_meetings_the_source_names_one_sided_publish_no_block(self):
        self.assertIsNone(b.h2h_block_stated({'matches': [], 'unreadable_rows': 10}))

    def test_a_block_with_rows_is_published_unchanged(self):
        h = {'matches': [{'utc': '2026-01-01', 'home_ar': 'أ', 'away_ar': 'ب'}], 'shown': 1}
        self.assertEqual(b.h2h_block_stated(dict(h)), h)

    def test_no_block_at_all_stays_none(self):
        self.assertIsNone(b.h2h_block_stated(None))


class TheAbsenceSaysWhichEmptyItIs(unittest.TestCase):
    def test_never_met(self):
        self.assertEqual(b.h2h_absence({'matches': [], 'finished_matches': 0}), 'no_meetings')

    def test_a_count_the_build_could_not_read(self):
        self.assertEqual(b.h2h_absence({'matches': [], 'finished_matches': 3}), 'not_read')

    def test_meetings_named_on_one_side_only(self):
        self.assertEqual(b.h2h_absence({'matches': [], 'unreadable_rows': 2}), 'rows_unreadable')

    def test_a_row_list_that_published_nothing_is_rows_unreadable(self):
        # called only when no block was published, so meetings that produced no row are the unreadable case
        self.assertEqual(b.h2h_absence({'matches': [{'utc': '2026-01-01'}]}), 'rows_unreadable')

    def test_the_published_row_state_no_rows_becomes_no_meetings(self):
        row = {'state': 'no_rows', 'matches': [], 'finished_matches': 0, 'source_url': 'x', 'read_at_utc': 'y'}
        self.assertIsNone(b.h2h_block(row), 'a row that states no meetings must not publish a block')
        self.assertEqual(b.h2h_absence(row), 'no_meetings')


class ABlockThatGoesIsNotALostValue(unittest.TestCase):
    def test_the_reason_written_at_absent_h2h_exempts_the_paths(self):
        doc = {'absent': {'h2h': 'no_meetings'}}
        self.assertTrue(b.absent_says_why(doc, 'h2h'))
        self.assertTrue(b.absent_says_why(doc, 'h2h.matches'))
        self.assertTrue(b.absent_says_why(doc, 'h2h.shown'))

    def test_without_the_reason_the_paths_are_a_loss(self):
        self.assertFalse(b.absent_says_why({}, 'h2h'))
        self.assertFalse(b.absent_says_why({'absent': {}}, 'h2h.matches'))

    def test_the_exemption_covers_nothing_else(self):
        doc = {'absent': {'h2h': 'no_meetings', 'stats': 'probed_empty'}}
        self.assertFalse(b.absent_says_why(doc, 'stats'))
        self.assertFalse(b.absent_says_why(doc, 'venue.name_ar'))


if __name__ == '__main__':
    unittest.main()
