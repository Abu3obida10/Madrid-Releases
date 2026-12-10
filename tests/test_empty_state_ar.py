"""The words an empty standings tab shows.

The screen shows a sentence to a viewer, not to a developer. Two of the empty
competitions carried an English sentence written for a developer and the rest carried a sentence that explains the
source instead of telling the viewer the table is not available yet. Every empty competition now carries a short
Arabic sentence, the machine answer in `reason_code`, and the explanation in `reason_tech_ar`, and the three states
stay three different `reason_code` values because a knockout with no table, a competition the source does not carry,
and an id this build never confirmed are three different facts.
"""
import json, os, re, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_competition_tables as B

ARABIC_ONLY = re.compile(r'[\u0600-\u06FF]')
LATIN = re.compile(r'[A-Za-z]')
CODES = {'source_has_no_table', 'no_table_in_file', 'source_missing_competition',
         'competition_unknown', 'source_unreachable'}
SENTENCES = {'الترتيب لسه مش متاح', 'الترتيب مش متاح'}


def empty(rec):
    return not any(t.get('rows') for t in (rec.get('tables') or []))


class EveryEmptyTabSpeaksArabic(unittest.TestCase):
    def setUp(self):
        self.doc = json.load(open(os.path.join(ROOT, 'competition_standings_dedup.json'), encoding='utf-8'))
        B.apply_empty_state_ar(self.doc)
        self.rows = [(k, v) for k, v in self.doc['competitions'].items() if isinstance(v, dict) and empty(v)]

    def test_there_is_something_to_check(self):
        self.assertGreater(len(self.rows), 10)

    def test_every_empty_competition_has_a_short_arabic_sentence(self):
        for k, v in self.rows:
            self.assertIn(v.get('reason_ar'), SENTENCES, k)

    def test_no_empty_competition_speaks_english(self):
        for k, v in self.rows:
            self.assertIsNone(LATIN.search(v.get('reason_ar') or ''), k)
            self.assertIsNotNone(ARABIC_ONLY.search(v.get('reason_ar') or ''), k)

    def test_the_sentence_is_not_the_developers_explanation(self):
        for k, v in self.rows:
            self.assertNotIn('المصدر', v.get('reason_ar') or '', k)
            self.assertNotIn('مالوش', v.get('reason_ar') or '', k)

    def test_every_empty_competition_carries_a_reason_code(self):
        for k, v in self.rows:
            self.assertIn(v.get('reason_code'), CODES, k)

    def test_the_explanation_is_kept_in_the_file(self):
        for k, v in self.rows:
            self.assertTrue(v.get('reason_tech_ar') or v.get('reason'), k)

    def test_the_empty_states_are_codes_the_function_knows(self):
        # 2026-12-10: this test used to require a named code to be present - first source_has_no_table, then
        # competition_unknown - and both of those are data states that go away when the work succeeds. Measured on
        # this tree: 19 source_has_no_table, 12 source_unreachable, 0 competition_unknown, so the test was red
        # because the data got better. The function that produces the codes is covered in TheFunctionItself; what
        # this file-level test can hold is that every code it publishes is one the function can produce, and that
        # it still tells more than one state apart.
        seen = {v.get('reason_code') for k, v in self.rows}
        self.assertGreaterEqual(len(seen), 2, seen)
        self.assertEqual(sorted(seen - CODES), [], 'a reason_code the function never produces')


class TheFunctionItself(unittest.TestCase):
    def test_a_knockout_gets_the_short_sentence_and_a_code(self):
        doc = {'competitions': {'كأس مصر': {'status': 'no_table_in_source', 'reason': 'source has no table'}}}
        B.apply_empty_state_ar(doc)
        rec = doc['competitions']['كأس مصر']
        self.assertEqual(rec['reason_ar'], 'الترتيب لسه مش متاح')
        self.assertEqual(rec['reason_code'], 'source_has_no_table')
        self.assertEqual(rec['reason'], 'source has no table')

    def test_a_competition_we_cannot_name_is_not_the_same_code(self):
        doc = {'competitions': {'كأس عاصمة مصر': {'status': 'no_competition',
                                                  'reason': 'no competition by this name in the feed and none on 365'}}}
        B.apply_empty_state_ar(doc)
        self.assertEqual(doc['competitions']['كأس عاصمة مصر']['reason_code'], 'competition_unknown')
        self.assertEqual(doc['competitions']['كأس عاصمة مصر']['reason_ar'], 'الترتيب لسه مش متاح')

    def test_a_file_with_no_table_is_its_own_code(self):
        doc = {'competitions': {'مباراة ودية': {'status': 'no_table', 'reason': 'this file has no table'}}}
        B.apply_empty_state_ar(doc)
        self.assertEqual(doc['competitions']['مباراة ودية']['reason_code'], 'no_table_in_file')

    def test_an_id_never_confirmed_makes_no_promise(self):
        doc = {'competitions': {'الدوري الليبي': {'status': 'unreachable'}}}
        B.apply_empty_state_ar(doc)
        self.assertEqual(doc['competitions']['الدوري الليبي']['reason_ar'], 'الترتيب مش متاح')

    def test_the_old_sentence_is_not_thrown_away(self):
        doc = {'competitions': {'كأس مصر': {'status': 'no_table_in_source',
                                            'reason_ar': 'المصدر مالوش جدول ترتيب للمسابقة دي.'}}}
        B.apply_empty_state_ar(doc)
        rec = doc['competitions']['كأس مصر']
        self.assertEqual(rec['reason_ar'], 'الترتيب لسه مش متاح')
        self.assertEqual(rec['reason_tech_ar'], 'المصدر مالوش جدول ترتيب للمسابقة دي.')


if __name__ == '__main__':
    unittest.main()
