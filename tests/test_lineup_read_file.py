"""A picture the build cannot read is handed to a reader that can see, and the read is checked before it publishes.

2026-12-09: «الـsha إلزامي» ... «البناء ينشر بس لو القراية موجودة وعدّت الشيك. مش موجودة →
`lineup_absent` زي دلوقتي.» The build has no eyes; the reader has. The two meet in a file, and this file is the
only place a read can turn into a published team sheet.

The contract these tests hold:
  * a missing read file is not an error - the item stays `lineup_absent` exactly as it is without the reader;
  * a read that was made on another picture never publishes: the sha in the read must be the sha of the picture
    the build asked about;
  * a picture whose own words say it is a guess or a composite never publishes as a lineup, read or not;
  * eleven names per team, and one shirt number twice in the same team is a manual review, not a publication;
  * at most five pictures are asked about in one build, and only the ones whose caption says lineup.
"""
import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_news_ticker as B  # noqa: E402

XI = ['ألفارو باييس', 'أيتور رويبال', 'دييغو يورينتي', 'ناتان', 'فران غارسيا', 'بيرنال', 'إيسكو',
      'داني سيبايوس', 'أنتوني', 'باروت', 'عبدي عزازولي']
NUMBERS = [1, 24, 3, 16, 11, 8, 22, 26, 7, 19, 10]


def _read(sha, names=None, numbers=None, team='ريال بيتيس'):
    names = XI if names is None else names
    numbers = NUMBERS if numbers is None else numbers
    return {'post': 'sport_news_6/551724', 'image_sha': sha, 'expected_sha': sha, 'reader': 'vision',
            'teams': [{'name': team, 'players': [{'name': n, 'number': num}
                                                 for n, num in zip(names, numbers)]}]}


class ReadFileMissing(unittest.TestCase):
    def test_no_file_is_an_empty_dict_not_a_failure(self):
        d = tempfile.mkdtemp(prefix='lineup-reads-')
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        try:
            self.assertEqual(B.lineup_reads(os.path.join(d, 'nothing.json')), {})
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_a_broken_file_is_an_empty_dict(self):
        d = tempfile.mkdtemp(prefix='lineup-reads-')
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        try:
            p = os.path.join(d, 'read.json')
            with open(p, 'w', encoding='utf-8') as fh:
                fh.write('{not json')
            self.assertEqual(B.lineup_reads(p), {})
        finally:
            shutil.rmtree(d, ignore_errors=True)


class ReadChecks(unittest.TestCase):
    def test_eleven_names_are_published(self):
        names, team = B.lineup_from_read(_read('a' * 64), {})
        self.assertEqual(len(names), B.GRAPHIC_XI)
        self.assertEqual(team, 'ريال بيتيس')

    def test_two_teams_in_one_read_are_refused(self):
        r = _read('a' * 64)
        r['teams'].append(r['teams'][0])
        names, reason = B.lineup_from_read(r, {})
        self.assertIsNone(names)
        self.assertIn('2 teams', reason)

    def test_ten_names_are_refused(self):
        names, reason = B.lineup_from_read(_read('a' * 64, names=XI[:10], numbers=NUMBERS[:10]), {})
        self.assertIsNone(names)
        self.assertIn('10 names', reason)

    def test_the_same_shirt_number_twice_in_one_team_is_a_manual_review(self):
        numbers = list(NUMBERS)
        numbers[5] = 6          # measured on the real Betis/Como picture: Como carried 6 twice
        numbers[4] = 6
        names, reason = B.lineup_from_read(_read('a' * 64, numbers=numbers), {})
        self.assertIsNone(names)
        self.assertIn('shirt number', reason)

    def test_a_reader_that_saw_a_composite_says_so_in_its_own_words(self):
        r = _read('a' * 64)
        r['rejected'] = 'COMBINED XI with ratings - not a team sheet'
        names, reason = B.lineup_from_read(r, {})
        self.assertIsNone(names)
        self.assertIn('COMBINED XI', reason)

    def test_a_read_of_another_picture_is_refused(self):
        r = _read('a' * 64)
        r['expected_sha'] = 'b' * 64
        names, reason = B.lineup_from_read(r, {})
        self.assertIsNone(names)
        self.assertIn('another picture', reason)


class RejectWords(unittest.TestCase):
    def test_a_combined_xi_is_never_a_team_sheet(self):
        self.assertTrue(B.LINEUP_REJECT.search('COMBINED XI - ARSENAL VS REAL MADRID, RATINGS'))
        self.assertTrue(B.LINEUP_REJECT.search('Predicted XI: Arsenal vs Madrid'))
        self.assertTrue(B.LINEUP_REJECT.search('التشكيل المتوقع للكلاسيكو'))
        self.assertTrue(B.LINEUP_REJECT.search('تشكيلة متوقعة'))

    def test_a_confirmed_lineup_is_not_caught(self):
        self.assertFalse(B.LINEUP_REJECT.search('تشكيلة ريال بيتيس أمام كومو'))
        self.assertFalse(B.LINEUP_REJECT.search('التشكيل الرسمي'))


class AskedCandidates(unittest.TestCase):
    def _cand(self, post, caption, absent='صورة فيها الفريقين', lineup=None):
        it = {'id': 'x-' + post, 'title_ar': caption}
        if absent:
            it['lineup_absent'] = absent
        if lineup:
            it['lineup_ar'] = lineup
        return {'item': it, 'post': post, 'title': caption, 'text': caption}

    def test_only_lineup_captions_are_asked_about_and_never_more_than_five(self):
        cands = [self._cand('ch/%d' % i, 'تشكيلة الفريق في الجولة') for i in range(9)]
        with mock.patch.object(B, 'get', return_value='<html>'), \
                mock.patch.object(B, 'post_image_url', return_value='https://cdn/x.jpg'), \
                mock.patch.object(B, 'get_bytes', return_value=b'\xff\xd8jpeg'):
            rows = B.lineup_candidates_from(cands)
        self.assertEqual(len(rows), B.LINEUP_READ_MAX)
        self.assertEqual(rows[0]['image_sha'], hashlib.sha256(b'\xff\xd8jpeg').hexdigest())

    def test_an_item_that_already_has_a_lineup_is_not_asked_about(self):
        cands = [self._cand('ch/1', 'تشكيلة', absent=None, lineup=list(XI))]
        with mock.patch.object(B, 'get', return_value='<html>'), \
                mock.patch.object(B, 'post_image_url', return_value='https://cdn/x.jpg'), \
                mock.patch.object(B, 'get_bytes', return_value=b'jpeg'):
            self.assertEqual(B.lineup_candidates_from(cands), [])

    def test_a_picture_that_will_not_download_is_one_fewer_candidate(self):
        cands = [self._cand('ch/1', 'تشكيلة')]
        with mock.patch.object(B, 'get', return_value='<html>'), \
                mock.patch.object(B, 'post_image_url', return_value='https://cdn/x.jpg'), \
                mock.patch.object(B, 'get_bytes', side_effect=OSError('boom')):
            self.assertEqual(B.lineup_candidates_from(cands), [])


if __name__ == '__main__':
    unittest.main()
