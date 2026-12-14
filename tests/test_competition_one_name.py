"""One competition, one name on the screen.

The served centre (tip 5414d06, 699 rows) printed one competition under two names:
«كأس الكونفدرالية الإفريقية» on 3 rows beside «كأس الكونفدرالية» on 21, and «الدوري السعودي» on 39 rows while his
own list names that league «دوري روشن السعودي». The name is not this lane's decision: competition_standings.json
already records the name his list publishes for every competition (`his_list_name`, decided in
build_competition_tables.py by the feed-and-centre-then-his-list order). These tests pin the centre to that record
instead of a second copy of the rule.

They test the rule, not the committed file: the refresh-centre lane runs its unit tests before the build, so a test
that asserts over the published match_center.json would fail on the row the build is about to fix.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_center as B


def standings(competitions):
    return {'schema': 'competition-standings/1', 'competitions': competitions}


class TheNameComesFromTheRecord(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def _write(self, doc):
        p = os.path.join(self.tmp, 'standings.json')
        with open(p, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False)
        return p

    def test_a_competition_named_differently_on_his_list_takes_his_name(self):
        p = self._write(standings({
            'الدوري السعودي': {'in_his_list': True, 'his_list_name': 'دوري روشن السعودي'},
        }))
        self.assertEqual(B.load_one_name_per_competition(p), {'الدوري السعودي': 'دوري روشن السعودي'})

    def test_a_label_already_carrying_his_name_is_not_a_rename(self):
        p = self._write(standings({
            'كأس الكونفيدرالية': {'in_his_list': True, 'his_list_name': 'كأس الكونفيدرالية'},
        }))
        self.assertEqual(B.load_one_name_per_competition(p), {})

    def test_a_competition_outside_his_list_is_left_alone(self):
        p = self._write(standings({
            'مباراة ودية': {'in_his_list': False, 'his_list_name': 'ودية'},
        }))
        self.assertEqual(B.load_one_name_per_competition(p), {})

    def test_an_empty_name_is_not_a_name(self):
        p = self._write(standings({'الدوري المصري': {'in_his_list': True, 'his_list_name': '  '}}))
        self.assertEqual(B.load_one_name_per_competition(p), {})

    def test_a_missing_file_changes_nothing(self):
        self.assertEqual(B.load_one_name_per_competition(os.path.join(self.tmp, 'nope.json')), {})

    def test_a_broken_file_changes_nothing(self):
        p = os.path.join(self.tmp, 'broken.json')
        with open(p, 'w', encoding='utf-8') as f:
            f.write('{not json')
        self.assertEqual(B.load_one_name_per_competition(p), {})


class TheRowIsRenamedAndKeepsWhatItReplaced(unittest.TestCase):

    def test_the_second_name_becomes_his_name_and_the_old_one_stays_on_the_row(self):
        rows = [{'match_key': 'k', 'competition_ar': 'الدوري السعودي'}]
        named, moved = B.apply_one_competition_name(rows, {'الدوري السعودي': 'دوري روشن السعودي'})
        self.assertEqual((named, moved), (0, 1))
        self.assertEqual(rows[0]['competition_ar'], 'دوري روشن السعودي')
        self.assertEqual(rows[0]['competition_ar_renamed_from'], 'الدوري السعودي')
        self.assertEqual(rows[0]['competition_note'], 'was "الدوري السعودي" in the feed')

    def test_a_row_already_at_his_name_is_not_touched(self):
        rows = [{'match_key': 'k', 'competition_ar': 'دوري روشن السعودي'}]
        self.assertEqual(B.apply_one_competition_name(rows, {'الدوري السعودي': 'دوري روشن السعودي'}), (0, 0))
        self.assertEqual(rows[0]['competition_ar'], 'دوري روشن السعودي')
        self.assertNotIn('competition_ar_renamed_from', rows[0])

    def test_a_label_no_record_carries_is_left_exactly_as_it_is(self):
        rows = [{'match_key': 'k', 'competition_ar': 'دوري أبطال أفريقيا'}]
        self.assertEqual(B.apply_one_competition_name(rows, {}), (0, 0))
        self.assertEqual(rows[0]['competition_ar'], 'دوري أبطال أفريقيا')

    def test_the_pipe_rule_still_runs_first(self):
        rows = [{'match_key': 'k', 'competition_ar': 'الدوري الإنجليزي | الدرجة الأولى'}]
        named, moved = B.apply_one_competition_name(rows, {})
        self.assertEqual((named, moved), (1, 0))
        self.assertEqual(rows[0]['competition_ar'], 'دوري الدرجة الأولى الإنجليزي')

    def test_the_second_step_reads_the_name_after_the_pipe_rule(self):
        rows = [{'match_key': 'k', 'competition_ar': 'الدوري الإنجليزي | الدرجة الأولى'}]
        named, moved = B.apply_one_competition_name(
            rows, {'دوري الدرجة الأولى الإنجليزي': 'دوري الدرجة الأولى الإنجليزي'})
        self.assertEqual((named, moved), (1, 0))
        self.assertEqual(rows[0]['competition_ar'], 'دوري الدرجة الأولى الإنجليزي')

    def test_a_note_already_on_the_row_is_not_overwritten(self):
        rows = [{'match_key': 'k', 'competition_ar': 'الدوري السعودي', 'competition_note': 'kept from a decision'}]
        B.apply_one_competition_name(rows, {'الدوري السعودي': 'دوري روشن السعودي'})
        self.assertEqual(rows[0]['competition_note'], 'kept from a decision')


if __name__ == '__main__':
    unittest.main()
