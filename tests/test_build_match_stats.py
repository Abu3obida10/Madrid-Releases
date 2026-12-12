"""Tests for scripts/build_match_stats.py - no network, no published files.

The point of these is the contract the details page depends on: a row that cannot be read as
key/label/home/away makes StatsReader draw no stats at all, and a value shape that changes
between runs would make the page flicker. Everything here is pure functions.
"""
import datetime
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_stats as bms  # noqa: E402


YS_HTML = '''
<div class="match-stats-block">
  <div class="team-item team-a">
    59 %
  </div>
  <div class="progress-value">الاستحواذ</div>
  <div class="team-item team-b">
    41 %
  </div>
  <span>12</span><span class="title">التسديدات</span><span>5</span>
  <span>4</span><span class="title">الركنيات</span><span>2</span>
</div>
'''


class Values(unittest.TestCase):
    def test_num_reads_what_a_source_printed(self):
        self.assertEqual(bms.num('34 %'), 34)
        self.assertEqual(bms.num('280 (81%)'), 280)
        self.assertEqual(bms.num('2.55'), 2.55)
        self.assertEqual(bms.num(0), 0)
        self.assertIsNone(bms.num(None))
        self.assertIsNone(bms.num(''))

    def test_pretty_keeps_the_files_own_forms(self):
        self.assertEqual(bms.pretty(34, 'FotMob'), 34)
        self.assertEqual(bms.pretty('2.55', 'FotMob'), '2.55')
        self.assertEqual(bms.pretty('244 (81%)', 'FotMob'), '244 (81%)')
        self.assertEqual(bms.pretty('59 %', 'YSscores'), '59%')
        self.assertEqual(bms.pretty('12', 'YSscores'), 12)

    def test_pct_int_only_reads_a_percent(self):
        self.assertEqual(bms.pct_int('280 (81%)'), 81)
        self.assertEqual(bms.pct_int('81%'), 81)
        self.assertEqual(bms.pct_int('34 %'), 34)
        self.assertIsNone(bms.pct_int('244'))


class YsParse(unittest.TestCase):
    def test_reads_possession_and_the_title_rows(self):
        out = bms.parse_ys_stats(YS_HTML)
        self.assertEqual(out['possession'], ('59 %', '41 %'))
        self.assertEqual(out['shots'], ('12', '5'))
        self.assertEqual(out['corners'], ('4', '2'))

    def test_no_block_is_empty_not_zero(self):
        self.assertEqual(bms.parse_ys_stats('<html>no stats here</html>'), {})


class Merge(unittest.TestCase):
    def rows(self, fot, ys):
        return {r['key']: r for r in bms.build_rows(fot, ys, 'fm', 'ys', '2026-12-05T00:00:00Z')}

    def test_two_sources_agreeing_is_verified(self):
        r = self.rows({'shots': (24, 10)}, {'shots': ('24', '10')})['shots']
        self.assertEqual(r['status'], 'verified')
        self.assertNotIn('disagreement', r)
        self.assertEqual((r['home'], r['away']), (24, 10))
        self.assertEqual([s['source'] for s in r['sources']], ['FotMob', 'YSscores'])

    def test_disagreement_keeps_the_fotmob_value_and_says_so(self):
        r = self.rows({'possession': (56, 44)}, {'possession': ('52 %', '48 %')})['possession']
        self.assertEqual(r['status'], 'conflict')
        self.assertTrue(r['disagreement'])
        self.assertEqual((r['home'], r['away']), (56, 44))
        self.assertEqual(len(r['sources']), 2)

    def test_one_source_is_single_source(self):
        r = self.rows({'fouls': (16, 6)}, {})['fouls']
        self.assertEqual(r['status'], 'single_source')
        self.assertEqual([s['source'] for s in r['sources']], ['FotMob'])

    def test_absent_from_both_is_no_row(self):
        self.assertEqual(self.rows({}, {}) , {})

    def test_real_zero_stays_zero(self):
        r = self.rows({'red_cards': (0, 0)}, {})['red_cards']
        self.assertEqual((r['home'], r['away']), (0, 0))

    def test_xg_carries_its_numeric_companion(self):
        r = self.rows({'xg': ('2.21', '1.18')}, {})['xg']
        self.assertEqual((r['home'], r['away']), ('2.21', '1.18'))
        self.assertEqual(r['xg_num'], {'home': 2.21, 'away': 1.18})

    def test_pass_accuracy_comes_from_fotmob_own_percentage(self):
        r = self.rows({'accurate_passes': ('280 (81%)', '379 (85%)')}, {})
        self.assertEqual(r['pass_accuracy']['home'], '81%')
        self.assertEqual(r['pass_accuracy']['pass_accuracy_int'], {'home': 81, 'away': 85})
        self.assertEqual(r['accurate_passes']['home'], '280 (81%)')

    def test_pass_accuracy_from_ys_when_fotmob_has_none(self):
        r = self.rows({}, {'pass_accuracy': ('73 %', '68 %')})['pass_accuracy']
        self.assertEqual(r['home'], '73%')
        self.assertEqual(r['pass_accuracy_int'], {'home': 73, 'away': 68})
        self.assertEqual(r['status'], 'single_source')

    def test_every_row_is_drawable(self):
        rows = bms.build_rows({'shots': (1, 2), 'xg': ('0.5', '0.7')},
                              {'pass_accuracy': ('50 %', '50 %')}, 'fm', 'ys', 'now')
        for r in rows:
            self.assertIsInstance(r['key'], str)
            self.assertIsInstance(r['label_ar'], str)
            self.assertIn('home', r)
            self.assertIn('away', r)
            self.assertIn(r['status'], ('verified', 'single_source', 'conflict'))


if __name__ == '__main__':
    unittest.main()


class OneTypePerKey(unittest.TestCase):
    """Owner 2026-12-07 (gate): possession, shots, fouls and offsides came back as ints in some rows and as
    strings like "59%" or "244 (81%)" in others, so the same stat had two types."""

    def row(self, stats):
        return {'stats': stats}

    def test_a_percent_string_becomes_the_count_its_key_means(self):
        r = self.row([{'key': 'possession', 'home': '59%', 'away': '41%'}])
        bms.normalise_stat_types(r)
        self.assertEqual((r['stats'][0]['home'], r['stats'][0]['away']), (59, 41))

    def test_a_numeric_string_becomes_an_int(self):
        r = self.row([{'key': 'shots', 'home': '10', 'away': '7'}])
        bms.normalise_stat_types(r)
        self.assertEqual((r['stats'][0]['home'], r['stats'][0]['away']), (10, 7))

    def test_a_percentage_printed_beside_a_count_gets_its_own_field(self):
        r = self.row([{'key': 'accurate_passes', 'home': '244 (81%)', 'away': '198 (74%)'}])
        bms.normalise_stat_types(r)
        s = r['stats'][0]
        self.assertEqual((s['home'], s['away']), (244, 198))
        self.assertEqual((s['home_pct'], s['away_pct']), (81, 74))

    def test_xg_is_a_float_and_not_a_string(self):
        r = self.row([{'key': 'xg', 'home': '2.55', 'away': '0.84'}])
        bms.normalise_stat_types(r)
        self.assertEqual((r['stats'][0]['home'], r['stats'][0]['away']), (2.55, 0.84))

    def test_every_key_ends_with_one_type(self):
        r = self.row([{'key': 'possession', 'home': '59%', 'away': 41},
                      {'key': 'fouls', 'home': '12', 'away': 9},
                      {'key': 'offsides', 'home': '2', 'away': 3},
                      {'key': 'pass_accuracy', 'home': '81%', 'away': '74%'}])
        bms.normalise_stat_types(r)
        for s in r['stats']:
            self.assertIsInstance(s['home'], int, s['key'])
            self.assertIsInstance(s['away'], int, s['key'])

    def test_a_key_with_no_time_is_recognised(self):
        self.assertTrue(bms.key_has_time('2026-12-08|15:00|had607ef5|h7070a0d7'))
        self.assertFalse(bms.key_has_time('2026-12-08|NA|had607ef5|h7070a0d7'))


class UnplayedStats(unittest.TestCase):
    """A stats block is a statement about a match that has been played.

    Owner 2026-12-08 (parent 15:00): the served file carried a `verified` possession block for a fixture a month
    away, because the row had been rekeyed onto another meeting of the same two teams. These two cases are the
    rule: unplayed drops and records, played keeps.
    """

    NOW = datetime.datetime(2026, 12, 8, 13, 5, tzinfo=datetime.timezone.utc)

    def test_a_stats_block_on_an_unplayed_fixture_is_dropped_and_recorded(self):
        row = {'match_key': '2027-01-07|20:00|ys:10260|ys:10261', 'kickoff_utc': '2027-01-07T20:00:00Z',
               'state': 'finished',
               'stats': [{'key': 'possession', 'home': 40, 'away': 60,
                          'sources': [{'source': 'FotMob', 'url': 'https://www.fotmob.com/match/5795543',
                                       'read_at_utc': '2026-12-04T07:07:38Z'}]}]}
        dropped = bms.drop_stats_on_unplayed([row], self.NOW)
        self.assertEqual(dropped, ['2027-01-07|20:00|ys:10260|ys:10261'])
        self.assertNotIn('stats', row)
        self.assertEqual(row['state'], 'not_played')
        self.assertEqual(row['stats_dropped_unplayed']['cited_urls'], ['https://www.fotmob.com/match/5795543'])
        self.assertIn('has not been played', row['stats_dropped_unplayed']['reason'])

    def test_a_played_fixture_keeps_its_stats(self):
        row = {'match_key': '2026-12-02|20:15|ys:1|ys:2', 'kickoff_utc': '2026-12-02T20:15:00Z',
               'stats': [{'key': 'possession', 'home': 40, 'away': 60}]}
        self.assertEqual(bms.drop_stats_on_unplayed([row], self.NOW), [])
        self.assertIn('stats', row)
        self.assertNotIn('stats_dropped_unplayed', row)


class TheReadBudgetAndTheClosedWindow(unittest.TestCase):
    """Owner 2026-12-09 (parent 01:40): 53 finished rows with an id sat on `not_read` inside the window and moved at
    most three a run, and rows past the window kept saying `not_read` on a fixture this lane will never read. A state
    that says waiting has to have something that moves it."""

    def test_the_finished_backlog_has_its_own_budget(self):
        src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts',
                                'build_match_stats.py'), encoding='utf-8').read()
        self.assertIn("FINISHED_BACKLOG_PER_RUN = int(os.environ.get('N_STATS_FINISHED', '60'))", src)
        self.assertIn('fetched_finished', src)
        self.assertIn('fetched_live', src)
        # the finished budget is larger than the live one, or the backlog does not clear
        self.assertGreater(bms.FINISHED_BACKLOG_PER_RUN, bms.N_PER_RUN)

    def test_the_window_is_named_once(self):
        # 2026-12-12 (parent): 3 -> 12. The centre keeps twelve days of finished matches and the window was three,
        # so a match that fell behind the backlog budget left the window unread and stayed a gap on screen - five
        # on 2026-12-07. The window spans the centre now, and match_stats_gap.py at baseline 0 is the guard.
        self.assertEqual(bms.WINDOW_PAST_DAYS, 12)

    def test_a_row_past_the_window_says_so_with_a_reason(self):
        now = datetime.datetime(2026, 12, 9, 1, 0, tzinfo=datetime.timezone.utc)
        past = now - datetime.timedelta(days=bms.WINDOW_PAST_DAYS)
        # the subject is a row past whatever the window is, not a hard-coded four days: a test pinned to a
        # number measures the number, and this one is about the state the row carries.
        beyond = now - datetime.timedelta(days=bms.WINDOW_PAST_DAYS + 1)
        got = bms.out_of_window_state(beyond, past, False, 'not_read')
        self.assertIsNotNone(got)
        self.assertEqual(got['state'], 'outside_read_window')
        self.assertIn('read window', got['reason'])
        self.assertIn('not waiting', got['reason'])

    def test_a_row_inside_the_window_keeps_waiting(self):
        now = datetime.datetime(2026, 12, 9, 1, 0, tzinfo=datetime.timezone.utc)
        past = now - datetime.timedelta(days=bms.WINDOW_PAST_DAYS)
        self.assertIsNone(bms.out_of_window_state(now - datetime.timedelta(days=1), past, False, 'not_read'))

    def test_a_row_with_numbers_is_never_renamed(self):
        now = datetime.datetime(2026, 12, 9, 1, 0, tzinfo=datetime.timezone.utc)
        past = now - datetime.timedelta(days=bms.WINDOW_PAST_DAYS)
        self.assertIsNone(bms.out_of_window_state(now - datetime.timedelta(days=9), past, True, 'finished'))

    def test_a_state_that_already_says_why_is_left_alone(self):
        now = datetime.datetime(2026, 12, 9, 1, 0, tzinfo=datetime.timezone.utc)
        past = now - datetime.timedelta(days=bms.WINDOW_PAST_DAYS)
        self.assertIsNone(bms.out_of_window_state(now - datetime.timedelta(days=9), past, False, 'ys_only'))
        self.assertIsNone(bms.out_of_window_state(now - datetime.timedelta(days=9), past, False, 'no_fotmob_id'))


class ALiveRowTeamIdIsNotAMatchId(unittest.TestCase):
    """Owner 2026-12-09 (parent 07:56): match_live.json carries a team id in `ys_match_id` on 69 of its 340 rows and
    this builder copied it into `fotmob_match_id` under `ys_id_same_numbering`, so 68 served rows carried a team id
    where a match id belongs. The row's own source_url carries the real id on all 69.
    """

    ROW = {'match_key': '2026-12-09|18:00|ys:80591|ys:101762', 'home_id': 'ys:80591', 'away_id': 'ys:101762',
           'source_url': 'https://www.ysscores.com/ar/match/5996778/Zamalek-SC-vs-El-Masry-SC'}

    def test_a_team_id_is_replaced_by_the_id_in_the_rows_own_url(self):
        self.assertEqual(bms.live_match_id(self.ROW, '80591'), '5996778')
        self.assertEqual(bms.live_match_id(self.ROW, '101762'), '5996778')

    def test_a_team_id_with_no_id_in_the_url_keeps_no_id_rather_than_a_wrong_one(self):
        row = dict(self.ROW, source_url='https://www.ysscores.com/ar/match/')
        self.assertIsNone(bms.live_match_id(row, '80591'))
        self.assertIsNone(bms.live_match_id(dict(self.ROW, source_url=None), '80591'))

    def test_a_real_match_id_passes_through_untouched(self):
        self.assertEqual(bms.live_match_id(self.ROW, '5996778'), '5996778')

    def test_the_team_ids_are_read_from_the_key_as_well_as_the_slots(self):
        row = {'match_key': '2026-12-09|18:00|ys:80591|ys:101762', 'source_url': 'https://x/match/5996778/slug'}
        self.assertEqual(bms.live_match_id(row, '80591'), '5996778')

    def test_an_absent_id_stays_absent(self):
        self.assertIsNone(bms.live_match_id(self.ROW, None))
        self.assertEqual(bms.live_match_id(self.ROW, ''), '')

    def test_the_build_guards_with_the_key_it_is_building_not_the_live_rows(self):
        """Owner 2026-12-09 (parent 08:53): a carried row has no live row, so the guard was handed an empty row
        and had no team ids to compare against - the inherited team id on the 68 rows was never checked. The key
        being built carries them, and the guard is given that key.
        """
        here = os.path.dirname(os.path.abspath(__file__))
        with open(os.path.join(here, '..', 'scripts', 'build_match_stats.py'), encoding='utf-8') as f:
            src = f.read()
        self.assertIn('live_match_id(dict(r, match_key=key), mid)', src)
        carried = {'match_key': '2026-12-08|11:00|ys:101646|ys:1034621'}
        self.assertIsNone(bms.live_match_id(dict(carried, match_key=carried['match_key']), '101646'))
        self.assertEqual(bms.live_match_id(dict(carried, match_key=carried['match_key']), '5996778'), '5996778')
