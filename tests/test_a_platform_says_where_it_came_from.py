"""A platform on a row says whether it was stated, read from the centre, or guessed from a name.

2026-12-16 (parent 23:00 EET). build_broadcasts.py took a platform from a token inside the channel name: «MBC شاهد»
gave `MBC`, while the centre on the same fixture says `channel_id=shahid, platform=شاهد`. A guessed label that looks
like a stated one is the defect - the fix is not to hide the guess but to keep it and mark it, so nothing disappears
from the screen and nothing invented becomes a source.
"""
import importlib.util
import json
import os
import shutil
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location('bb', os.path.join(ROOT, 'scripts', 'build_broadcasts.py'))
bb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bb)


class TheOrderOfAuthority(unittest.TestCase):

    def test_the_pair_beats_everything(self):
        self.assertEqual(bb.choose_platform('beIN', 'شاهد', 'MBC', 'x'), ('beIN', ''))

    def test_the_centre_beats_a_guess_from_the_name(self):
        self.assertEqual(bb.choose_platform(None, 'شاهد', 'MBC', None), ('شاهد', 'centre'))

    def test_a_guess_from_the_name_is_kept_and_marked(self):
        self.assertEqual(bb.choose_platform(None, None, 'MBC', None), ('MBC', 'inferred_from_name'))

    def test_a_value_the_published_row_carries_is_marked_carried(self):
        self.assertEqual(bb.choose_platform(None, None, None, 'beIN'), ('beIN', 'carried'))

    def test_nothing_says_a_platform(self):
        self.assertEqual(bb.choose_platform(None, None, None, None), (None, ''))


class TheCentreIsReadByChannelIdToo(unittest.TestCase):
    def test_a_centre_channel_is_reachable_by_its_name_and_by_its_id(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        path = os.path.join(tmp, 'match_center.json')
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump({'matches': [{'match_key': 'k', 'channels': [
                {'name': 'إم بي سي شاهد رياضة', 'channel_id': 'shahid', 'platform': 'شاهد'}]}]}, fh, ensure_ascii=False)
        got = bb.centre_platforms(path)
        self.assertEqual(got[('k', bb.norm('إم بي سي شاهد رياضة'))], 'شاهد')
        self.assertEqual(got[('k', 'id:shahid')], 'شاهد')


if __name__ == '__main__':
    unittest.main()
