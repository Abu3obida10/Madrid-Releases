"""The lineups export is merged as data: per-fixture ownership, a checked_at that is never inherited, and a
document that says how old its oldest entry is.

Owner 2026-12-07 (parent): the lineups lane reads 365scores and SofaScore in a clone with no credentials, so nothing
it read reached the served index - the served shard said `predicted 4` for a day whose real build said `predicted 10`.
These tests pin the three properties that make the merge safe: only a lane-owned entry replaces anything, a newer
read wins per fixture and an entry with no read time never wins, and a fixture the export does not carry keeps what
the index already had.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import merge_lineups_export as M  # noqa: E402


def write_json(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False)
    return path


def entry(key, source="365scores", checked="2026-12-07T14:25:21+00:00", lt="standard", file=None):
    return {"match_key": key, "lineup_type": lt, "source": source, "checked_at": checked,
            "file": file, "sides": {"home": {"team_id": 1, "starters": [{"player_id": 9}]},
                                    "away": {"team_id": 2, "starters": [{"player_id": 8}]}}}


class Merge(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.files = os.path.join(self.tmp, "export")
        self.lineups = os.path.join(self.tmp, "lineups")
        os.makedirs(self.lineups)
        self.index = {"schema": "lineups-index/1", "matches": {
            "old|key": {"file": "lineups/old.json", "lineup_type": "standard"},
            "bot|key": {"file": "lineups/bot.json", "lineup_type": "standard"}}}
        self.predicted = {"fixtures": []}

    def merge(self, export, write=True):
        return M.merge({"matches": export}, self.index, self.predicted, self.files, self.lineups, write)

    def test_a_lane_entry_replaces_the_entry_for_that_key(self):
        st = self.merge({"old|key": entry("old|key")})
        self.assertEqual(st["merged_index"], 1)
        self.assertEqual(self.index["matches"]["old|key"]["source"], "365scores")
        self.assertEqual(self.index["matches"]["old|key"]["checked_at"], "2026-12-07T14:25:21+00:00")

    def test_an_entry_that_is_not_the_lanes_never_replaces_anything(self):
        st = self.merge({"bot|key": entry("bot|key", source=None)})
        self.assertEqual(st["not_lane_source"], 1)
        self.assertNotIn("source", self.index["matches"]["bot|key"])

    def test_an_older_read_does_not_overwrite_a_newer_one(self):
        self.index["matches"]["old|key"] = {"file": "lineups/old.json", "source": "365scores",
                                            "checked_at": "2026-12-07T15:00:00+00:00"}
        st = self.merge({"old|key": entry("old|key", checked="2026-12-07T14:25:21+00:00")})
        self.assertEqual(st["kept_existing_newer"], 1)
        self.assertEqual(self.index["matches"]["old|key"]["checked_at"], "2026-12-07T15:00:00+00:00")

    def test_a_none_from_the_builder_does_not_beat_another_sources_predicted_sheet(self):
        # 2026-12-08 (lineups lane + parent): the 365-only builder never opens SofaScore, so its `none` is not a
        # newer read of that sheet. It used to win on checked_at alone and drop a sheet nobody had re-read.
        self.predicted = {"fixtures": [{"match_key": "k1", "state": "none",
                                        "checked_at": "2026-12-08T07:15:00+00:00"}]}
        st = self.merge({"k1": entry("k1", source="sofascore", lt="predicted",
                                     checked="2026-12-08T06:03:10+00:00")})
        self.assertEqual(self.predicted["fixtures"][0]["state"], "predicted")
        self.assertEqual(st["predicted_kept_newer"], 0)

    def test_a_none_from_the_builder_does_not_beat_another_sources_confirmed_sheet(self):
        # parent 2026-12-08: the rule protected `predicted` only. A confirmed XI is stronger evidence than a
        # predicted one, so losing it to a `none` from a source that was never read is the same defect, worse.
        self.predicted = {"fixtures": [{"match_key": "k1", "state": "none",
                                        "checked_at": "2026-12-08T07:15:00+00:00"}]}
        st = self.merge({"k1": entry("k1", source="sofascore", lt="standard",
                                     checked="2026-12-08T06:03:10+00:00")})
        self.assertEqual(self.predicted["fixtures"][0]["state"], "confirmed")
        self.assertEqual(st["predicted_kept_newer"], 0)

    def test_an_entry_with_no_read_time_never_wins(self):
        st = self.merge({"old|key": entry("old|key", checked=None)})
        self.assertEqual(st["kept_existing_newer"], 1)
        self.assertNotIn("checked_at", self.index["matches"]["old|key"])

    def test_a_fixture_the_export_does_not_carry_is_left_alone(self):
        self.merge({"old|key": entry("old|key")})
        self.assertEqual(self.index["matches"]["bot|key"], {"file": "lineups/bot.json", "lineup_type": "standard"})

    def test_the_document_says_how_old_its_oldest_entry_is(self):
        self.index["matches"]["bot|key"]["checked_at"] = "2026-12-07T07:53:25+00:00"
        self.merge({"old|key": entry("old|key")})
        self.assertEqual(M.restamp(self.index), "2026-12-07T07:53:25Z")
        self.assertEqual(self.index["entries_without_checked_at"], 0)
        self.assertEqual(self.index["newest_checked_at"], "2026-12-07T14:25:21Z")

    def test_the_counts_are_recomputed_from_the_entries(self):
        self.merge({"old|key": entry("old|key")})
        counts = M.recount(self.index)
        self.assertEqual(counts["matches"], 2)
        self.assertEqual(counts["kept_owned_by_365"], 1)
        self.assertEqual(counts["lineup_standard"], 2)

    def test_a_predicted_entry_also_lands_in_the_predicted_fixtures(self):
        st = self.merge({"old|key": entry("old|key", lt="predicted")})
        self.assertEqual(st["predicted_merged"], 1)
        self.assertEqual(self.predicted["fixtures"][0]["match_key"], "old|key")
        self.assertEqual(self.predicted["fixtures"][0]["checked_at"], "2026-12-07T14:25:21+00:00")

    def test_a_per_match_file_travels_with_its_entry(self):
        write_json(os.path.join(self.files, "lineups", "new.json"),
                   {"home": {"starters": [{"player_id": 1}]}, "away": {"starters": []}})
        st = self.merge({"old|key": entry("old|key", file="lineups/new.json")})
        self.assertEqual(st["files_copied"], 1)
        self.assertTrue(os.path.exists(os.path.join(self.lineups, "new.json")))
        self.assertEqual(st["sheets_before"], 0)
        self.assertEqual(st["sheets_after"], 1)


    def test_a_sheet_the_tree_already_names_is_not_written_under_a_second_name(self):
        # the lane names its file from its own `|HHMM|` fixture key while the document inside is
        # keyed `|HH:MM|`, so one read landed twice - 2026_12_07_1500_... and 2026_12_07_15_00_..., both standard,
        # both 11+11, and only the index's `file` could tell them apart. The name already on disk wins.
        key = "2026-12-07|15:00|ys:1|ys:2"
        write_json(os.path.join(self.lineups, "2026_12_07_15_00_ys_1_ys_2.json"),
                   {"match_key": key, "home": {"starters": [{"player_id": 1}]},
                    "away": {"starters": [{"player_id": 2}]}})
        write_json(os.path.join(self.files, "lineups", "2026_12_07_1500_ys_1_ys_2.json"),
                   {"match_key": key, "home": {"starters": [{"player_id": 1}]},
                    "away": {"starters": [{"player_id": 2}]}})
        st = self.merge({key: entry(key, file="lineups/2026_12_07_1500_ys_1_ys_2.json")})
        self.assertEqual(sorted(f for f in os.listdir(self.lineups) if f.endswith(".json")),
                         ["2026_12_07_15_00_ys_1_ys_2.json"])
        self.assertEqual(st["name_resolved"], 1)
        self.assertEqual(self.index["matches"][key]["file"], "lineups/2026_12_07_15_00_ys_1_ys_2.json")

    def test_a_row_pointing_at_a_file_keeps_its_own_pointer(self):
        key = "2026-12-07|15:00|ys:1|ys:2"
        write_json(os.path.join(self.lineups, "kept.json"),
                   {"match_key": key, "home": {"starters": [{"player_id": 1}]}})
        self.index["matches"][key] = {"file": "lineups/kept.json", "lineup_type": "standard"}
        write_json(os.path.join(self.files, "lineups", "2026_12_07_1500_ys_1_ys_2.json"),
                   {"match_key": key, "home": {"starters": [{"player_id": 1}]}})
        st = self.merge({key: entry(key, file="lineups/2026_12_07_1500_ys_1_ys_2.json")})
        self.assertEqual(self.index["matches"][key]["file"], "lineups/kept.json")
        self.assertEqual(st["name_resolved"], 1)

    def test_a_fixture_nothing_has_named_keeps_the_lane_name(self):
        # renaming files that are already there would orphan them in the other direction
        write_json(os.path.join(self.files, "lineups", "lane.json"), {"home": {"starters": [{"player_id": 1}]}})
        st = self.merge({"new|key": entry("new|key", file="lineups/lane.json")})
        self.assertTrue(os.path.exists(os.path.join(self.lineups, "lane.json")))
        self.assertEqual(st["name_resolved"], 0)

class TheCountersDescribeTheFileTheyAreIn(unittest.TestCase):
    """Owner 2026-12-07 (parent): counts said fixtures: 64 in a file that carried 101, because they were the old
    builder's numbers and the merge never recomputed them. A counter that describes a file it is no longer is the
    same defect as a stamp that lies."""

    def doc(self):
        return {
            'fixtures': [
                # a side publishes only as a complete eleven of named men (owner 2026-12-15), so the one side this
                # fixture carries is a real one; the counters below are about the file, not about a short side
                {'state': 'predicted',
                 'home': {'status': 'predicted', 'bench': [],
                          'starters': [{'name_ar': 'لاعب %d' % i, 'photo': 'p'} for i in range(11)]},
                 'away': {'status': 'predicted', 'starters': [], 'bench': [1, 2]}},
                {'state': 'none', 'home': {'status': None, 'starters': [], 'bench': []},
                 'away': {'status': None, 'starters': [], 'bench': []}},
            ],
            'unmapped': [{'reason': 'no_365_game'}],
            'counts': {'fixtures': 64, 'both_sides': 6},
            'fill': {'starter_slots': 132},
            'oldest_checked_at': '2026-12-06T21:22:18Z',
        }

    def test_every_counter_is_the_file_in_front_of_it(self):
        doc = M.recount_predicted(self.doc())
        self.assertEqual(doc['counts']['fixtures'], 2)
        self.assertEqual(doc['counts']['both_sides'], 0)
        self.assertEqual(doc['counts']['none'], 1)
        self.assertEqual(doc['counts']['by_state'], {'none': 1, 'predicted': 1})
        self.assertEqual(doc['counts']['sides_predicted'], 2)
        self.assertEqual(doc['counts']['unmapped'], 1)
        self.assertEqual(doc['fill']['starter_slots'], 11)
        self.assertEqual(doc['fill']['bench_sides'], 1)
        self.assertEqual(doc['fill']['bench_max'], 2)

    def test_the_counters_the_builder_computes_about_absences_survive_the_merge(self):
        """2026-12-11: `none_waiting` and `competitions` were computed by the builder every cycle and dropped here,
        because this function rebuilds `counts` from the file. They describe the file this write leaves, so they are
        recomputed here with the builder's own functions instead of being lost."""
        doc = self.doc()
        doc['fixtures'][1]['waiting'] = True
        doc['fixtures'][1]['competition_ar'] = 'ليغا'
        doc['fixtures'][1]['game_365_id'] = 12
        doc['fixtures'][0]['competition_ar'] = 'ليغا'
        doc['fixtures'][0]['game_365_id'] = 11
        got = M.recount_predicted(doc)['counts']
        self.assertEqual(got['none_waiting'], {'waiting': 1, 'not_waiting': 0})
        self.assertEqual(got['competitions']['ليغا']['fixtures'], 2)
        self.assertEqual(got['competitions']['ليغا']['mapped'], 2)
        self.assertEqual(got['competitions']['ليغا']['verdict'], 'source_covers_with_xi')

    def test_the_age_of_the_document_is_not_a_count_and_is_left_alone(self):
        doc = M.recount_predicted(self.doc())
        self.assertEqual(doc['oldest_checked_at'], '2026-12-06T21:22:18Z')


class AShortSideNeverReachesTheServedFile(unittest.TestCase):
    """Owner 2026-12-15 (parent, this lane): the builder refuses a short side and this merge runs after it.

    Measured on the served file of 2026-12-15T00:28Z: three sides carried `status: confirmed` with 3, 5 and 1
    starters. The builder now drops them, but a lane export merged afterwards can put one back, and this function
    then rewrote `counts` without the builder's own `partial_sheets` and `by_xi_state` - so the number that would
    have said a side was short never reached the file the app reads.
    """

    def test_a_short_side_is_dropped_and_the_row_says_which_one(self):
        doc = {'fixtures': [{'match_key': 'k1', 'state': 'both',
                             'home': {'status': 'confirmed', 'starters': [{'name_ar': 'لاعب'}] * 3},
                             'away': {'status': 'confirmed', 'starters': [{'name_ar': 'لاعب'}] * 11}}],
               'unmapped': []}
        out = M.recount_predicted(doc)
        row = out['fixtures'][0]
        self.assertIsNone(row['home'])
        self.assertEqual(row['state'], 'one_side')
        self.assertEqual(row['partial_sides'], {'home': 3})
        self.assertIn('3 من 11', row['reason_ar'])
        self.assertEqual(out['counts']['partial_sheets'], 1)

    def test_a_player_with_no_name_in_either_script_is_not_counted_as_eleven(self):
        unnamed = {'name_ar': None, 'name_latin': None}
        doc = {'fixtures': [{'match_key': 'k2', 'state': 'both',
                             'home': {'status': 'confirmed',
                                      'starters': [{'name_ar': 'لاعب'}] * 10 + [unnamed]},
                             'away': {'status': 'confirmed', 'starters': [{'name_ar': 'لاعب'}] * 11}}],
               'unmapped': []}
        out = M.recount_predicted(doc)
        self.assertIsNone(out['fixtures'][0]['home'])
        self.assertEqual(out['counts']['partial_sheets'], 1)

    def test_the_builders_counters_survive_the_rewrite(self):
        doc = {'counts': {'zero_yield': ['دوري'], 'read_zero': 2},
               'fixtures': [{'match_key': 'k3', 'state': 'both',
                             'home': {'status': 'confirmed', 'starters': [{'name_ar': 'لاعب'}] * 11},
                             'away': {'status': 'confirmed', 'starters': [{'name_ar': 'لاعب'}] * 11}}],
               'unmapped': []}
        out = M.recount_predicted(doc)
        self.assertEqual(out['counts']['zero_yield'], ['دوري'])
        self.assertEqual(out['counts']['read_zero'], 2)
        self.assertEqual(out['counts']['partial_sheets'], 0)


class AConfirmedSheetIsNotAnAbsentOne(unittest.TestCase):
    """Owner 2026-12-07 (parent): a `standard` entry is a sheet the source published and confirmed. It lands in
    expected_lineups.json as `confirmed`, it creates the row when there is none, it beats an older predicted row, and
    it is never itself replaced by a prediction. `none` says "no XI published" and saying that about a match with a
    confirmed sheet is a false statement on a served file."""

    def standard(self, key='k1', checked='2026-12-07T20:32:55+00:00'):
        return {'match_key': key, 'lineup_type': 'standard', 'source': '365scores', 'checked_at': checked,
                'file': None, 'status_by_side': {'home': 'confirmed', 'away': 'confirmed'},
                'sides': {'home': {'status': 'confirmed', 'starters': [{'player_id': 1}]},
                          'away': {'status': 'confirmed', 'starters': [{'player_id': 2}]}}}

    def merge(self, fixtures, entries):
        predicted = {'fixtures': fixtures}
        index = {'matches': {}}
        M.merge({'matches': entries, 'generated_at_utc': '2026-12-07T20:32:11Z'}, index, predicted, '/tmp', '/tmp',
                write=False)
        return predicted, index

    def test_a_confirmed_sheet_creates_the_row_when_there_is_none(self):
        predicted, _ = self.merge([], {'k1': self.standard()})
        self.assertEqual(predicted['fixtures'][0]['state'], 'confirmed')
        self.assertEqual(predicted['fixtures'][0]['checked_at'], '2026-12-07T20:32:55+00:00')

    def test_a_confirmed_sheet_replaces_an_older_predicted_row(self):
        old = {'match_key': 'k1', 'state': 'predicted', 'checked_at': '2026-12-07T15:08:16+00:00'}
        predicted, _ = self.merge([old], {'k1': self.standard()})
        self.assertEqual(predicted['fixtures'][0]['state'], 'confirmed')

    def test_a_confirmed_sheet_replaces_a_none_row_from_the_morning(self):
        old = {'match_key': 'k1', 'state': 'none', 'checked_at': '2026-12-07T07:53:25.176593+00:00'}
        predicted, _ = self.merge([old], {'k1': self.standard()})
        self.assertEqual(predicted['fixtures'][0]['state'], 'confirmed')

    def test_a_confirmed_row_is_never_replaced_by_a_newer_prediction(self):
        cur = {'match_key': 'k1', 'state': 'confirmed', 'checked_at': '2026-12-07T19:00:00+00:00'}
        entry = self.standard(checked='2026-12-07T20:32:55+00:00')
        entry['lineup_type'] = 'predicted'
        predicted, _ = self.merge([cur], {'k1': entry})
        self.assertEqual(predicted['fixtures'][0]['state'], 'confirmed')

    def test_a_confirmed_sheet_never_writes_the_word_none(self):
        predicted, _ = self.merge([], {'k1': self.standard()})
        self.assertNotEqual(predicted['fixtures'][0]['state'], 'none')

    def test_the_counters_carry_confirmed_and_add_up(self):
        predicted, _ = self.merge([], {'k1': self.standard()})
        M.recount_predicted(predicted)
        self.assertEqual(predicted['counts']['by_state'].get('confirmed'), 1)
        self.assertEqual(sum(predicted['counts']['by_state'].values()), predicted['counts']['fixtures'])
        self.assertEqual(predicted['counts']['sides_confirmed'], 2)


class ASheetTheSourceNoLongerCarriesIsWithdrawn(unittest.TestCase):
    """Owner 2026-12-09 (parent): "a carried sheet must not stay attached as if it were read."

    The merge only ever added and replaced, so a sheet the lane stopped carrying stayed on the screen for ever: two
    Egyptian fixtures were served as a SofaScore predicted XI read at 00:07Z while the source answered empty at 04:59
    and again live at 07:27. `sources_read` on the row is what separates "the source has no sheet" from "nobody
    looked", and the two tests in the middle of this class are that pair: a 365-only cycle must leave the sheet
    alone, and a cycle that read SofaScore and got nothing must take it away.
    """

    SHEET_AT = '2026-12-09T00:07:25.109Z'

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.files = os.path.join(self.tmp, 'export')
        self.lineups = os.path.join(self.tmp, 'lineups')
        os.makedirs(self.lineups)

    def sheet_index(self, source='sofascore'):
        return {'matches': {'k1': {'lineup_type': 'predicted', 'source': source,
                                   'source_by_side': {'home': source, 'away': source},
                                   'checked_at': self.SHEET_AT}}}

    def predicted(self):
        return {'fixtures': [{'match_key': 'k1', 'state': 'predicted', 'checked_at': self.SHEET_AT,
                              'home': {'starters': [{'player_id': 1}]},
                              'away': {'starters': [{'player_id': 2}]}}]}

    def verdict(self, read=('365scores', 'sofascore'), no_sheet=('365scores', 'sofascore'),
                retired=None, checked='2026-12-09T04:05:09+00:00'):
        e = {'match_key': 'k1', 'checked_at': checked, 'lineup_type': None, 'source': None,
             'sources_read': list(read), 'sources_no_sheet': list(no_sheet),
             'sides': {'home': None, 'away': None}, 'reason_ar': 'التشكيل لم يُنشر بعد'}
        if retired is not None:
            e['sheets_retired'] = retired
        return e

    def merge(self, entry, index=None):
        index = index or self.sheet_index()
        predicted = self.predicted()
        st = M.merge({'matches': {'k1': entry}}, index, predicted, self.files, self.lineups, write=False)
        return st, index, predicted

    def test_a_cycle_that_read_only_365_leaves_the_sofascore_sheet_alone(self):
        st, index, predicted = self.merge(self.verdict(read=['365scores'], no_sheet=['365scores']))
        self.assertIn('k1', index['matches'])
        self.assertEqual(st['sheets_withdrawn'], 0)
        self.assertEqual(predicted['fixtures'][0]['state'], 'predicted')

    def test_a_cycle_that_read_sofascore_and_found_nothing_withdraws_the_sheet(self):
        st, index, predicted = self.merge(self.verdict())
        self.assertNotIn('k1', index['matches'])
        self.assertEqual(st['sheets_withdrawn'], 1)
        self.assertEqual(st['withdrawn'][0]['why'], 'read_no_sheet')
        self.assertEqual(st['withdrawn'][0]['sheet_checked_at'], self.SHEET_AT)
        self.assertEqual(predicted['fixtures'][0]['state'], 'none')

    def test_a_retired_carry_withdraws_the_sheet_without_reading_the_source(self):
        st, index, _ = self.merge(self.verdict(
            read=['365scores'], no_sheet=['365scores'],
            retired=[{'source': 'sofascore', 'why': 'carried_expired', 'age_s': 19620}]))
        self.assertNotIn('k1', index['matches'])
        self.assertEqual(st['withdrawn'][0]['why'], 'carried_expired')

    def test_an_older_verdict_never_withdraws_a_newer_sheet(self):
        st, index, _ = self.merge(self.verdict(checked='2026-12-08T22:00:00+00:00'))
        self.assertIn('k1', index['matches'])
        self.assertEqual(st['sheets_withdrawn'], 0)

    def test_a_sheet_this_lane_does_not_own_is_never_withdrawn(self):
        st, index, _ = self.merge(self.verdict(), index=self.sheet_index(source='fotmob'))
        self.assertIn('k1', index['matches'])
        self.assertEqual(st['sheets_withdrawn'], 0)

    def test_an_entry_that_already_says_none_is_not_withdrawn(self):
        # 19 of the served entries carry source 365scores and lineup_type none: they own no sheet, so a `none` row
        # saying the same thing withdraws nothing and must not delete the entry.
        index = {'matches': {'k1': {'lineup_type': 'none', 'source': '365scores',
                                    'checked_at': self.SHEET_AT}}}
        st, index, _ = self.merge(self.verdict(), index=index)
        self.assertIn('k1', index['matches'])
        self.assertEqual(st['sheets_withdrawn'], 0)

    def test_a_row_that_still_carries_a_sheet_replaces_and_never_withdraws(self):
        e = self.verdict()
        e['lineup_type'] = 'predicted'
        e['source'] = '365scores'
        e['sides'] = {'home': {'starters': [{'player_id': 3}]}, 'away': None}
        st, index, _ = self.merge(e)
        self.assertEqual(st['sheets_withdrawn'], 0)
        self.assertEqual(index['matches']['k1']['source'], '365scores')

class TheMergedRowCarriesTheRowsThisFileReads(unittest.TestCase):
    """The export's own `rows` is not what lands in the served file: the merge prints them, like the builder does.

    2026-12-10: the served file carried 2 sides of `2026-12-09|19:00|ys:8370|ys:8315` as
    `{position, label_ar, count, from, to}` on every cycle. The builder had corrected those sides, and this merge -
    which replaces the whole fixture row with the export's - put the old shape back. `LineupsSection` reads `count`
    and nothing else, and a row it cannot read empties the whole list, so the shape is not cosmetic.
    """

    OLD_SHAPE = [
        {'position': 'GK', 'label_ar': 'حارس مرمى', 'count': 1, 'from': 0, 'to': 1},
        {'position': 'DF', 'label_ar': 'الدفاع', 'count': 4, 'from': 1, 'to': 5},
        {'position': 'MF', 'label_ar': 'الوسط', 'count': 2, 'from': 5, 'to': 7},
        {'position': 'MF', 'label_ar': 'الوسط', 'count': 3, 'from': 7, 'to': 10},
        {'position': 'FW', 'label_ar': 'الهجوم', 'count': 1, 'from': 10, 'to': 11},
    ]

    def a_side(self, rows=None, pitch=True):
        ys = [0] + [25] * 4 + [50] * 2 + [75] * 3 + [100]
        starters = [{'player_id': i, 'name_latin': 'p%d' % i, 'position': 'GK' if i == 0 else 'DF',
                     'x': 50, 'y': ys[i] if pitch else None} for i in range(11)]
        side = {'team_id': 1, 'formation': '4-2-3-1', 'source': '365scores', 'has_field_positions': pitch,
                'starters': starters}
        if rows is not None:
            side['rows'] = list(rows)
            side['rows_source'] = 'export'
        return side

    def an_entry(self, home):
        return {'match_key': '2026-12-09|19:00|ys:8370|ys:8315', 'source': '365scores',
                'checked_at': '2026-12-08T05:51:24+00:00', 'sides': {'home': home}}

    def test_an_old_shape_side_comes_out_as_counts(self):
        out = M.fixture_entry(self.an_entry(self.a_side(self.OLD_SHAPE)))
        self.assertEqual(out['home']['rows'],
                         [{'count': 1}, {'count': 4}, {'count': 2}, {'count': 3}, {'count': 1}])

    def test_every_row_is_only_a_count(self):
        out = M.fixture_entry(self.an_entry(self.a_side(self.OLD_SHAPE)))
        for row in out['home']['rows']:
            self.assertEqual(list(row), ['count'])

    def test_a_side_with_no_pitch_gets_null_not_the_export_rows(self):
        # a partition nothing can re-derive is the shape of an older cycle, not a fact about this one
        out = M.fixture_entry(self.an_entry(self.a_side(self.OLD_SHAPE, pitch=False)))
        self.assertIn('rows', out['home'])
        self.assertIsNone(out['home']['rows'])
