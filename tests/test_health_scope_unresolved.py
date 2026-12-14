"""A flagged row has to be readable where a run is read: health.json, not only on the row.

"لو الصفوف معلّمة والرن بيطبع والقائمة في data/scope_dropped.json، بس اللي
بيقرا health.json مش شايفها، يبقى السجل موجود في مكان ومخفي في المكان اللي بيتقرأ منه." And: zero is written as a
zero, never as a missing key.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'feed_gate'))
import validate_feeds as V  # noqa: E402


class TheBlockIsWrittenEvenWhenEmpty(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def write(self, name, doc):
        with open(os.path.join(self.root, name), 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False)

    def test_no_flagged_rows_is_an_explicit_zero(self):
        self.write('match_center.json', {'matches': [{'match_key': 'k1', 'competition_ar': 'الدوري المصري'}]})
        block = V.scope_unresolved_block(self.root)
        self.assertEqual(block['count'], 0)
        self.assertEqual(block['rows'], 0)
        self.assertEqual(block['strings'], [])
        self.assertEqual(block['by_file']['match_center.json'], 0)

    def test_a_flagged_row_names_its_competition(self):
        self.write('match_center.json', {'matches': [
            {'match_key': 'k1', 'competition_ar': 'كأس السوبر الإيطالي', 'scope_unresolved': 'not classified'},
            {'match_key': 'k2', 'competition_ar': 'الدوري المصري'},
        ]})
        self.write('match_scorers.json', {'rows': [
            {'match_key': 'k1', 'competition': 'كأس السوبر الإيطالي', 'scope_unresolved': 'not classified'},
        ]})
        block = V.scope_unresolved_block(self.root)
        self.assertEqual(block['count'], 1)
        self.assertEqual(block['strings'], ['كأس السوبر الإيطالي'])
        self.assertEqual(block['rows'], 2)
        self.assertEqual(block['by_file']['match_scorers.json'], 1)

    def test_an_unreadable_file_is_null_not_zero(self):
        with open(os.path.join(self.root, 'match_channels.json'), 'w', encoding='utf-8') as f:
            f.write('{not json')
        block = V.scope_unresolved_block(self.root)
        self.assertIsNone(block['by_file']['match_channels.json'])
        self.assertEqual(block['count'], 0)


if __name__ == '__main__':
    unittest.main()
