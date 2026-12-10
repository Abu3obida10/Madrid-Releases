"""One key per competition, a photo the source actually sent, and no Latin in the Arabic field.

Owner 2026-12-08 (main): the English second tier was published three times in the standings file and twice in the
scorers file, 650 scorer rows carried photo null while the source was sending the athlete id and its imageVersion on
every row, and 209 match scorer rows printed a Latin name in player_name_ar. Each is measured here on the function
that produces it, not on the published file, so a later build that undoes one of them fails here first.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import build_competition_tables as B  # noqa: E402
import build_match_scorers as M  # noqa: E402


class OneKey(unittest.TestCase):
    def test_a_spelling_the_canonical_map_lists_keeps_its_competition(self):
        # the real case: both canonical data files dropped this spelling on 2026-12-08
        self.assertEqual(B.map_cid('تشامبيون شيب'), 'c365:1')

    def test_a_name_bucket_gives_no_id(self):
        # 2026-12-10: this read `map_cid('الدوري البولندي الممتاز') is None`, because the friendlies bucket was the
        # only entry that listed that spelling and a name-keyed bucket carries no id. The bucket was listing twelve
        # real competitions under one key; the spelling now belongs to the record that owns the competition, so the
        # assertion moves to the label the bucket is actually for.
        self.assertEqual(B.map_cid('الدوري البولندي الممتاز'), 'c365:153')
        self.assertIsNone(B.map_cid('المباريات الودية للأندية'))

    def test_a_folded_table_is_counted_as_carried(self):
        table = {'name_ar': 'الدرجة الأولى', 'group_num': None, 'rows': [{'rank': 1, 'points': 3}]}
        doc = {'competitions': {'canonical': {'status': 'league', 'tables': [table]},
                                'other': {'status': 'alias', 'tables': [],
                                          'folded': {'tables': 1, 'rows': 1, 'identical_to': 'canonical'}}}}
        on_disk = {'competitions': {'canonical': {'status': 'league', 'tables': [table]},
                                    'other': {'status': 'league', 'tables': [table]}}}
        self.assertGreaterEqual(B.identical_fold_leaves(doc, on_disk), B.nonnull([table]))

    def test_a_folded_table_that_differs_is_not_excused(self):
        a = {'name_ar': 'x', 'group_num': None, 'rows': [{'rank': 1, 'points': 3}]}
        b = {'name_ar': 'x', 'group_num': None, 'rows': [{'rank': 1, 'points': 4}]}
        doc = {'competitions': {'canonical': {'status': 'league', 'tables': [a]},
                                'other': {'status': 'alias', 'tables': [],
                                          'folded': {'tables': 1, 'rows': 1, 'identical_to': 'canonical'}}}}
        on_disk = {'competitions': {'canonical': {'status': 'league', 'tables': [a]},
                                    'other': {'status': 'league', 'tables': [b]}}}
        self.assertEqual(B.identical_fold_leaves(doc, on_disk), 0)


class Photos(unittest.TestCase):
    def setUp(self):
        self._saved = B.correct_team_names
        B.correct_team_names = lambda rows: rows

    def tearDown(self):
        B.correct_team_names = self._saved

    def table(self, image_version=28):
        ent = {'id': 92139, 'name': 'برينجولفور داري ويلومسون', 'competitorId': 692}
        if image_version is not None:
            ent['imageVersion'] = image_version
        return [{'name': 'الأهداف', 'rows': [{'entity': ent, 'stats': [{'typeId': 1, 'value': '10'}]}]}]

    def test_a_photo_is_built_from_the_id_the_source_sent(self):
        rows = B.direct_rows(self.table(), ('الأهداف',), {692: 'نيميخين'}, 1)
        self.assertEqual(rows[0]['photo'], B.ATHLETE_365 % 92139)

    def test_no_image_version_means_no_photo_rather_than_a_guess(self):
        rows = B.direct_rows(self.table(image_version=None), ('الأهداف',), {692: 'نيميخين'}, 1)
        self.assertIsNone(rows[0]['photo'])


class ArabicField(unittest.TestCase):
    def test_a_latin_name_leaves_the_arabic_field(self):
        scorers = [{'player_name_ar': 'Joel Randall'}, {'player_name_ar': 'محمد صلاح'}]
        moved = M.move_latin_names(scorers)
        self.assertEqual(moved, ['Joel Randall'])
        self.assertIsNone(scorers[0]['player_name_ar'])
        self.assertEqual(scorers[0]['name_latin'], 'Joel Randall')
        self.assertEqual(scorers[0]['name_lang'], 'latin')
        self.assertEqual(scorers[1]['player_name_ar'], 'محمد صلاح')
        self.assertNotIn('name_latin', scorers[1])


if __name__ == '__main__':
    unittest.main()
