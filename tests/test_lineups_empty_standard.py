"""An entry typed standard must have starters behind it, or it is typed unavailable with its reason on the entry.

Owner 2026-12-07 (parent): "An entry with no starters is not standard, whatever the upstream note says. Type it
none/unavailable with the reason carried on the entry." Twenty entries served lineup_type standard with file: null.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import merge_lineups_export as X


def _idx(entries):
    return {'matches': entries}


class EmptyStandard(unittest.TestCase):
    def test_a_standard_claim_with_no_xi_is_typed_unavailable(self):
        idx = _idx({'k': {'lineup_type': 'standard', 'file': None,
                          'note': 'FotMob marks the lineup standard but carries no starters'}})
        self.assertEqual(X.downgrade_empty_standard(idx), 1)
        e = idx['matches']['k']
        self.assertEqual(e['lineup_type'], 'unavailable')
        self.assertIn('FotMob marks the lineup standard', e['note'])
        self.assertIn('typed unavailable', e['note'])

    def test_a_standard_claim_with_a_file_is_left_alone(self):
        idx = _idx({'k': {'lineup_type': 'standard', 'file': 'lineups/x.json'}})
        self.assertEqual(X.downgrade_empty_standard(idx), 0)
        self.assertEqual(idx['matches']['k']['lineup_type'], 'standard')

    def test_a_predicted_claim_with_no_file_is_left_alone(self):
        idx = _idx({'k': {'lineup_type': 'predicted', 'file': None}})
        self.assertEqual(X.downgrade_empty_standard(idx), 0)
        self.assertEqual(idx['matches']['k']['lineup_type'], 'predicted')


if __name__ == '__main__':
    unittest.main()
