"""The dedup file keeps one table per competition and still answers the name on his followed list.

Owner 2026-12-09 (parent): the dedup file keeps one key per 365 competition id, so «دوري ORA» - the name on his list
for the Egyptian league, whose table is kept under «الدوري المصري» - had no key there at all. A screen that searches
that name reads nothing. The name gets a key of its own that points at the entry carrying the table, and carries no
rows, so one table per competition still holds.
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_competition_tables as B  # noqa: E402


def rows(n=20):
    return [{'rank': i + 1, 'name_ar': 'فريق %d' % (i + 1), 'points': 20 - i} for i in range(n)]


def dedup_comps():
    return {
        'الدوري المصري': {
            'status': 'league', 'competition_id': '552', 'canonical_id': 'c365:552',
            'display_ar': 'الدوري المصري', 'his_list_name': 'الدوري المصري',
            'his_list_name_source': 'feed+centre', 'in_his_list': True, 'row_count': 20,
            'tables': [{'name_ar': 'الترتيب', 'group_name_ar': 'الترتيب', 'rows': rows(20)}],
        },
    }


class DedupKeepsOneTableAndAnswersHisName(unittest.TestCase):

    def test_his_spelling_gets_a_pointer_key(self):
        comps = dedup_comps()
        B.followed_alias_entries(comps)
        self.assertIn('دوري ORA', comps)
        ora = comps['دوري ORA']
        self.assertEqual(ora['status'], 'alias')
        self.assertEqual(ora['alias_of'], 'الدوري المصري')
        self.assertEqual(ora['row_count'], 20)
        self.assertEqual(ora['display_ar'], 'الدوري المصري')
        self.assertTrue(ora['in_his_list'])

    def test_the_key_carries_the_rows_as_well_as_the_pointer(self):
        # the reader is not known yet: a key that only points reads empty to a screen that takes .tables off it
        comps = dedup_comps()
        B.followed_alias_entries(comps)
        ora = comps['دوري ORA']
        self.assertEqual(ora['alias_of'], 'الدوري المصري')
        self.assertEqual(ora['rows_copied_from'], 'الدوري المصري')
        self.assertEqual(len(ora['tables']), 1)
        self.assertEqual(len(ora['tables'][0]['rows']), 20)
        self.assertEqual(ora['tables'], comps['الدوري المصري']['tables'])

    def test_the_surviving_entry_is_not_touched(self):
        comps = dedup_comps()
        keep = json.loads(json.dumps(comps['الدوري المصري']))
        B.followed_alias_entries(comps)
        self.assertEqual(comps['الدوري المصري'], keep)
        # the copy is a copy: editing it must not reach the entry that owns the rows
        comps['دوري ORA']['tables'][0]['rows'].pop()
        self.assertEqual(len(comps['الدوري المصري']['tables'][0]['rows']), 20)

    def test_a_spelling_not_on_his_list_gets_no_key(self):
        comps = dedup_comps()
        B.followed_alias_entries(comps)
        self.assertNotIn('تشامبيون شيب', comps)
        self.assertNotIn('الدوري المصري | الدرجة الأولى', comps)

    def test_a_name_the_centre_prints_answers_too(self):
        comps = {'كأس الكونفدرالية الإفريقية': {
            'status': 'groups', 'competition_id': '627', 'canonical_id': 'c365:627',
            'display_ar': 'كأس الكونفدرالية الإفريقية', 'row_count': 16,
            'tables': [{'name_ar': 'المجموعة أ', 'rows': rows(16)}],
        }}
        B.followed_alias_entries(comps)
        short = comps.get('كأس الكونفدرالية')
        self.assertIsNotNone(short, 'the name the centre prints has no key of its own')
        self.assertEqual(short['alias_of'], 'كأس الكونفدرالية الإفريقية')
        self.assertEqual(len(short['tables'][0]['rows']), 16)


if __name__ == '__main__':
    unittest.main()
