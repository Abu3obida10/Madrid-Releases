"""A wrong Arabic name is removed and the Latin one published - never replaced with a name this table does not have.

Owner 2026-12-19 (parent 17:46 EET): the correction table says the Arabic name on the row is wrong, not what the
right one is, and the wrong one came from 365 - so reading 365 again returns the same wrong name. A matched row
publishes `player_ar: null` with `name_ar_suppressed: true` and the reason, and keeps the Latin name the row already
carries, so the screen shows the Latin name for those rows only. 15 rows of 1,369: a correct Latin name beats an
Arabic name that belongs to someone else.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import scorer_name_corrections as S  # noqa: E402


class TheArabicNameIsSuppressed(unittest.TestCase):
    def test_the_wrong_name_leaves_and_the_latin_one_stays(self):
        row = {'player_ar': 'ساول جارسيا', 'player_en': 'Mario Garcia', 'player_id': '125595'}
        S.suppress_the_arabic_name(row, {'suppressed_reason': 'اسم لاعب تاني', 'latin': 'Mario Garcia'})
        self.assertIsNone(row['player_ar'], 'no Arabic name at all: this table does not know the right one')
        self.assertTrue(row['name_ar_suppressed'])
        self.assertEqual(row['name_latin'], 'Mario Garcia')
        self.assertEqual(row['suppressed_reason'], 'اسم لاعب تاني')
        self.assertEqual(row['name_ar_suppressed_from'], 'ساول جارسيا', 'what was there is recorded, not lost')

    def test_a_matched_correction_writes_on_the_row_it_names(self):
        rows = [{'player_id': '125595', 'player_en': 'Mario Garcia', 'player_ar': 'ساول جارسيا'},
                {'player_id': '999', 'player_en': 'Someone Else', 'player_ar': 'حد تاني'}]
        corr = [{'player_id': '125595', 'player_latin': 'Mario Garcia', 'competition': 'x',
                 'suppress_ar': True, 'latin': 'Mario Garcia', 'suppressed_reason': 'wrong player'}]
        report = S.apply_to_rows(corr, rows, competition_of=lambda r: 'x')
        self.assertEqual(report['applied'], 1)
        self.assertIsNone(rows[0]['player_ar'])
        self.assertEqual(rows[1]['player_ar'], 'حد تاني', 'a row no correction names is untouched')

    def test_a_correction_with_no_row_writes_nothing(self):
        rows = [{'player_id': '1', 'player_en': 'A', 'player_ar': 'أ'}]
        corr = [{'player_id': '2', 'player_latin': 'B', 'competition': 'x', 'suppress_ar': True, 'latin': 'B'}]
        report = S.apply_to_rows(corr, rows, competition_of=lambda r: 'x')
        self.assertEqual(report['unmatched:no_row'], 1)
        self.assertEqual(report['applied'], 0)
        self.assertEqual(rows[0]['player_ar'], 'أ')

    def test_the_table_says_suppress_and_carries_no_replacement_name(self):
        table = json.load(open(os.path.join(ROOT, 'data', 'scorer_name_corrections.json'), encoding='utf-8'))
        entries = table['corrections']
        self.assertEqual(len(entries), 15)
        for e in entries:
            self.assertTrue(e.get('suppress_ar'), e)
            self.assertTrue(e.get('latin'), e)
            self.assertNotIn('name_ar', e, 'this table never carries the name to write')
