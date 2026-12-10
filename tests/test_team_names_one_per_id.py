"""One name per team id, decided once, with the rule that decided it written on the row.

Owner 2026-12-08 (parent): 61 team ids printed more than one Arabic name across the two files and 51 of them were
split inside the centre alone, so the same club could read `مان يونايتد` on one card and `مانشستر يونايتد` on the
next. A per-fixture comparison cannot see that, because each fixture only shows one of the two.

The decision is stored in `data/team_names.json` and never recomputed from the counts on a later build: a name
that flips because two fixtures were added is the moving-window defect again. These tests hold the rule order
(majority, then the spelling rule, then the longer name), the decision's permanence, and the fact that both lanes
write the same name from the same table.
"""
import importlib.util
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import team_names as T  # noqa: E402


class TheRuleDecides(unittest.TestCase):
    def test_a_strict_majority_wins_and_says_the_count(self):
        name, method, evidence = T.decide({'مان يونايتد': 8, 'مانشستر يونايتد': 3})
        self.assertEqual((name, method), ('مان يونايتد', 'majority'))
        self.assertEqual(evidence, '8 vs 3')

    def test_a_tie_between_two_spellings_of_one_name_is_the_spelling_rule(self):
        name, method, _ = T.decide({'اربيل': 2, 'أربيل': 2})
        self.assertEqual(method, 'orthography')
        self.assertEqual(name, 'أربيل', 'the marked spelling is the fuller one')

    def test_a_tie_between_two_different_names_is_the_longer_one(self):
        name, method, _ = T.decide({'باريس': 1, 'باريس سان جيرمان': 1})
        self.assertEqual(method, 'longer')
        self.assertEqual(name, 'باريس سان جيرمان')

    def test_the_short_name_is_never_chosen_over_the_long_one_on_a_tie(self):
        name, _, _ = T.decide({'بريستول': 1, 'بريستول سيتي': 1})
        self.assertEqual(name, 'بريستول سيتي')

    def test_one_spelling_is_not_a_decision(self):
        self.assertIsNone(T.decide({'شالكه': 4}))

    def test_the_three_names_the_owner_named_are_the_longer_ones(self):
        cases = (
            ('9847', {'باريس': 1, 'باريس سان جيرمان': 1}, 'باريس سان جيرمان'),
            ('8611', {'تفينتي': 3, 'تفينتي أنشخيده': 1}, 'تفينتي أنشخيده'),
            ('9789', {'دورتموند': 3, 'بوروسيا دورتموند': 3, 'بروسيا دورتموند': 1}, 'بوروسيا دورتموند'),
        )
        for tid, counts, expected in cases:
            name, method, evidence = T.decide(counts, tid)
            self.assertEqual(name, expected, 'ys:%s' % tid)
            self.assertEqual(method, 'longer')
            self.assertIn('owner', evidence, 'ys:%s must say the owner named it' % tid)

    def test_a_transliteration_the_rule_cannot_settle_says_so(self):
        name, _, evidence = T.decide({'أورلاندو بايرتس': 2, 'أورلاندو بيراتس': 2}, '7866')
        self.assertEqual(evidence, 'needs an owner decision - transliteration, not orthography')
        self.assertTrue(name)


class TheDecisionSticks(unittest.TestCase):
    def test_a_decided_id_is_never_recomputed_from_later_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'team_names.json')
            with open(path, 'w', encoding='utf-8') as f:
                json.dump({'schema': 'team-names/1', 'teams': [
                    {'id': '9', 'name': 'مان يونايتد', 'method': 'majority', 'evidence': '8 vs 3'}]}, f)
            centre = [{'home_team_id': 9, 'home_ar': 'مانشستر يونايتد'},
                      {'home_team_id': 9, 'home_ar': 'مانشستر يونايتد'},
                      {'home_team_id': 9, 'home_ar': 'مانشستر يونايتد'}]
            added, kept = T.seed(centre, [], path)
            self.assertEqual((added, kept), (0, 1), 'a stored decision is kept, not re-decided')
            with open(path, encoding='utf-8') as f:
                self.assertEqual(json.load(f)['teams'][0]['name'], 'مان يونايتد')


class BothLanesWriteIt(unittest.TestCase):
    def setUp(self):
        self.table = {'9': {'id': '9', 'name': 'مان يونايتد', 'method': 'majority', 'evidence': '8 vs 3'}}

    def test_a_centre_row_is_renamed_by_its_id_field(self):
        rows = [{'home_team_id': 9, 'home_ar': 'مانشستر يونايتد', 'away_team_id': 7, 'away_ar': 'تشيلسي'}]
        self.assertEqual(T.apply(rows, self.table, centre=True), 1)
        self.assertEqual(rows[0]['home_ar'], 'مان يونايتد')
        self.assertEqual(rows[0]['away_ar'], 'تشيلسي')

    def test_a_row_whose_id_is_only_in_its_key_is_renamed_too(self):
        rows = [{'match_key': 'postponed|ys:9|ys:7', 'home_ar': 'مانشستر يونايتد', 'away_ar': 'تشيلسي'}]
        self.assertEqual(T.apply(rows, self.table, centre=True), 1)
        self.assertEqual(rows[0]['home_ar'], 'مان يونايتد')

    def test_a_channels_row_is_renamed_by_the_ids_in_its_key(self):
        rows = [{'match_key': '2026-12-01|10:00|ys:9|ys:7', 'home_name_ar': 'مانشستر يونايتد',
                 'away_name_ar': 'تشيلسي'}]
        self.assertEqual(T.apply(rows, self.table, centre=False), 1)
        self.assertEqual(rows[0]['home_name_ar'], 'مان يونايتد')

    def test_a_row_whose_id_has_no_decided_name_is_left_alone(self):
        rows = [{'home_team_id': 5, 'home_ar': 'اسم مش في الجدول'}]
        self.assertEqual(T.apply(rows, self.table, centre=True), 0)
        self.assertEqual(rows[0]['home_ar'], 'اسم مش في الجدول')

    def test_the_replaced_name_and_the_rule_stay_on_the_row(self):
        rows = [{'home_team_id': 9, 'home_ar': 'مانشستر يونايتد'}]
        T.apply(rows, self.table, centre=True)
        self.assertEqual(rows[0]['home_ar_renamed_from'], 'مانشستر يونايتد')
        self.assertEqual(rows[0]['name_correction_notes'][0]['method'], 'majority')


class TheShippedTable(unittest.TestCase):
    def test_every_row_names_its_method_and_its_evidence(self):
        table = T.load()
        self.assertTrue(table, 'the table is seeded')
        for tid, row in table.items():
            self.assertIn(row.get('method'), T.METHODS, 'ys:%s has no known method' % tid)
            self.assertTrue(row.get('evidence'), 'ys:%s does not say why' % tid)

    def test_no_team_id_appears_twice(self):
        with open(T.PATH, encoding='utf-8') as f:
            ids = [str(r['id']) for r in json.load(f)['teams']]
        self.assertEqual(len(ids), len(set(ids)))

    def test_the_table_has_no_id_left_with_two_names(self):
        centre, channels = [], []
        for tid, row in T.load().items():
            centre.append({'home_team_id': int(tid), 'home_ar': row['name']})
            channels.append({'match_key': '2026-12-01|10:00|ys:%s|ys:1' % tid, 'home_name_ar': row['name']})
        self.assertEqual(T.apply(centre, centre=True), 0)
        self.assertEqual(T.apply(channels, centre=False), 0)

    def test_a_source_row_says_the_source_is_what_the_centre_had_to_follow(self):
        table = T.load()
        source = {t: r for t, r in table.items() if r.get('method') == 'source'}
        self.assertTrue(source, 'the source-decided rows are in the table')
        for tid, row in source.items():
            self.assertIn('source', row['evidence'], 'ys:%s does not say where the name came from' % tid)
            self.assertTrue(row.get('replaced'), 'ys:%s does not keep the name it replaced' % tid)
            self.assertNotIn(row['name'], row['replaced'], 'ys:%s kept the name it says it corrected' % tid)


if __name__ == '__main__':
    unittest.main()


class TheCentreSettlesGenuinelyDifferentNames(unittest.TestCase):
    """rule 2 said the centre settles two genuinely different names, and the code ranked
    them by count. The count is how many desks typed it; the centre is the surface the app draws."""

    def test_a_majority_of_one_spelling_does_not_beat_the_shape_the_centre_prints(self):
        name, method, evidence = T.decide({'مان يونايتد': 8, 'مانشستر يونايتد': 3}, '999', 'مانشستر يونايتد')
        self.assertEqual((name, method), ('مانشستر يونايتد', 'centre'))
        self.assertIn('مانشستر يونايتد', evidence)

    def test_orthography_still_reads_before_the_centre(self):
        name, method, _ = T.decide({'الاهلي': 10, 'الأهلي': 1}, '999', 'الاهلي')
        self.assertEqual((name, method), ('الأهلي', 'orthography'))

    def test_without_a_centre_shape_the_count_still_decides(self):
        name, method, _ = T.decide({'مان يونايتد': 8, 'مانشستر يونايتد': 3}, '999')
        self.assertEqual((name, method), ('مان يونايتد', 'majority'))

    def test_the_doubled_qualifier_the_old_rule_picked_is_not_picked(self):
        # the real id: 101755 printed النصر العماني العُماني under `longer`, and the centre prints النصر العماني
        name, method, _ = T.decide({'النصر العماني العُماني': 1, 'النصر العماني': 1}, '101755', 'النصر العماني')
        self.assertEqual((name, method), ('النصر العماني', 'centre'))
