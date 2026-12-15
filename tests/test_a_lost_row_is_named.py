"""A lost row must be named the way a person can act on it.

2026-12-15 (parent 21:55 Cairo). Run #3497 failed with:
    pipeline/elgoal_weekly.json (rows:rows): {'base_rows': 97, 'local_rows': 95, 'missing_rows': 2}
        missing row#95
        missing row#96
The two rows that were dropped could not be identified from that message. `pipeline/elgoal_weekly.json` rows carry
none of the guard's IDENTITY fields - they are date, cairo_time, competition_ar, home_ar, away_ar - so every loss in
that file was reported as a position, and a position is not a name: the same index is a different fixture the moment
one row leaves the list.

Pinned here: the row's own natural keys name it, an explicit identity field still wins, and only a row that carries
nothing naming it falls back to a position - and then the position says so.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import guard_content_not_lost as G  # noqa: E402

ELGOAL_ROW = {'date_source': 'page_heading', 'date': [2026, 12, 15], 'cairo_time': '17:00',
              'competition_ar': None, 'home_ar': 'الجونة', 'away_ar': 'أبو قير للأسمدة',
              'channel_ar': 'أون سبورت 1', 'commentator_ar': 'محمد عفيفي'}


class NamedRowTest(unittest.TestCase):

    def test_an_elgoal_row_is_named_by_its_fixture_not_its_position(self):
        name = G.row_identity(ELGOAL_ROW, 95)
        self.assertEqual('date=2026-12-15|cairo_time=17:00|home_ar=الجونة|away_ar=أبو قير للأسمدة', name)
        self.assertNotIn('row#95', name, 'the position is not the name')

    def test_an_explicit_identity_still_wins(self):
        self.assertEqual('match_key=2026-12-15|18:00|ys:1|ys:2',
                         G.row_identity({'match_key': '2026-12-15|18:00|ys:1|ys:2', 'date': [2026, 12, 15]}, 3))

    def test_a_row_that_names_nothing_says_so(self):
        name = G.row_identity({'count': 4}, 7)
        self.assertEqual('row#7 (no identity field and no natural key)', name)

    def test_the_name_is_stable_when_the_list_shifts(self):
        other = dict(ELGOAL_ROW, home_ar='الأهلي', away_ar='الزمالك')
        first = [G.row_identity(ELGOAL_ROW, 0), G.row_identity(other, 1)]
        second = [G.row_identity(other, 0)]
        self.assertEqual(first[1], second[0], 'the same fixture keeps its name when the index moves')


if __name__ == '__main__':
    unittest.main()
