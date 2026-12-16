import shutil, tempfile, unittest, sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
from live_from_lane import apply_lane, preseed_upcoming
from live_from_lane import RC_PAUSED, drop_unfed_preseed

def row(k, **kw):
    r = {'match_key': k, 'status': 'delayed', 'minute': None, 'score_home': None, 'score_away': None,
         'channel_ar': 'X', 'commentator_ar': 'Y'}
    r.update(kw); return r

class T(unittest.TestCase):
    def test_live_single(self):
        live = {'rows': [row('a')]}
        lane = {'generated_utc': 'Z', 'matches': {'a': {'status': 'LIVE', 'minute_text': "35'", 'home_goals': 3, 'away_goals': 0,
                'confidence': {'score': 'single'}, 'status_source': '365scores'}}}
        self.assertEqual(apply_lane(live, lane, 'N'), 1)
        r = live['rows'][0]
        self.assertEqual((r['status'], r['minute'], r['score_home'], r['score_away']), ('live', 35, 3, 0))
        # 2026-12-12 (owner): `minute` is the number the app reads with `toIntOrNull()`; the source's printed
        # form is kept beside it, where a display value belongs.
        self.assertEqual(r['minute_text'], "35'")
        self.assertEqual((r['channel_ar'], r['commentator_ar']), ('X', 'Y'))
    def test_disputed_keeps_score(self):
        live = {'rows': [row('a', score_home=1, score_away=1)]}
        lane = {'matches': {'a': {'status': 'LIVE', 'minute_text': "9'", 'home_goals': 5, 'away_goals': 5, 'confidence': {'score': 'disputed'}}}}
        apply_lane(live, lane, 'N')
        self.assertEqual(live['rows'][0]['score_home'], 1)
        self.assertFalse(live['rows'][0]['score_is_current'])
    def test_ft_and_unknown_row(self):
        live = {'rows': [row('a', status='live', minute="80'"), row('b')]}
        lane = {'matches': {'a': {'status': 'FT', 'home_goals': 2, 'away_goals': 1, 'confidence': {'score': 'confirmed'}}}}
        apply_lane(live, lane, 'N')
        self.assertEqual((live['rows'][0]['status'], live['rows'][0]['minute']), ('finished', None))
        self.assertEqual(live['rows'][1]['status'], 'delayed')

class DerivedScore(unittest.TestCase):
    """Owner 2026-12-07 (parent): the score may never be folded minus a shootout, in either direction."""
    def test_a_score_that_is_the_fold_minus_a_shootout_is_refused(self):
        live = {'rows': [row('a', status='live', minute="120'")]}
        lane = {'matches': {'a': {'status': 'FT', 'home_goals': 1, 'away_goals': 0,
                                  'confidence': {'score': 'confirmed'}, 'score_365_folded': {'home': 3, 'away': 2},
                                  'shootout': {'home': 2, 'away': 2}}}}
        apply_lane(live, lane, 'N')
        r = live['rows'][0]
        self.assertIsNone(r['score_home'])
        self.assertFalse(r['score_is_current'])
        self.assertEqual(r['score_refused_derived']['folded'], {'home': 3, 'away': 2})
        self.assertEqual(r['score_refused_derived']['printed_as_score'], {'home': 1, 'away': 0})

    def test_a_score_the_fold_does_not_explain_is_written_as_before(self):
        live = {'rows': [row('a', status='live', minute="30'")]}
        lane = {'matches': {'a': {'status': 'LIVE', 'minute_text': "30'", 'home_goals': 1, 'away_goals': 0,
                                  'confidence': {'score': 'confirmed'}, 'score_365_folded': {'home': 1, 'away': 0}}}}
        apply_lane(live, lane, 'N')
        r = live['rows'][0]
        self.assertEqual((r['score_home'], r['score_away']), (1, 0))
        self.assertNotIn('score_refused_derived', r)


class Shootout(unittest.TestCase):
    """Owner 2026-12-07 (parent): a shootout is a number a source publishes, never one this mirror computes.

    The defect: a match LiveScore had decided 4-3 on kicks was published with a 2-2 shootout, because the number
    came from score_365_folded minus the match score and that difference moved between reads.
    """
    def test_a_shootout_with_no_source_is_refused_and_named(self):
        live = {'rows': [row('a', status='live', minute="120'")]}
        lane = {'matches': {'a': {'status': 'LIVE', 'minute_text': "120'", 'home_goals': 2, 'away_goals': 2,
                                  'confidence': {'score': 'single'},
                                  'shootout': {'home': 2, 'away': 2}}}}
        apply_lane(live, lane, 'N')
        r = live['rows'][0]
        self.assertNotIn('shootout', r)
        self.assertIn('no source', r['shootout_refused'])

    def test_a_published_shootout_decides_the_match(self):
        live = {'rows': [row('a', status='live', minute="120'")]}
        lane = {'matches': {'a': {'status': 'LIVE', 'minute_text': "120'", 'home_goals': 2, 'away_goals': 2,
                                  'confidence': {'score': 'single'},
                                  'shootout': {'home': 3, 'away': 4, 'source': 'livescore/Trp'}}}}
        apply_lane(live, lane, 'N')
        r = live['rows'][0]
        self.assertEqual((r['status'], r['minute']), ('finished', None))
        self.assertEqual(r['shootout'], {'home': 3, 'away': 4, 'source': 'livescore/Trp'})

    def test_a_level_published_shootout_leaves_the_row_as_the_status_left_it(self):
        live = {'rows': [row('a', status='live', minute="120'")]}
        lane = {'matches': {'a': {'status': 'LIVE', 'minute_text': "120'", 'home_goals': 2, 'away_goals': 2,
                                  'confidence': {'score': 'single'},
                                  'shootout': {'home': 2, 'away': 2, 'source': 'livescore/Trp'}}}}
        apply_lane(live, lane, 'N')
        r = live['rows'][0]
        self.assertEqual(r['status'], 'live')
        self.assertEqual(r['shootout']['home'], 2)

    def test_a_folded_number_that_disagrees_is_recorded_and_loses(self):
        live = {'rows': [row('a', status='live', minute="120'")]}
        lane = {'matches': {'a': {'status': 'LIVE', 'minute_text': "120'", 'home_goals': 2, 'away_goals': 2,
                                  'confidence': {'score': 'single'}, 'score_365_folded': {'home': 6, 'away': 5},
                                  'shootout': {'home': 3, 'away': 4, 'source': 'livescore/Trp'}}}}
        apply_lane(live, lane, 'N')
        r = live['rows'][0]
        self.assertEqual(r['shootout'], {'home': 3, 'away': 4, 'source': 'livescore/Trp'})
        self.assertEqual(r['shootout_disagreement']['computed'], {'home': 4, 'away': 3})
        self.assertIn('published shootout', r['shootout_disagreement']['note'])


class PreseedUpcoming(unittest.TestCase):
    """A fixture inside the next hour is appended before kickoff, so the first tick lands on a row that exists.

    Owner 2026-12-08 (parent 04:15Z): the route was only populated from lane ticks, so a fixture entered it 1.4-4.8
    minutes AFTER kickoff (measured at commit level on 2026-12-07) and the centre showed not_started for a match in
    play. The appended row carries no status and no score: the centre derives the state from the kickoff time.
    """

    @staticmethod
    def _ch(key, kickoff, canon=None):
        return {'match_key': key, 'date': kickoff[:10], 'kickoff_utc': kickoff,
                'home_name_ar': 'أ', 'away_name_ar': 'ب', 'competition': 'دوري',
                'canon': canon or 'ys:1|ys:2'}

    def _five_then_one_later(self):
        rows = [self._ch('2026-12-08|11:00|ys:%d|ys:%d' % (i, i + 100), '2026-12-08T11:00:00Z',
                         'ys:%d|ys:%d' % (i, i + 100)) for i in range(1, 6)]
        rows.append(self._ch('2026-12-08|13:00|ys:9|ys:99', '2026-12-08T13:00:00Z', 'ys:9|ys:99'))
        return rows

    def test_fixtures_inside_the_next_hour_are_added_as_not_started_and_with_no_score(self):
        # Owner 2026-12-08 12:56Z: the row used to carry no status at all, and `null` is a value the app's enum does
        # not know, so it draws nothing. A match that has not started is known: not_started.
        live = {'rows': []}
        added = preseed_upcoming(live, '2026-12-08T10:30:00Z', self._five_then_one_later())
        self.assertEqual(added, 5)
        self.assertEqual(len(live['rows']), 5)
        for r in live['rows']:
            self.assertEqual(r['status'], 'not_started')
            self.assertNotIn('score_home', r)
            self.assertEqual(r['state'], 'preseeded_from_channels')
            self.assertEqual(r['kickoff_utc'], '2026-12-08T11:00:00Z')
        self.assertEqual(live['rows'][0]['ys_home_team_id'], 1)

    def test_a_second_call_adds_nothing(self):
        rows = self._five_then_one_later()
        live = {'rows': []}
        self.assertEqual(preseed_upcoming(live, '2026-12-08T10:30:00Z', rows), 5)
        self.assertEqual(preseed_upcoming(live, '2026-12-08T10:31:00Z', rows), 0)
        self.assertEqual(len(live['rows']), 5)

    def test_a_fixture_more_than_an_hour_away_is_not_added(self):
        live = {'rows': []}
        self.assertEqual(preseed_upcoming(live, '2026-12-08T09:00:00Z', self._five_then_one_later()), 0)
        self.assertEqual(live['rows'], [])

    def test_a_fixture_that_kicked_off_minutes_ago_is_added_inside_the_grace_window(self):
        live = {'rows': []}
        self.assertEqual(preseed_upcoming(live, '2026-12-08T11:03:00Z', self._five_then_one_later()), 5)

    def test_a_row_already_in_the_file_is_never_replaced(self):
        rows = self._five_then_one_later()
        live = {'rows': [{'match_key': rows[0]['match_key'], 'status': 'live', 'minute': "12'",
                          'score_home': 1, 'score_away': 0}]}
        self.assertEqual(preseed_upcoming(live, '2026-12-08T10:30:00Z', rows), 4)
        kept = [r for r in live['rows'] if r['match_key'] == rows[0]['match_key']][0]
        self.assertEqual((kept['status'], kept['score_home']), ('live', 1))

    def test_a_channel_row_without_names_is_not_appended(self):
        rows = [self._ch('2026-12-08|11:00|ys:7|ys:8', '2026-12-08T11:00:00Z', 'ys:7|ys:8')]
        rows[0]['home_name_ar'] = None
        rows[0]['home'] = None
        live = {'rows': []}
        self.assertEqual(preseed_upcoming(live, '2026-12-08T10:30:00Z', rows), 0)


class UnfedPreseedIsDropped(unittest.TestCase):
    """Owner 2026-12-08 (parent 13:04Z): a row in a file named live must have a source feeding it.

    The five 11:00Z Iraqi fixtures were pre-seeded from match_channels and the lane carried none of them, so the
    served file showed matches in play with no score, no minute and a read time from before kickoff.
    """

    @staticmethod
    def _fresh(now_iso):
        """A lane document written at the moment of the run: age 0, so the reaper is allowed to judge feeding.

        Parent 2026-12-16 14:36 (Cairo): drop_unfed_preseed refuses to delete a row on a stale or unknown document,
        because silence in a document nobody could read is not evidence that a row went unfed. These tests are about
        the reaper's own rules, so they hand it a document written at the run's own moment. Two of them used to pass
        with no lane at all - and after that change they passed for the wrong reason, which is worse than failing.
        """
        return {'generated_utc': now_iso}

    @staticmethod
    def _row(key, kickoff, **kw):
        r = {'match_key': key, 'kickoff_utc': kickoff, 'state': 'preseeded_from_channels',
             'status': 'not_started', 'minute': None, 'score_home': None, 'score_away': None}
        r.update(kw)
        return r

    def test_a_row_past_kickoff_that_was_never_fed_is_removed(self):
        live = {'rows': [self._row('a', '2026-12-08T11:00:00Z')]}
        self.assertEqual(drop_unfed_preseed(live, '2026-12-08T11:40:00Z', lane=self._fresh('2026-12-08T11:40:00Z')), 1)
        self.assertEqual(live['rows'], [])

    def test_a_row_that_has_a_minute_stays(self):
        live = {'rows': [self._row('a', '2026-12-08T11:00:00Z', minute="37'")]}
        self.assertEqual(drop_unfed_preseed(live, '2026-12-08T11:40:00Z', lane=self._fresh('2026-12-08T11:40:00Z')), 0)
        self.assertEqual(len(live['rows']), 1)

    def test_a_row_that_has_a_score_stays(self):
        live = {'rows': [self._row('a', '2026-12-08T11:00:00Z', score_home=1, score_away=0)]}
        self.assertEqual(drop_unfed_preseed(live, '2026-12-08T11:40:00Z', lane=self._fresh('2026-12-08T11:40:00Z')), 0)

    def test_a_row_still_inside_the_grace_window_stays(self):
        live = {'rows': [self._row('a', '2026-12-08T11:00:00Z')]}
        self.assertEqual(drop_unfed_preseed(live, '2026-12-08T11:05:00Z', lane=self._fresh('2026-12-08T11:05:00Z')), 0)
        self.assertEqual(len(live['rows']), 1)

    def test_a_row_already_published_is_not_removed_for_being_unfed(self):
        """Parent 2026-12-16 14:47 (Cairo): a row already in the file stays as it is.

        Measured on run 49799837491 at 12:46Z: the reaper removed two published 10:00Z preseeded rows a fresh lane
        never fed, the content guard refused the commit with missing_rows 2, and the lane could not publish at all.
        A row with no new reading is not a row that was withdrawn.
        """
        live = {'rows': [self._row('a', '2026-12-08T11:00:00Z')]}
        dropped = drop_unfed_preseed(live, '2026-12-08T11:40:00Z',
                                     lane=self._fresh('2026-12-08T11:40:00Z'), published_keys={'a'})
        self.assertEqual(dropped, 0)
        self.assertEqual(len(live['rows']), 1)

    def test_a_row_this_run_preseeded_and_nothing_fed_is_still_not_published(self):
        live = {'rows': [self._row('b', '2026-12-08T11:00:00Z')]}
        dropped = drop_unfed_preseed(live, '2026-12-08T11:40:00Z',
                                     lane=self._fresh('2026-12-08T11:40:00Z'), published_keys={'a'})
        self.assertEqual(dropped, 1)
        self.assertEqual(live['rows'], [])

    def test_no_document_at_all_is_not_a_verdict_on_feeding(self):
        """Absence of measurement is not measurement of absence: with no lane document the reaper drops nothing.

        Parent 2026-12-16 14:05 (Cairo). Measured on origin/main: two preseeded rows at 10:00Z were removed at 124
        minutes past kickoff by a run whose lane document was 13,564 s old, because silence in that document was read
        as silence in the rows.
        """
        live = {'rows': [self._row('a', '2026-12-08T11:00:00Z')]}
        self.assertEqual(drop_unfed_preseed(live, '2026-12-08T11:40:00Z'), 0)
        self.assertEqual(len(live['rows']), 1)

    def test_a_row_of_another_state_is_never_dropped_here(self):
        live = {'rows': [self._row('a', '2026-12-08T11:00:00Z', state='single_source_filgoal_only')]}
        self.assertEqual(drop_unfed_preseed(live, '2026-12-08T11:40:00Z', lane=self._fresh('2026-12-08T11:40:00Z')), 0)


if __name__ == '__main__': unittest.main()


class ResolveNames(unittest.TestCase):
    def test_fill(self):
        from scripts.live_from_lane import resolve_goal_names
        lane = {'matches': {'k': {'events': [
            {'type': 'goal', 'minute': 8, 'player': None, 'id': '365/1'},
            {'type': 'goal', 'minute': 30, 'player': 'Arabic', 'id': '365/1'}]}}}
        game = {'members': [[{'id': 5, 'name': 'Cunha'}], {'id': 6, 'name': 'Bruno'}],
                'events': [{'eventType': {'id': 1}, 'gameTime': 8, 'playerId': 5, 'extraPlayers': [6]}]}
        n = resolve_goal_names(lane, fetch=lambda g: game, sleep=0)
        e = lane['matches']['k']['events']
        self.assertEqual(n, 1)
        self.assertEqual((e[0]['player'], e[0]['assist_name']), ('Cunha', 'Bruno'))
        self.assertEqual(e[1]['player'], 'Arabic')


class VoidAndMinusOne(unittest.TestCase):
    """Owner 2026-12-07 (gate): a postponed fixture was mirrored as FT with -1 goals, and match_live folded the -1
    into its score. The mirror is the last writer before the file is served, so it refuses both."""

    def test_postponed_text_beats_the_folded_ft(self):
        from scripts.live_from_lane import sanitise_lane, apply_lane
        lane = {'matches': {'a': {'status': 'FT', 'status_text': 'Postponed',
                                  'home_goals': -1, 'away_goals': -1,
                                  'score_365_folded': {'home': -1, 'away': -1, 'note': 'raw'},
                                  'confidence': {'score': 'single'}}}}
        self.assertEqual(sanitise_lane(lane), 4)          # two goal counts and the two folded values
        m = lane['matches']['a']
        self.assertEqual(m['status'], 'POSTPONED')
        self.assertIsNone(m['home_goals'])
        self.assertIsNone(m['score_365_folded']['home'])
        self.assertEqual(len(m['score_refused']), 2)
        self.assertNotIn('score_rejected', m)
        live = {'rows': [{'match_key': 'a', 'status': 'live', 'minute': "12'", 'score_home': None, 'score_away': None}]}
        apply_lane(live, lane, 'N')
        self.assertEqual(live['rows'][0]['status'], 'postponed')
        self.assertIsNone(live['rows'][0]['score_home'])
        self.assertFalse(live['rows'][0]['score_is_current'])

    def test_a_real_score_still_lands(self):
        from scripts.live_from_lane import sanitise_lane, apply_lane
        lane = {'matches': {'a': {'status': 'FT', 'status_text': 'Ended', 'home_goals': 2, 'away_goals': 0,
                                  'confidence': {'score': 'confirmed'}}}}
        self.assertEqual(sanitise_lane(lane), 0)
        live = {'rows': [{'match_key': 'a', 'status': 'live', 'minute': None, 'score_home': None, 'score_away': None}]}
        apply_lane(live, lane, 'N')
        self.assertEqual((live['rows'][0]['status'], live['rows'][0]['score_home']), ('finished', 2))

    def test_sanitise_is_idempotent(self):
        from scripts.live_from_lane import sanitise_lane
        lane = {'matches': {'a': {'status': 'FT', 'status_text': 'Postponed', 'home_goals': -1, 'away_goals': -1}}}
        sanitise_lane(lane)
        self.assertEqual(sanitise_lane(lane), 0)


class HalfTimeMarker(unittest.TestCase):
    """The lane reports a status, not an event, so the end of the first half is derived here and says so.

    Owner 2026-12-07 (parent): the live feed carries goals and penalties only, and status_text has no half-time
    value, so nothing could announce the end of the first half. The marker is recorded from the status turning HT,
    carries no source minute and no source text, and must not multiply when the same status is re-read.
    """

    def lane(self, status):
        return {'generated_utc': '2026-12-07T15:00:00Z',
                'matches': {'a': {'status': status, 'minute_text': "45'", 'home_goals': 1, 'away_goals': 0,
                                  'confidence': {'score': 'single'}, 'status_source': '365scores'}}}

    def test_the_status_turning_ht_records_a_derived_marker(self):
        live = {'rows': [row('a', status='live', minute="45'")]}
        apply_lane(live, self.lane('HT'), '2026-12-07T15:00:05Z')
        r = live['rows'][0]
        # half time is a state, not a minute: `minute` stays a number field and `minute_text` carries the word
        self.assertIsNone(r['minute'])
        self.assertEqual(r['minute_text'], 'HT')
        marks = [m for m in r.get('derived_markers') or [] if m['type'] == 'half_time']
        self.assertEqual(len(marks), 1)
        m = marks[0]
        self.assertEqual(m['derived_from'], 'status_change')
        self.assertIsNone(m['source_minute'], 'a derived marker must not carry a minute no source gave')
        self.assertIsNone(m['source_text'])
        self.assertEqual(m['source_status'], 'HT')

    def test_a_reread_of_the_same_status_does_not_add_a_second_marker(self):
        live = {'rows': [row('a', status='live', minute="45'")]}
        apply_lane(live, self.lane('HT'), '2026-12-07T15:00:05Z')
        apply_lane(live, self.lane('HT'), '2026-12-07T15:01:05Z')
        marks = [m for m in live['rows'][0]['derived_markers'] if m['type'] == 'half_time']
        self.assertEqual(len(marks), 1)

    def test_a_row_that_jumps_straight_to_ht_still_gets_the_marker(self):
        # the mirror missed the first half (a delayed row, or a row the lane only just started carrying). The lane
        # says HT now, so the half did end: the marker records that, and it still carries no source minute.
        live = {'rows': [row('a', status='delayed')]}
        apply_lane(live, self.lane('HT'), '2026-12-07T15:00:05Z')
        marks = [m for m in live['rows'][0].get('derived_markers') or [] if m['type'] == 'half_time']
        self.assertEqual(len(marks), 1)
        self.assertIsNone(marks[0]['source_minute'])


class ReadAtMovesWithTheRow(unittest.TestCase):
    """A row the mirror changed carries the time it was read, not the time of the last read that changed nothing."""

    def test_a_changed_row_takes_the_current_read_time(self):
        live = {'rows': [row('a', read_at_utc='2026-12-07T16:01:00Z')]}
        lane = {'generated_utc': 'Z', 'matches': {'a': {'status': 'FT', 'home_goals': 2, 'away_goals': 2,
                                                        'confidence': {'score': 'single'}}}}
        apply_lane(live, lane, '2026-12-07T17:51:00Z')
        self.assertEqual(live['rows'][0].get('read_at_utc'), '2026-12-07T17:51:00Z')

    def test_a_row_the_lane_does_not_carry_keeps_its_read_time(self):
        live = {'rows': [row('a', status='finished', minute=None, score_home=2, score_away=2,
                             read_at_utc='2026-12-07T16:01:00Z')]}
        apply_lane(live, {'generated_utc': 'Z', 'matches': {}}, '2026-12-07T17:51:00Z')
        self.assertEqual(live['rows'][0].get('read_at_utc'), '2026-12-07T16:01:00Z')


class DelayedIsAState(unittest.TestCase):
    """The lane says `delayed`; the row must say scheduled + the word.

    Nine fixtures carried status 'delayed' with status_text 'Delayed' and this mirror had no mapping for the word,
    so the row lost its state instead of carrying it. "Scheduled, later than announced" is information; a null is
    not. resolve_status stays as it is: it answers a kickoff that has passed with no result, which is a different
    question from a status word the lane did state.
    """

    def test_a_delayed_tick_schedules_the_row_and_keeps_the_word(self):
        live = {'rows': [row('a', status=None, minute=None)]}
        lane = {'generated_utc': 'Z', 'matches': {'a': {'status': 'delayed', 'status_text': 'Delayed',
                                                        'home_goals': 0, 'away_goals': 0,
                                                        'confidence': {'score': 'none', 'baseline': 'schedule'}}}}
        apply_lane(live, lane, '2026-12-07T18:44:00Z')
        r = live['rows'][0]
        self.assertEqual(r.get('status'), 'scheduled')
        self.assertEqual(r.get('status_note'), 'delayed')
        self.assertIsNone(r.get('minute'))
        self.assertIsNone(r.get('score_home'))
        # no match page was read for this row, so its read time does not move: a row that was never read stays
        # null rather than taking the mirror's clock, because a read time that moves without a read describes
        # something other than itself.
        self.assertIsNone(r.get('read_at_utc'))

    def test_a_delayed_tick_never_writes_a_score_of_zero_zero(self):
        # the lane prints 0-0 with confidence 'none' for a fixture that has not kicked off; that is not a score
        live = {'rows': [row('a', status=None, minute=None)]}
        lane = {'generated_utc': 'Z', 'matches': {'a': {'status': 'delayed', 'home_goals': 0, 'away_goals': 0,
                                                        'confidence': {'score': 'none', 'baseline': 'schedule'}}}}
        apply_lane(live, lane, 'N')
        self.assertIsNone(live['rows'][0].get('score_home'))

    def test_an_unmapped_status_word_still_leaves_the_row_without_a_status(self):
        # the mapping is for the word the source actually used, not a blanket default for any unknown word
        live = {'rows': [row('a', status=None, minute=None)]}
        apply_lane(live, {'generated_utc': 'Z', 'matches': {'a': {'status': 'SOMETHING_NEW'}}}, 'N')
        self.assertIsNone(live['rows'][0].get('status'))

    def test_an_appended_delayed_row_carries_the_state_and_not_the_no_mapping_note(self):
        # 2026-12-13: the fixture is 74 minutes late, not 299. `delayed` maps to `scheduled` only while the word
        # can still be true - past DELAYED_MAX_MINUTES (180) the row says `unknown` with `delayed_window_passed`,
        # which is the owner's rule of 2026-12-13 and has its own file
        # (tests/test_a_delayed_row_stops_claiming_delayed.py). This test is about the state the row carries
        # instead of a "no mapping" note, so it uses a row inside that window; the 13:45 kickoff it used to carry
        # made it assert the rule that rule replaced.
        from live_from_lane import append_missing
        import datetime as _dt
        now = '2026-12-07T18:44:00Z'
        # the kickoff is measured from `now`, not written down: a fixed pair of stamps ages into a different test
        # every hour (a lane test with a hard-coded 2026-12-13|12:00 key failed at 15:08 because the row had become
        # 188 minutes old). This one asks about a fixture 74 minutes late - inside DELAYED_MAX_MINUTES - for ever.
        key = ((_dt.datetime.strptime(now, '%Y-%m-%dT%H:%M:%SZ') - _dt.timedelta(minutes=74))
               .strftime('%Y-%m-%d|%H:%M') + '|ys:102141|ys:176352')
        live = {'rows': []}
        lane = {'generated_utc': '2026-12-07T18:44:00Z',
                'matches': {key: {'status': 'delayed', 'status_text': 'Delayed',
                                                        'home_goals': 0, 'away_goals': 0, 'seen_by': [],
                                                        'confidence': {'score': 'none'}}}}
        chrows = [{'match_key': key, 'home_name_ar': 'الأهلي', 'away_name_ar': 'الزمالك', 'competition': 'الدوري'}]
        self.assertEqual(append_missing(live, lane, now, chrows), 1)
        apply_lane(live, lane, now)
        r = live['rows'][0]
        self.assertEqual(r.get('status'), 'scheduled')
        self.assertEqual(r.get('status_note'), 'delayed')
        self.assertNotIn('no mapping', r.get('note') or '')


class AStartedMatchCarriesItsScore(unittest.TestCase):
    """Owner 2026-12-07 (parent 20:52): a live card with no result is the complaint the day was about.

    'none' in the lane's confidence means the two sources did not agree on the number, not that the number is
    absent. A match that has kicked off carries the score the lane prints, with the label that says how sure it is;
    a fixture that has not kicked off still carries no score at all.
    """

    def test_a_live_tick_with_an_uncorroborated_score_is_written(self):
        live = {'rows': [row('a', status='live', minute="61'")]}
        lane = {'generated_utc': 'Z', 'matches': {'a': {'status': 'LIVE', 'home_goals': 1, 'away_goals': 1,
                                                        'confidence': {'score': 'none'},
                                                        'status_source': '365scores'}}}
        apply_lane(live, lane, 'N')
        r = live['rows'][0]
        self.assertEqual((r.get('score_home'), r.get('score_away')), (1, 1))
        self.assertEqual(r['score']['source'], 'live-lane/365scores')
        self.assertEqual(r['score']['confidence'], 'none')

    def test_a_finished_tick_with_an_uncorroborated_score_is_written(self):
        live = {'rows': [row('a', status='live', minute="90+2'")]}
        lane = {'generated_utc': 'Z', 'matches': {'a': {'status': 'FT', 'home_goals': 2, 'away_goals': 1,
                                                        'confidence': {'score': 'none'},
                                                        'status_source': '365scores'}}}
        apply_lane(live, lane, 'N')
        r = live['rows'][0]
        self.assertEqual((r.get('status'), r.get('score_home'), r.get('score_away')), ('finished', 2, 1))

    def test_a_delayed_tick_still_writes_no_score(self):
        live = {'rows': [row('a', status=None, minute=None)]}
        lane = {'generated_utc': 'Z', 'matches': {'a': {'status': 'delayed', 'home_goals': 0, 'away_goals': 0,
                                                        'confidence': {'score': 'none'}}}}
        apply_lane(live, lane, 'N')
        r = live['rows'][0]
        self.assertEqual(r.get('status'), 'scheduled')
        self.assertIsNone(r.get('score_home'))
        self.assertIsNone(r.get('score'))


class APostponedTickIsNotDropped(unittest.TestCase):
    """Owner 2026-12-07 (parent): the day a tick belongs to was read off the key's prefix. A postponed fixture is
    keyed `postponed|ys:HOME|ys:AWAY`, which names no date, so a postponed row coming from the lane could never be
    appended - it was not a wrong date, it was no row at all. The day is a fact on the row."""

    def setUp(self):
        from live_from_lane import append_missing
        self.append = append_missing

    def test_the_rows_own_date_puts_the_tick_in_todays_file(self):
        live = {'rows': []}
        lane = {'generated_utc': '2026-12-07T20:00:00Z',
                'matches': {'postponed|ys:7866|ys:207873': {'status': 'POSTPONED', 'stale': False}}}
        channels = [{'match_key': 'postponed|ys:7866|ys:207873', 'date': '2026-12-07',
                     'canon': 'postponed|ys:7866|ys:207873', 'home_name_ar': 'الزمالك', 'away_name_ar': 'الأهلي'}]
        added = self.append(live, lane, '2026-12-07T20:00:00Z', channels)
        self.assertEqual(added, 1)
        self.assertEqual(live['rows'][0]['match_key'], 'postponed|ys:7866|ys:207873')

    def test_a_tick_with_no_date_anywhere_is_still_skipped(self):
        live = {'rows': []}
        lane = {'generated_utc': '2026-12-07T20:00:00Z',
                'matches': {'postponed|ys:7866|ys:207873': {'status': 'POSTPONED', 'stale': False}}}
        channels = [{'match_key': 'postponed|ys:7866|ys:207873',
                     'canon': 'postponed|ys:7866|ys:207873', 'home_name_ar': 'الزمالك', 'away_name_ar': 'الأهلي'}]
        self.assertEqual(self.append(live, lane, '2026-12-07T20:00:00Z', channels), 0)

    def test_a_normal_key_still_lands_by_its_prefix(self):
        live = {'rows': []}
        lane = {'generated_utc': '2026-12-07T20:00:00Z',
                'matches': {'2026-12-07|19:00|ys:1|ys:2': {'status': 'LIVE', 'stale': False}}}
        channels = [{'match_key': '2026-12-07|19:00|ys:1|ys:2', 'date': '2026-12-07',
                     'canon': '2026-12-07T19:00:00|ys:1|ys:2', 'home_name_ar': 'أ', 'away_name_ar': 'ب'}]
        self.assertEqual(self.append(live, lane, '2026-12-07T20:00:00Z', channels), 1)


class PausedLaneT(unittest.TestCase):
    """Owner 2026-12-08: a paused lane used to leave the previous snapshot on disk, still saying paused=false and
    age_s=1 from its last tick. The served file then described a lane that had stopped hours earlier as running."""

    def _run(self, lane, previous):
        import json, sys as _sys
        import live_from_lane as L
        # every fixture directory this helper makes is removed when the test ends - the
        # helper runs once per test and the suite's temp-dir count is a ceiling, not a suggestion.
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        with open(os.path.join(d, 'live_ticks.json'), 'w', encoding='utf8') as f:
            json.dump(previous, f)
        inp = os.path.join(d, 'lane.json')
        with open(inp, 'w', encoding='utf8') as f:
            json.dump(lane, f)
        argv = _sys.argv[:]
        _sys.argv = ['live_from_lane.py', '--input', inp, '--root', d]
        try:
            rc = L.main()
        finally:
            _sys.argv = argv
        with open(os.path.join(d, 'live_ticks.json'), encoding='utf8') as f:
            return rc, json.load(f)

    def test_a_paused_lane_publishes_a_paused_snapshot(self):
        previous = {'schema': 1, 'paused': False, 'age_s': 1, 'stale_ms': 1102,
                    'generated_utc': '2026-12-07T23:13:46.630Z', 'matches': {'a': {'status': 'FT'}}}
        lane = {'schema': 1, 'paused': True, 'generated_utc': '2026-12-07T23:13:46.630Z',
                'matches': {'a': {'status': 'FT'}}}
        rc, got = self._run(lane, previous)
        self.assertEqual(rc, RC_PAUSED)
        self.assertTrue(got['paused'])
        self.assertNotEqual(got['generated_utc'], '2026-12-07T23:13:46.630Z')
        self.assertIn('a', got['matches'])
        self.assertTrue(got.get('updated_at') or got.get('updated'))

    def test_an_empty_lane_leaves_the_file_exactly_as_it_was(self):
        previous = {'schema': 1, 'paused': False, 'generated_utc': '2026-12-07T23:13:46.630Z', 'matches': {}}
        rc, got = self._run({'schema': 1, 'paused': True, 'matches': {}}, previous)
        self.assertEqual(rc, RC_PAUSED)
        self.assertEqual(got, previous)


class RowGuardUnit(unittest.TestCase):
    """scripts/lane_guard.py - the two row rules, on their own."""

    def setUp(self):
        import lane_guard
        self.G = lane_guard

    def test_identical_content_is_the_same_row_whatever_the_provenance_says(self):
        prev = {'status': 'FT', 'score_home': 1, 'score_away': 1, 'status_source': 'live_job', 'served_from': 'repo',
                'read_at_utc': '2026-12-09T05:00:00Z'}
        new = {'status': 'FT', 'score_home': 1, 'score_away': 1, 'status_source': '365scores', 'served_from': 'live',
               'read_at_utc': '2026-12-09T05:00:00Z'}
        kept, note = self.G.guard_row(prev, new)
        self.assertEqual(self.G.content(kept), self.G.content(prev))
        self.assertEqual(note['held'], 'identical_content')
        # The row is no longer returned untouched: it says on itself that it was held (see TheHeldRowSaysSoOnItself).
        self.assertEqual(kept['lane_guard']['held'], 'identical_content')

    def test_a_real_score_change_is_not_held(self):
        prev = {'status': 'LIVE', 'score_home': 0, 'score_away': 0, 'status_source': 'schedule'}
        new = {'status': 'LIVE', 'score_home': 1, 'score_away': 0, 'status_source': 'schedule'}
        kept, note = self.G.guard_row(prev, new)
        self.assertIsNone(note)
        self.assertEqual(kept['score_home'], 1)

    def test_a_terminal_status_is_not_reopened_by_the_schedule(self):
        prev = {'status': 'FT', 'minute': None, 'status_source': 'live_job'}
        new = {'status': 'LIVE', 'minute': 67, 'minute_text': "67'", 'minute_at': 'T', 'status_source': 'schedule'}
        kept, note = self.G.guard_row(prev, new)
        self.assertEqual(kept['status'], 'FT')
        self.assertIsNone(kept.get('minute'))
        self.assertNotIn('minute_text', kept)
        self.assertIn('held FT', kept['status_guard'])
        self.assertEqual(note['held'], 'terminal_reopened')

    def test_postponed_and_cancelled_are_terminal_too(self):
        for st in ('POSTPONED', 'CANCELLED'):
            kept, note = self.G.guard_row({'status': st}, {'status': 'LIVE', 'status_source': 'schedule'})
            self.assertEqual(kept['status'], st, st)
            self.assertIsNotNone(note, st)

    def test_a_live_source_may_reopen_a_finished_match(self):
        kept, note = self.G.guard_row({'status': 'FT'}, {'status': 'LIVE', 'status_source': '365scores'})
        self.assertIsNone(note)
        self.assertEqual(kept['status'], 'LIVE')

    def test_a_live_row_is_never_held(self):
        kept, note = self.G.guard_row({'status': 'LIVE', 'score_home': 0}, {'status': 'LIVE', 'score_home': 1,
                                                                            'status_source': 'schedule'})
        self.assertIsNone(note)
        self.assertEqual(kept['score_home'], 1)

    def test_guard_map_reports_every_held_row_with_its_key(self):
        prev = {'a': {'status': 'FT'}, 'b': {'status': 'FT'}, 'c': {'status': 'LIVE', 'score_home': 0}}
        new = {'a': {'status': 'LIVE', 'status_source': 'schedule'},
               'b': {'status': 'FT'},
               'c': {'status': 'LIVE', 'score_home': 2, 'status_source': 'schedule'},
               'd': {'status': 'NS'}}
        rows, notes = self.G.guard_map(prev, new)
        self.assertEqual(sorted(n['key'] for n in notes), ['a', 'b'])
        self.assertEqual(rows['a']['status'], 'FT')
        self.assertEqual(rows['c']['score_home'], 2)
        self.assertEqual(rows['d']['status'], 'NS')


class RowGuardPublish(unittest.TestCase):
    """The rules where the damage happened: the mirror replacing the published file."""

    def _publish(self, previous, lane, now=None):
        import json
        import live_from_lane as L
        # removed when the test ends, for the same reason as PausedLaneT._run above.
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        p = os.path.join(d, 'live_ticks.json')
        with open(p, 'w', encoding='utf8') as f:
            json.dump(previous, f)
        out = L.publish_lane(d, json.loads(json.dumps(lane)), now=now)
        with open(p, encoding='utf8') as f:
            return out, json.load(f)

    def _prev(self, row):
        return {'schema': 1, 'generated_utc': '2026-12-09T00:01:06.674Z', 'served_at_utc': '2026-12-09T00:01:06Z',
                'served_from': 'repo', 'paused': True, 'lane_state': 'paused',
                'matches': {'2026-12-08|20:00|ys:10260|ys:178475': row}}

    def test_b876363de_cannot_happen_again(self):
        """00:01:16Z: live_job had the row FT, the worker said LIVE from the schedule, and the file took the worker."""
        prev = self._prev({'status': 'FT', 'minute': None, 'score_home': 1, 'score_away': 1,
                           'status_source': 'live_job', 'served_from': 'repo'})
        lane = {'schema': 1, 'paused': True, 'generated_utc': '2026-12-09T00:05:00Z', 'served_from': 'live',
                'matches': {'2026-12-08|20:00|ys:10260|ys:178475': {
                    'status': 'LIVE', 'minute': 67, 'minute_text': "67'", 'score_home': 1, 'score_away': 1,
                    'status_source': 'schedule', 'served_from': 'live'}}}
        _, got = self._publish(prev, lane)
        row = got['matches']['2026-12-08|20:00|ys:10260|ys:178475']
        self.assertEqual(row['status'], 'FT')
        self.assertIsNone(row.get('minute'))
        self.assertIn('held FT', row['status_guard'])

    def test_a_provenance_only_change_does_not_touch_the_row(self):
        """The 30 FT -> FT rows of b876363de: same content, different writer. The file must not move at all."""
        import copy, datetime as dt
        key = '2026-12-08|20:00|ys:10260|ys:178475'
        prev = self._prev({'status': 'FT', 'score_home': 1, 'score_away': 1,
                           'status_source': 'live_job', 'served_from': 'repo'})
        _, first = self._publish(prev, copy.deepcopy(prev))
        lane = copy.deepcopy(first)
        lane['generated_utc'] = '2026-12-09T00:05:00Z'
        lane['served_from'] = 'live'
        lane['matches'][key]['status_source'] = '365scores'
        lane['matches'][key]['served_from'] = 'live'
        _, got = self._publish(first, lane, now=dt.datetime.now(dt.timezone.utc))
        row = got['matches'][key]
        self.assertEqual(row['status_source'], 'live_job')
        self.assertEqual(row['served_from'], 'repo')
        self.assertEqual(got['guard'][0]['held'], 'identical_content')
        self.assertEqual(got['guard'][0]['key'], key)

    def test_a_real_live_source_still_reopens_the_row(self):
        prev = self._prev({'status': 'FT', 'score_home': 1, 'score_away': 1, 'status_source': 'live_job'})
        lane = {'schema': 1, 'paused': False, 'generated_utc': '2026-12-09T00:05:00Z', 'served_from': 'live',
                'matches': {'2026-12-08|20:00|ys:10260|ys:178475': {
                    'status': 'LIVE', 'minute': 12, 'score_home': 2, 'score_away': 1,
                    'status_source': '365scores', 'served_from': 'live'}}}
        _, got = self._publish(prev, lane)
        row = got['matches']['2026-12-08|20:00|ys:10260|ys:178475']
        self.assertEqual(row['status'], 'LIVE')
        self.assertEqual(row['score_home'], 2)
        self.assertNotIn('status_guard', row)


class UnknownSourceIsNotLive(unittest.TestCase):
    def test_an_unknown_source_cannot_reopen_a_finished_match(self):
        """Owner 2026-12-09 (parent 05:26Z): 'nobody said why' is not a live source."""
        import lane_guard as G
        kept, note = G.guard_row({'status': 'FT'}, {'status': 'LIVE'})
        self.assertEqual(kept['status'], 'FT')
        self.assertEqual(note['held'], 'terminal_reopened')
        self.assertEqual(note['new_source'], None)


class ReadStampVsContentStamp(unittest.TestCase):
    """Owner 2026-12-09 (parent 05:26Z): build_match_center refuses a build whose newest row read is older than the
    file it replaces (_as_of = score.as_of or read_at_utc). A row that re-stamped its read only when its value moved
    made every rebuild look older than the published centre - 12 refused runs from 02:52Z. The read stamp now moves
    every cycle; the content stamp and the file's updated_at move only when the content does."""

    def _live(self):
        return {'updated_at': 'T0',
                'rows': [{'match_key': 'k1', 'status': 'live', 'minute': "60'", 'score_home': 1, 'score_away': 0,
                          'score': {'home': 1, 'away': 0, 'source': 'live-lane/365scores', 'as_of': 'T0'},
                          'score_as_of_utc': 'T0', 'read_at_utc': 'T0'}]}

    def _lane(self):
        return {'generated_utc': 'G1', 'matches': {'k1': {'status': 'LIVE', 'minute_text': "60'", 'home_goals': 1,
                                                          'away_goals': 0, 'confidence': {'score': 'single'},
                                                          'status_source': '365scores'}}}

    def test_a_row_read_again_moves_its_read_stamp_only(self):
        import live_from_lane as L
        live, lane = self._live(), self._lane()
        L.apply_lane(live, lane, 'T1')
        row = live['rows'][0]
        self.assertEqual((row['read_at_utc'], row['changed_at_utc']), ('T1', 'T1'))
        self.assertEqual(live['last_read_utc'], 'T1')
        self.assertEqual(L.apply_lane(live, lane, 'T2'), 0)
        row = live['rows'][0]
        self.assertEqual(row['read_at_utc'], 'T2')
        self.assertEqual(row['changed_at_utc'], 'T1')
        self.assertEqual(live['last_read_utc'], 'T2')
        self.assertEqual(row['score']['as_of'], 'T2')

    def test_updated_at_does_not_move_when_only_the_read_moved(self):
        import live_from_lane as L
        live, lane = self._live(), self._lane()
        L.apply_lane(live, lane, 'T1')
        live['updated_at'] = 'T1'
        L.apply_lane(live, lane, 'T2')
        self.assertEqual(live['updated_at'], 'T1')
        self.assertEqual(live['last_read_utc'], 'T2')

    def test_a_real_content_change_still_moves_updated_at(self):
        import live_from_lane as L
        live, lane = self._live(), self._lane()
        L.apply_lane(live, lane, 'T1')
        lane['matches']['k1']['home_goals'] = 2
        live['updated_at'] = 'T1'
        self.assertEqual(L.apply_lane(live, lane, 'T2'), 1)
        self.assertEqual(live['updated_at'], 'T2')
        self.assertEqual(live['rows'][0]['changed_at_utc'], 'T2')

    def test_the_marker_does_not_move_for_a_read_stamp(self):
        import json, os
        from feed_stamp import save_feed
        import lane_guard as G
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        p = os.path.join(d, 'm.json')
        with open(p, 'w', encoding='utf8') as f:
            json.dump({'updated_at': 'OLD', 'rows': [{'read_at_utc': 'T1', 'status': 'live', 'score_home': 1}]}, f)
        changed, stamp = save_feed(p, {'updated_at': 'NEW',
                                       'rows': [{'read_at_utc': 'T2', 'status': 'live', 'score_home': 1}]},
                                   content=G.strip_reads)
        self.assertFalse(changed)
        self.assertEqual(stamp, 'OLD')
        with open(p, encoding='utf8') as f:
            got = json.load(f)
        self.assertEqual(got['updated_at'], 'OLD')
        self.assertEqual(got['rows'][0]['read_at_utc'], 'T2')


class AGoalTheLaneStatesReachesTheRow(unittest.TestCase):
    """2026-12-11 12:23Z: Al-Qadsiah x Al-Fateh live at 1-1, and the outer card drew no scorers.

    The lane carried both goals - minute 27 home 'ماتيو ريتيجي' assisted by 'ناتشو فيرنانديز', minute 40 away
    'مراد باتنا' assisted by 'عبدالعزيز الفواز', each with a photo - and match_live.json had no goals field at all,
    in any of its 438 rows. The row now carries the list in the shape the per-match documents publish.
    """

    TICK = {'status': 'LIVE', 'minute_text': "43'", 'home_goals': 1, 'away_goals': 1,
            'confidence': {'score': 'single'}, 'status_source': '365scores',
            'events': [
                {'seq': 1, 'type': 'goal', 'minute': 27, 'team': 'home', 'player_name': 'ماتيو ريتيجي',
                 'player_photo': 'https://imagecache.365scores.com/image/upload/v36/Athletes/64506',
                 'assist_name': 'ناتشو فيرنانديز', 'state': 'unconfirmed'},
                {'seq': 2, 'type': 'goal', 'minute': 40, 'team': 'away', 'player_name': 'مراد باتنا',
                 'player_photo': 'https://imagecache.365scores.com/image/upload/v22/Athletes/54099',
                 'assist_name': 'عبدالعزيز الفواز', 'state': 'unconfirmed'},
            ]}

    def _apply(self, tick, live_row=None):
        live = {'rows': [live_row or row('a', status='live', minute="39'")]}
        apply_lane(live, {'generated_utc': 'Z', 'matches': {'a': tick}}, 'N')
        return live['rows'][0]

    def test_both_goals_arrive_with_minute_side_name_assist_and_photo(self):
        g = self._apply(self.TICK)['goals']
        self.assertEqual([(x['minute'], x['team'], x['player_ar'], x['assist_ar']) for x in g],
                         [(27, 'home', 'ماتيو ريتيجي', 'ناتشو فيرنانديز'),
                          (40, 'away', 'مراد باتنا', 'عبدالعزيز الفواز')])
        self.assertTrue(g[0]['player_photo'].endswith('/Athletes/64506'))
        # 2026-12-12 (parent): `state` no longer rides a goal that is not cancelled - it is the one value a reader
        # acts on - and `name_missing_reason` is always present, null here because the name is there.
        self.assertNotIn('state', g[1])
        self.assertIsNone(g[1]['name_missing_reason'])

    def test_the_shape_is_the_one_the_details_documents_publish(self):
        g = self._apply(self.TICK)['goals'][0]
        # one shape, widened on purpose (parent 2026-12-11): a name field says which script it is written in, on
        # every goal row, so a reader never has to guess from the field's name. The set stays single and exact -
        # this is the guard that stops a second shape appearing on a second screen.
        self.assertEqual(sorted(g), ['assist_ar', 'assist_script', 'minute', 'name_missing_reason', 'player_ar',
                                     'player_photo', 'player_script', 'source', 'source_urls', 'team', 'type'])
        self.assertEqual((g['type'], g['source_urls']), ('goal', []))

    def test_an_empty_event_list_is_a_list_and_not_a_gap(self):
        r = self._apply({'status': 'LIVE', 'home_goals': 0, 'away_goals': 0, 'confidence': {'score': 'single'},
                         'status_source': '365scores', 'events': []})
        self.assertEqual(r['goals'], [])
        self.assertNotIn('goals_absent', r)

    def test_no_event_list_is_recorded_as_a_gap_and_does_not_erase_an_earlier_list(self):
        first = self._apply(self.TICK)
        self.assertEqual(len(first['goals']), 2)
        r = self._apply({'status': 'LIVE', 'home_goals': 1, 'away_goals': 1, 'confidence': {'score': 'single'},
                         'status_source': '365scores'}, live_row=first)
        self.assertEqual(len(r['goals']), 2)          # the lane not saying is not the match having none
        self.assertIn('no events list', r['goals_absent'])

    def test_a_goal_with_no_minute_or_no_side_is_not_published_at_minute_zero(self):
        r = self._apply({'status': 'LIVE', 'home_goals': 1, 'away_goals': 0, 'confidence': {'score': 'single'},
                         'status_source': '365scores',
                         'events': [{'type': 'goal', 'minute': None, 'team': 'home', 'player_name': 'X'},
                                    {'type': 'goal', 'minute': 12, 'team': None, 'player_name': 'Y'},
                                    {'type': 'goal', 'minute': 30, 'team': 'away', 'player_name': 'Z'}]})
        self.assertEqual([(x['minute'], x['team']) for x in r['goals']], [(30, 'away')])

    def test_a_goal_the_lane_did_not_name_is_still_a_goal(self):
        g = self._apply({'status': 'LIVE', 'home_goals': 1, 'away_goals': 0, 'confidence': {'score': 'single'},
                         'status_source': '365scores',
                         'events': [{'type': 'goal', 'minute': 61, 'team': 'home', 'player_name': None}]})['goals']
        self.assertEqual(len(g), 1)
        self.assertIsNone(g[0]['player_ar'])

    def test_a_card_or_a_substitution_is_not_a_goal(self):
        g = self._apply({'status': 'LIVE', 'home_goals': 0, 'away_goals': 0, 'confidence': {'score': 'single'},
                         'status_source': '365scores',
                         'events': [{'type': 'yellow_card', 'minute': 20, 'team': 'home'},
                                    {'type': 'substitution', 'minute': 60, 'team': 'away'}]})['goals']
        self.assertEqual(g, [])

    def test_a_new_goal_moves_the_content_stamp(self):
        first = self._apply(self.TICK)
        first['changed_at_utc'] = 'T1'
        tick = dict(self.TICK)
        tick['events'] = self.TICK['events'] + [
            {'seq': 3, 'type': 'goal', 'minute': 51, 'team': 'home', 'player_name': 'ثالث'}]
        tick.update({'home_goals': 2, 'away_goals': 1})
        r = self._apply(tick, live_row=first)
        self.assertEqual(len(r['goals']), 3)
        self.assertEqual(r['changed_at_utc'], 'N')

    def test_a_row_the_lane_does_not_carry_keeps_no_goal_list(self):
        live = {'rows': [row('a', status='live', minute="39'")]}
        apply_lane(live, {'generated_utc': 'Z', 'matches': {'other': self.TICK}}, 'N')
        self.assertNotIn('goals', live['rows'][0])
