"""A fixture whose own listing read states a match id and this row's kickoff has a page to read.

The corrected Faisaly row (2026-12-10|14:45|ys:205687|ys:550433) carried YS match 5970218 in its kickoff source
and a null top-level id, and was filed `no_page_for_fixture` with every block not_probed.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_details_feed as B  # noqa: E402
import read_ys_match_pages as R  # noqa: E402

SRC = {'kind': 'listing_read', 'feed': 'ys_day', 'match_id': '5970218', 'value_utc': '2026-12-10T14:45:00Z',
       'read_at_utc': '2026-12-08T12:32:24Z'}


def row(**kw):
    r = {'match_key': '2026-12-10|14:45|ys:205687|ys:550433', 'kickoff_utc': '2026-12-10T14:45:00Z',
         'followed': True, 'ys_match_id': None, 'kickoff_sources': [dict(SRC)]}
    r.update(kw)
    return r


class DiscoveryUsesOnlyAProvenMatchId(unittest.TestCase):
    def test_the_listing_read_id_is_used(self):
        self.assertEqual(B.verified_ys_match_id(row()), '5970218')

    def test_a_team_id_in_the_key_is_never_a_match_id(self):
        self.assertEqual(B.verified_ys_match_id(row(kickoff_sources=[])), '')
        self.assertEqual(B.verified_ys_match_id(row(ys_match_id='205687', kickoff_sources=[])), '')

    def test_a_source_stating_another_kickoff_is_another_fixture(self):
        other = dict(SRC, value_utc='2026-12-10T05:45:00Z')
        self.assertEqual(B.verified_ys_match_id(row(kickoff_sources=[other])), '')

    def test_two_ids_for_one_row_prove_nothing(self):
        self.assertEqual(B.verified_ys_match_id(row(kickoff_sources=[SRC, dict(SRC, match_id='1')])), '')

    def test_a_non_listing_source_is_not_used(self):
        self.assertEqual(B.verified_ys_match_id(row(kickoff_sources=[dict(SRC, kind='own_read')])), '')


class UnreadIsNotAbsent(unittest.TestCase):
    def test_a_row_with_a_proven_page_id_is_not_named_no_page(self):
        self.assertEqual(B.unread_reason_code({}, row()), 'source_page_known_not_read')
        self.assertIn('source_page_known_not_read', B.NO_READ_REASONS)

    def test_with_no_proof_the_old_code_stands(self):
        self.assertEqual(B.unread_reason_code({}, row(kickoff_sources=[])), 'reason_not_recorded')
        self.assertEqual(B.unread_reason_code({}), 'reason_not_recorded')

    def test_the_index_only_row_states_the_reason_and_no_status_it_does_not_hold(self):
        doc, idx = B.unread_followed_row(row(status=None, score=None), 'x', {})
        self.assertEqual(doc['no_read_reason_code'], 'source_page_known_not_read')
        self.assertEqual(idx['no_read_reason_code'], 'source_page_known_not_read')
        self.assertIsNone(doc['score'])


class TheReaderTakesOnlyThisFixturesPage(unittest.TestCase):
    def test_a_followed_row_with_a_proven_id_not_in_the_store_is_a_target(self):
        self.assertEqual(list(R.new_targets({}, [row()])), ['5970218'])

    def test_a_page_already_stored_is_not_a_new_target(self):
        self.assertEqual(R.new_targets({'5970218': {}}, [row()]), {})

    def test_a_team_id_or_conflicting_fixture_or_unfollowed_row_is_no_target(self):
        self.assertEqual(R.new_targets({}, [row(kickoff_sources=[])]), {})
        self.assertEqual(R.new_targets({}, [row(kickoff_sources=[dict(SRC, value_utc='2026-12-10T05:45:00Z')])]), {})
        self.assertEqual(R.new_targets({}, [row(followed=False)]), {})

    def test_the_page_kickoff_comes_from_its_gmt_stamp_not_its_clock(self):
        html = '<b>06:45 ص</b> 0 0 0 5970218 941825 Thu, 10 Dec 2026 14:45:00 GMT'
        self.assertEqual(R.page_kickoff_utc(html), '2026-12-10T14:45:00Z')
        self.assertIsNone(R.page_kickoff_utc('<b>06:45 ص</b> الخميس 10-12-2026'))

    def test_the_page_parser_does_not_carry_a_score_or_status(self):
        html = '<span class="mm-league-round">الجولة 15</span> 2 - 0 in progress'
        self.assertEqual(R.parse_page(html), {'round': 'الجولة 15'})


class AFirstReadIsNotHeldOnItsIndexOnlyState(unittest.TestCase):
    def test_the_index_only_reason_is_build_metadata_not_a_published_field(self):
        """Measured on the corrected Faisaly row with its page in the store: the build held the row because the
        index-only reason was gone, and the round and referee it had just read were thrown away."""
        self.assertIn('no_read_reason', B.BUILD_METADATA)
        self.assertIn('no_read_reason_code', B.BUILD_METADATA)


if __name__ == '__main__':
    unittest.main()
