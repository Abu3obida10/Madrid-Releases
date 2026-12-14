"""A row that publishes a name fills the list the detail screen reads, before the derived guard looks.

Owner 2026-12-14 (parent): the build stopped on `commentators` at `2026-12-16|15:00|ys:101757|ys:797212` - the name
had appeared and the list was still empty. The cause was ordering: the list is built early and the name is filled by
a later lane. The fix is the order, not the record, and not a new "known field".
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_match_center as b  # noqa: E402


class TheListIsFilledFromTheName(unittest.TestCase):
    def test_a_name_with_an_empty_list_is_filled_and_carries_its_own_source(self):
        rows = [{'match_key': 'k', 'commentator_ar': 'عيسى الحربي', 'channel_ar': 'ستارزبلاي',
                 'commentators': [],
                 'commentator_provenance': {'source_url': 'https://www.ysscores.com/ar/match/1/x',
                                            'read_at_utc': '2026-12-13T07:20:00Z'}}]
        self.assertEqual(1, b.settle_commentators_from_the_name(rows))
        entry = rows[0]['commentators'][0]
        self.assertEqual(entry['commentator_ar'], 'عيسى الحربي')
        self.assertEqual(entry['channel_ar'], 'ستارزبلاي')
        self.assertEqual(entry['source_url'], 'https://www.ysscores.com/ar/match/1/x')
        self.assertEqual(entry['read_at'], '2026-12-13T07:20:00Z')
        self.assertEqual(rows[0]['commentators_from'], 'commentator_ar')

    def test_a_row_with_no_name_keeps_its_empty_list_and_invents_nothing(self):
        rows = [{'match_key': 'k', 'commentator_ar': None, 'commentators': []}]
        self.assertEqual(0, b.settle_commentators_from_the_name(rows))
        self.assertEqual(rows[0]['commentators'], [])
        self.assertNotIn('commentators_from', rows[0])

    def test_an_entry_the_row_already_carries_is_never_replaced(self):
        held = [{'commentator_ar': 'راشد الدوسري', 'source_url': 'https://example.test/a'}]
        rows = [{'match_key': 'k', 'commentator_ar': 'راشد الدوسري', 'commentators': list(held)}]
        self.assertEqual(0, b.settle_commentators_from_the_name(rows))
        self.assertEqual(rows[0]['commentators'], held)

    def test_a_provenance_with_no_url_writes_no_url(self):
        rows = [{'match_key': 'k', 'commentator_ar': 'عامر الخوذيري', 'commentators': [],
                 'commentator_provenance': {'source': 'live_lane_commentator'}}]
        b.settle_commentators_from_the_name(rows)
        self.assertNotIn('source_url', rows[0]['commentators'][0])
        self.assertNotIn('read_at', rows[0]['commentators'][0])


if __name__ == '__main__':
    unittest.main()
