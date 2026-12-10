"""Every tie in club_ties_365.json carries its own proof, and no club is claimed twice.

The failure this guards against is a tie with no evidence: a row that says two ids are one club because someone
believed it. It is written down per row, so the file can be read without trusting whoever wrote it, and the
competition answer is a field rather than a comment - a screen that shows a club in a competition the source did
not confirm is a wrong fact on the club's page, not a cosmetic gap.
"""
import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(ROOT, 'data', 'club_ties_365.json')

# The three ties whose Latin identity matched and whose competition the source did not confirm. They stay false
# until a read confirms them; flipping one without that read is the failure this list exists to catch.
UNCONFIRMED_COMPETITION = {'ASKO Kara', 'Singida Black Stars', 'Maniema Union'}


def _doc():
    with open(PATH, encoding='utf-8') as f:
        return json.load(f)


def _profiles():
    with open(os.path.join(ROOT, 'club_profile', 'index.json'), encoding='utf-8') as f:
        prof = json.load(f)['teams']
    with open(os.path.join(ROOT, 'team_blocks_index.json'), encoding='utf-8') as f:
        blocks = json.load(f)['teams']
    return set(prof), set(blocks)


class EveryTieCarriesItsProof(unittest.TestCase):
    def test_no_row_is_a_tie_without_evidence(self):
        for row in _doc()['ties']:
            self.assertEqual(row.get('evidence_type'), 'source_identity')
            self.assertTrue((row.get('evidence') or '').strip(), 'tie with no evidence: %s' % row.get('c365_competitor_id'))
            self.assertTrue((row.get('source_url') or '').startswith('http'), 'tie with no source_url: %s' % row.get('c365_competitor_id'))
            self.assertTrue((row.get('read_at_utc') or '').endswith('Z'), 'tie with no read time: %s' % row.get('c365_competitor_id'))
            self.assertIsInstance(row.get('competition_confirmed'), bool)

    def test_the_competition_answer_is_a_field_and_it_still_says_false(self):
        doc = _doc()
        unconfirmed = {r['centre_name_latin'] for r in doc['ties'] if r['competition_confirmed'] is False}
        self.assertEqual(unconfirmed, UNCONFIRMED_COMPETITION,
                         'a row flipped to confirmed needs a read that confirms it, not an edit')
        self.assertEqual(doc['counts']['tied_without_competition_confirmed'], len(UNCONFIRMED_COMPETITION))

    def test_every_tie_lands_on_a_club_that_exists(self):
        prof, blocks = _profiles()
        for row in _doc()['ties']:
            tid = str(row['centre_team_id'])
            self.assertTrue(tid in prof or tid in blocks, 'tie to a team with no profile and no block: %s' % tid)

    def test_no_club_is_claimed_twice_on_either_side(self):
        doc = _doc()
        c365 = [r['c365_competitor_id'] for r in doc['ties']]
        centre = [r['centre_team_id'] for r in doc['ties']]
        self.assertEqual(len(c365), len(set(c365)), 'the same 365 competitor id appears twice')
        self.assertEqual(len(centre), len(set(centre)), 'two 365 ids claim the same centre club')

    def test_the_counts_are_the_rows(self):
        doc = _doc()
        self.assertEqual(doc['counts']['tied'], len(doc['ties']))
        self.assertEqual(doc['counts']['not_tied'], len(doc['not_tied']))
        for row in doc['not_tied']:
            self.assertTrue((row.get('reason') or '').strip(), 'an unlinked club with no reason reads as an oversight')


if __name__ == '__main__':
    unittest.main()
