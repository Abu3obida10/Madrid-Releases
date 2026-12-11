"""A scorer row takes the decided spelling where the builder still holds the club's own id.

Owner 2026-12-11: 13 scorer and assist rows printed a spelling `data/team_names.json` had decided against, because
no lane that writes a scorer row read the table. The row carries no id, but the builder does - so the correction
happens where the id is, and the published row keeps its shape.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import team_names  # noqa: E402

DECIDED = {'50527': 'البنك الأهلي', '12254': 'بترول أسيوط', '1978': 'بودو/جليمت',
           '100': 'الاتحاد السكندري'}


class AScorerRowTakesTheDecidedName(unittest.TestCase):
    def setUp(self):
        self.real = team_names.by_competitor
        team_names.by_competitor = lambda table=None: dict(DECIDED)

    def tearDown(self):
        team_names.by_competitor = self.real

    def test_a_spelling_of_the_decided_name_is_corrected(self):
        self.assertEqual(team_names.decided_for_competitor('50527', 'البنك الاهلي'), 'البنك الأهلي')
        self.assertEqual(team_names.decided_for_competitor('12254', 'بترول اسيوط'), 'بترول أسيوط')

    def test_a_slash_and_a_space_are_the_same_name(self):
        # `بودو جليمت` and `بودو/جليمت` are one name; the fold strips the separator, so the decision reaches the row
        self.assertEqual(team_names.decided_for_competitor('1978', 'بودو جليمت'), 'بودو/جليمت')

    def test_a_genuinely_different_name_is_left_alone(self):
        # الاتحاد and الاتحاد السكندري are two clubs, and no fold may put one on the other's row
        self.assertIsNone(team_names.decided_for_competitor('100', 'الاتحاد'))

    def test_a_row_with_no_pair_or_no_name_is_left_alone(self):
        self.assertIsNone(team_names.decided_for_competitor('8239', 'النادي الأفريقي'))
        self.assertIsNone(team_names.decided_for_competitor('', 'البنك الاهلي'))
        self.assertIsNone(team_names.decided_for_competitor('50527', None))
        self.assertIsNone(team_names.decided_for_competitor('50527', '   '))

    def test_the_already_correct_name_is_not_touched(self):
        self.assertIsNone(team_names.decided_for_competitor('50527', 'البنك الأهلي'))


if __name__ == '__main__':
    unittest.main()
