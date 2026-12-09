"""A game page that came out of the cache is not a page read now.

Owner 2026-12-09 07:30 Cairo (parent): 87 of 94 rows in the published file said `carried_from_previous_build`, and
the file stamped every one of them with the build clock. backfill_scores.get serves its cache file forever - no TTL
- so a page first cached at 00:07 was still the page behind a 05:02 build, and a lineup published in between never
reached the card. These tests pin the rule: the page is re-read inside the near-kickoff window, the read time is
the page's own, and a cached read says so.
"""
import datetime as dt
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_expected_lineups as B  # noqa: E402

NOW = dt.datetime(2026, 12, 9, 5, 2, tzinfo=dt.timezone.utc)


class APageReadIsDatedByItsOwnRead(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cache = self.tmp.name
        self.patches = [mock.patch.object(B.b365, 'CACHE', self.cache),
                        mock.patch.object(B.b365, 'get_json', return_value={'game': {}})]
        for p in self.patches:
            p.start()
        self.get_json = B.b365.get_json

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def write(self, gid, age_minutes):
        path = os.path.join(self.cache, 'game_%s.json' % gid)
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write('{}')
        ts = NOW.timestamp() - age_minutes * 60
        os.utime(path, (ts, ts))
        return path

    def test_a_page_cached_hours_ago_is_read_again_near_kickoff(self):
        kickoff = NOW + dt.timedelta(minutes=40)          # inside the near-kickoff window
        self.write(7, age_minutes=300)
        back = NOW + dt.timedelta(seconds=5)
        with mock.patch.object(B, '_clock', return_value=back):
            page, read_at, mode = B.read_game_page(7, kickoff, NOW, refresh=False)
        self.assertEqual(mode, 'live')
        # 2026-12-09 13:41: a live read is stamped when the page came back, never with the build clock (`now`)
        self.assertEqual(read_at, back)
        self.assertNotEqual(read_at, NOW)
        self.assertTrue(self.get_json.call_args[0][2])     # refresh=True reached the reader

    def test_a_fresh_page_far_from_kickoff_is_used_and_its_own_time_is_returned(self):
        kickoff = NOW + dt.timedelta(days=2)
        self.write(9, age_minutes=30)
        page, read_at, mode = B.read_game_page(9, kickoff, NOW, refresh=False)
        self.assertEqual(mode, 'cache')
        self.assertEqual(read_at, NOW - dt.timedelta(minutes=30))
        self.assertFalse(self.get_json.call_args[0][2])

    def test_a_stale_page_far_from_kickoff_is_read_again(self):
        kickoff = NOW + dt.timedelta(days=2)
        self.write(11, age_minutes=6 * 60 + 1)             # just past the six hours
        page, read_at, mode = B.read_game_page(11, kickoff, NOW, refresh=False)
        self.assertEqual(mode, 'live')
        self.assertTrue(self.get_json.call_args[0][2])

    def test_a_page_that_was_never_cached_is_read(self):
        page, read_at, mode = B.read_game_page(13, NOW + dt.timedelta(days=3), NOW, refresh=False)
        self.assertEqual(mode, 'live')
        self.assertTrue(self.get_json.call_args[0][2])


class AReasonSaysWhichOwnerIsAtFault(unittest.TestCase):
    """Owner 2026-12-09 07:33 Cairo (parent): five Iraqi fixtures the source does not carry were published as
    `names_disagree_at_kickoff`. A name disagreement is our defect; a competition the source does not cover is not.
    """

    def test_a_competition_the_source_does_not_carry_is_not_a_name_disagreement(self):
        reason = B.unmapped_reason('no game at that kickoff with both names matching',
                                   {'coverage': 'source_does_not_cover'})
        self.assertEqual(reason, 'source_does_not_cover')

    def test_a_real_name_mismatch_keeps_its_own_label(self):
        reason = B.unmapped_reason('no game at that kickoff with both names matching',
                                   {'coverage': 'unclassified'})
        self.assertEqual(reason, 'names_disagree_at_kickoff')

    def test_a_kickoff_we_disagree_about_keeps_its_label(self):
        reason = B.unmapped_reason('no game at that kickoff with both names matching',
                                   {'coverage': 'kickoff_disagrees'})
        self.assertEqual(reason, 'names_disagree_at_kickoff')

    def test_no_coverage_verdict_leaves_the_matcher_words_alone(self):
        self.assertEqual(B.unmapped_reason('no game within 3h of that kickoff in the listing', {}),
                         'no_game_near_kickoff')
