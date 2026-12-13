"""The evidence that holds a ys id is ordered by strength, not just by "not the Arabic name".

Owner 2026-12-13 (parent 04:28), after the 02:17Z build published an AFC Champions League row with no id while the
repo held it: `_binding_rank` returned 2 for anything that was not the Arabic name, so ONE source read
(`competitors_read`) and FOUR agreeing catalogues were the same number. ys 165255 was claimed by تاي بورت (four
catalogues) and إيه إس بورت (one source read), the two ranked equal, and the tie rule - which is right, two equal
pieces of evidence are not a reason to guess - wiped the id off both.

Two different strengths under one number is the same defect as `referee_with_source: 312`: a count that merged two
things, and a decision taken on the count. This test asserts the order itself, so a later edit that collapses two
strengths back into one number fails here instead of publishing a table with a hole in it.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_table as B  # noqa: E402


def rank(*bound_by):
    return B._binding_rank({'ys_team_id_bound_by': list(bound_by)} if bound_by else {})


class TheEvidenceRankOrdersTheSources(unittest.TestCase):
    def test_the_five_strengths_are_five_different_numbers_in_order(self):
        multi = rank('crests_by_id.json', 'team_canon', 'team_crests.json')
        single = rank('crests_by_id.json')
        read = rank('competitors_read')
        name = rank(B.WEAK_BINDING)
        none = rank()
        self.assertEqual([multi, single, read, name, none], [3, 2, 1, 0, -1])

    def test_both_kinds_of_source_read_rank_the_same_and_below_one_catalogue(self):
        self.assertEqual(rank('club_ties'), rank('competitors_read'))
        self.assertGreater(rank('crests_by_id.json'), rank('club_ties'))

    def test_a_catalogue_plus_a_name_is_still_one_catalogue(self):
        # the name entry adds nothing to a catalogue: it is the same evidence, not a second one
        self.assertEqual(rank('crests_by_id.json', B.WEAK_BINDING), rank('crests_by_id.json'))

    def test_four_catalogues_beat_one_source_read_and_keep_the_id(self):
        """The 2026-12-13 case, as a rule: this is the row the tie used to wipe."""
        doc = {'tables': [{'rows': [
            {'name_ar': 'تاي بورت', 'ys_team_id': '165255', 'source_competitor_id': '7769',
             'ys_team_id_bound_by': ['crests_by_id.json', 'data/fotmob_team_ids.json', 'team_canon',
                                     'team_crests.json']},
            {'name_ar': 'إيه إس بورت', 'ys_team_id': '165255', 'source_competitor_id': '90291',
             'ys_team_id_bound_by': ['competitors_read']},
        ]}]}
        self.assertEqual(B.enforce_one_cid_per_ys_id(doc, verbose=False), 1)
        winner, loser = doc['tables'][0]['rows']
        self.assertEqual(winner['ys_team_id'], '165255')
        self.assertIsNone(loser['ys_team_id'])
        # the loss is on the row that lost it, with who kept it and why - a decision, not a value that went missing
        self.assertEqual(loser['ys_team_id_dropped']['kept_by'], '7769')
        self.assertEqual(loser['ys_team_id_dropped']['claimants'], ['7769', '90291'])

    def test_a_real_tie_still_wipes_the_id_from_every_claimant(self):
        doc = {'tables': [{'rows': [
            {'name_ar': 'أ', 'ys_team_id': '9', 'source_competitor_id': '1',
             'ys_team_id_bound_by': ['competitors_read']},
            {'name_ar': 'ب', 'ys_team_id': '9', 'source_competitor_id': '2',
             'ys_team_id_bound_by': ['club_ties']},
        ]}]}
        self.assertEqual(B.enforce_one_cid_per_ys_id(doc, verbose=False), 2)
        for row in doc['tables'][0]['rows']:
            self.assertIsNone(row['ys_team_id'])
            self.assertIsNone(row['ys_team_id_dropped']['kept_by'])
            self.assertIn('the same evidence', row['ys_team_id_dropped']['rule'])


if __name__ == '__main__':
    unittest.main()
