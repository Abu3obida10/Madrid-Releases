"""A name on his list is a pointer, not a display string.

Owner 2026-12-08 (parent 13:42Z): his list spells the English second tier «تشامبيون شيب». The feed and the centre
both print «دوري الدرجة الأولى الإنجليزي», and that agreement is what decides the display name - two independent
sources agreeing beats one, with no dictionary and no knowledge of spelling.

The order is: a name the feed and the centre both print, then his list's own spelling, then the correction table.
The table applies to whichever of the two won, so it is no longer a special case for the names it lists. An entry
that reaches none of the three stops the build, so no name reaches a screen without a decision behind it.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_competition_tables as B


def doc(*keys):
    return {'block': 'competition_standings', 'competitions': {k: {} for k in keys}}


class TheFeedAndTheCentreDecideTheName(unittest.TestCase):

    def test_the_championship_is_named_the_way_both_sources_name_it(self):
        d = doc('دوري الدرجة الأولى الإنجليزي', 'الدوري الإنجليزي | الدرجة الأولى')
        B.annotate([d])
        rec = d['competitions']['دوري الدرجة الأولى الإنجليزي']
        self.assertTrue(rec.get('in_his_list'), 'the championship is on his list')
        self.assertEqual(rec.get('his_list_name'), 'دوري الدرجة الأولى الإنجليزي')
        self.assertEqual(rec.get('his_list_name_source'), 'feed+centre')
        self.assertNotIn('تشامبيون شيب', rec.get('his_list_name') or '')

    def test_the_saudi_sponsor_name_is_kept(self):
        d = doc('دوري روشن السعودي')
        B.annotate([d])
        rec = d['competitions']['دوري روشن السعودي']
        self.assertEqual(rec.get('his_list_name'), 'دوري روشن السعودي')
        self.assertEqual(rec.get('his_list_name_source'), 'his_list_kept')
        self.assertIn('الراعي', rec.get('his_list_name_reason') or '')

    def test_the_centre_prints_the_second_tier_by_its_arabic_name(self):
        import competition_display
        self.assertEqual(competition_display.display_ar('تشامبيون شيب'), 'دوري الدرجة الأولى الإنجليزي')

    def test_the_misspelling_no_longer_reaches_a_display_name(self):
        d = doc('دوري الدرجة الأولى الإنجليزي')
        B.annotate([d])
        self.assertNotEqual(d['competitions']['دوري الدرجة الأولى الإنجليزي'].get('his_list_name'), 'تشامبيون شيب')


class NoNameWithoutADecision(unittest.TestCase):

    def test_every_his_list_entry_records_which_rule_named_it(self):
        keys = ('دوري الدرجة الأولى الإنجليزي', 'الدوري الإسباني', 'الدوري الإيطالي', 'الدوري الألماني',
                'كأس مصر', 'كأس العالم تحت 17 سنة')
        d = doc(*keys)
        B.annotate([d])
        for k, rec in d['competitions'].items():
            if not rec.get('in_his_list'):
                continue
            self.assertTrue(rec.get('his_list_name'), '%s is on his list with no name' % k)
            self.assertIn(rec.get('his_list_name_source'), ('feed+centre', 'his_list', 'his_list_kept'),
                          '%s was named without a recorded rule' % k)


class TheAgreementRuleItself(unittest.TestCase):

    def test_one_shared_name_wins(self):
        cid_of = {'a': 'c1', 'b': 'c1'}
        self.assertEqual(B._agreed_name('c1', ['a', 'b'], {'b', 'x'}, cid_of), 'b')

    def test_two_shared_names_decide_nothing(self):
        cid_of = {'a': 'c1', 'b': 'c1'}
        self.assertIsNone(B._agreed_name('c1', ['a', 'b'], {'a', 'b'}, cid_of))

    def test_no_shared_name_decides_nothing(self):
        cid_of = {'a': 'c1'}
        self.assertIsNone(B._agreed_name('c1', ['a'], {'x'}, cid_of))

    def test_a_competition_with_no_id_decides_nothing(self):
        self.assertIsNone(B._agreed_name(None, ['a'], {'a'}, {'a': 'c1'}))


if __name__ == '__main__':
    unittest.main()
