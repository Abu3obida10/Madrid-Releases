"""The predicted block must name the source it actually came from.

Owner 2026-12-07 (parent): the lineups lane overlays SofaScore XIs where 365 has none, and the sides are merged
independently, so one block can carry one side from each source. A block labelled 365 that is really SofaScore is
a source mislabelled as another source, and on the screen it is indistinguishable from correct data.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))
import build_lineups_day as B  # noqa: E402


def row(**kw):
    base = {'checked_at': '2026-12-07T10:00:00Z',
            'home': {'source': '365scores', 'source_url': 'https://365/1', 'starters': []},
            'away': {'source': '365scores', 'source_url': 'https://365/1', 'starters': []}}
    base.update(kw)
    return base


class PredictedSourceLabelTests(unittest.TestCase):
    def test_a_365_block_says_365(self):
        b = B.predicted_block(row())
        self.assertEqual(b['source'], '365scores')
        self.assertIn('predicted XI', b['note'])
        self.assertNotIn('SofaScore', b['note'])

    def test_a_sofascore_block_says_sofascore_and_carries_its_own_note(self):
        b = B.predicted_block(row(home={'source': 'sofascore', 'starters': []},
                                  away={'source': 'sofascore', 'starters': []}))
        self.assertEqual(b['source'], 'sofascore')
        self.assertIn('SofaScore', b['note'])
        self.assertNotIn('365', b['note'])

    def test_a_mixed_block_names_both_sources_and_is_not_labelled_365(self):
        b = B.predicted_block(row(home={'source': '365scores', 'starters': []},
                                  away={'source': 'sofascore', 'starters': []}))
        self.assertEqual(b['home']['source'], '365scores')
        self.assertEqual(b['away']['source'], 'sofascore')
        self.assertIn('مصدرين', b['note'])
        self.assertIn('sofascore', b['note'])
        self.assertIn('365scores', b['note'])
        self.assertNotIn('predicted XI', b['note'])

    def test_each_side_carries_its_own_source(self):
        b = B.predicted_block(row())
        self.assertEqual(b['home']['source'], '365scores')
        self.assertEqual(b['away']['source'], '365scores')


if __name__ == '__main__':
    unittest.main()
