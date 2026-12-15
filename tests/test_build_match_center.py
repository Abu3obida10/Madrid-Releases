import json
import os
import re
import shutil
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_center as B

STAMP = '2026-12-06T12:00:00Z'


def centre_row(**kw):
    row = {
        'match_key': '2026-12-06|15:15|athletic-club|real-madrid',
        'date': '2026-12-06',
        'kickoff_utc': '2026-12-06T15:15:00Z',
        'home_ar': 'أتلتيك بلباو',
        'away_ar': 'ريال مدريد',
        'competition_ar': 'الدوري الإسباني',
        'status': 'not_started',
        'score': None,
        'score_home': None,
        'score_away': None,
        'minute': None,
        'status_note': None,
        'state': 'single_source_filgoal_only',
        'scorers': {'home': [], 'away': []},
        'canon': '2026-12-06T15:15:00Z|ys:8315|ys:8633',
        'legacy_keys': ['2026-12-06|15:15|ys:8315|ys:8633'],
        'channel_disputed': None,
        'fix': None,
        'note': 'kept by the rebuild',
        'read_at_utc': '2026-12-05T23:06:52Z',
    }
    row.update(kw)
    return row


def channels_row(**kw):
    row = {
        'match_key': '2026-12-06|15:15|ys:8315|ys:8633',
        'date': '2026-12-06',
        'kickoff_utc': '2026-12-06T15:15:00Z',
        'home_name_ar': 'أتلتيك بلباو',
        'away_name_ar': 'ريال مدريد',
        'competition': 'الدوري الإسباني',
        'canon': '2026-12-06T15:15:00Z|ys:8315|ys:8633',
        'status': 'confirmed',
        'match_state': 'not_started',
    }
    row.update(kw)
    return row


def live_row(**kw):
    row = {
        'match_key': '2026-12-06|15:15|athletic-club|real-madrid',
        'date': '2026-12-06',
        'kickoff_utc': '2026-12-06T15:15:00Z',
        'home_ar': 'أتلتيك بلباو',
        'away_ar': 'ريال مدريد',
        'competition_ar': 'الدوري الإسباني',
        'status': 'live',
        'score_home': 1,
        'score_away': 0,
        'minute': "39'",
        'state': 'two_source_agree',
        'read_at_utc': '2026-12-06T15:54:00Z',
        'score_as_of_utc': '2026-12-06T15:54:00Z',
    }
    row.update(kw)
    return row


def tick(**kw):
    row = {
        'status': 'LIVE',
        'minute': 39,
        'minute_text': "39'",
        'home_goals': 0,
        'away_goals': 0,
        'events': [],
    }
    row.update(kw)
    return row


def doc(rows):
    return {'schema': 4, 'block': 'match_center', 'note': 'n', 'commentators_checked_at': 'x',
            'updated_at': '2026-12-06T07:30:56Z', 'matches': rows}


class T(unittest.TestCase):
    def build(self, prev, ch=None, live=None, scorers=None, ticks=None):
        return B.build(doc(prev), ch if ch is not None else [channels_row()],
                       live if live is not None else [], scorers or [], ticks or {}, STAMP)

    def test_a_channel_row_matched_by_legacy_key_updates_the_row_instead_of_adding_one(self):
        out, s = self.build([centre_row()])
        self.assertEqual(s['rows'], 1)
        self.assertEqual(s['added'], 0)
        # a row carrying both team ids is keyed by them, because that is the key the app
        # computes for its stats join. The slug key it used to carry stays on the row as a legacy key.
        self.assertEqual(out['matches'][0]['match_key'], '2026-12-06|15:15|ys:8315|ys:8633')
        self.assertIn('2026-12-06|15:15|athletic-club|real-madrid',
                      out['matches'][0].get('legacy_keys') or [])

    def test_a_fixture_the_centre_never_had_is_added_with_the_channels_key(self):
        extra = channels_row(match_key='2026-12-06|19:00|ys:1|ys:2', home_name_ar='أ', away_name_ar='ب',
                             canon='2026-12-06T19:00:00Z|ys:1|ys:2', kickoff_utc='2026-12-06T19:00:00Z')
        out, s = self.build([centre_row()], ch=[channels_row(), extra])
        self.assertEqual((s['rows'], s['added']), (2, 1))
        self.assertEqual(out['matches'][1]['match_key'], '2026-12-06|19:00|ys:1|ys:2')
        self.assertEqual(out['matches'][1]['status'], 'not_started')

    def test_a_channel_projection_row_with_no_state_is_labelled_seeded_from_channel(self):
        # 23 rows on the served centre were projections of a channels row and carried
        # state null, because the channels row carried no state_default. The writer fills it now, every pass.
        prev = centre_row(state=None, source='match_channels_projection')
        out, _ = self.build([prev], live=[])
        self.assertEqual(out['matches'][0]['state'], 'seeded_from_channel')

    def test_a_channel_projection_row_with_a_sourced_score_says_scored(self):
        proof = {'home': 2, 'away': 1, 'source': 'filgoal', 'as_of': '2026-12-05T23:06:52Z',
                 'verified_url': 'https://www.filgoal.com/matches/1', 'verified_at': '2026-12-05T19:00:00Z'}
        prev = centre_row(state=None, source='match_channels_projection', status='finished',
                          score=proof, score_home=2, score_away=1)
        out, _ = self.build([prev], live=[])
        self.assertEqual(out['matches'][0]['state'], 'seeded_from_channel_scored')

    def test_a_row_that_already_carries_a_state_is_not_relabelled(self):
        prev = centre_row(state='two_source_agree', source='match_channels_projection')
        out, _ = self.build([prev], live=[])
        self.assertEqual(out['matches'][0]['state'], 'two_source_agree')

    def test_a_row_with_no_live_row_keeps_its_published_state_and_proof(self):
        proof = {'home': 2, 'away': 1, 'source': 'filgoal', 'as_of': '2026-12-05T23:06:52Z',
                 'verified_url': 'https://www.filgoal.com/matches/1', 'verified_at': '2026-12-05T19:00:00Z'}
        # the kickoff is behind the build's own clock: `finished` on a fixture that has not kicked off is refused
        # since 2026-12-15, and this test is about the published state and proof surviving, not about that refusal.
        prev = centre_row(status='finished', score=proof, score_home=2, score_away=1,
                          date='2026-12-05', kickoff_utc='2026-12-05T15:15:00Z',
                          match_key='2026-12-05|15:15|athletic-club|real-madrid')
        # no channel row: the default one names 2026-12-06 15:15 and re-keys this row onto a kickoff that is still
        # ahead of the build's clock, which is the one thing a `finished` row may no longer carry.
        out, _ = self.build([prev], ch=[], live=[])
        row = out['matches'][0]
        self.assertEqual(row['status'], 'finished')
        self.assertEqual(row['score']['verified_url'], 'https://www.filgoal.com/matches/1')
        self.assertEqual(row['score']['home'], 2)
        self.assertEqual(row['read_at_utc'], '2026-12-05T23:06:52Z')

    def test_live_state_overwrites_the_published_state_and_keeps_the_proof_fields(self):
        prev = centre_row(score={'home': 0, 'away': 0, 'verified_url': 'https://www.filgoal.com/matches/1',
                                 'verified_at': '2026-12-05T19:00:00Z', 'source': 'filgoal'})
        out, _ = self.build([prev], live=[live_row()], ticks={'2026-12-06|15:15|athletic-club|real-madrid': tick()})
        row = out['matches'][0]
        self.assertEqual((row['status'], row['score_home'], row['score_away']), ('live', 1, 0))
        self.assertEqual(row['minute'], 39)
        self.assertEqual(row['status_note'], "39'")
        self.assertEqual(row['score']['verified_url'], 'https://www.filgoal.com/matches/1')
        self.assertEqual(row['score']['as_of'], '2026-12-06T15:54:00Z')

    def test_a_finished_match_does_not_get_a_minute(self):
        prev = centre_row(status='finished')
        out, _ = self.build([prev], live=[live_row(status='finished', score_home=2, score_away=0)],
                            ticks={'2026-12-06|15:15|athletic-club|real-madrid': tick(status='FT', minute=90)})
        self.assertIsNone(out['matches'][0]['minute'])

    def test_a_kickoff_correction_rekeys_the_row_and_records_the_old_key(self):
        # a legacy key must share the row's own kickoff, so the key a correction retires
        # leaves legacy_keys and its value is kept in rejected_legacy_keys. A reader that must still find the
        # old key reads that field; a join that trusts legacy_keys no longer follows it to the wrong kickoff.
        ch = channels_row(kickoff_utc='2026-12-06T17:30:00Z', canon='2026-12-06T17:30:00Z|ys:8315|ys:8633')
        out, _ = self.build([centre_row()], ch=[ch])
        row = out['matches'][0]
        self.assertEqual(row['match_key'], '2026-12-06|17:30|ys:8315|ys:8633')
        self.assertEqual(row['match_key_previous'], '2026-12-06|15:15|athletic-club|real-madrid')
        self.assertNotIn('2026-12-06|15:15|athletic-club|real-madrid', row.get('legacy_keys') or [])
        self.assertIn('2026-12-06|15:15|athletic-club|real-madrid',
                      [j['key'] for j in row['rejected_legacy_keys']])
        self.assertEqual(row['canon'], '2026-12-06T17:30:00Z|ys:8315|ys:8633')

    def test_scorers_keep_own_goals_when_the_file_agrees_with_the_tick(self):
        prev = centre_row(status='finished', score_home=1, score_away=0)
        sc = [{'match_key': '2026-12-06|15:15|athletic-club|real-madrid', 'scorers': [
            {'player_name_ar': 'دانيلو', 'side': 'home', 'minute': 10, 'type': 'own', 'photo': None}]}]
        t = tick(status='FT', home_goals=1, away_goals=0,
                 events=[{'type': 'goal', 'minute': 10, 'team': 'home', 'player_name': 'دانيلو',
                          'player_photo': None}])
        out, _ = self.build([prev], live=[live_row(status='finished', score_home=1, score_away=0)],
                            scorers=sc, ticks={'2026-12-06|15:15|athletic-club|real-madrid': t})
        self.assertEqual(out['matches'][0]['scorers']['home'][0]['type'], 'own_goal')

    def test_two_rows_for_one_fixture_publish_the_one_that_names_more_goals(self):
        prev = centre_row(status='finished', score_home=2, score_away=0)
        sc = [
            {'match_key': '2026-12-06|15:15|athletic-club|real-madrid',
             'match_key_source': 'live_ticks_365_detail',
             'scorers': [{'player_name_ar': 'Unai Gomez', 'side': 'home', 'minute': 10, 'type': 'normal',
                          'photo': None}]},
            {'match_key': '2026-12-06|15:15|athletic-club|real-madrid', 'match_key_source': 'match_center',
             'scorers': [{'player_name_ar': 'أوناي غوميز', 'side': 'home', 'minute': 10, 'type': 'normal',
                          'photo': None},
                         {'player_name_ar': 'إيناكي ويليامز', 'side': 'home', 'minute': 70, 'type': 'normal',
                          'photo': None}]},
        ]
        out, _ = self.build([prev], live=[live_row(status='finished', score_home=2, score_away=0)], scorers=sc)
        self.assertEqual([e['player'] for e in out['matches'][0]['scorers']['home']],
                         ['أوناي غوميز', 'إيناكي ويليامز'])

    def test_a_tick_goal_the_file_has_not_seen_yet_wins(self):
        prev = centre_row(status='live', scorers={'home': [], 'away': []})
        t = tick(home_goals=1, away_goals=0,
                 events=[{'type': 'goal', 'minute': 39, 'team': 'home', 'player_name': 'لاعب',
                          'player_photo': 'p.png'}])
        out, _ = self.build([prev], live=[live_row()], ticks={'2026-12-06|15:15|athletic-club|real-madrid': t})
        self.assertEqual(out['matches'][0]['scorers']['home'][0]['player'], 'لاعب')

    def test_the_file_never_publishes_fewer_rows_than_it_already_has(self):
        prev = doc([centre_row(), centre_row(match_key='2026-12-07|15:15|a|b', date='2026-12-07',
                                             kickoff_utc='2026-12-07T15:15:00Z',
                                             canon='2026-12-07T15:15:00Z|ys:1|ys:2',
                                             home_ar='أ', away_ar='ب')])
        prev['matches'][1]['legacy_keys'] = []
        out, s = B.build(prev, [channels_row()], [], [], {}, STAMP)
        self.assertEqual(s['rows'], 2)
        self.assertEqual([m['match_key'] for m in out['matches']],
                         ['2026-12-06|15:15|ys:8315|ys:8633', '2026-12-07|15:15|a|b'])

    def test_the_shrink_guard_is_armed(self):
        with self.assertRaises(ValueError):
            B.guard_rows([{}], [{}, {}])

    def test_the_stamp_moves_only_with_the_content(self):
        out, _ = self.build([centre_row()])
        self.assertEqual(out['updated_at'], STAMP)
        self.assertEqual(out['note'], 'n')
        self.assertEqual(out['schema'], 4)

    def test_two_bodies_in_the_same_second_get_different_stamps(self):
        """Owner 2026-12-07: a clock stamp cannot tell two bodies apart inside one second, which is how a served
        centre and a repo centre both read 10:00:00Z while holding different rows."""
        first, _ = B.build(doc([centre_row()]), [channels_row(broadcasts=[{'channel': 'قناة أ'}])],
                           [], [], {}, STAMP)
        second, _ = B.build(first, [channels_row(broadcasts=[{'channel': 'قناة ب'}])], [], [], {}, STAMP)
        self.assertEqual(first['updated_at'], STAMP)
        self.assertNotEqual(first['updated_at'], second['updated_at'])
        self.assertTrue(second['updated_at'].startswith(STAMP))


class ChannelRanks(unittest.TestCase):
    """Owner 2026-12-07: the first channel on the ysscores page is channel_primary, the second is channel_alt,
    anything from the third on is kept in channel_others and never printed on the card."""

    def test_two_channels_give_primary_and_alt(self):
        ch = channels_row(broadcasts=[{'channel': 'أبو ظبي الرياضية 1'}, {'channel': 'دبي الرياضية 1'}])
        self.assertEqual(B.channel_ranks(ch), ('أبو ظبي الرياضية 1', 'دبي الرياضية 1', []))

    def test_a_third_channel_goes_to_others(self):
        ch = channels_row(broadcasts=[{'channel': 'أ'}, {'channel': 'ب'}, {'channel': 'ج'}])
        self.assertEqual(B.channel_ranks(ch), ('أ', 'ب', ['ج']))

    def test_one_channel_has_an_explicit_null_alt(self):
        self.assertEqual(B.channel_ranks(channels_row(broadcasts=[{'channel': 'أ'}])), ('أ', None, []))

    def test_no_channel_is_an_explicit_null_primary(self):
        self.assertEqual(B.channel_ranks(channels_row()), (None, None, []))

    def test_two_spellings_of_one_channel_are_one_channel(self):
        ch = channels_row(broadcasts=[{'channel': 'بي إن سبورت 1'}, {'channel': 'بي ان سبورت 1'}])
        self.assertEqual(B.channel_ranks(ch), ('بي إن سبورت 1', None, []))

    def test_the_order_is_the_source_order_not_the_alphabet(self):
        ch = channels_row(broadcasts=[{'channel': 'ب'}, {'channel': 'أ'}])
        self.assertEqual(B.channel_ranks(ch)[0], 'ب')

    def test_build_writes_all_three_fields_on_every_row(self):
        prev = {'matches': [centre_row()], 'schema': 4, 'block': 'match_center', 'note': 'n'}
        ch = channels_row(broadcasts=[{'channel': 'أ'}, {'channel': 'ب'}, {'channel': 'ج'}])
        out, _ = B.build(prev, [ch], [], [], {}, STAMP)
        r = out['matches'][0]
        self.assertEqual((r['channel_primary'], r['channel_alt'], r['channel_others']), ('أ', 'ب', ['ج']))

    def test_a_row_with_no_channel_carries_a_null_primary(self):
        prev = {'matches': [centre_row()], 'schema': 4, 'block': 'match_center', 'note': 'n'}
        out, _ = B.build(prev, [], [], [], {}, STAMP)
        r = out['matches'][0]
        self.assertEqual((r['channel_primary'], r['channel_alt'], r['channel_others']), (None, None, []))


class YsReferee(unittest.TestCase):
    """Owner 2026-12-07 (parent): the referee the ysscores page carries fills a row, and may also correct one.

    The rule used to be "fill only where nothing else gave one", so a referee the page had replaced could never
    reach a row that already carried the old name - five rows on the served centre named a man the page had
    dropped. The page owns the field: it replaces its own older value and keeps the one it replaced. It still may
    not overwrite a name another lane read off a page.
    """

    def test_an_empty_referee_is_filled(self):
        rec = centre_row()
        self.assertEqual(B.apply_ys_ref(rec, 'دانييلي دوفيري'), 1)
        self.assertEqual(rec['referee_ar'], 'دانييلي دوفيري')

    def test_a_referee_with_no_record_of_where_it_came_from_is_replaced(self):
        rec = centre_row(referee_ar='حكم من مصدر تاني')
        self.assertEqual(B.apply_ys_ref(rec, 'دانييلي دوفيري'), 1)
        self.assertEqual(rec['referee_ar'], 'دانييلي دوفيري')
        self.assertEqual(rec['referee_ar_previous'], 'حكم من مصدر تاني')

    def test_a_referee_another_lane_read_off_a_page_is_not_overwritten(self):
        rec = centre_row(referee_ar='حكم من مصدر تاني')
        rec['referee_ar_provenance'] = {'source': 'match_channels', 'source_label': 'match_channels.json'}
        self.assertEqual(B.apply_ys_ref(rec, 'دانييلي دوفيري'), 0)
        self.assertEqual(rec['referee_ar'], 'حكم من مصدر تاني')


class CanonDuplicate(unittest.TestCase):
    """Owner 2026-12-07: one team registered under both the ys: and the fm: id printed the match twice."""

    def test_one_match_with_two_id_prefixes_is_one_row(self):
        a = centre_row(canon='2026-12-06T16:00:00Z|ys:1799393|ys:101668', kickoff_utc='2026-12-06T16:00:00Z',
                       match_key='2026-12-06|16:00|wiliete|petro')
        b = centre_row(canon='2026-12-06T16:00:00Z|fm:1799393|fm:101668', kickoff_utc='2026-12-06T16:00:00Z',
                       match_key='2026-12-06|16:00|h2c610024|h54318973')
        rows, dropped, dropped_rows = B.dedupe_matches([a, b])
        self.assertEqual(len(rows), 1)
        self.assertEqual(len(dropped), 1)
        kept = rows[0]
        # the survivor carries the dropped key, so the app still finds the match by either key
        self.assertIn(dropped[0], kept['legacy_keys'])
        self.assertNotEqual(kept['match_key'], dropped[0])
        self.assertEqual(len(kept['legacy_keys']), len(set(kept['legacy_keys'])))

    def test_the_guard_allows_a_merge_and_nothing_else(self):
        B.guard_rows([{'legacy_keys': ['k2']}], [{'match_key': 'k1'}, {'match_key': 'k2'}], merged=['k2'])
        with self.assertRaises(ValueError):
            # the dropped key is nowhere on the surviving row: that is a real loss, not a merge
            B.guard_rows([{'legacy_keys': []}], [{'match_key': 'k1'}, {'match_key': 'k2'}], merged=['k2'])

    def test_two_different_matches_stay_two_rows(self):
        a = centre_row()
        b = centre_row(match_key='2026-12-07|15:15|a|b', kickoff_utc='2026-12-07T15:15:00Z',
                       canon='2026-12-07T15:15:00Z|ys:1|ys:2')
        rows, dropped, _ = B.dedupe_matches([a, b])
        self.assertEqual((len(rows), dropped), (2, []))

    def test_a_correction_is_applied_only_at_the_kickoff_it_was_proven_at(self):
        rec = centre_row()
        corr = {'k': {'match_key': 'k', 'kickoff_utc': '2026-12-06T15:15:00Z', 'channels': ['أ', 'ب']}}
        self.assertEqual(B.apply_corrections(rec, corr), 0)  # match_key does not match this row
        rec['match_key'] = 'k'
        self.assertEqual(B.apply_corrections(rec, corr), 1)
        self.assertEqual((rec['channel_primary'], rec['channel_alt'], rec['channel_ar']), ('أ', 'ب', 'أ'))
        other = centre_row(match_key='k', kickoff_utc='2026-12-09T15:15:00Z')
        self.assertEqual(B.apply_corrections(other, corr), 0)


if __name__ == '__main__':
    unittest.main()


class TickScorers(unittest.TestCase):
    """Owner 2026-12-07: a partially named tick is better than nothing on the card, and the named goals never go
    backwards."""

    def tick(self, events, hg, ag):
        return {'status': 'LIVE', 'home_goals': hg, 'away_goals': ag, 'events': events}

    def test_a_partially_named_tick_keeps_the_goals_it_has(self):
        sc = B.tick_scorers(self.tick([{'type': 'goal', 'team': 'home', 'player_name': 'بيلينغهام', 'minute': 12},
                                       {'type': 'goal', 'team': 'home', 'player_name': None, 'minute': 44}], 2, 0))
        self.assertEqual([(e['player'], e['minute']) for e in sc['home']], [('بيلينغهام', 12), (None, 44)])
        self.assertEqual(sc['away'], [])

    def test_a_tick_short_of_the_score_still_returns_its_goals(self):
        sc = B.tick_scorers(self.tick([{'type': 'goal', 'team': 'away', 'player_name': 'فينيسيوس',
                                        'minute': 70}], 1, 2))
        self.assertEqual(sc['away'][0]['player'], 'فينيسيوس')

    def test_no_goal_event_still_returns_nothing(self):
        self.assertIsNone(B.tick_scorers(self.tick([{'type': 'card', 'team': 'home'}], 0, 0)))
        self.assertIsNone(B.tick_scorers(None))

    def test_a_longer_but_nameless_tick_does_not_replace_named_scorers(self):
        rec = {'scorers': None}
        file_row = {'scorers': [{'player_name_ar': 'أ', 'side': 'home', 'minute': 10, 'type': 'normal'},
                                {'player_name_ar': 'ب', 'side': 'home', 'minute': 20, 'type': 'normal'},
                                {'player_name_ar': 'ج', 'side': 'away', 'minute': 30, 'type': 'penalty'}]}
        tick = self.tick([{'type': 'goal', 'team': 'home', 'player_name': None, 'minute': 5},
                          {'type': 'goal', 'team': 'home', 'player_name': None, 'minute': 15},
                          {'type': 'goal', 'team': 'home', 'player_name': 'س', 'minute': 60},
                          {'type': 'goal', 'team': 'away', 'player_name': None, 'minute': 80}], 3, 1)
        B.apply_scorers(rec, file_row, tick)
        named = [e['player'] for side in ('home', 'away') for e in rec['scorers'][side] if e['player']]
        self.assertEqual(len(named), 3)
        self.assertEqual([e['type'] for e in rec['scorers']['away']], ['penalty_goal'])

    def test_a_tick_that_names_more_goals_still_wins(self):
        rec = {'scorers': None}
        file_row = {'scorers': [{'player_name_ar': 'أ', 'side': 'home', 'minute': 10, 'type': 'normal'}]}
        tick = self.tick([{'type': 'goal', 'team': 'home', 'player_name': 'س', 'minute': 5},
                          {'type': 'goal', 'team': 'away', 'player_name': 'ص', 'minute': 60}], 1, 1)
        B.apply_scorers(rec, file_row, tick)
        self.assertEqual([e['player'] for e in rec['scorers']['home']], ['س'])
        self.assertEqual([e['player'] for e in rec['scorers']['away']], ['ص'])


class FinaliseScorers(unittest.TestCase):
    """Owner 2026-12-07: a card never prints more goal rows for a side than its score, and never a bare minute.

    Owner 2026-12-08 (parent): the score cap moved out of finalise_scorers() into cap_scorers_to_score(), which the
    build calls after apply_score_corrections(). Inside finalise it cut real goals down to a superseded live read -
    3-2 printed 1-1 on two finished matches. The rule is the same; the tests below follow it to where it now lives.
    """

    def sc(self, home, away):
        return {'home': list(home), 'away': list(away)}

    def e(self, player, minute, side='home'):
        return {'player': player, 'minute': minute, 'type': 'goal', 'photo': None, 'side': side}

    def test_a_row_with_no_player_is_dropped(self):
        got = B.finalise_scorers(self.sc([self.e('أ', 10), self.e(None, 20)], []))
        self.assertEqual([x['player'] for x in got['home']], ['أ'])

    def test_finalise_alone_never_cuts_a_named_goal(self):
        got = B.finalise_scorers(self.sc([self.e('أ', 10), self.e('ب', 20), self.e('ج', 30)], []))
        self.assertEqual([x['minute'] for x in got['home']], [10, 20, 30])

    def test_no_more_rows_than_the_score(self):
        got = B.cap_scorers_to_score(self.sc([self.e('أ', 10), self.e('ب', 20), self.e('ج', 30)], []),
                                     {'home': 2, 'away': 0})
        self.assertEqual([x['minute'] for x in got['home']], [10, 20])

    def test_a_short_side_is_left_alone(self):
        got = B.cap_scorers_to_score(self.sc([self.e('أ', 10)], []), {'home': 2, 'away': 0})
        self.assertEqual(len(got['home']), 1)

    def test_no_score_means_no_trimming(self):
        got = B.cap_scorers_to_score(self.sc([self.e('أ', 10), self.e('ب', 20)], []), {'home': None, 'away': None})
        self.assertEqual(len(got['home']), 2)

    def test_the_card_block_is_finalised_after_the_sources_are_merged(self):
        rec = {'score': {'home': 1, 'away': 0}}
        file_row = {'scorers': [{'player_name_ar': 'أ', 'side': 'home', 'minute': 10, 'type': 'normal'},
                                {'player_name_ar': None, 'side': 'home', 'minute': 20, 'type': 'normal'}]}
        B.apply_scorers(rec, file_row, None)
        self.assertEqual([(x['player'], x['minute']) for x in rec['scorers']['home']], [('أ', 10)])


class VoidAndTimeless(unittest.TestCase):
    """Owner 2026-12-07 (gate): a postponed match was served as finished with -1 goals, and one fixture was keyed
    with NA where the app reads a kickoff time."""

    def row(self, **kw):
        rec = {'match_key': '2026-12-06|15:45|ado-den-haag|excelsior-rotterdam', 'status': 'not_started',
               'score': None, 'score_home': None, 'score_away': None, 'minute': None, 'status_note': None}
        rec.update(kw)
        return rec

    def test_a_postponed_tick_does_not_make_the_row_finished(self):
        rec = self.row()
        lv = {'status': 'finished', 'score_home': -1, 'score_away': -1, 'score': {'home': -1, 'away': -1}}
        B.apply_live(rec, lv, {'status': 'FT', 'status_text': 'Postponed', 'minute_text': None})
        self.assertEqual(rec['status'], 'postponed')
        self.assertIsNone(rec['score'])
        self.assertIsNone(rec['score_home'])
        self.assertIsNone(rec['score_away'])

    def test_minus_one_is_never_written_whatever_the_tick_says(self):
        rec = self.row()
        B.apply_live(rec, {'status': 'finished', 'score_home': -1, 'score_away': -1}, None)
        self.assertIsNone(rec['score_home'])
        self.assertIsNone(rec['score_away'])
        self.assertIsNone(rec['score'])

    def test_a_real_score_still_lands(self):
        rec = self.row()
        B.apply_live(rec, {'status': 'finished', 'score_home': 2, 'score_away': 1}, {'status': 'FT'})
        self.assertEqual((rec['status'], rec['score_home'], rec['score_away']), ('finished', 2, 1))

    def test_a_cancelled_tick_is_named_as_such(self):
        rec = self.row()
        B.apply_live(rec, {'status': 'finished'}, {'status': 'FT', 'status_text': 'Cancelled'})
        self.assertEqual(rec['status'], 'cancelled')

    def test_a_key_needs_a_real_time(self):
        self.assertTrue(B.key_has_time('2026-12-06|15:45|ado-den-haag|excelsior-rotterdam'))
        self.assertTrue(B.key_has_time('2026-12-06|9:05|a|b'))
        self.assertFalse(B.key_has_time('2026-12-05|NA|had607ef5|h7070a0d7'))
        self.assertFalse(B.key_has_time('postponed|2026-12-05|orlando-pirates|stellenbosch'))
        self.assertFalse(B.key_has_time(None))

    def test_holding_a_timeless_row_is_allowed_and_only_for_that_reason(self):
        prev = [self.row(match_key='2026-12-05|NA|had607ef5|h7070a0d7')]
        B.guard_rows([], prev, (), ['2026-12-05|NA|had607ef5|h7070a0d7'])
        with self.assertRaises(ValueError):
            B.guard_rows([], prev, (), ['2026-12-06|15:45|ado-den-haag|excelsior-rotterdam'])


class JustifiedFieldDrop(unittest.TestCase):
    """Owner 2026-12-08 (parent): the centre stopped publishing at 05:09:20Z because guard_fields read only
    matches[] and counted three rows that the hold rule had moved into held[] - whole, with their stadium and
    their reason - as a shrink. A justified drop passes and a silent one still stops."""

    def row(self, **kw):
        r = {'match_key': '2027-01-10|NA|ys:8633|ys:8581', 'stadium_ar': '\u0625\u064a\u0633\u062a\u0627\u062f\u064a\u0648 \u0628\u064a\u0631\u0646\u0627\u0628\u064a\u0648'}
        r.update(kw)
        return r

    def test_a_field_on_a_row_held_whole_is_not_a_shrink(self):
        prev = [self.row()]
        B.guard_fields([], prev, (), (), [{'match_key': '2027-01-10|NA|ys:8633|ys:8581',
                                          'reason': 'match_key carries no kickoff time (the source has not announced one)',
                                          'row': self.row()}])

    def test_a_held_row_does_not_excuse_a_different_row_losing_the_field(self):
        prev = [self.row(), self.row(match_key='2027-01-17|NA|ys:9864|ys:8633')]
        with self.assertRaises(ValueError):
            B.guard_fields([], prev, (), (), [{'match_key': '2027-01-10|NA|ys:8633|ys:8581',
                                               'reason': 'no kickoff time', 'row': self.row()}])

    def test_a_field_that_disappears_with_no_reason_stops_the_publish(self):
        prev = [self.row(match_key='2026-12-13|20:00|ys:8633|ys:8371')]
        out = [{'match_key': '2026-12-13|20:00|ys:8633|ys:8371'}]
        with self.assertRaises(ValueError):
            B.guard_fields(out, prev)

    def test_a_reason_written_on_the_row_passes_and_an_empty_one_does_not(self):
        prev = [self.row(match_key='2026-12-13|20:00|ys:8633|ys:8371')]
        k = '2026-12-13|20:00|ys:8633|ys:8371'
        B.guard_fields([{'match_key': k, 'stadium_dropped': {'value': 'x', 'reason': 'the source page names no venue',
                                                             'source': 'match_channels.json'}}], prev)
        with self.assertRaises(ValueError):
            B.guard_fields([{'match_key': k, 'stadium_dropped': {'value': 'x', 'reason': '  ', 'source': 'x'}}], prev)


class TeamIdRefusal(unittest.TestCase):
    """Owner 2026-12-07: a CAF fixture carried the Saudi Al Hilal badge because its canon named ys:2529 while its
    own key named ys:102769. An id is written only where the two agree; where they do not, nothing is drawn."""

    def rec(self, **kw):
        r = {'match_key': '2026-11-29|19:00|ys:102769|ys:164919', 'canon': '2026-11-29T19:00:00Z|ys:2529|ys:164919',
             'home_team_id': 2529, 'away_team_id': 164919}
        r.update(kw)
        return r

    def test_a_disagreement_refuses_the_side(self):
        got = B.team_id_refusal(self.rec())
        self.assertIn('home', got)
        self.assertNotIn('away', got)
        self.assertIn('102769', got['home'])

    def test_agreement_refuses_nothing(self):
        self.assertEqual(B.team_id_refusal(self.rec(canon='2026-11-29T19:00:00Z|ys:102769|ys:164919')), {})

    def test_a_key_without_numeric_ids_refuses_nothing(self):
        self.assertEqual(B.team_id_refusal({'match_key': '2026-12-06|15:45|ado-den-haag|excelsior-rotterdam',
                                            'canon': '2026-12-06T15:45:00Z|ys:1|ys:2'}), {})

    def test_the_key_side_reader(self):
        self.assertEqual(B.key_side_id('2026-11-29|19:00|ys:102769|ys:164919', 'home'), 102769)
        self.assertEqual(B.key_side_id('2026-11-29|19:00|ys:102769|ys:164919', 'away'), 164919)
        self.assertIsNone(B.key_side_id('2026-12-06|15:45|ado-den-haag|excelsior-rotterdam', 'home'))
        self.assertIsNone(B.key_side_id('2026-12-06|15:45|h967e627d|hb0d35517', 'home'))


class CanonWithoutAKickoff(unittest.TestCase):
    """A postponed fixture has no kickoff to name, so its canon names only the two clubs.

    Owner 2026-12-07: the row 2026-12-08|NA|had607ef5|h7070a0d7 carried the two Orlando ids as a hand edit, which the
    next build overwrote, because the ids are derived from canon and the canon was null. The canon now carries them.
    """

    def test_ids_are_read_from_a_canon_with_an_empty_kickoff(self):
        canon = '|ys:7866|ys:207873'
        self.assertEqual(B.team_id_from_canon(canon, 'home'), 7866)
        self.assertEqual(B.team_id_from_canon(canon, 'away'), 207873)

    def test_a_canon_that_is_not_three_parts_still_names_nothing(self):
        self.assertIsNone(B.team_id_from_canon('ys:7866|ys:207873', 'home'))


class ChannelGaps(unittest.TestCase):
    """A row with no channel says which kind of gap it is, and no channel is ever invented."""

    def rows(self):
        return [{"match_key": "a", "competition_ar": "كأس الاتحاد الإنجليزي", "channel_ar": None},
                {"match_key": "b", "competition_ar": "كأس الاتحاد الإنجليزي", "channel_ar": "بي إن سبورت 1"},
                {"match_key": "c", "competition_ar": "الدوري السوداني الممتاز", "channel_ar": None},
                {"match_key": "d", "competition_ar": "الدوري المغربي", "channel_ar": None, "status": "postponed"}]

    def test_a_competition_that_publishes_a_box_is_not_published_yet(self):
        rows = self.rows()
        B.label_channel_gaps(rows, False)
        self.assertEqual(rows[0]["channel_state"], "not_published_yet")
        self.assertIn("لم يُعلن", rows[0]["channel_state_note_ar"])

    def test_a_competition_with_no_channel_anywhere_has_no_broadcaster_named(self):
        rows = self.rows()
        B.label_channel_gaps(rows, False)
        self.assertEqual(rows[2]["channel_state"], "no_broadcaster_named")

    def test_a_postponed_row_needs_no_channel_state(self):
        rows = self.rows()
        B.label_channel_gaps(rows, False)
        self.assertNotIn("channel_state", rows[3])

    def test_a_row_with_a_channel_is_untouched(self):
        rows = self.rows()
        before = dict(rows[1])
        B.label_channel_gaps(rows, True)
        self.assertEqual(rows[1], before)

    def test_a_failed_lane_outranks_both_absences(self):
        rows = self.rows()
        B.label_channel_gaps(rows, True)
        self.assertEqual(rows[0]["channel_state"], "lookup_failed")
        self.assertEqual(rows[2]["channel_state"], "lookup_failed")

    def test_a_row_whose_source_named_a_channel_is_not_a_gap(self):
        # 2026-12-10: ten served rows carried channel_name_unresolved beside an empty channel_ar, because a Latin
        # label cannot fill the Arabic field. One of them stated «لم يذكر أي مصدر ناقلاً لهذه المباراة» beside
        # «beIN Xtra 5». The name stays on the row, nothing is invented into channel_ar, and the state says so.
        rows = [{"match_key": "n1", "competition_ar": "الدوري السوداني الممتاز", "channel_ar": None,
                 "channel_name_unresolved": "beIN Xtra 5", "channel_primary": "beIN Xtra 5"}]
        B.label_channel_gaps(rows, False)
        self.assertEqual(rows[0]["channel_state"], "named_not_in_registry")
        self.assertEqual(rows[0]["channel_name_unresolved"], "beIN Xtra 5")
        self.assertIsNone(rows[0]["channel_ar"])

    def test_the_named_state_outranks_the_box_and_a_failed_lane(self):
        rows = [{"match_key": "n2", "competition_ar": "الدوري اليوناني", "channel_ar": None,
                 "channel_name_unresolved": "beIN Xtra 7", "kickoff_utc": "2026-12-07T18:00:00Z"}]
        B.label_channel_gaps(rows, False, now="2026-12-07T20:00:00Z")
        self.assertEqual(rows[0]["channel_state"], "named_not_in_registry")
        B.label_channel_gaps(rows, True)
        self.assertEqual(rows[0]["channel_state"], "named_not_in_registry")

    def test_the_named_note_carries_no_latin_and_no_placeholder(self):
        rows = [{"match_key": "n3", "competition_ar": "الدوري المغربي", "channel_ar": None,
                 "channel_name_unresolved": "Bein Sport 2 EN"}]
        B.label_channel_gaps(rows, False)
        note = rows[0]["channel_state_note_ar"]
        self.assertFalse(re.search(r"[A-Za-z]", note))
        self.assertNotIn("غير معروف", note)
        self.assertIn("دفتر القنوات", note)

    def test_an_empty_unresolved_name_is_not_a_named_channel(self):
        rows = [{"match_key": "n4", "competition_ar": "الدوري السوداني الممتاز", "channel_ar": None,
                 "channel_name_unresolved": "  "}]
        B.label_channel_gaps(rows, False)
        self.assertEqual(rows[0]["channel_state"], "no_broadcaster_named")
    def test_a_listed_competition_with_one_fixture_today_is_not_published_yet(self):
        # The file cannot tell here: the Greek league has one fixture today and no other row carrying a channel.
        # This is the case the first attempt got wrong, so it is the one that has to stay proved.
        rows = [{"match_key": "e", "competition_ar": "الدوري اليوناني", "channel_ar": None,
                 "kickoff_utc": "2026-12-07T18:00:00Z"}]
        B.label_channel_gaps(rows, False, now="2026-12-07T14:00:00Z")
        self.assertEqual(rows[0]["channel_state"], "not_published_yet")

    def test_a_second_name_for_the_same_competition_inherits_its_channel_evidence(self):
        # The Portuguese league is filed under two names. The long name's fixture carries a channel, so the short
        # name's fixture is not "no source names a broadcaster" - it is the same competition, not published yet.
        rows = [{"match_key": "p1", "competition_ar": "الدوري البرتغالي الممتاز", "channel_ar": "منصة شاشا",
                 "kickoff_utc": "2026-12-05T18:00:00Z"},
                {"match_key": "p2", "competition_ar": "الدوري البرتغالي", "channel_ar": None,
                 "kickoff_utc": "2026-12-08T20:15:00Z"}]
        B.label_channel_gaps(rows, False, now="2026-12-07T14:00:00Z")
        self.assertEqual(rows[1]["channel_state"], "not_published_yet")

    def test_a_box_that_never_came_is_visible_instead_of_waiting_forever(self):
        rows = [{"match_key": "f", "competition_ar": "الدوري اليوناني", "channel_ar": None,
                 "kickoff_utc": "2026-12-07T18:00:00Z"}]
        B.label_channel_gaps(rows, False, now="2026-12-07T20:00:00Z")
        self.assertEqual(rows[0]["channel_state"], "box_overdue")
        self.assertIn("data/channel_boxes_by_competition.json", rows[0]["channel_state_note_ar"])

    def test_a_listed_competition_before_kickoff_is_not_overdue(self):
        rows = [{"match_key": "g", "competition_ar": "الدوري اليوناني", "channel_ar": None,
                 "kickoff_utc": "2026-12-07T22:00:00Z"}]
        B.label_channel_gaps(rows, False, now="2026-12-07T20:00:00Z")
        self.assertEqual(rows[0]["channel_state"], "not_published_yet")

    def test_an_unlisted_competition_past_kickoff_stays_no_broadcaster_named(self):
        rows = [{"match_key": "h", "competition_ar": "الدوري السوداني الممتاز", "channel_ar": None,
                 "kickoff_utc": "2026-12-07T15:00:00Z"}]
        B.label_channel_gaps(rows, False, now="2026-12-07T20:00:00Z")
        self.assertEqual(rows[0]["channel_state"], "no_broadcaster_named")

    def test_the_hand_list_carries_its_evidence_and_does_not_grow_by_guesswork(self):
        import json, os
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "data", "channel_boxes_by_competition.json")
        raw = json.load(open(path, encoding="utf-8"))
        entries = raw["competitions"]
        self.assertTrue(entries)
        for e in entries:
            self.assertIsInstance(e, dict, "a bare name has no evidence: %r" % (e,))
            self.assertTrue(e.get("competition"))
            self.assertTrue(e.get("added_at"), e)
            self.assertTrue(e.get("evidence"), e)
            self.assertIn("page_checked_at", e, "an entry must say whether its own page was ever checked")
        self.assertTrue(raw.get("rule") and raw.get("source") and raw.get("how_to_change"))


class SeededRows(unittest.TestCase):
    """A row created from a channel row stops calling itself a stub once it carries a score."""

    def test_a_scored_row_is_labelled_by_what_it_is(self):
        rows = [{"state": "stub_channel_only", "score": {"home": 2, "away": 2, "source": "ysscores"}}]
        self.assertEqual(B.relabel_seeded_states(rows), 1)
        self.assertEqual(rows[0]["state"], "seeded_from_channel_scored")
        self.assertEqual(rows[0]["state_origin"], "stub_channel_only")

    def test_a_row_with_no_score_is_seeded_but_not_scored(self):
        rows = [{"state": "stub_saudi_fd", "score": {}}]
        B.relabel_seeded_states(rows)
        self.assertEqual(rows[0]["state"], "seeded_from_channel")
        self.assertEqual(rows[0]["state_origin"], "stub_saudi_fd")

    def test_a_score_with_no_source_does_not_count_as_scored(self):
        # a score object without a source is not evidence that anyone read the goals
        rows = [{"state": "stub_channel_only", "score": {"home": 1, "away": 0}}]
        B.relabel_seeded_states(rows)
        self.assertEqual(rows[0]["state"], "seeded_from_channel")

    def test_any_other_state_is_untouched(self):
        rows = [{"state": "two_source_agree"}, {}]
        self.assertEqual(B.relabel_seeded_states(rows), 0)
        self.assertEqual(rows[0], {"state": "two_source_agree"})

    def test_no_row_keeps_a_stub_state_after_the_pass(self):
        rows = [{"state": "stub_channel_only", "score": {}}, {"state": "stub_saudi_fd"}]
        B.relabel_seeded_states(rows)
        self.assertFalse([r["state"] for r in rows if str(r["state"]).startswith("stub")])


class UnidentifiedSide(unittest.TestCase):
    """A side with no id says why, instead of drawing nothing and leaving the reader to guess."""

    def test_a_blank_side_is_marked_with_its_reason(self):
        rows = [{"match_key": "2026-11-30|15:30|n:تشيلي|ys:482938",
                 "canon": "2026-11-30T15:30:00Z|n:تشيلي|ys:482938",
                 "home_team_id": None, "away_team_id": 482938}]
        self.assertEqual(B.refuse_team_ids(rows), 1)
        self.assertIn("unidentified", rows[0]["home_team_id_refused"])
        self.assertNotIn("away_team_id_refused", rows[0])

    def test_an_existing_refusal_keeps_its_own_reason(self):
        rows = [{"match_key": "k", "canon": "c", "home_team_id": None,
                 "home_team_id_refused": "match_key names ys:1, canon names ys:2"}]
        B.refuse_team_ids(rows)
        self.assertEqual(rows[0]["home_team_id_refused"], "match_key names ys:1, canon names ys:2")

    def test_a_row_with_both_ids_is_untouched(self):
        rows = [{"match_key": "2026-12-07|19:30|ys:4096|ys:9819",
                 "canon": "2026-12-07T19:30:00Z|ys:4096|ys:9819",
                 "home_team_id": 4096, "away_team_id": 9819}]
        before = dict(rows[0])
        self.assertEqual(B.refuse_team_ids(rows), 0)
        self.assertEqual(rows[0], before)


class DelayedFromTheLiveRow(unittest.TestCase):
    """The mirror records the lane's word for a late kick-off; the card has to carry it in the app's vocabulary.

    'scheduled' is not one of the four states the app knows, so a centre row carrying it would draw an unknown chip
    and the source's statement would be lost. The app's word for a fixture that has not been played is not_started,
    and the source's own word rides beside it.
    """

    def test_a_delayed_live_row_is_not_started_with_the_word_kept(self):
        rec = {'match_key': 'k'}
        B.apply_live(rec, {'status': 'scheduled', 'status_note': 'delayed', 'state': 'appended_by_mirror'}, None)
        self.assertEqual(rec.get('status'), 'not_started')
        self.assertEqual(rec.get('status_note'), 'delayed')

    def test_the_mirrors_own_diagnostic_note_does_not_land_on_the_card(self):
        rec = {'match_key': 'k'}
        B.apply_live(rec, {'status': 'scheduled',
                           'status_note': 'no live source listed this fixture; status and score from live_ticks (Ended)'},
                     None)
        self.assertIsNone(rec.get('status_note'))

    def test_a_live_row_with_no_status_leaves_the_rows_state_alone(self):
        rec = {'match_key': 'k', 'status': 'not_started'}
        B.apply_live(rec, {'status': None}, None)
        self.assertEqual(rec.get('status'), 'not_started')


class FinishedIsFinal(unittest.TestCase):
    """A row the centre recorded as finished never goes backwards, whatever the lagging mirror says.

    Owner 2026-12-07 (parent 21:15): 2026-12-07|13:45|ys:102141|ys:176352 was finished with the score filgoal
    published and a live read at 19:10Z came back 'scheduled' + status_note 'delayed'. The centre wiped
    finished, wrote not_started, and left the result beside it - the card drew "not started" over a match that
    had ended hours earlier.
    """

    def test_a_delayed_scheduled_row_does_not_unfinish_a_finished_row(self):
        rec = {'match_key': 'k', 'status': 'finished', 'score_home': 3, 'score_away': 2}
        B.apply_live(rec, {'status': 'scheduled', 'status_note': 'delayed', 'state': 'appended_by_mirror'}, None)
        self.assertEqual(rec['status'], 'finished')
        self.assertIsNone(rec.get('status_note'))
        self.assertEqual((rec['score_home'], rec['score_away']), (3, 2))

    def test_a_postponed_tick_does_not_beat_finished(self):
        rec = {'match_key': 'k', 'status': 'finished', 'score_home': 1, 'score_away': 1}
        B.apply_live(rec, {'status': 'finished'}, {'status': 'FT', 'status_text': 'Postponed'})
        self.assertEqual(rec['status'], 'finished')

    def test_a_cancelled_tick_does_not_beat_finished(self):
        rec = {'match_key': 'k', 'status': 'finished'}
        B.apply_live(rec, {'status': 'finished'}, {'status': 'FT', 'status_text': 'Cancelled'})
        self.assertEqual(rec['status'], 'finished')

    def test_a_lagging_live_word_does_not_unfinish_a_finished_row(self):
        rec = {'match_key': 'k', 'status': 'finished', 'score_home': 2, 'score_away': 0}
        B.apply_live(rec, {'status': 'live', 'score_home': 2, 'score_away': 0}, {'status': 'LIVE', 'minute': 71})
        self.assertEqual(rec['status'], 'finished')

    def test_a_finished_live_row_leaves_it_finished(self):
        rec = {'match_key': 'k', 'status': 'finished', 'score_home': 2, 'score_away': 1}
        B.apply_live(rec, {'status': 'finished', 'score_home': 2, 'score_away': 1}, {'status': 'FT'})
        self.assertEqual(rec['status'], 'finished')

    def test_a_verified_result_is_not_demoted_by_a_schedule_word(self):
        # 2026-12-07|13:45|ys:102141|ys:176352: filgoal's page gave the result, the tick says 'delayed' with
        # status_source 'schedule', and the row was published as not_started with 3-2 beside it
        rec = {'match_key': 'k', 'status': 'not_started', 'status_note': 'delayed',
               'score_home': 3, 'score_away': 2, 'score': {'home': 3, 'away': 2, 'verified_url': 'https://x/1'}}
        B.apply_live(rec, {'status': 'scheduled', 'status_note': 'delayed', 'status_source': 'schedule'}, None)
        self.assertEqual(rec['status'], 'finished')
        self.assertIsNone(rec.get('status_note'))
        self.assertEqual((rec['score_home'], rec['score_away']), (3, 2))

    def test_a_verified_result_is_not_restored_when_the_live_word_is_play(self):
        rec = {'match_key': 'k', 'status': 'not_started',
               'score_home': 1, 'score_away': 0, 'score': {'home': 1, 'away': 0, 'verified_url': 'https://x/1'}}
        B.apply_live(rec, {'status': 'live', 'status_source': 'page'}, {'status': 'LIVE'})
        self.assertEqual(rec['status'], 'live')

    def test_a_score_with_no_verified_url_is_not_a_result(self):
        rec = {'match_key': 'k', 'status': 'not_started', 'score_home': 3, 'score_away': 2, 'score': {}}
        B.apply_live(rec, {'status': 'scheduled', 'status_note': 'delayed', 'status_source': 'schedule'}, None)
        # no verified_url on the score block, so there is no result to protect: the ordinary path still runs
        self.assertEqual(rec['status'], 'not_started')

    def test_a_row_that_has_not_finished_still_takes_the_live_status(self):
        rec = {'match_key': 'k', 'status': 'not_started'}
        B.apply_live(rec, {'status': 'live', 'score_home': 1, 'score_away': 0}, {'status': 'LIVE'})
        self.assertEqual(rec['status'], 'live')


class NoScoreWithoutASource(unittest.TestCase):
    """A published score names who published it; numbers with no source are not published."""

    def test_a_live_row_with_numbers_and_no_source_names_the_lane(self):
        # the numbers are the live lane's, so the block says so instead of publishing an empty source
        rec = {'match_key': 'k'}
        B.apply_live(rec, {'status': 'live', 'score_home': 1, 'score_away': 0}, None)
        self.assertEqual(rec['score']['source'], 'live-lane/unstated')
        self.assertEqual((rec.get('score_home'), rec.get('score_away')), (1, 0))

    def test_a_live_row_that_names_its_source_keeps_the_score(self):
        rec = {'match_key': 'k'}
        B.apply_live(rec, {'status': 'live', 'score_home': 1, 'score_away': 0,
                           'score': {'home': 1, 'away': 0, 'source': 'live-lane/365scores'}}, None)
        self.assertEqual(rec['score']['source'], 'live-lane/365scores')
        self.assertEqual((rec.get('score_home'), rec.get('score_away')), (1, 0))


class ABackfilledScoreNamesItsSource(unittest.TestCase):
    """A score block names its source; a record that names none says so instead of publishing an empty field."""

    def _rec(self):
        return {'match_key': 'k', 'status': 'finished', 'score': None}

    def _sb(self, **kw):
        base = {'home': 2, 'away': 1, 'read_at_utc': '2026-12-07T18:00:00Z',
                'source_url': 'https://www.ysscores.com/ar/match/6050016/x'}
        base.update(kw)
        return base

    def test_the_records_own_source_is_carried(self):
        rec = self._rec()
        B.apply_score_backfill(rec, self._sb(source='ysscores'))
        self.assertEqual(rec['score']['source'], 'ysscores')

    def test_a_record_that_names_its_source_under_another_key_is_still_named(self):
        rec = self._rec()
        B.apply_score_backfill(rec, self._sb(source_url_source='ysscores'))
        self.assertEqual(rec['score']['source'], 'ysscores')

    def test_a_record_that_names_no_source_says_unstated(self):
        rec = self._rec()
        B.apply_score_backfill(rec, self._sb())
        self.assertEqual(rec['score']['source'], 'unstated')
        self.assertTrue(rec['score']['source'].strip())


class PostponedKeyShape(unittest.TestCase):
    """Owner 2026-12-07 (parent): a postponed fixture that has both ids keys on postponed|ys:HOME|ys:AWAY, a shape
    every key reader knows, instead of the hash fallback that put NA where the time field goes."""

    def test_a_postponed_row_with_both_ids_takes_the_postponed_shape(self):
        rec = centre_row(match_key='2026-12-08|NA|had607ef5|h7070a0d7', date='2026-12-08', kickoff_utc=None,
                         status='postponed', home_team_id=7866, away_team_id=207873)
        moved = B.rekey_to_id_pair([rec])
        self.assertEqual(rec['match_key'], 'postponed|ys:7866|ys:207873')
        self.assertEqual(moved, 1)
        self.assertIn('2026-12-08|NA|had607ef5|h7070a0d7', rec['legacy_keys'])

    def test_a_row_with_no_kickoff_that_is_not_postponed_is_not_keyed_this_way(self):
        rec = centre_row(match_key='2026-12-08|NA|had607ef5|h7070a0d7', kickoff_utc=None, status='not_started',
                         home_team_id=7866, away_team_id=207873)
        self.assertEqual(B.rekey_to_id_pair([rec]), 0)
        self.assertEqual(rec['match_key'], '2026-12-08|NA|had607ef5|h7070a0d7')

    def test_the_old_key_stays_while_the_row_names_no_kickoff(self):
        rec = centre_row(match_key='postponed|ys:7866|ys:207873', date='2026-12-08', kickoff_utc=None,
                         status='postponed', legacy_keys=['2026-12-08|NA|had607ef5|h7070a0d7'])
        B.split_legacy_keys([rec])
        self.assertIn('2026-12-08|NA|had607ef5|h7070a0d7', rec.get('legacy_keys') or [])

    def test_a_legacy_key_from_another_day_still_leaves(self):
        rec = centre_row(match_key='postponed|ys:7866|ys:207873', date='2026-12-08', kickoff_utc=None,
                         status='postponed', legacy_keys=['2026-12-05|NA|had607ef5|h7070a0d7'])
        B.split_legacy_keys([rec])
        self.assertNotIn('2026-12-05|NA|had607ef5|h7070a0d7', rec.get('legacy_keys') or [])
        self.assertEqual([j['key'] for j in rec.get('rejected_legacy_keys') or []],
                         ['2026-12-05|NA|had607ef5|h7070a0d7'])


class NoTeamIdList(unittest.TestCase):
    """Owner 2026-12-07 (parent): a row missing a team id cannot carry a ys key, so it is listed with the side
    that has no id instead of serving a fallback key that says nothing about why."""

    def test_a_row_missing_an_id_is_listed_with_the_side(self):
        rows = [centre_row(match_key='2026-11-30|15:30|h3aa82c0e|h94b11d17', home_team_id=None, away_team_id=482938),
                centre_row(match_key='2026-12-06|15:15|ys:8315|ys:8633', home_team_id=8315, away_team_id=8633)]
        listed = B.no_team_id_rows(rows)
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0]['missing'], ['home'])
        self.assertEqual(listed[0]['match_key'], '2026-11-30|15:30|h3aa82c0e|h94b11d17')
        self.assertTrue(listed[0]['reason'].startswith('no_team_id'))
        self.assertEqual(rows[0]['key_state'], 'no_team_id')
        self.assertNotIn('key_state', rows[1])

    def test_both_sides_missing_are_both_named(self):
        rows = [centre_row(home_team_id=None, away_team_id=None)]
        self.assertEqual(B.no_team_id_rows(rows)[0]['missing'], ['home', 'away'])


class DatedPostponedKeyStays(unittest.TestCase):
    """Owner 2026-12-07 (parent): apply_postponements says a postponed fixture keeps its key, and every other file
    that joins the centre is keyed on the dated form. Only the key that names no kickoff at all moves shape."""

    def test_a_postponed_row_that_still_names_its_kickoff_keeps_that_key(self):
        rec = centre_row(match_key='2026-12-07|17:00|ys:316652|ys:102032', date='2026-12-07', kickoff_utc=None,
                         status='postponed', home_team_id=316652, away_team_id=102032)
        self.assertEqual(B.rekey_to_id_pair([rec]), 0)
        self.assertEqual(rec['match_key'], '2026-12-07|17:00|ys:316652|ys:102032')


class ScorersAreNeverListedTwice(unittest.TestCase):
    """One goal is one row.

    Owner 2026-12-07 (parent): a 6-2 fixture carried eight goal rows and only six names, because the source
    printed two goals twice and the copies carried the same player, the same minute and the same photo. A brace
    is two different minutes, so the same player at the same minute is one goal. A row with no minute cannot be
    told apart from a second goal of the same player, so it is left alone.
    """

    def finalise(self, rows, score):
        sc = {'home': [dict(r) for r in rows], 'away': []}
        return B.finalise_scorers(sc, score)['home']

    def test_the_same_goal_twice_is_one_row(self):
        rows = [
            {'player': 'Harry Boyes', 'minute': 17, 'type': 'goal', 'photo': 'p/94797'},
            {'player': 'Harry Boyes', 'minute': 17, 'type': 'goal', 'photo': 'p/94797'},
            {'player': 'Joe Grey', 'minute': 49, 'type': 'goal', 'photo': None},
        ]
        out = self.finalise(rows, {'home': 6, 'away': 2})
        self.assertEqual([e['player'] for e in out], ['Harry Boyes', 'Joe Grey'])

    def test_a_real_brace_is_two_rows(self):
        rows = [
            {'player': 'Jovan Malcolm', 'minute': 55, 'type': 'goal', 'photo': None},
            {'player': 'Jovan Malcolm', 'minute': 71, 'type': 'goal', 'photo': None},
        ]
        out = self.finalise(rows, {'home': 2, 'away': 0})
        self.assertEqual([e['minute'] for e in out], [55, 71])

    def test_a_row_with_no_minute_is_not_deduped(self):
        rows = [
            {'player': 'Joe Grey', 'minute': None, 'type': 'goal', 'photo': None},
            {'player': 'Joe Grey', 'minute': None, 'type': 'goal', 'photo': None},
        ]
        out = self.finalise(rows, {'home': 2, 'away': 0})
        self.assertEqual(len(out), 2)


class VenueFillFillsOnlyWhatIsEmpty(unittest.TestCase):
    """Owner 2026-12-07 (parent): the details lane's page read fills an empty stadium or referee and never
    overwrites one. A wrong stadium on the card is worse than a missing one."""

    def test_an_empty_stadium_is_filled(self):
        rec = centre_row(stadium_ar=None)
        n = B.apply_venue_fill(rec, {'stadium_ar': 'استاد القاهرة'})
        self.assertEqual(n, 1)
        self.assertEqual(rec['stadium_ar'], 'استاد القاهرة')
        self.assertEqual(rec['stadium_ar_provenance']['source'], 'venue_fill')

    def test_a_stadium_already_there_is_never_replaced(self):
        rec = centre_row(stadium_ar='ملعب إيميراتيس')
        n = B.apply_venue_fill(rec, {'stadium_ar': 'الامارات'})
        self.assertEqual(n, 0)
        self.assertEqual(rec['stadium_ar'], 'ملعب إيميراتيس')

    def test_the_referee_is_filled_the_same_way(self):
        rec = centre_row(referee_ar=None)
        B.apply_venue_fill(rec, {'referee_ar': 'عبدالرحمن الجاسم'})
        self.assertEqual(rec['referee_ar'], 'عبدالرحمن الجاسم')

    def test_a_latin_name_is_never_written_into_an_arabic_field(self):
        rec = centre_row(stadium_ar=None)
        self.assertEqual(B.apply_venue_fill(rec, {'stadium_ar': 'Cairo Stadium'}), 0)
        self.assertIsNone(rec.get('stadium_ar'))

    def test_no_row_for_this_fixture_changes_nothing(self):
        rec = centre_row(stadium_ar=None)
        self.assertEqual(B.apply_venue_fill(rec, None), 0)


class AbsentGoals(unittest.TestCase):
    """A side the score says scored, with no name under it, is absent - never 'there were none'."""

    def build(self, prev, scorers=None, live=None):
        return B.build(doc(prev), [channels_row()], live or [], scorers or [], {}, STAMP)

    def test_a_held_row_publishes_unknown_goals_with_the_lane_reason(self):
        prev = centre_row(status='finished', score_home=2, score_away=2,
                          scorers={'home': [], 'away': []})
        sc = [{'match_key': '2026-12-06|15:15|athletic-club|real-madrid', 'scorers': [],
               'scorers_state': 'needs_review'}]
        out, _ = self.build([prev], scorers=sc,
                            live=[live_row(status='finished', score_home=2, score_away=2)])
        row = out['matches'][0]
        self.assertIsNone(row['scorers'])
        self.assertTrue(row['absent']['goals'].startswith('needs_review: '))

    def test_a_named_side_is_kept_and_the_other_side_is_marked(self):
        prev = centre_row(status='finished', score_home=2, score_away=1,
                          scorers={'home': [{'player': 'لاعب', 'minute': 10, 'type': 'goal', 'photo': None}],
                                   'away': []})
        out, _ = self.build([prev], live=[live_row(status='finished', score_home=2, score_away=1)])
        row = out['matches'][0]
        self.assertEqual(row['scorers']['home'][0]['player'], 'لاعب')
        self.assertIn('goals.away', row['absent'])
        self.assertNotIn('goals', row['absent'])

    def test_a_side_with_no_goals_keeps_its_empty_list(self):
        prev = centre_row(status='finished', score_home=1, score_away=0,
                          scorers={'home': [{'player': 'لاعب', 'minute': 5, 'type': 'goal', 'photo': None}],
                                   'away': []})
        out, _ = self.build([prev], live=[live_row(status='finished', score_home=1, score_away=0)])
        row = out['matches'][0]
        self.assertEqual(row['scorers']['away'], [])
        self.assertNotIn('absent', row)


class ShortGoalLists(unittest.TestCase):
    """A list with fewer names than the score is marked, not left to read as the whole story.

    Owner 2026-12-08 (parent, 07:38): three served rows published a goal list one goal short of their score and
    nothing on the row said so. An empty list says "not read"; a short list says "this is what happened" while
    missing a goal, which is the worse of the two. The count rides in goals_incomplete as expected and found.
    """

    def build(self, prev, live=None):
        return B.build(doc(prev), [channels_row()], live or [], [], {}, STAMP)

    def _goal(self, name, minute):
        return {'player': name, 'minute': minute, 'type': 'goal', 'photo': None}

    def test_one_short_side_carries_its_count(self):
        prev = centre_row(status='finished', score_home=2, score_away=4,
                          scorers={'home': [self._goal('لاعب', 10)],
                                   'away': [self._goal('أ', 1), self._goal('ب', 2),
                                            self._goal('ج', 3), self._goal('د', 4)]})
        out, _ = self.build([prev], live=[live_row(status='finished', score_home=2, score_away=4)])
        row = out['matches'][0]
        self.assertEqual(row['absent']['goals_incomplete.home'], {'expected': 2, 'found': 1})
        self.assertNotIn('goals_incomplete.away', row['absent'])
        self.assertNotIn('goals', row['absent'])

    def test_a_full_list_carries_no_marker(self):
        prev = centre_row(status='finished', score_home=1, score_away=1,
                          scorers={'home': [self._goal('لاعب', 10)],
                                   'away': [self._goal('آخر', 20)]})
        out, _ = self.build([prev], live=[live_row(status='finished', score_home=1, score_away=1)])
        row = out['matches'][0]
        self.assertFalse(row.get('absent') or {})

    def test_two_short_sides_share_one_key_with_the_totals(self):
        prev = centre_row(status='finished', score_home=3, score_away=2,
                          scorers={'home': [self._goal('لاعب', 10)],
                                   'away': [self._goal('آخر', 20)]})
        out, _ = self.build([prev], live=[live_row(status='finished', score_home=3, score_away=2)])
        row = out['matches'][0]
        self.assertEqual(row['absent']['goals_incomplete'], {'expected': 5, 'found': 2})

    def test_a_short_side_and_an_unread_side_are_told_apart(self):
        prev = centre_row(status='finished', score_home=2, score_away=1,
                          scorers={'home': [self._goal('لاعب', 10)], 'away': []})
        out, _ = self.build([prev], live=[live_row(status='finished', score_home=2, score_away=1)])
        row = out['matches'][0]
        self.assertEqual(row['absent']['goals_incomplete.home'], {'expected': 2, 'found': 1})
        self.assertIn('goals.away', row['absent'])
        self.assertNotIn('goals', row['absent'])


class TheClubMapFillsAnEmptyTeamId(unittest.TestCase):
    """Owner 2026-12-09 (parent 01:47): the centre filled a FotMob team id from the channel row only, and that field
    is on 37 of 1,065 rows. Three rules: never overwrite, say where a filled id came from, never fail on a missing
    map."""

    def setUp(self):
        import build_match_center as B
        self.B = B
        self.map = {'101649': {'fotmob_team_id': '12345', 'read_at_utc': '2026-12-09T00:00:00Z',
                               'status': 'bound'}}

    def test_it_fills_an_empty_side_and_says_where_from(self):
        rec = {'home_team_id': 101649}
        self.assertTrue(self.B.fill_fotmob_team_id(rec, 'home', self.map))
        self.assertEqual(rec['home_fotmob_id'], 12345)
        self.assertEqual(rec['home_fotmob_id_source'], 'map')
        self.assertEqual(rec['home_fotmob_id_read_at_utc'], '2026-12-09T00:00:00Z')

    def test_it_never_writes_over_an_id_that_is_already_there(self):
        rec = {'home_team_id': 101649, 'home_fotmob_id': 777}
        self.assertFalse(self.B.fill_fotmob_team_id(rec, 'home', self.map))
        self.assertEqual(rec['home_fotmob_id'], 777)
        self.assertNotIn('home_fotmob_id_source', rec)

    def test_a_club_that_is_not_in_the_map_is_left_alone(self):
        rec = {'home_team_id': 999}
        self.assertFalse(self.B.fill_fotmob_team_id(rec, 'home', self.map))
        self.assertNotIn('home_fotmob_id', rec)

    def test_a_missing_map_is_not_a_failed_build(self):
        import os
        import tempfile
        old = self.B.ROOT
        try:
            self.B.ROOT = tempfile.mkdtemp()
            self.addCleanup(shutil.rmtree, self.B.ROOT, ignore_errors=True)
            self.assertEqual(self.B.fotmob_team_map(), {})
        finally:
            self.B.ROOT = old

    def test_the_gate_accepts_the_renamed_state(self):
        src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts', 'feed_gate',
                                'validate_feeds.py'), encoding='utf-8').read()
        self.assertIn('no_fotmob_team_id', src)

class AFieldNothingWritesIsNotPublished(unittest.TestCase):
    """`stats_gap` is written by nothing in this repo and still shipped on three rows.

    `rg stats_gap scripts/` returns no line: no writer has produced it since the build that wrote it was removed.
    The three served rows carrying it say "no stats row under either key at plan time" on rows that publish 17 stat
    rows, so the field can only mislead. Measured 2026-12-10.
    """

    def test_the_field_is_removed(self):
        rows = [{'match_key': 'a', 'stats_gap': 'no stats row under either key at plan time'},
                {'match_key': 'b'}]
        self.assertEqual(B.drop_fields_with_no_writer(rows), 1)
        self.assertNotIn('stats_gap', rows[0])
        self.assertEqual(rows[1], {'match_key': 'b'})

    def test_a_row_without_it_is_not_touched_and_a_second_pass_is_zero(self):
        rows = [{'match_key': 'a'}, {'match_key': 'b', 'stats_gap': None}]
        self.assertEqual(B.drop_fields_with_no_writer(rows), 1)
        self.assertEqual(B.drop_fields_with_no_writer(rows), 0)

    def test_the_list_names_the_fields_it_removes(self):
        self.assertIn('stats_gap', B.DEAD_FIELDS)
