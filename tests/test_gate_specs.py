"""Every served file the gate claims to watch has to declare where its rows are.

Owner 2026-12-09 (parent, 17:14): thirty-nine published root files had no `SPECS` entry at all. They were watched
for their stamps by `stamp_scan_results`, which builds an entry from the directory and carries sha and stamps - not
rows - so `records` was zero for them by construction and the count and ratio comparisons never ran. The gate called
them clean while reading no row of them, and the sentence in `stamp_scan_results` said it watched every published
file while it watched their stamps.

These tests are about the reading list, not about the files: a file that leaves `SPECS` leaves the gate's rows with
it, and a file that enters it with no `required` list fails `validate_file` outright (it reads `spec["required"]`).
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'feed_gate'))
import validate_feeds as V  # noqa: E402

# The thirty-nine entries added on 2026-12-09, with the row container each one declares. Named here so a deleted
# entry fails a test instead of quietly taking a file out of the reading list.
STAMPED_FILES = {
    "channel_alias_ar.json": "aliases", "channel_sat_map.json": "channels",
    "combined_match_table.json": "matches", "competition_country.json": "competitions",
    "competition_ids_canonical_map.json": "competitions", "competition_standings_dedup.json": "competitions",
    "cup_panels.json": "competitions", "cup_panels_rendered.json": "panels", "cycle_stamp.json": "lanes",
    "ds_history.json": "days", "family_only_rows.json": "rows", "favorites_fixtures.json": "matches",
    "fixture_layer.json": "rows", "kickoff_map.json": "matches", "league_scorers_ar.json": "competitions",
    "league_table_map.json": "competitions", "lineups_index.json": "matches",
    "match_alerts.json": "alerts", "match_channels.json": "matches", "match_events.json": "matches",
    "match_h2h.json": "fixtures", "match_live.json": "rows", "match_table.json": "tables",
    "match_team_numbers.json": "matches", "mobile_channels.json": "platforms",
    "sat_frequencies.json": "transponders", "schedule_merge_dec4_7.json": "matches", "sources.json": "sources",
    "state.json": "files", "team_blocks_index.json": "teams", "team_canon.json": "teams",
    "team_country.json": "teams", "team_name_map.json": "resolved", "team_stats.json": "matches",
    "ys_365_crosswalk.json": "pairs", "ys_cards.json": "rows", "ys_lineups_history.json": "rows",
    "ys_match_page.json": "pages",
}


class EverySpecDeclaresItsRows(unittest.TestCase):

    def test_every_spec_carries_a_records_key_and_a_required_list(self):
        for name, spec in V.SPECS.items():
            self.assertIn("records", spec, "%s declares no row container" % name)
            self.assertIn("required", spec, "%s declares no required list" % name)
            self.assertIsInstance(spec["required"], list, name)

    def test_the_thirty_eight_stamped_files_are_in_the_reading_list(self):
        # 39 until 2026-12-13, when the owner deleted live_news.json and its lane: no reader in the app, and the
        # file had not been written since 2026-12-12T10:04:24Z. The count goes down with the file.
        self.assertEqual(len(STAMPED_FILES), 38)
        missing = sorted(n for n in STAMPED_FILES if n not in V.SPECS)
        self.assertEqual(missing, [], "these files left the reading list: %s" % ", ".join(missing))

    def test_each_one_declares_the_container_its_rows_are_under(self):
        wrong = {n: V.SPECS[n].get("records") for n, k in STAMPED_FILES.items()
                 if n in V.SPECS and V.SPECS[n].get("records") != k}
        self.assertEqual(wrong, {})


if __name__ == '__main__':
    unittest.main()
