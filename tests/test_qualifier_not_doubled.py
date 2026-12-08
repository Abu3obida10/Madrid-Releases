"""The qualifier is appended once, and never to a name that already carries it.

Owner 2026-12-09: the health gate found «النصر العماني العُماني» in the channels file against «النصر العماني» in
the centre, same match `2026-12-11|12:45|ys:155998|ys:101755`. The builder appended Oman's adjective to a name that
already ended in it. The fold makes the two spellings the same word, so the check sees it; the counter
`qualifier_already_present` says how often the guard fired, because a number that grows later means the names
coming in already carry their country rather than this function being wrong.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import team_display_names as T  # noqa: E402


def rows_two_ids(name):
    return [{'home_id': 'ys:155998', 'home_ar': name}, {'home_id': 'ys:999999', 'home_ar': name}]


TABLE = {'155998': {'club': '', 'country': 'عمان'}, '999999': {'club': '', 'country': 'عمان'}}


class TheQualifierIsAppendedOnce(unittest.TestCase):
    def test_a_name_that_already_carries_it_is_not_qualified_again(self):
        rows = rows_two_ids('النصر العماني')
        report = T.apply(rows, table=TABLE)
        self.assertEqual(rows[0]['home_ar'], 'النصر العماني')
        self.assertNotIn('العُماني العُماني', rows[0]['home_ar'])
        self.assertEqual(report['changed'], 0)

    def test_the_guard_is_counted(self):
        rows = rows_two_ids('النصر العماني')
        report = T.apply(rows, table=TABLE)
        self.assertEqual(report['qualifier_already_present'], 2)
        self.assertEqual(sorted(report['qualifier_already_present_ids']), ['155998', '999999'])

    def test_a_bare_name_still_gets_its_qualifier(self):
        rows = rows_two_ids('النصر')
        report = T.apply(rows, table=TABLE)
        self.assertEqual(rows[0]['home_ar'], 'النصر العُماني')
        self.assertEqual(report['qualifier_already_present'], 0)

    def test_the_collision_is_still_reported(self):
        """Skipping the append does not settle the collision, and the report must keep saying so."""
        rows = rows_two_ids('النصر العماني')
        report = T.apply(rows, table=TABLE)
        self.assertEqual(report['conflicts'][0]['name'], 'النصر العماني')
        self.assertEqual(report['conflicts'][0]['ids'], ['155998', '999999'])


if __name__ == '__main__':
    unittest.main()
