"""The Latin spelling of a referee is a subfield, not the referee.

The screen draws the Arabic name when a source states one, and a document that has no referee at all records
`absent.referee` with its reason - every published document without a referee carries that record (measured on the
served set at 2026-12-10T22:59:56Z: 646 of 646). Freezing the whole row to protect a Latin spelling is the worse
defect, because the row then serves every other field from an old copy.

What the stop was protecting on the served set was a name only the excluded source had: 11 rows froze on
`referee.name_latin` alone, every one on a Latin name read on 2026-12-08 from a page this lane no longer reads,
while the sources read this cycle stated no referee at all. The absence is still recorded in `dropped` and in
`absent`; it no longer holds the row.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_match_details_feed as B  # noqa: E402

KEY = '2026-12-13|19:00|ys:9826|ys:10260'


def a_published_referee():
    return {
        'match_key': KEY,
        'referee': {'name_latin': 'Simon Hooper', 'name_ar': None, 'name_ar_source': 'missing',
                    'provenance': {'name_latin': {'source': 'FotMob match page',
                                                  'source_url': 'https://www.fotmob.com/match/5795558',
                                                  'read_at_utc': '2026-12-08T06:33:05Z'}}},
    }


class TheLatinSpellingIsNotTheReferee(unittest.TestCase):
    def test_the_path_is_named_as_one_this_build_does_not_stop_for(self):
        self.assertIn('referee.name_latin', B.NOT_A_LOSS_PATHS)
        # it is still a loss in the general sense: the record of it stays, only the freeze is withheld
        self.assertTrue(B.is_loss('referee.name_latin'))

    def test_a_row_that_loses_only_the_latin_name_publishes(self):
        prev = a_published_referee()
        nxt = {'match_key': KEY,
               'referee': {'name_ar': 'سيمون هوبر', 'name_ar_source': 'source',
                           'provenance': {'name_ar': {'source': 'ysscores match page',
                                                      'read_at_utc': '2026-12-10T22:00:00Z'}}}}
        gone = B.note_nested(nxt, prev)
        # the absence is still recorded where a reader of the file finds it
        self.assertIn('referee.name_latin', gone)
        self.assertIn('referee.name_latin', (nxt.get('dropped') or {}).get('fields') or [])
        # and it no longer holds the row
        self.assertNotIn('referee.name_latin', (nxt.get('stopped') or {}).get('fields') or [])

    def test_the_arabic_name_going_is_still_a_loss(self):
        prev = {'match_key': KEY,
                'referee': {'name_ar': 'سيمون هوبر', 'name_ar_source': 'source',
                            'provenance': {'name_ar': {'source': 'ysscores match page',
                                                       'read_at_utc': '2026-12-10T22:00:00Z'}}}}
        nxt = {'match_key': KEY,
               'referee': {'name_latin': 'Simon Hooper',
                           'provenance': {'name_latin': {'source': 'ysscores match page',
                                                         'read_at_utc': '2026-12-10T22:00:00Z'}}}}
        gone = B.note_nested(nxt, prev)
        self.assertIn('referee.name_ar', gone)
        self.assertIn('referee.name_ar', (nxt.get('stopped') or {}).get('fields') or [])

    def test_a_stop_naming_only_the_latin_name_does_not_hold_the_row(self):
        prev_row = {'match_key': KEY, 'referee': {'name_latin': 'Simon Hooper'}}
        row = B.stopped_row(prev_row, {'fields': ['referee.name_latin'], 'reason': 'r'}, {})
        self.assertNotIn('stopped', row)


if __name__ == '__main__':
    unittest.main()
