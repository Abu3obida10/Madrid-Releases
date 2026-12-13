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


class RowNamedAndPageVerified(unittest.TestCase):
    URL = 'https://www.ysscores.com/ar/match/5970221/Al-Nassr-FC-vs-Al-Shabab-FC'
    KEY = '2026-12-12|16:00|ys:101918|ys:101916'
    AT = '2026-12-12T16:00:00Z'
    READ = '2026-12-12T22:02:39Z'

    def fixture(self):
        return dict(match_key=self.KEY, kickoff_utc=self.AT, source_url=self.URL, followed=True,
                    round_ar_absent='not_read', stadium_ar='الأول بارك',
                    stadium_ar_provenance={'source_url': self.URL, 'read_at_utc': self.READ})

    def test_named_page_is_a_bounded_candidate_not_a_proved_page(self):
        rec = self.fixture()
        self.assertEqual(list(R.new_targets({}, [rec], now=R.parse_at(self.READ))), ['5970221'])
        self.assertEqual(R.new_targets({}, [rec], now=R.parse_at('2026-12-15T16:00:00Z')), {})
        self.assertEqual(R.new_targets({}, [dict(rec, source_url='https://example.org/ar/match/5970221/x')],
                                       now=R.parse_at(self.READ)), {})
        self.assertEqual(B.ys_page_for_details(rec, {'5970221': {'referee': 'ماجد الشمراني'}}), ('', {}))

    def test_names_and_attendance_are_read_only_from_the_verified_fixture(self):
        rec = self.fixture()
        page = dict(for_match_key=self.KEY, kickoff_utc_read=self.AT, read_url=self.URL,
                    read_at_utc=self.READ, referee='ماجد الشمراني', round='الجولة 15',
                    attendance_state='not_published')
        mid, got = B.ys_page_for_details(rec, {'5970221': page})
        self.assertEqual(got, page)
        self.assertEqual(B.ys_page_for_details(rec, {'5970221': dict(page, kickoff_utc_read=self.READ)}), ('', {}))
        referee = B.build_referee(rec, {}, {}, {}, got, mid, got['read_at_utc'])
        self.assertEqual(referee['name_ar'], 'ماجد الشمراني')
        self.assertEqual(referee['provenance']['name_ar']['source_url'], self.URL)
        doc = {'round': {'value': got['round'], 'source': B.S_YS}}
        self.assertFalse(B.follow_the_centres_round_withdrawal(doc, rec))
        B.note_ys_attendance_absence(doc, rec, {}, mid)
        self.assertNotIn('absent', doc)
        B.note_ys_attendance_absence(doc, rec, got, mid)
        self.assertEqual(doc['absent']['attendance'], 'not_published')
        self.assertEqual(doc['absent_provenance']['attendance']['read_at_utc'], self.READ)

    def test_witnessed_arabic_venue_keeps_the_latin_name_and_names_its_page(self):
        # Owner 2026-12-13: no source is excluded any more (the owner's 11 Dec rule - carry every source, no
        # conditions), so the Latin name a club page gave is carried instead of dropped, and the provenance says
        # which page it came from. What this asserted before was "the excluded host's name is gone"; what it
        # asserts now is "the name stays and the source is written down", which is the same fact about the row
        # under the policy that replaced it.
        rec = self.fixture()
        club_page = {'name': 'Al-Awwal Park', 'source_url': 'https://www.fotmob.com/match/1'}
        venue = B.build_venue(rec, {}, club_page, {})
        self.assertEqual(venue['name_ar'], 'الأول بارك')
        self.assertEqual(venue.get('name_latin'), 'Al-Awwal Park')
        self.assertEqual(venue['provenance']['name_latin']['source_url'], 'https://www.fotmob.com/match/1')
        club_page['source_url'] = self.URL
        self.assertEqual(B.build_venue(rec, {}, club_page, {})['name_latin'], 'Al-Awwal Park')

    def test_a_notice_of_missing_attendance_is_not_carried_into_a_new_read(self):
        self.assertTrue(R.page_omits_attendance('<div class="match-info-item">معلومات اللقاء</div>'))
        self.assertFalse(R.page_omits_attendance('<div class="match-info-item">الحضور 123</div>'))
        self.assertFalse(R.page_omits_attendance('<html>unrelated</html>'))
        page = R.next_page({'attendance_state': 'not_published'}, {'stadium': 'الأول بارك'}, self.READ, self.URL)
        self.assertNotIn('attendance_state', page)
