"""The day-listing reader creates fixtures from ids, never from a name.

2026-12-07: eleven real men's fixtures over two days existed in no file, because the only creator of
fixtures resolved a club name to a ysscores id and refused the row when the name was ambiguous (النصر,
الأهلي, شاختار). ysscores prints both ids in the listing row, so this reader keys on the page's own ids and
cannot put a fixture on the wrong club.

These tests pin the four things that make that safe:
  1. the clock on that listing is US Pacific, and the conversion is exact (the same fixture reads 11:00 PM on
     the Riyadh page and 12:00 PM here);
  2. a fixture that is already in match_channels is skipped by its id pair, whatever its names;
  3. a row is only written when both clubs already carry a country and its competition is declared, because
     the publish gate fails the whole cycle on either being missing;
  4. the Pacific/Riyadh trap refuses the whole layer instead of appending a fixture three or eleven hours out.
"""
import datetime as dt
import json
import os
import sys
import unittest
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import ys_day_fixtures as Y  # noqa: E402

PAGE = os.path.join(ROOT, "tests", "fixtures", "ys_day_2026-12-08.html")
DAY = dt.date(2026, 12, 8)


ZONE_BLOCK = ('<div class="settings--item-wrap"><div class="title">التوقيت</div>'
              '<div class="settings-item-content"><a href="#" class="settings-link-item timezone">'
              '<h6>منطقتك الزمنية</h6><div class="action"><span>%s</span></div></a></div></div>')


def html(body="", zone="America/Los_Angeles"):
    """A listing in the page's own markup: the settings block that names the zone, then the fixture rows."""
    head = ZONE_BLOCK % zone if zone else ''
    return head + ('<div class="matches-wrapper is-collapsible " id="943230" champ_title="دوري أبطال أوروبا" >'
            '<div class="header"><a href="https://www.ysscores.com/ar/championship/12048/UEFA-Champions-League"'
            ' class="champ-title"></a></div>' + body + '</div>')


def row(home="برشلونة", away="مان سيتي", ids=("8634", "8456"), clock=("12", "00", "م"), status="0",
        mid="6106262"):
    return ('<div class="mb-row-shell"><a href="https://www.ysscores.com/ar/match/%s/x" title="الجولة 6"'
            ' home_name="%s" away_name="%s" match_id="%s" data-status="%s"'
            ' home_link="https://www.ysscores.com/ar/team/%s/Barcelona"'
            ' away_link="https://www.ysscores.com/ar/team/%s/Man-City" class="ajax-match-item mb-row">'
            '<b class="match-date">%s:%s<i class="mb-meridiem">%s</i></b></a></div>'
            % (mid, home, away, mid, status, ids[0], ids[1], clock[0], clock[1], clock[2]))


TEAMS = {"8634": {"country": "إسبانيا", "club": "برشلونة"},
         "8456": {"country": "إنجلترا", "club": "مان سيتي"},
         "101897": {"country": "قطر", "club": "الغرافة"},
         "101918": {"country": "السعودية", "club": "النصر"}}
COMPS = {"دوري أبطال أوروبا": {"kind": "continental"},
         "الدوري الإسباني": {"kind": "national", "country": "إسبانيا"},
         "دوري أبطال آسيا للنخبة": {"kind": "continental"}}
EMPTY_FEED = {"matches": []}


def build(page, feed=None, teams=None, comps=None, aliases=None, side_corrections=None, zone=None):
    url = "https://example.test/match_date_to"
    entry = (DAY, page, url) if zone is None else (DAY, page, url, zone)
    return Y.build([entry],
                   feed if feed is not None else EMPTY_FEED,
                   teams if teams is not None else TEAMS,
                   comps if comps is not None else COMPS,
                   aliases, side_corrections=side_corrections)


class Clock(unittest.TestCase):
    def test_the_clock_is_read_in_the_zone_the_page_names(self):
        # 09:45 AM Pacific is 17:45Z, the published UCL kickoff for 2026-12-08.
        self.assertEqual(Y.kickoff_utc(DAY, ("09", "45", "ص"), 'America/Los_Angeles'),
                         dt.datetime(2026, 12, 8, 17, 45, tzinfo=dt.timezone.utc))
        # the same clock in the zone the page answered with on 2026-12-09 is a different instant
        self.assertEqual(Y.kickoff_utc(DAY, ("09", "45", "ص"), 'Asia/Riyadh'),
                         dt.datetime(2026, 12, 8, 6, 45, tzinfo=dt.timezone.utc))
        # 12:00 PM Pacific is 20:00Z.
        self.assertEqual(Y.kickoff_utc(DAY, ("12", "00", "م"), 'America/Los_Angeles'),
                         dt.datetime(2026, 12, 8, 20, 0, tzinfo=dt.timezone.utc))
        self.assertEqual(Y.kickoff_utc(DAY, ("08", "00", "م"), 'Africa/Cairo'),
                         dt.datetime(2026, 12, 8, 18, 0, tzinfo=dt.timezone.utc))
        # 12:30 AM Pacific is 08:30Z, not 00:30 and not 12:30.
        self.assertEqual(Y.kickoff_utc(DAY, ("12", "30", "ص"), 'America/Los_Angeles'),
                         dt.datetime(2026, 12, 8, 8, 30, tzinfo=dt.timezone.utc))

    def test_the_zone_label_is_read_off_the_page_and_never_assumed(self):
        # the page states the zone it prints; the reader takes that answer and nothing else
        self.assertEqual(Y.listing_zone(html()), 'America/Los_Angeles')
        self.assertEqual(Y.listing_zone(html(zone='Africa/Cairo')), 'Africa/Cairo')
        self.assertIsNone(Y.listing_zone(html(zone=None)))
        self.assertIsNone(Y.listing_zone('<html><body>no settings block</body></html>'))

    def test_a_listing_that_does_not_print_its_zone_publishes_its_matches_with_no_time(self):
        # 2026-12-09: the row that was right at 18:00Z got re-read to 04:00Z by a reader that
        # assumed a zone, so the clock is refused. The fixture is not: it is real, confirmed, and the only thing
        # unknown about it is the hour, so it is published with no time and says why.
        rows, skipped, problems, needs = build(html(zone=None) + row())
        self.assertEqual(problems, [])
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual(r['match_key'], '2026-12-08|NA|ys:8634|ys:8456')
        self.assertIsNone(r['kickoff_utc'])
        self.assertIs(r['kickoff_time_unknown'], True)
        self.assertEqual(r['kickoff_state'], 'not_announced')
        self.assertTrue(r['kickoff_reason_ar'].strip())
        self.assertEqual(r['kickoff_source_kind'], 'no_time')

    def test_a_row_with_no_time_passes_the_merge_that_reads_it(self):
        import fixture_layer_merge as M
        rows, _, _, _ = build(html(zone=None) + row())
        feed = {'matches': []}
        res = M.merge(feed, {'schema': 'fixture-layer/1', 'rows': rows})
        self.assertEqual(res['problems'], [], res['problems'])
        self.assertEqual(res['appended'], 1)
        self.assertIsNone(feed['matches'][0]['kickoff_utc'])
        self.assertIs(feed['matches'][0]['kickoff_time_unknown'], True)

    def test_the_same_clock_in_two_zones_is_two_different_instants(self):
        # 08:00 م is 18:00Z in Cairo and 04:00Z the next day when the same clock is read as Pacific - the ten hours
        # that separated the published 18:00Z from the re-read 04:00Z.
        cairo = Y.kickoff_utc(DAY, ("08", "00", "م"), 'Africa/Cairo')
        pacific = Y.kickoff_utc(DAY, ("08", "00", "م"), 'America/Los_Angeles')
        self.assertEqual(cairo, dt.datetime(2026, 12, 8, 18, 0, tzinfo=dt.timezone.utc))
        self.assertEqual(pacific, dt.datetime(2026, 12, 9, 4, 0, tzinfo=dt.timezone.utc))
        self.assertEqual((pacific - cairo).total_seconds() / 3600.0, 10.0)


class Parse(unittest.TestCase):
    def test_a_saved_page_keeps_every_row_with_its_own_two_ids(self):
        with open(PAGE, encoding="utf-8") as fh:
            rows = Y.parse_day(fh.read())
        self.assertGreaterEqual(len(rows), 10, "the saved page carries two competitions")
        first = rows[0]
        self.assertEqual(first["ids"], ["8478", "10235"])
        self.assertEqual((first["home"], first["away"]), ("فيكينغ", "فاينورد"))
        self.assertEqual(first["comp"], "دوري أبطال أوروبا")
        self.assertTrue(all(r["status"] == "0" for r in rows))

    def test_a_row_with_no_clock_is_not_parsed_into_a_fixture(self):
        page = html(row())
        page = page.replace('<b class="match-date">12:00<i class="mb-meridiem">م</i></b>', "")
        self.assertEqual(Y.parse_day(page), [])


class Build(unittest.TestCase):
    def test_a_new_fixture_is_keyed_on_the_pages_ids_and_carries_no_channel(self):
        rows, skipped, problems, needs = build(html(row()))
        self.assertEqual(problems, [])
        self.assertEqual(len(rows), 1, skipped)
        r = rows[0]
        self.assertEqual(r["match_key"], "2026-12-08|20:00|ys:8634|ys:8456")
        self.assertEqual((r["home_team_id"], r["away_team_id"]), ("8634", "8456"))
        self.assertEqual(r["kickoff_utc"], "2026-12-08T20:00:00Z")
        self.assertEqual(r["kickoff_state"], "single_source")
        self.assertEqual(r["source"]["feed"], "ys_day")
        self.assertNotIn("pairs", r, "a fixture is born without a channel claim")

    def test_a_pair_already_in_match_channels_is_skipped_whatever_its_names(self):
        feed = {"matches": [{"match_key": "2026-12-08|20:00|ys:8634|ys:8456",
                             "home": "برشلونه", "away": "مانشستر سيتي"}]}
        rows, skipped, _, _ = build(html(row(home="برشلونة", away="مان سيتي")), feed=feed)
        self.assertEqual(rows, [])
        self.assertEqual(skipped[0]["code"], "pair_in_channels_same_key")

    def test_a_legacy_key_is_identity_too(self):
        feed = {"matches": [{"match_key": "2026-12-09|20:00|ys:1|ys:2",
                             "legacy_keys": ["2026-12-08|20:00|ys:8634|ys:8456"]}]}
        rows, _, _, _ = build(html(row()), feed=feed)
        self.assertEqual(rows, [])

    def test_a_finished_fixture_is_not_appended(self):
        rows, skipped, _, _ = build(html(row(status="4")))
        self.assertEqual(rows, [])
        self.assertIn("not a fixture that has not started", skipped[0]["reason"])

    def test_a_club_with_no_country_skips_the_row_instead_of_guessing(self):
        rows, skipped, _, needs = build(html(row(ids=("8634", "999999"))))
        self.assertEqual(rows, [])
        self.assertIn("has no country in team_country.json", skipped[0]["reason"])
        self.assertEqual(needs[0]["team_id"], "999999", "the country lane gets a work list, not a count")

    def test_an_undeclared_competition_skips_the_row(self):
        page = html(row()).replace('champ_title="دوري أبطال أوروبا"', 'champ_title="دوري أبطال الخليج"')
        rows, skipped, _, _ = build(page)
        self.assertEqual(rows, [])
        self.assertIn("not declared in competition_country.json", skipped[0]["reason"])

    def test_a_national_competition_refuses_a_club_from_another_country(self):
        page = html(row(ids=("8634", "8456"))).replace('champ_title="دوري أبطال أوروبا"',
                                                       'champ_title="الدوري الإسباني"')
        teams = {"8634": {"country": "إسبانيا"}, "8456": {"country": "إنجلترا"}}
        rows, skipped, _, _ = build(page, teams=teams)
        self.assertEqual(rows, [])
        self.assertIn("إنجلترا", skipped[0]["reason"])

    def test_the_zone_trap_refuses_the_whole_layer(self):
        # the same id pair, but match_channels holds the Riyadh reading of the same fixture
        feed = {"matches": [{"match_key": "2026-12-08|17:00|ys:8634|ys:8456", "kickoff_utc": "2026-12-08T17:00:00Z"}]}
        rows, _, problems, _ = build(html(row()), feed=feed)
        self.assertEqual(rows, [])
        self.assertTrue(problems, "a three-hour disagreement is the zone trap and must refuse the layer")
        self.assertIn("zone trap", problems[0])

    def test_a_moved_kickoff_is_not_corrected_here(self):
        feed = {"matches": [{"match_key": "2026-12-08|19:30|ys:8634|ys:8456", "kickoff_utc": "2026-12-08T19:30:00Z"}]}
        rows, skipped, problems, needs = build(html(row()), feed=feed)
        self.assertEqual((rows, problems), ([], []))
        self.assertEqual(skipped[0]["code"], "pair_in_channels_disagrees")
        self.assertEqual(skipped[0]["gap_hours"], 0.5)
        self.assertFalse(skipped[0]["date_differs"])


class Layer(unittest.TestCase):
    def test_the_written_layer_validates_through_the_merge_that_reads_it(self):
        import fixture_layer_merge as M
        rows, _, _, _ = build(html(row()))
        doc = {"schema": "fixture-layer/1", "rows": rows}
        feed = {"matches": []}
        res = M.merge(feed, doc)
        self.assertEqual(res["problems"], [], res["problems"])
        self.assertEqual(res["appended"], 1)
        self.assertEqual(feed["matches"][0]["match_key"], "2026-12-08|20:00|ys:8634|ys:8456")
        self.assertEqual(feed["matches"][0]["pairs"], [])

    def test_the_layer_names_the_file_it_came_from(self):
        rows, _, _, _ = build(html(row()))
        rows[0]["added_by"] = "pipeline/ys_day_layer.json - the day listing carried this fixture"
        import fixture_layer_merge as M
        feed = {"matches": []}
        M.merge(feed, {"schema": "fixture-layer/1", "rows": rows})
        self.assertIn("ys_day_layer.json", feed["matches"][0]["added_by"])


def comp(title, cid="943230", zone="America/Los_Angeles"):
    head = ZONE_BLOCK % zone if zone else ''
    return head + ('<div class="matches-wrapper is-collapsible " id="%s" champ_title="%s" >'
            '<div class="header"><a href="https://www.ysscores.com/ar/championship/%s/x"'
            ' class="champ-title"></a></div>' % (cid, title, cid))


class Aliases(unittest.TestCase):
    """One round is published under one label. A listing that names the same round
    differently is mapped onto the published label, never declared a second time."""

    def test_a_listing_label_is_mapped_onto_the_published_label(self):
        comps = dict(COMPS, **{"الدوري الإنجليزي | الدرجة الأولى": {"kind": "national", "country": "إنجلترا"}})
        teams = dict(TEAMS, **{"8634": {"country": "إنجلترا", "club": "بلاكبيرن"},
                               "8456": {"country": "إنجلترا", "club": "نوريتش"}})
        page = comp("دوري البطولة الإنجليزية") + row(home="بلاكبيرن", away="نوريتش", clock=("11", "45", "ص"))
        rows, skipped, problems, needs = build(page, teams=teams, comps=comps,
                                               aliases={"دوري البطولة الإنجليزية": "الدوري الإنجليزي | الدرجة الأولى"})
        self.assertEqual(problems, [])
        self.assertEqual(len(rows), 1, skipped)
        self.assertEqual(rows[0]["competition_ar"], "الدوري الإنجليزي | الدرجة الأولى")
        # the label the source printed is kept, so the mapping can be re-checked later
        self.assertEqual(rows[0]["source"]["listing_label"], "دوري البطولة الإنجليزية")

    def test_without_the_alias_the_fixture_is_refused_rather_than_declared_a_second_time(self):
        comps = dict(COMPS, **{"الدوري الإنجليزي | الدرجة الأولى": {"kind": "national", "country": "إنجلترا"}})
        teams = dict(TEAMS, **{"8634": {"country": "إنجلترا", "club": "بلاكبيرن"},
                               "8456": {"country": "إنجلترا", "club": "نوريتش"}})
        page = comp("دوري البطولة الإنجليزية") + row(home="بلاكبيرن", away="نوريتش", clock=("11", "45", "ص"))
        rows, skipped, _, _ = build(page, teams=teams, comps=comps)
        self.assertEqual(rows, [])
        self.assertEqual(skipped[0]["reason"], "competition is not declared in competition_country.json")


class WorkLists(unittest.TestCase):
    def test_a_club_without_a_country_is_skipped_and_named_for_the_country_lane(self):
        page = html(row(home="الشرطة", away="ايست بنغال", ids=("101655", "165184")))
        rows, skipped, problems, needs = build(page)
        self.assertEqual(rows, [])
        self.assertEqual(problems, [])
        self.assertEqual(len(needs), 1)
        self.assertEqual(needs[0]["team_id"], "101655")
        self.assertEqual(needs[0]["club"], "الشرطة")
        self.assertEqual(needs[0]["side"], "home")
        self.assertEqual(needs[0]["fixture"], "2026-12-08|20:00|ys:101655|ys:165184")

    def test_a_national_competition_refuses_a_club_from_another_country(self):
        page = html(row(home="الغرافة", away="النصر", ids=("101897", "101918")))
        comps = dict(COMPS, **{"دوري أبطال أوروبا": {"kind": "national", "country": "إسبانيا"}})
        rows, skipped, _, _ = build(page, comps=comps)
        self.assertEqual(rows, [])
        self.assertIn("is قطر and دوري أبطال أوروبا is declared إسبانيا", skipped[0]["reason"])


class NationalTeams(unittest.TestCase):
    """2026-12-08: in a competition declared sides=national_teams the side is the country. No lookup, no
    invention. A club cup never declares it, so an unresolved club there is still refused."""

    def test_a_national_team_side_needs_no_country_entry(self):
        comps = {"كأس العالم تحت 17 سنة": {"kind": "international", "sides": "national_teams"}}
        page = comp("كأس العالم تحت 17 سنة") + row(home="إسبانيا", away="السنغال", ids=("6585", "1068865"),
                                                    clock=("05", "30", "ص"))
        rows, skipped, problems, needs = build(page, comps=comps)
        self.assertEqual(problems, [])
        self.assertEqual(len(rows), 1, skipped)
        self.assertEqual(rows[0]["country_source"]["home"]["status"], "national_team")
        self.assertEqual(rows[0]["country_source"]["home"]["country"], "إسبانيا")
        self.assertEqual(rows[0]["country_source"]["away"]["country"], "السنغال")
        self.assertEqual(needs, [])

    def test_a_club_cup_without_the_declaration_still_refuses_an_unknown_club(self):
        comps = {"كأس الإنتركونتيننتال للأندية": {"kind": "international"}}
        page = comp("كأس الإنتركونتيننتال للأندية") + row(home="بالميراس", away="تولكا",
                                                          ids=("10283", "6618"), clock=("09", "00", "ص"))
        rows, skipped, _, needs = build(page, comps=comps)
        self.assertEqual(rows, [])
        self.assertEqual(len(needs), 1)
        self.assertEqual(needs[0]["team_id"], "10283")


class Exclusions(unittest.TestCase):
    """2026-12-08: an exclusion is a decision in competition_country.json, counted and named, never dropped."""

    def test_an_undeclared_friendly_is_refused_by_the_declaration_rule_first(self):
        """The exclusion is what names it; without either, the ordinary undeclared rule still refuses it."""
        page = comp("مباراة ودية") + row(home="أمريكا", away="جاميكا", ids=("6713", "5806"), clock=("12", "30", "م"))
        rows, skipped, problems, needs = build(page)
        self.assertEqual(problems, [])
        self.assertEqual(rows, [])
        self.assertIn("competition is not declared", skipped[0]["reason"])

    def test_the_exclusion_list_stops_the_fixture_by_name(self):
        page = comp("مباراة ودية") + row(home="أمريكا", away="جاميكا", ids=("6713", "5806"), clock=("12", "30", "م"))
        rows, skipped, problems, needs = Y.build([(DAY, page, "https://example.test/match_date_to")],
                                                 EMPTY_FEED, TEAMS, COMPS, None,
                                                 {"مباراة ودية": "a friendly is not a competition the launcher lists"})
        self.assertEqual(problems, [])
        self.assertEqual(rows, [])
        self.assertEqual(needs, [])
        self.assertTrue(skipped[0]["reason"].startswith("excluded by competition_country.json:"))
        self.assertIn("friendly", skipped[0]["reason"])


class AnNAKeyedFixtureIsAlreadyInTheFile(unittest.TestCase):
    """2026-12-09: known_pairs skipped `date|NA|` keys, so build() saw the pair as new and appended a
    second row for a fixture match_channels already carries - and the zone-trap guard, which reads this map, never
    saw it."""

    def test_the_pair_is_known_and_holds_no_time(self):
        feed = {"matches": [{"match_key": "2026-12-10|NA|ys:101752|ys:101745", "kickoff_utc": None}]}
        pairs = Y.known_pairs(feed)
        self.assertIn(("101752", "101745"), pairs)
        self.assertIsNone(pairs[("101752", "101745")])

    def test_a_timed_row_still_reports_its_time(self):
        feed = {"matches": [{"match_key": "2026-12-10|18:00|ys:101752|ys:101745",
                             "kickoff_utc": "2026-12-10T18:00:00Z"}]}
        self.assertEqual(Y.known_pairs(feed)[("101752", "101745")], "2026-12-10T18:00:00Z")

    def test_a_legacy_key_is_still_read(self):
        feed = {"matches": [{"match_key": "2026-12-10|18:00|ys:101752|ys:101745",
                             "kickoff_utc": "2026-12-10T18:00:00Z",
                             "legacy_keys": ["2026-12-10|NA|ys:101752|ys:101745"]}]}
        self.assertIn(("101752", "101745"), Y.known_pairs(feed))


if __name__ == "__main__":
    unittest.main()


class RateLimitTest(unittest.TestCase):
    """A 429 is an instruction to slow down, not an empty answer. 2026-12-08."""

    def _opener(self, failures, body=b'{"ok":1}'):
        calls = {'n': 0}

        class Resp(object):
            def read(self):
                return body

        class Opener(object):
            def open(self, req, timeout=None):
                calls['n'] += 1
                if calls['n'] <= failures:
                    raise urllib.error.HTTPError(req.full_url, 429, 'Too Many Requests', {}, None)
                return Resp()

        return Opener(), calls

    def test_a_429_is_retried_rather_than_read_as_an_empty_page(self):
        opener, calls = self._opener(2)
        waits = []
        out = Y.fetch('https://example.invalid/x', opener=opener, sleep=waits.append)
        self.assertEqual(out, '{"ok":1}')
        self.assertEqual(calls['n'], 3, 'two 429s then the answer: three attempts')
        self.assertEqual(waits, [1.5, 3.0], 'the wait grows instead of hammering')

    def test_a_404_is_not_retried(self):
        class Opener(object):
            def __init__(self):
                self.n = 0

            def open(self, req, timeout=None):
                self.n += 1
                raise urllib.error.HTTPError(req.full_url, 404, 'Not Found', {}, None)

        o = Opener()
        with self.assertRaises(urllib.error.HTTPError):
            Y.fetch('https://example.invalid/x', opener=o, sleep=lambda s: None)
        self.assertEqual(o.n, 1, 'a page that is not there is not a rate limit')

    def test_it_gives_up_and_says_so_after_the_last_attempt(self):
        opener, calls = self._opener(99)
        with self.assertRaises(urllib.error.HTTPError):
            Y.fetch('https://example.invalid/x', opener=opener, sleep=lambda s: None)
        self.assertEqual(calls['n'], 4, 'attempts are bounded')

    def test_the_default_pace_is_at_least_two_seconds(self):
        ap = Y.main
        import inspect
        src = inspect.getsource(ap)
        self.assertIn("'--pace'", src)
        self.assertIn('default=2.5', src)


class SideCorrections(unittest.TestCase):
    """A listing row can print the two clubs the wrong way round: the correction file swaps it, once.

    2026-12-08: the River Plate v Rosario row printed River Plate at home while the match
    page puts Rosario Central there. An inverted pair does not just mislabel the fixture, it attributes every
    goal to the wrong team. The correction is declarative data, applied after parse_day(), and it only matches
    the orientation it names - so a listing that prints the pair the right way round is left alone.
    """

    DOC = {"corrections": [{"home_team_id": 8634, "away_team_id": 8456, "date": "2026-12-08", "swap": True,
                            "note_ar": "الاتنين اتقلبوا", "evidence": {"says": "the page names the other side home"}}]}

    def test_a_listed_inversion_is_swapped_and_the_evidence_stays_on_the_row(self):
        rows, skipped, problems, needs = build(html(row()), side_corrections=self.DOC)
        self.assertEqual(problems, [])
        self.assertEqual(len(rows), 1, skipped)
        r = rows[0]
        self.assertEqual(r["match_key"], "2026-12-08|20:00|ys:8456|ys:8634")
        self.assertEqual((r["home_team_id"], r["away_team_id"]), ("8456", "8634"))
        self.assertEqual(r["side_correction"]["swapped_from"], [8634, 8456])
        self.assertEqual(r["side_correction"]["evidence"]["says"], "the page names the other side home")

    def test_a_correction_for_another_day_does_not_fire(self):
        doc = {"corrections": [{"home_team_id": 8634, "away_team_id": 8456, "date": "2026-12-09", "swap": True}]}
        rows, _, _, _ = build(html(row()), side_corrections=doc)
        self.assertEqual(rows[0]["match_key"], "2026-12-08|20:00|ys:8634|ys:8456")
        self.assertNotIn("side_correction", rows[0])

    def test_an_entry_that_does_not_ask_for_a_swap_does_nothing(self):
        doc = {"corrections": [{"home_team_id": 8634, "away_team_id": 8456, "date": "2026-12-08"}]}
        rows, _, _, _ = build(html(row()), side_corrections=doc)
        self.assertEqual(rows[0]["match_key"], "2026-12-08|20:00|ys:8634|ys:8456")

    def test_the_committed_correction_file_names_the_river_plate_row(self):
        with open(os.path.join(ROOT, "data", "side_corrections.json"), encoding="utf-8") as fh:
            doc = json.load(fh)
        entries = {(str(c["home_team_id"]), str(c["away_team_id"]), c["date"]) for c in doc["corrections"]}
        self.assertIn(("10076", "10084", "2026-12-12"), entries)
        self.assertTrue(all(c.get("evidence") for c in doc["corrections"]), "a correction with no evidence is a guess")


class TheLayerIsShiftedByTheOffsetItsOwnRowsAgreeOn(unittest.TestCase):
    """2026-12-10: a whole layer was refused for eleven hours because one row's clock disagreed.

    The trap is a disagreement between two responses - the settings label comes from GET /ar/fixtures and the clocks
    come from POST /ar/match_date_to, which names no zone - so the label cannot be evidence of the clocks' zone. The
    fixtures already in match_channels are. Measured on one box in three minutes: label Asia/Riyadh with Los Angeles
    clocks (11 hours), label America/Los_Angeles with New York clocks (3 hours), and one run where both were Los
    Angeles and all 58 rows agreed.
    """

    def page(self, rows, zone="America/Los_Angeles"):
        return html("".join(rows), zone=zone)

    def rows(self, n, clock=("12", "00", "م"), first=1000):
        return [row(ids=(str(first + i), str(first + 500 + i)), mid=str(7000 + i), clock=clock) for i in range(n)]

    def feed(self, n, kickoff="2026-12-08T17:00:00Z", first=1000):
        return {"matches": [{"match_key": "2026-12-08|17:00|ys:%d|ys:%d" % (first + i, first + 500 + i),
                             "kickoff_utc": kickoff} for i in range(n)]}

    def test_rows_that_share_one_offset_are_shifted(self):
        # 12:00 in Los Angeles is 20:00Z; match_channels holds 17:00Z for the same pairs, so the listing is 3 ahead.
        got = Y.zone_shift([(DAY, self.page(self.rows(6)), "x")], self.feed(6))
        self.assertEqual(got["rows_compared"], 6)
        self.assertEqual(got["mode_hours"], 3)
        self.assertEqual(got["coverage"], 1.0)
        self.assertEqual(got["shift"], 3)

    def test_the_shift_is_what_puts_the_row_on_the_published_kickoff(self):
        # six known pairs carry the offset, and a seventh fixture is new: shifted, it lands on 17:00Z, the time the
        # rest of the layer agrees with. Unshifted the same page is the trap, and it is refused.
        page = self.page(self.rows(7))
        feed = self.feed(6)
        teams = dict(TEAMS)
        teams["1006"] = {"country": "إسبانيا", "club": "فالنسيا"}
        teams["1506"] = {"country": "إنجلترا", "club": "إيفرتون"}
        _, _, problems, _ = build(page, feed=feed, teams=teams, zone="America/Los_Angeles")
        self.assertTrue(problems, "unshifted, the same page is the trap and the layer is refused")
        rows, _, problems, _ = Y.build([(DAY, page, "x", "America/Los_Angeles")], feed, teams, COMPS, shift=3)
        self.assertEqual(problems, [])
        self.assertEqual([r["kickoff_utc"] for r in rows], ["2026-12-08T17:00:00Z"])

    def test_a_layer_that_agrees_needs_no_shift(self):
        got = Y.zone_shift([(DAY, self.page(self.rows(6)), "x")], self.feed(6, kickoff="2026-12-08T20:00:00Z"))
        self.assertEqual((got["mode_hours"], got["coverage"], got["shift"]), (0, 1.0, 0))

    def test_a_majority_that_needs_no_correction_does_not_refuse_the_layer(self):
        """2026-12-19 (parent 00:02, option A): a majority of zero is not a zone trap.

        Measured on the live listing: rows_compared 632, mode_hours 0, rows_agreeing 566, coverage 0.896. There was no
        offset to apply, so the 66 rows that disagreed were individual rows, not a page read in the wrong zone - and
        refusing the layer over them held the whole channels lane (runs 603 and 605 failed on this step, and
        match_channels.json sat at 00:57:19Z). The two cases are kept apart here: this one publishes and names the
        row, and `test_rows_that_do_not_agree_are_refused_rather_than_averaged` still refuses a non-zero majority
        under the same coverage.
        """
        feed = self.feed(6, kickoff="2026-12-08T20:00:00Z")
        feed["matches"] += self.feed(1, kickoff="2026-12-08T17:00:00Z", first=2000)["matches"]
        page = self.page(self.rows(6) + self.rows(1, first=2000))
        got = Y.zone_shift([(DAY, page, "x")], feed)
        self.assertEqual(got["rows_compared"], 7)
        self.assertEqual(got["mode_hours"], 0)
        self.assertEqual(got["coverage"], 0.857)
        self.assertEqual(got["shift"], 0, "no offset is applied when the majority already agrees")
        self.assertEqual(got["minority_rows"], 1)
        self.assertIn("the majority needs no correction", got["why"])

    def test_the_disagreeing_row_is_named_with_both_clocks(self):
        teams = dict(TEAMS)
        teams["2000"] = {"country": "إسبانيا", "club": "فالنسيا"}
        teams["2500"] = {"country": "إنجلترا", "club": "إيفرتون"}
        feed = self.feed(6, kickoff="2026-12-08T20:00:00Z")
        feed["matches"] += self.feed(1, kickoff="2026-12-08T17:00:00Z", first=2000)["matches"]
        page = self.page(self.rows(6) + self.rows(1, first=2000))
        _, skipped, problems, _ = Y.build([(DAY, page, "x", "America/Los_Angeles")], feed, teams, COMPS, shift=0)
        self.assertEqual(problems, [], "a minority may not hold the layer")
        named = [s for s in skipped if s.get("kickoff_disputed")]
        self.assertEqual(len(named), 1)
        self.assertEqual(named[0]["kickoff_listing_utc"], "2026-12-08T20:00:00Z")
        self.assertEqual(named[0]["kickoff_channels_utc"], "2026-12-08T17:00:00Z")
        self.assertEqual(named[0]["disputed_hours"], 3)

    def test_rows_that_do_not_agree_are_refused_rather_than_averaged(self):
        # four rows three hours out, two on the published time: no single offset is true of this layer.
        feed = self.feed(4)
        feed["matches"] += self.feed(2, kickoff="2026-12-08T20:00:00Z", first=2000)["matches"]
        page = self.page(self.rows(4) + self.rows(2, first=2000))
        got = Y.zone_shift([(DAY, page, "x")], feed)
        self.assertEqual(got["rows_compared"], 6)
        self.assertEqual(got["coverage"], 0.667)
        self.assertIsNone(got["shift"])

    def test_too_few_rows_is_not_a_majority(self):
        # one row three hours out is as likely a moved kickoff as a zone trap.
        got = Y.zone_shift([(DAY, self.page(self.rows(3)), "x")], self.feed(3))
        self.assertEqual(got["rows_compared"], 3)
        self.assertIsNone(got["shift"])

    def test_the_written_layer_says_what_it_was_shifted_by(self):
        import tempfile, shutil
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        page_path = os.path.join(tmp, "page.html")
        with open(page_path, "w", encoding="utf-8") as fh:
            fh.write(self.page(self.rows(6)))
        channels = os.path.join(tmp, "channels.json")
        with open(channels, "w", encoding="utf-8") as fh:
            json.dump(self.feed(6), fh)
        teams = os.path.join(tmp, "teams.json")
        with open(teams, "w", encoding="utf-8") as fh:
            json.dump({"teams": {str(1000 + i): {"country": "إسبانيا"} for i in range(12)}}, fh)
        comps = os.path.join(tmp, "comps.json")
        with open(comps, "w", encoding="utf-8") as fh:
            json.dump({"competitions": {"دوري أبطال أوروبا": {"kind": "continental"}}}, fh)
        out = os.path.join(tmp, "layer.json")
        saved = (Y.CHANNELS, Y.TEAM_COUNTRY, Y.COMP_COUNTRY)
        Y.CHANNELS, Y.TEAM_COUNTRY, Y.COMP_COUNTRY = channels, teams, comps
        try:
            rc = Y.main(["--page", page_path, "--day", "2026-12-08", "--out", out])
        finally:
            Y.CHANNELS, Y.TEAM_COUNTRY, Y.COMP_COUNTRY = saved
        self.assertEqual(rc, 0)
        doc = json.load(open(out, encoding="utf-8"))
        self.assertEqual(doc["zone_shift"]["mode_hours"], 3)
        self.assertEqual(doc["zone_shift"]["rows_compared"], 6)
        self.assertEqual(doc["zone_corrected_by"]["hours"], 3)
        self.assertEqual(doc["zone_corrected_by"]["coverage"], 1.0)
        self.assertEqual(doc["zone_corrected_by"]["zone_page_said"], "America/Los_Angeles")

    def test_a_layer_with_no_shift_carries_no_correction(self):
        import tempfile, shutil
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        page_path = os.path.join(tmp, "page.html")
        with open(page_path, "w", encoding="utf-8") as fh:
            fh.write(self.page(self.rows(6)))
        channels = os.path.join(tmp, "channels.json")
        with open(channels, "w", encoding="utf-8") as fh:
            json.dump(self.feed(6, kickoff="2026-12-08T20:00:00Z"), fh)
        teams = os.path.join(tmp, "teams.json")
        with open(teams, "w", encoding="utf-8") as fh:
            json.dump({"teams": {str(1000 + i): {"country": "إسبانيا"} for i in range(12)}}, fh)
        comps = os.path.join(tmp, "comps.json")
        with open(comps, "w", encoding="utf-8") as fh:
            json.dump({"competitions": {"دوري أبطال أوروبا": {"kind": "continental"}}}, fh)
        out = os.path.join(tmp, "layer.json")
        saved = (Y.CHANNELS, Y.TEAM_COUNTRY, Y.COMP_COUNTRY)
        Y.CHANNELS, Y.TEAM_COUNTRY, Y.COMP_COUNTRY = channels, teams, comps
        try:
            rc = Y.main(["--page", page_path, "--day", "2026-12-08", "--out", out])
        finally:
            Y.CHANNELS, Y.TEAM_COUNTRY, Y.COMP_COUNTRY = saved
        self.assertEqual(rc, 0)
        doc = json.load(open(out, encoding="utf-8"))
        self.assertEqual(doc["zone_shift"]["coverage"], 1.0)
        self.assertIsNone(doc["zone_corrected_by"])

    def test_a_refusal_says_which_refusal_it_is(self):
        """2026-12-10: the reason has to name the cause, not "the zone is unclear".

        Two different refusals lead a reader to the same dead end: too few rows to take a majority of, and rows that
        share no single offset. Each says its own thing.
        """
        got = Y.zone_shift([(DAY, self.page(self.rows(3)), "x")], self.feed(3))
        self.assertIsNone(got["shift"])
        self.assertIn("only 3 row(s) could be compared", got["why"])
        self.assertIn("fewer than the 5", got["why"])
        feed = self.feed(4)
        feed["matches"] += self.feed(2, kickoff="2026-12-08T20:00:00Z", first=2000)["matches"]
        page = self.page(self.rows(4) + self.rows(2, first=2000))
        got = Y.zone_shift([(DAY, page, "x")], feed)
        self.assertIsNone(got["shift"])
        self.assertIn("the rows agree on no single offset", got["why"])
        self.assertIn("66.7%", got["why"])

    def test_the_refusal_message_carries_the_reason(self):
        _, _, problems, _ = Y.build([(DAY, self.page(self.rows(3)), "x", "America/Los_Angeles")], self.feed(3),
                                    TEAMS, COMPS, shift=None,
                                    shift_why=Y.zone_shift([(DAY, self.page(self.rows(3)), "x")], self.feed(3))["why"])
        self.assertTrue(problems)
        self.assertIn("fewer than the 5", problems[0])


class DefaultClockTest(unittest.TestCase):
    """A clock the page repeats down its own rows is the page's default, not a kickoff.

    2026-12-10: nine La Liga fixtures reached the centre carrying 14:00Z, all nine from one read of a day page that
    printed `08:00 ص` on every row, and 14:00Z is not one of La Liga's four recorded winter weekend slots. The rule
    belongs where the clock is read: a value never written needs no guard to undo it.
    """

    DAY = dt.date(2027, 1, 10)
    SLOTS = {"الدوري الإسباني": [{"utc": {"13:00", "15:15", "17:30", "20:00"},
                                 "lo": dt.datetime(2026, 10, 25, tzinfo=dt.timezone.utc),
                                 "hi": dt.datetime(2027, 3, 28, tzinfo=dt.timezone.utc)}]}

    def rows(self, n, clock=("08", "00", "ص"), comp="الدوري الإسباني", first=100):
        return [{"ids": [str(first + i), str(first + 100 + i)], "clock": clock, "comp": comp,
                 "home": "h%d" % i, "away": "a%d" % i, "round": "10", "match_id": str(first + i),
                 "status": "not_started"} for i in range(n)]

    def test_a_clock_repeated_down_the_page_and_not_a_slot_is_stripped(self):
        got = Y.default_clock_strips(self.rows(9), self.DAY, "America/Chicago", slots=self.SLOTS,
                                     comps={"الدوري الإسباني": {}})
        self.assertEqual(len(got), 9)
        reason = got[("100", "200")]
        self.assertIn("الدوري الإسباني", reason)
        self.assertIn("9", reason, "the reason says how many matches the page printed that clock on")
        self.assertIn("مش معلن", reason)

    def test_a_shared_clock_that_is_a_recorded_slot_is_kept(self):
        # three o'clock on a Saturday is a round, not a default
        got = Y.default_clock_strips(self.rows(6, clock=("15", "00", "م")), dt.date(2027, 1, 9), "UTC",
                                     slots={"الدوري الإنجليزي": [{"utc": {"15:00"}, "lo": None, "hi": None}]},
                                     comps={"الدوري الإنجليزي": {}})
        self.assertEqual(got, {})

    def test_a_competition_with_no_recorded_slots_is_not_judged(self):
        got = Y.default_clock_strips(self.rows(5), self.DAY, "America/Chicago", slots={},
                                     comps={"الدوري الإسباني": {}})
        self.assertEqual(got, {}, "nothing to compare against, so the page's clock stands")

    def test_a_clock_on_one_row_is_not_a_default(self):
        got = Y.default_clock_strips(self.rows(1), self.DAY, "America/Chicago", slots=self.SLOTS,
                                     comps={"الدوري الإسباني": {}})
        self.assertEqual(got, {})

    def test_a_rule_outside_its_window_does_not_judge_the_day(self):
        got = Y.default_clock_strips(self.rows(9), dt.date(2027, 6, 1), "America/Chicago", slots=self.SLOTS,
                                     comps={"الدوري الإسباني": {}})
        self.assertEqual(got, {}, "the recorded slots are a winter table and say nothing about June")


class ATimeItsCompetitionNeverPlaysAt(unittest.TestCase):
    """2026-12-10 (parent): eight rows published 05:30Z for Bundesliga fixtures - half past six in the morning in
    Germany - because the clock and the zone came from different responses. A derived time its own competition has
    never played at is not a kickoff, and the row says the time is not known instead.
    """

    HOURS = {"الدوري الألماني": ["10:30", "14:30", "16:30", "17:30", "18:30", "19:30"]}

    def ko(self, h, m=0):
        return dt.datetime(2026, 12, 12, h, m, tzinfo=dt.timezone.utc)

    def test_a_time_no_other_match_of_the_competition_plays_at_is_refused(self):
        why = Y.implausible_reason("الدوري الألماني", self.ko(5, 30), self.HOURS)
        self.assertIsNotNone(why)
        self.assertIn("الدوري الألماني", why)
        self.assertIn("مش معلن", why)

    def test_the_real_slot_is_kept(self):
        self.assertIsNone(Y.implausible_reason("الدوري الألماني", self.ko(14, 30), self.HOURS))

    def test_a_competition_with_fewer_than_five_recorded_times_is_not_judged(self):
        thin = {"الدوري الألماني": ["10:30", "14:30"]}
        self.assertIsNone(Y.implausible_reason("الدوري الألماني", self.ko(5, 30), thin))

    def test_an_unknown_competition_is_not_judged(self):
        self.assertIsNone(Y.implausible_reason("دوري مش معروف", self.ko(5, 30), self.HOURS))


class TheZoneIsCheckedAgainstTheSameResponse(unittest.TestCase):
    """2026-12-10 (parent): the day fragment states no zone - no settings block, no per-row timestamp - so a clock
    and its zone can only be tied together by checking one against the other inside the same response. A page whose
    known fixtures all land the same non-zero offset away was read in another zone, and none of its times is a
    kickoff. The check can refuse a time; it never moves one.
    """

    DAY = dt.date(2026, 12, 12)

    def rows(self, n):
        return [{"ids": [str(100 + i), str(200 + i)], "clock": ("08", "30", "ص"), "comp": "الدوري الألماني"}
                for i in range(n)]

    def pairs(self, n, ko="2026-12-12T14:30:00Z"):
        return {(str(100 + i), str(200 + i)): ko for i in range(n)}

    def test_a_page_read_in_the_wrong_zone_is_caught(self):
        gap, checked = Y.page_zone_check(self.rows(3), self.DAY, "Asia/Riyadh", self.pairs(3))
        self.assertEqual(gap, 9, "08:30 in Riyadh is 05:30Z; the centre says 14:30Z - nine hours")
        self.assertEqual(checked, 3)

    def test_the_same_page_in_the_zone_its_clocks_are_printed_in_is_fine(self):
        gap, checked = Y.page_zone_check(self.rows(3), self.DAY, "America/Chicago", self.pairs(3))
        self.assertIsNone(gap)
        self.assertEqual(checked, 3)

    def test_one_known_fixture_is_not_a_check(self):
        gap, checked = Y.page_zone_check(self.rows(3), self.DAY, "Asia/Riyadh", self.pairs(1))
        self.assertIsNone(gap)
        self.assertEqual(checked, 1)

    def test_known_fixtures_that_disagree_among_themselves_are_not_a_single_zone(self):
        pairs = self.pairs(3)
        pairs[("100", "200")] = "2026-12-12T17:30:00Z"
        gap, _ = Y.page_zone_check(self.rows(3), self.DAY, "Asia/Riyadh", pairs)
        self.assertIsNone(gap, "not every known fixture lands the same offset away, so no zone is proved wrong")
