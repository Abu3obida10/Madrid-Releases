"""The centre reads the announced commentator from the fill file by its own path.

Eight names announced in the 15:39 round were still missing from the 16:08 and 16:36 centre builds while
pipeline/commentator_fill.json held them: the file reaches the centre through merge_channel_fill, which gates on
channel_state and channel_ar, and a commentator row carries neither.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_match_center as b  # noqa: E402


class AnnouncedCommentator(unittest.TestCase):
    def _run(self, rows, fill_rows):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        p = os.path.join(tmp, 'commentator_fill.json')
        with open(p, 'w', encoding='utf-8') as fh:
            json.dump({'rows': fill_rows}, fh, ensure_ascii=False)
        return b.apply_announced_commentators(rows, path=p)

    def test_an_announced_name_reaches_the_row(self):
        rows = [{'match_key': 'k1'}]
        n = self._run(rows, [{'match_key': 'k1', 'state': 'announced', 'commentator_ar': 'عصام الشوالي'}])
        self.assertEqual(n, 1)
        self.assertEqual(rows[0]['commentator_ar'], 'عصام الشوالي')
        self.assertEqual(rows[0]['commentator_source'], 'commentator_fill.json:announced')

    def test_a_row_the_lane_has_not_published_says_nothing(self):
        rows = [{'match_key': 'k1'}]
        n = self._run(rows, [{'match_key': 'k1', 'state': 'not_published_yet', 'commentator_ar': 'اسم'}])
        self.assertEqual(n, 0)
        self.assertNotIn('commentator_ar', rows[0])

    def test_an_existing_name_is_kept_as_the_previous_one(self):
        rows = [{'match_key': 'k1', 'commentator_ar': 'غازي العمري'}]
        self._run(rows, [{'match_key': 'k1', 'state': 'announced', 'commentator_ar': 'حازم عبدالسلام'}])
        self.assertEqual(rows[0]['commentator_ar'], 'حازم عبدالسلام')
        self.assertEqual(rows[0]['commentator_was'], 'غازي العمري')

    def test_a_missing_file_is_not_an_error(self):
        rows = [{'match_key': 'k1'}]
        self.assertEqual(b.apply_announced_commentators(rows, path='/nonexistent/x.json'), 0)


if __name__ == '__main__':
    unittest.main()
