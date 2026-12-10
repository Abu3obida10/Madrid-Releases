"""A competition the source does not carry is not "unreachable".

The Iraqi first division sat as unreachable, which reads as "we could not get to it".
365 carries three Iraqi competitions and none of them is that one, so nothing was ever going to arrive: the honest state
is no_table. The decision also refuses the tempting shortcut - 6822 is the top division and already belongs to another
key, and reusing it would open the first division and draw the top division's table.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_competition_tables as B  # noqa: E402

DATA = os.path.join(ROOT, 'data', 'competition_no_table_names.json')


class NoTableWithoutAnId(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(DATA, encoding='utf-8') as f:
            cls.doc = json.load(f)
        cls.entries = cls.doc.get('entries') or []

    def test_every_entry_carries_its_reason_and_the_answer_it_was_checked_against(self):
        self.assertTrue(self.entries)
        for e in self.entries:
            self.assertTrue(e.get('name'), e)
            self.assertEqual(e.get('status'), 'no_table', e)
            self.assertTrue(e.get('why'), e)
            ev = ' '.join(e.get('evidence') or [])
            self.assertIn('365scores.com', ev, e)

    def test_the_iraqi_first_division_is_the_one_recorded(self):
        names = [e['name'] for e in self.entries]
        self.assertIn('الدوري العراقي الدرجة الأولى', names)

    def test_its_reason_refuses_to_reuse_the_top_division_id(self):
        e = [x for x in self.entries if x['name'] == 'الدوري العراقي الدرجة الأولى'][0]
        self.assertIn('6822', e['why'])
        self.assertIn('top division', e['why'])

    def test_a_recorded_name_publishes_as_no_table(self):
        state, reason = B.empty_state_for('الدوري العراقي الدرجة الأولى', 'no verified 365 id yet')
        self.assertEqual(state, 'no_table')
        self.assertNotEqual(reason, 'no verified 365 id yet')

    def test_a_name_that_is_not_recorded_stays_unreachable(self):
        state, reason = B.empty_state_for('دوري غير مسجّل', 'no verified 365 id yet')
        self.assertEqual(state, 'unreachable')
        self.assertEqual(reason, 'no verified 365 id yet')

    def test_the_published_code_is_the_one_the_screen_filters_on(self):
        self.assertEqual(B.STATUS_RENAMES.get('no_table'), 'no_table_in_source')
        self.assertEqual(B.REASON_CODE.get('no_table_in_source'), 'source_has_no_table')


if __name__ == '__main__':
    unittest.main()
