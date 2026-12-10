"""A name is matched on its folded key, and one athlete prints one name.

Owner 2026-12-11 (parent): athlete 52811 printed «أشرف بن شرقي» in دوري ORA and «أشرف بنشرقي» in كأس الرابطة
المصرية. The second-Arabic-source comparison used the printed name as a dict key, so the two spellings were two
people, the row stayed single_source, and nothing recorded that a comparison had been tried and missed. The failure
was silent, which is what made it a defect rather than a gap.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import ar_text as ar  # noqa: E402
import build_competition_tables as B  # noqa: E402


class TheFoldIsTheKey(unittest.TestCase):
    def test_a_space_inside_the_name_does_not_make_two_people(self):
        self.assertEqual(ar.name_key('أشرف بن شرقي'), ar.name_key('أشرف بنشرقي'))

    def test_the_hamza_and_the_tashkeel_fold_too(self):
        self.assertEqual(ar.name_key('أحمد'), ar.name_key('احمد'))
        self.assertEqual(ar.name_key('مُحَمَّد'), ar.name_key('محمد'))

    def test_the_key_does_not_merge_two_different_names(self):
        self.assertNotEqual(ar.name_key('أشرف بن شرقي'), ar.name_key('أشرف بن يوسف'))


class OneAthletePrintsOneName(unittest.TestCase):
    def doc(self):
        return {'competitions': {
            'دوري ORA': {'canonical_id': 'c365:552', 'scorers': [
                {'player_ar': 'أشرف بن شرقي', 'value': 2,
                 'photo': 'https://imagecache.365scores.com/x/v1/Athletes/52811'}]},
            'كأس الرابطة المصرية': {'canonical_id': 'c365:7808', 'scorers': [
                {'player_ar': 'أشرف بنشرقي', 'value': 1,
                 'photo': 'https://imagecache.365scores.com/x/v1/Athletes/52811'}]},
            'دوري آخر': {'scorers': [
                {'player_ar': 'لاعب تاني', 'value': 3,
                 'photo': 'https://imagecache.365scores.com/x/v1/Athletes/99999'}]},
        }}

    def test_the_two_spellings_become_one_and_it_is_written_down(self):
        doc = self.doc()
        self.assertEqual(B.unify_player_names(doc), 1)
        names = [r['player_ar'] for c in doc['competitions'].values() for r in c['scorers']]
        self.assertEqual(len({ar.name_key(n) for n in names if 'أشرف' in n}), 1)
        self.assertEqual(doc['names_unified'][0]['player_365_id'], '52811')
        self.assertEqual(sorted(doc['names_unified'][0]['variants']), sorted(['أشرف بن شرقي', 'أشرف بنشرقي']))
        self.assertIn('rule', doc['names_unified'][0])

    def test_one_spelling_is_left_alone(self):
        doc = self.doc()
        B.unify_player_names(doc)
        other = doc['competitions']['دوري آخر']['scorers'][0]
        self.assertEqual(other['player_ar'], 'لاعب تاني')

    def test_the_athlete_id_is_read_from_the_photo_when_the_row_carries_no_id(self):
        self.assertEqual(B.athlete_id_of(
            {'photo': 'https://imagecache.365scores.com/x/v1/Athletes/52811'}), '52811')
        self.assertEqual(B.athlete_id_of({'player_365_id': '777'}), '777')
        self.assertEqual(B.athlete_id_of({}), '')


if __name__ == '__main__':
    unittest.main()
