"""The expected-lineups builder maps a 365scores game page into the shape the shards read.

Owner 2026-12-07 (parent): nothing in the repo wrote expected_lineups.json, so the day shards published
`unavailable` for most fixtures. The dangerous part of a builder like this is the status word: 365 writes
"مؤكد" for a confirmed XI and "ليس مؤكد" for an expected one, and the second string contains the first, so a
substring test serves a predicted XI as a team sheet. That is pinned here, with the player mapping and the
"no XI is a state, never an empty array" rule.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_expected_lineups as builder  # noqa: E402


def member(pid, pos, status, name="لاعب", athlete=None, shirt=7):
    return {"id": pid, "statusText": status, "position": {"id": pos, "name": "x"},
            "yardFormation": {"line": 1, "fieldPosition": 1}}


def members(*ids):
    return [{"id": i, "athleteId": 100 + i, "name": "لاعب %d" % i, "jerseyNumber": i % 30,
             "imageVersion": 3} for i in ids]


def competitor(name="فريق", cid=10, status="مؤكد", formation="4-2-3-1", rows=None):
    return {"id": cid, "name": name,
            "lineups": {"status": status, "formation": formation, "hasFieldPositions": True,
                        "members": rows if rows is not None else
                        [member(i, 1, "Starting") for i in range(1, 12)]
                        + [member(20, 2, "Substitute"), member(21, 0, "Management")]}}


class Status(unittest.TestCase):
    def test_an_expected_xi_is_not_confirmed(self):
        rows = [member(i, 2, "Starting") for i in range(1, 12)]
        s, how = builder.side(competitor(status="ليس مؤكد", rows=rows), members(*range(1, 12)), None)
        self.assertEqual(s["status"], "predicted")
        self.assertEqual(s["status_label_ar"], "متوقعة")
        self.assertEqual(s["status_source_ar"], "ليس مؤكد")

    def test_a_confirmed_xi_is_confirmed(self):
        rows = [member(i, 2, "Starting") for i in range(1, 12)]
        s, how = builder.side(competitor(status="مؤكد", rows=rows), members(*range(1, 12)), None)
        self.assertEqual(s["status"], "confirmed")
        self.assertEqual(s["status_label_ar"], "مؤكدة")

    def test_no_starters_is_none_and_never_an_empty_list(self):
        rows = [member(20, 2, "Substitute")]
        s, how = builder.side(competitor(rows=rows), members(20), None)
        self.assertIsNone(s)
        self.assertEqual(how, builder.XI_NOT_PUBLISHED)


class AShortSideIsNotASheet(unittest.TestCase):
    """Owner 2026-12-15 (parent, this lane): a side with fewer than eleven named starters is not a team sheet.

    Measured on a build of 2026-12-15 21:28Z: three sides published as `both` with 3, 5 and 1 starters, two of them
    carrying players with no name in either script. The screen drew a pitch with three men on it under «مؤكدة» and
    said nothing about why. `confirmed` means "we have the eleven"; a short side is an absence, and an absence that
    states its reason is worth more than a claim that reads as a sheet.
    """

    def test_a_short_side_is_not_published_and_says_how_short(self):
        rows = [member(i, 2, "Starting") for i in range(1, 4)]
        s, how = builder.side(competitor(rows=rows), members(*range(1, 4)), None)
        self.assertIsNone(s)
        self.assertEqual(how, 'partial_sheet:3')

    def test_a_complete_eleven_still_publishes(self):
        rows = [member(i, 2, "Starting") for i in range(1, 12)]
        s, how = builder.side(competitor(rows=rows), members(*range(1, 12)), None)
        self.assertEqual(how, builder.XI_PARSED)
        self.assertEqual(len(s['starters']), 11)

    def test_a_player_with_no_name_in_either_script_is_not_printed(self):
        # id 5 is not in the roster, so the builder has no name for him in either script: he cannot be drawn
        rows = [member(i, 2, "Starting") for i in range(1, 12)]
        roster = [m for m in members(*range(1, 12)) if m['id'] != 5]
        s, how = builder.side(competitor(rows=rows), roster, None)
        self.assertIsNone(s, 'ten named men is not an eleven')
        self.assertEqual(how, 'partial_sheet:10')

    def test_the_row_says_which_side_was_short(self):
        state, reason = builder.xi_row_state({'x': 1}, None, builder.XI_PARSED, 'partial_sheet:3')
        self.assertEqual(state, 'one_side')
        self.assertIn('3 من 11', reason)

    def test_a_row_with_no_complete_side_says_the_sheet_was_short(self):
        state, reason = builder.xi_row_state(None, None, 'partial_sheet:3', builder.XI_NOT_PUBLISHED)
        self.assertEqual(state, 'none')
        self.assertIn('3 من 11', reason)

    def test_a_short_side_is_reported_and_the_document_still_publishes(self):
        """Owner 2026-12-15 (parent, this lane): a guard must not stop the publish to prevent one bad row.

        `match_channels.json` stood still for hours behind a check that refused instead of warned. The short side is
        already dropped before this runs, so the guard's job is to say the number, not to hold the file back.
        """
        doc = {'counts': {'partial_sheets': 1, 'sides_confirmed': 10},
               'fixtures': [{'match_key': 'k', 'home': {'status': 'confirmed',
                                                        'starters': [{'name_ar': 'لاعب'}] * 3},
                             'away': None}]}
        self.assertIsNone(builder.report_partial_sheets(doc))

    def test_a_source_that_goes_short_is_named_and_the_file_still_publishes(self):
        """Owner 2026-12-16 (parent 15:44 Cairo): "SystemExit يتشال. نهائيًا."

        The 13:43Z run carried 6 short sides of 10 confirmed ones (60%, over the 25% ceiling) and raised here, so
        `expected_lineups.json` stayed at 09:28:37Z through a kickoff at 14:30Z. A share over ten rows is not a
        source shape, and the short sides are dropped before this runs, so the publish carries nothing it cannot
        draw. The number is said out loud and the document goes out.
        """
        doc = {'counts': {'partial_sheets': 6, 'sides_confirmed': 10}, 'fixtures': []}
        self.assertIsNone(builder.report_partial_sheets(doc))
        self.assertEqual(doc['counts']['partial_sheets'], 6)

    def test_a_document_of_complete_sides_is_silent(self):
        doc = {'counts': {'partial_sheets': 0, 'sides_confirmed': 12},
               'fixtures': [{'match_key': 'k', 'home': {'status': 'confirmed', 'starters': [{}] * 11},
                             'away': None}]}
        self.assertIsNone(builder.report_partial_sheets(doc))


class Players(unittest.TestCase):
    def test_starters_and_bench_are_split_and_management_is_dropped(self):
        rows = ([member(i, 2, "Starting") for i in range(1, 12)]
                + [member(20, 3, "Substitute"), member(21, 0, "Management")])
        s, how = builder.side(competitor(rows=rows), members(*range(1, 12), 20, 21), None)
        self.assertEqual(len(s["starters"]), 11)
        self.assertEqual(len(s["bench"]), 1)
        self.assertNotIn(21, [p["player_id"] for p in s["starters"] + s["bench"]])

    def test_each_player_carries_the_arabic_name_and_a_photo(self):
        rows = [member(i, 2, "Starting") for i in range(1, 12)]
        s, how = builder.side(competitor(rows=rows), members(*range(1, 12)), None)
        p = s["starters"][0]
        self.assertEqual(p["name_ar"], "لاعب 1")
        self.assertEqual(p["name_ar_source"], "365scores")
        self.assertEqual(p["position"], "DF")
        self.assertTrue(p["photo"].startswith("https://imagecache.365scores.com/"))

    def test_first_seen_is_carried_not_refreshed(self):
        rows = [member(i, 2, "Starting") for i in range(1, 12)]
        s, how = builder.side(competitor(rows=rows), members(*range(1, 12)),
                         {"first_seen_utc": "2026-12-01T00:00:00+00:00"})
        self.assertEqual(s["first_seen_utc"], "2026-12-01T00:00:00+00:00")

    def test_the_side_names_its_source_page(self):
        rows = [member(i, 2, "Starting") for i in range(1, 12)]
        s, how = builder.side(competitor(rows=rows), members(*range(1, 12)), None)
        self.assertEqual(s["source"], "365scores")
        self.assertTrue(s["single_source"])


if __name__ == "__main__":
    unittest.main()


class Folding(unittest.TestCase):
    """Folding is a comparison aid, one way, and it never reaches a published name."""

    def test_persian_and_hamza_letters_fold(self):
        self.assertEqual(builder.fold("تراکتورسازي"), builder.fold("تراكتورسازي"))
        self.assertEqual(builder.fold("أحمد"), builder.fold("احمد"))
        self.assertEqual(builder.fold("مكة"), builder.fold("مكه"))

    def test_folding_is_one_way_and_the_input_is_untouched(self):
        name = "تراکتورسازي"
        builder.fold(name)
        self.assertEqual(name, "تراکتورسازي")

    def test_folding_joins_the_convention_pairs_and_leaves_the_rest_alone(self):
        import backfill_scores as b365
        # a kaf written in persian letters is the same club: folding makes the two names identical
        ours, theirs = "تراكتورسازي", "تراکتورسازي"
        self.assertNotEqual(ours, theirs)
        self.assertEqual(builder.fold(ours), builder.fold(theirs))
        self.assertEqual(builder.sim(ours, theirs), 1.0)
        # and folding does not invent a match for a name that is simply a different spelling
        self.assertLess(b365.team_sim("مالاجا", "مالقا"), 0.85)
        self.assertLess(builder.sim("مالاجا", "مالقا"), 0.85)

    def test_a_pair_folding_cannot_reach_stays_below_the_bar(self):
        import backfill_scores as b365
        # ج against غ is a different letter, not a convention: only a recorded alias can join these two
        self.assertLess(builder.sim("جوزتيبي", "غوز تبة"), 0.85)
        self.assertLess(b365.team_sim("جوزتيبي", "غوز تبة"), 0.85)

    def test_a_recorded_alias_is_honoured_and_an_unknown_one_is_not(self):
        self.assertIsNone(builder.alias("لا يوجد"))
        builder.ALIASES["مالقا"] = "مالاجا"
        try:
            self.assertGreater(builder.sim("مالاجا", "مالقا"), 0.9)
        finally:
            builder.ALIASES.pop("مالقا", None)

    def test_the_published_side_keeps_the_spelling_the_source_printed(self):
        rows = [member(i, 2, "Starting") for i in range(1, 12)]
        s, how = builder.side(competitor(name="تراکتورسازي", rows=rows), members(*range(1, 12)), None)
        self.assertEqual(s["team_name_ar"], "تراکتورسازي")


class Aliases(unittest.TestCase):
    """A recorded alias is proof of one club, and a youth side is never merged into a senior one."""

    def test_no_alias_points_at_a_youth_side(self):
        # 365scores prints the senior name for under-17 sides; recording one would merge a youth team into the
        # senior team, which is a wrong club rather than a spelling difference
        bad = [(k, v) for k, v in builder.ALIASES.items() if 'تحت' in str(v)]
        self.assertEqual(bad, [])

    def test_the_refusal_is_written_down_in_the_record(self):
        doc = builder.json.load(open(builder.ALIAS_PATH, encoding='utf-8'))
        self.assertIn('under-17', doc.get('refused_on_purpose') or '')
        self.assertIn('youth', doc.get('refused_on_purpose') or '')


import datetime as dt  # noqa: E402  (used by the conflict tests below)


def game(gid, iso, home, away, comp='الدوري الإسباني'):
    return {'id': gid, 'startTime': iso, 'competitionDisplayName': comp,
            'homeCompetitor': {'id': 1, 'name': home}, 'awayCompetitor': {'id': 2, 'name': away}}


class IdentityIsTheTeamsAndTheDay(unittest.TestCase):
    """Owner 2026-12-08 (parent 12:13): the kickoff is an attribute of a fixture, not part of its identity.

    Rayo Vallecano v Athletic Club read 19:00Z on ys and 20:00Z on 365, both names agreeing perfectly, and the
    fixture resolved to nothing because every rule above this one asks for the minute. One dissenting source took a
    whole match out of the file. These pin the rule that keeps it: the two teams and the day identify the match, the
    minute is recorded as a disagreement, and a second candidate on the day still means no answer.
    """
    row = {'match_key': '2026-12-09|19:00|ys:8370|ys:8315', 'kickoff_utc': '2026-12-09T19:00:00Z',
           'home_ar': 'رايو فاييكانو', 'away_ar': 'أتلتيك بلباو', 'competition_ar': 'الدوري الإسباني'}

    def test_another_minute_on_the_same_day_is_the_same_match(self):
        g, how = builder.resolve(self.row, [game(4750833, '2026-12-09T22:00:00+02:00',
                                                 'رايو فاييكانو', 'أتلتيك بلباو')], {})
        # The rule lives in the shared matcher now (`widened_day`, same Cairo day); the lane's job is to record
        # the difference the decision was made on, and to say on the row that it was decided on a difference.
        self.assertEqual(how, builder.BY_NAMES_SAME_DAY)
        self.assertEqual(g['id'], 4750833)
        self.assertEqual(g['_kickoff_differs'][0], '2026-12-09T19:00:00Z')
        self.assertEqual(g['_kickoff_differs'][1], '2026-12-09T20:00:00Z')

    def test_a_name_under_the_strong_floor_resolves_on_a_unique_pair_on_the_day(self):
        # The source moved these eight fixtures three hours and their names sit at 0.92-0.93, under the strong floor
        # the day rule uses. The pair is unique on the day, so the clock is what is wrong, not the match.
        row = {'match_key': '2026-12-10|20:45|ys:4622|ys:8638', 'kickoff_utc': '2026-12-10T20:45:00Z',
               'home_ar': 'سيليي', 'away_ar': 'أولمبياكوس', 'competition_ar': 'الدوري الأوروبي'}
        g, how = builder.resolve(row, [game(4828660, '2026-12-10T19:45:00+02:00', 'تسيليى', 'أولمبياكوس')], {})
        self.assertEqual(how, builder.BY_NAMES_SAME_DAY)
        self.assertEqual(g['id'], 4828660)
        self.assertEqual(builder.kickoff_mismatch_minutes(g['_kickoff_differs']), -180)

    def test_another_day_is_not_the_same_match(self):
        g, _ = builder.resolve(self.row, [game(1, '2026-12-10T22:00:00+02:00',
                                              'رايو فاييكانو', 'أتلتيك بلباو')], {})
        self.assertIsNone(g)

    def test_two_candidates_on_the_day_are_not_a_choice(self):
        games = [game(1, '2026-12-09T15:00:00+02:00', 'رايو فاييكانو', 'أتلتيك بلباو'),
                 game(2, '2026-12-09T22:00:00+02:00', 'رايو فاييكانو', 'أتلتيك بلباو')]
        g, _ = builder.resolve(self.row, games, {})
        self.assertIsNone(g)

    def test_a_name_that_only_looks_close_is_not_the_match(self):
        g, _ = builder.resolve(self.row, [game(3, '2026-12-09T22:00:00+02:00',
                                               'رايو ماخاذاوندا', 'أتلتيك بلباو')], {})
        self.assertIsNone(g)


class TheConflictIsRecordedOnTheRow(unittest.TestCase):
    """Both times, each with the page it came from and when that page was read."""

    now = dt.datetime(2026, 12, 8, 10, 15, 24, tzinfo=dt.timezone.utc)
    differs = ('2026-12-09T19:00:00Z', '2026-12-09T20:00:00Z', 1.0)

    def test_the_difference_is_a_number_on_the_row(self):
        # Owner 2026-12-09 05:22 Cairo (parent): the difference goes where it can be seen and is never used for
        # display - the app keeps showing the centre's time, and the wrong number stays visible instead of being
        # smoothed over. Positive means the source lists the game later than we do.
        self.assertEqual(builder.kickoff_mismatch_minutes(self.differs), 60)
        self.assertEqual(builder.kickoff_mismatch_minutes(('2026-12-09T20:45:00Z', '2026-12-09T17:45:00Z', 1.0)),
                         -180)
        self.assertIsNone(builder.kickoff_mismatch_minutes(('2026-12-09T20:45:00Z', None, 1.0)))
        self.assertIsNone(builder.kickoff_mismatch_minutes(None))

    def test_ours_keeps_its_own_page_and_theirs_names_the_day_listing(self):
        row = {'kickoff_utc': '2026-12-09T19:00:00Z',
               'kickoff_sources': [{'kind': 'listing_read', 'url': 'https://www.ysscores.com/ar/match_date_to',
                                    'read_at_utc': '2026-12-07T11:47:15Z', 'value_utc': '2026-12-09T19:00:00Z'}]}
        s = builder.kickoff_conflict_sources(row, self.differs, '2026-12-09', self.now)
        self.assertEqual(len(s), 2)
        self.assertEqual(s[0]['url'], 'https://www.ysscores.com/ar/match_date_to')
        self.assertEqual(s[0]['value_utc'], '2026-12-09T19:00:00Z')
        self.assertEqual(s[1]['value_utc'], '2026-12-09T20:00:00Z')
        self.assertIn('09/12/2026', s[1]['url'])
        self.assertEqual(s[1]['read_at_utc'], self.now.isoformat())

    def test_a_row_with_no_record_of_its_own_says_so_instead_of_borrowing_theirs(self):
        s = builder.kickoff_conflict_sources({'kickoff_utc': '2026-12-09T19:00:00Z'}, self.differs,
                                             '2026-12-09', self.now)
        self.assertEqual(s[0]['kind'], 'unrecorded')
        self.assertNotIn('url', s[0])
        self.assertEqual(s[0]['value_utc'], '2026-12-09T19:00:00Z')


class TestReasonClass(unittest.TestCase):
    """The published reason comes from the verdict, not from the matcher's sentence.

    Owner 2026-12-09 (parent 07:32): five fixtures in a competition the day listing does not carry were published as
    `names_disagree_at_kickoff`. The sentence was true of the comparison and false of the world: there were no two
    names to compare, there was no game.
    """

    def test_a_coverage_gap_is_published_as_a_coverage_gap(self):
        self.assertEqual(builder._reason_class('no game at that kickoff with both names matching',
                                               'source_does_not_cover'), 'source_does_not_cover')

    def test_a_verified_pair_is_published_as_a_name_variant(self):
        self.assertEqual(builder._reason_class('no game at that kickoff with both names matching', 'name_variant'),
                         'name_variant_in_listing')

    def test_a_kickoff_disagreement_is_published_as_one(self):
        self.assertEqual(builder._reason_class('no game at that kickoff with both names matching', 'kickoff_disagrees'),
                         'kickoff_disagrees_with_listing')

    def test_an_unclassified_row_says_unclassified_instead_of_borrowing_a_verdict(self):
        # This test used to require `names_disagree_at_kickoff` here, and it was wrong for the
        # reason the class docstring above already gives: the published reason comes from the verdict, not from the
        # matcher's sentence. `unclassified` is the classifier saying it could not place the row - no name was shown
        # to disagree - and the sentence it used to borrow ("no game at that kickoff with both names matching")
        # sends the next reader to compare two club names that were never the problem. The row says what it is.
        self.assertEqual(builder._reason_class('no game at that kickoff with both names matching', 'unclassified'),
                         'unclassified')

    def test_a_row_with_no_verdict_still_gets_a_reason(self):
        self.assertEqual(builder._reason_class('no game within the listing window'), 'no_game_near_kickoff')


if __name__ == '__main__':
    unittest.main()
