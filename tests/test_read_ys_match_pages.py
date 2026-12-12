"""The ysscores page reader: what it counts, what it skips, and what it does not invent.

The lane reads a page at a time and writes what the page states. Nothing tested it, so the two things that go wrong
quietly - a summary block carried over from an older read, and a field filled with a placeholder - had nothing
standing in their way.
"""
import datetime as dt
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import read_ys_match_pages as R


def ago(hours):
    return (dt.datetime.utcnow() - dt.timedelta(hours=hours)).strftime('%Y-%m-%dT%H:%M:%SZ')


class TheSummaryIsCountedNotCarried(unittest.TestCase):
    def test_a_counts_block_from_an_older_read_is_replaced_by_the_pages_underneath(self):
        """The file arrived claiming 222 pages and 129 stadiums while the pages carried 219 and 154."""
        doc = {'pages': {'1': {'stadium': 'x'}, '2': {'stadium': 'y'}, '3': {'referee': 'z'}},
               'counts': {'pages': 222, 'with_stadium': 129, 'with_referee': 74, 'with_pairs': 146}}
        counts = R.recount(doc)
        self.assertEqual(counts, {'pages': 3, 'with_stadium': 2, 'with_referee': 1, 'with_pairs': 0})

    def test_an_empty_value_is_not_a_value(self):
        doc = {'pages': {'1': {'stadium': '', 'referee': [], 'pairs': {}}}}
        self.assertEqual(R.recount(doc)['with_stadium'], 0)
        self.assertEqual(R.recount(doc)['with_referee'], 0)
        self.assertEqual(R.recount(doc)['with_pairs'], 0)

    def test_a_page_that_is_not_a_document_does_not_count(self):
        doc = {'pages': {'1': None, '2': {'stadium': 'x'}}}
        counts = R.recount(doc)
        self.assertEqual(counts['pages'], 2)
        self.assertEqual(counts['with_stadium'], 1)


class WhatItReadsNext(unittest.TestCase):
    def test_a_page_read_an_hour_ago_is_skipped(self):
        pages = {'fresh': {'read_at_utc': ago(1)}, 'old': {'read_at_utc': ago(72)}}
        self.assertEqual(R.targets_in_order(pages, [], 2.0), ['old'])

    def test_the_page_behind_more_drawn_cells_is_read_first(self):
        pages = {'quiet': {'read_at_utc': ago(72)}, 'busy': {'read_at_utc': ago(72)}}
        centre = [{'a_provenance': {'source_label': 'ys_match_page.json#busy'}},
                  {'b_provenance': {'source_label': 'ys_match_page.json#busy'}}]
        self.assertEqual(R.targets_in_order(pages, centre, 2.0), ['busy', 'quiet'])

    def test_between_two_pages_used_alike_the_older_read_goes_first(self):
        pages = {'newer': {'read_at_utc': ago(60)}, 'older': {'read_at_utc': ago(90)}}
        self.assertEqual(R.targets_in_order(pages, [], 2.0), ['older', 'newer'])

    def test_a_page_with_no_read_time_is_not_treated_as_fresh(self):
        pages = {'never': {}, 'old': {'read_at_utc': ago(72)}}
        self.assertEqual(R.targets_in_order(pages, [], 2.0), ['never', 'old'])


class ThePageSaysWhatItSays(unittest.TestCase):
    def test_the_four_fields_come_out_of_the_markup(self):
        html = ('<span class="mm-league-name">دوري أبطال أوروبا</span>'
                '<span class="mm-league-round">الجولة 5</span>'
                '<div class="title">ملعب المباراة</div><a href="/x">سانتياغو برنابيو</a>'
                '<a class="match-info-referees__name">أحمد الغندور</a>')
        got = R.parse_page(html)
        self.assertEqual(got['comp'], 'دوري أبطال أوروبا')
        self.assertEqual(got['round'], 'الجولة 5')
        self.assertEqual(got['stadium'], 'سانتياغو برنابيو')
        self.assertEqual(got['referee'], 'أحمد الغندور')

    def test_a_field_the_page_does_not_state_is_absent_not_empty(self):
        """An empty string would count as a stadium in every reader that only checks the key exists."""
        got = R.parse_page('<span class="mm-league-name">دوري</span>')
        self.assertEqual(got, {'comp': 'دوري'})


ROW = {'match_key': '2026-12-10|14:45|ys:205687|ys:550433', 'kickoff_utc': '2026-12-10T14:45:00Z',
       'followed': True,
       'kickoff_sources': [{'kind': 'listing_read', 'match_id': '5970218', 'value_utc': '2026-12-10T14:45:00Z'}]}

EVENT = ('<script type="application/ld+json">{"@context":"https://schema.org","@type":"SportsEvent",'
         '"url":"https://www.ysscores.com/ar/match/5970218/Al-Faisaly-FC-vs-Al-Khaleej-FC",'
         '"startDate":"2026-12-10T14:45:00+00:00",'
         '"homeTeam":{"@type":"SportsTeam","url":"https://www.ysscores.com/ar/team/205687/Al-Faisaly-FC"},'
         '"awayTeam":{"@type":"SportsTeam","url":"https://www.ysscores.com/ar/team/550433/Al-Khaleej-FC"}}'
         '</script>')


class APageIsThisFixtureOrItIsNotRead(unittest.TestCase):
    """Kickoff equality alone is not identity: another match can be listed at the same minute."""

    def test_the_page_naming_both_of_the_rows_teams_and_its_kickoff_is_this_fixture(self):
        self.assertTrue(R.page_is_fixture(EVENT, ROW, '5970218', 'match'))

    def test_a_page_naming_another_club_is_not_this_fixture(self):
        other = EVENT.replace('/team/550433/', '/team/999999/')
        self.assertFalse(R.page_is_fixture(other, ROW, '5970218', 'match'))

    def test_a_page_stating_another_kickoff_is_not_this_fixture(self):
        other = EVENT.replace('14:45:00', '05:45:00')
        self.assertFalse(R.page_is_fixture(other, ROW, '5970218', 'match'))

    def test_a_page_with_no_event_block_is_not_this_fixture(self):
        self.assertFalse(R.page_is_fixture('<html></html>', ROW, '5970218', 'match'))

    def test_two_events_prove_nothing(self):
        self.assertFalse(R.page_is_fixture(EVENT + EVENT, ROW, '5970218', 'match'))

    def test_an_event_url_naming_another_page_id_is_not_this_fixture(self):
        other = EVENT.replace('/match/5970218/', '/match/1234567/')
        self.assertFalse(R.page_is_fixture(other, ROW, '5970218', 'match'))

    def test_a_redirect_away_from_the_named_page_is_refused(self):
        self.assertFalse(R.url_names_match('https://www.ysscores.com/ar/match/1234567/x', '5970218', 'match'))
        self.assertFalse(R.url_names_match('https://example.com/ar/match/5970218/x', '5970218', 'match'))
        self.assertTrue(R.url_names_match('https://www.ysscores.com/ar/match/5970218/x', '5970218', 'match'))


class OnePageIdCannotProveTwoFixtures(unittest.TestCase):
    def test_a_page_id_two_rows_claim_is_read_for_neither(self):
        second = dict(ROW, match_key='2026-12-10|14:45|ys:1|ys:2')
        self.assertEqual(R.new_targets({}, [ROW, second]), {})


if __name__ == '__main__':
    unittest.main()

class AFieldTheLaneNoLongerStatesIsRemoved(unittest.TestCase):
    """146 pages carried `pairs` - match-info stat rows an older parse took for a broadcaster pair, and on 101 of them
    the vote-confirmation string. Nothing writes the field since 2026-12-11 and nothing reads it, and the merge kept
    it on every page for ever: the health gate read the file as `fail` on 101 dashes inside it."""

    def test_a_value_the_read_did_not_produce_does_not_survive_the_read(self):
        prev = {'pairs': [['البطاقات الصفراء', '1']], 'referee': 'old', 'for_match_key': 'k',
                'kickoff_utc_read': '2026-12-12T12:30:00Z'}
        page = R.next_page(prev, {'referee': 'new'}, '2026-12-12T00:00:00Z', 'u')
        self.assertNotIn('pairs', page)
        self.assertEqual(page['referee'], 'new')
        self.assertEqual(page['for_match_key'], 'k')
        self.assertEqual(page['kickoff_utc_read'], '2026-12-12T12:30:00Z')

    def test_the_read_records_its_own_time_and_url(self):
        page = R.next_page({}, {'stadium': 'x'}, '2026-12-12T00:00:00Z', 'https://example/1')
        self.assertEqual(page['read_at_utc'], '2026-12-12T00:00:00Z')
        self.assertEqual(page['read_url'], 'https://example/1')

    def test_a_page_that_states_nothing_this_lane_records_is_not_written(self):
        page = R.next_page({}, {'referee': '', 'round': None, 'stadium': 'x'}, 't', 'u')
        self.assertEqual(sorted(set(page) - {'read_at_utc', 'read_url'}), ['stadium'])

    def test_the_cleanup_removes_the_key_from_every_page_not_only_the_one_read(self):
        doc = {'pages': {'1': {'pairs': [['a', 'b']], 'stadium': 'x'}, '2': {'pairs': []},
                         '3': None}}
        self.assertEqual(R.drop_unstated_fields(doc), 2)
        self.assertNotIn('pairs', doc['pages']['1'])
        self.assertNotIn('pairs', doc['pages']['2'])
        self.assertEqual(doc['pages']['1']['stadium'], 'x')

    def test_a_page_the_lane_still_states_is_untouched(self):
        doc = {'pages': {'1': {'comp': 'c', 'round': 'r', 'stadium': 's', 'referee': 'f',
                               'read_at_utc': 't', 'read_url': 'u', 'for_match_key': 'k',
                               'kickoff_utc_read': 't2'}}}
        self.assertEqual(R.drop_unstated_fields(doc), 0)


if __name__ == "__main__":
    unittest.main()
