"""Published files that stay in the tree with no writer that runs, and why.

2026-12-10: 27 of the 71 files in manifest.json have no writer a workflow runs. They are kept, not removed: the
worker still serves them and no build reads them, so removing one is a separate decision with its own evidence.
What was missing was the record, and manifest.json cannot hold it - refresh-stats.yml rebuilds that file from
`ls -1 *.json` at commit time as a flat list of names, so any annotation written there is gone on the next commit
and any reader that expects a list of strings breaks on an object.

Four states, and they are not the same state:
  none     no write site in the repo at all. A stale copy of something written elsewhere, or an input.
  manual   a write site exists in a manual script and no workflow runs that script.
  not-run  the builder is in the repo and no workflow runs it.
  hidden   the worker hides it on purpose: it has no reader the worker could measure, and no producer has run
           since a recorded date. The file stays in the tree and comes back to the served set when both exist.
  retired_input
           the producer is retired and the file is still READ - a live script opens it as its input. "No writer"
           does not mean "no use": removing it would break the script that reads it, so the record says which
           script reads it and since when it has had no producer. The file stays on disk and is never deleted.

This table is read, not regenerated. file_manifest_guard.py uses it so that a worker which stops serving one of
these cannot fail a lane that protects nothing; publish_integrity.py uses it so a file with no writer is reported
as a fact about the tree rather than as a stalled lane.
"""

# file -> (state, why). The reason is written for the next reader, not for a log line.
ARCHIVED = {
    'combined_table_supplement.json': ('none', 'no write site in the repo: nothing opens it for writing. Read as an input by combined_table_build.py.'),
    'competition_country.json': ('none', 'no write site in the repo. Read by build_match_h2h_ar.py and the competition tables build.'),
    'crests_extra.json': ('none', 'no write site in the repo. Read by add_crests_to_channels.py.'),
    'cup_panels.json': ('none', 'no write site in the repo: it is an input to build_cup_panels.py, whose output is cup_panels_rendered.json.'),
    'cycle_decisions.json': ('none', 'written outside the repo: pub_api.py uploads /downloads/cycle_decisions.json from the publishing box.'),
    'ds_cards.json': ('none', 'no write site in the repo, and 0 rows. Unchanged since 2026-11-28.'),
    'ds_history.json': ('none', 'no write site in the repo, and 0 rows. Unchanged since 2026-11-28.'),
    'ds_tables.json': ('none', 'no write site in the repo, and 0 rows. Unchanged since 2026-11-28.'),
    'family_only_rows.json': ('none', 'no write site for the root file. data/family_only_rows.json is the input other scripts read.'),
    'leagues.json': ('none', 'no write site in the repo, and 0 rows. Unchanged since 2026-11-30.'),
    'mobile_channels.json': ('none', 'curated by hand: build_sat_data.py says so at the top of the file, and no code writes it.'),
    'pair_overlay.json': ('none', 'no write site in the repo, and 0 rows. Unchanged since 2026-12-04.'),
    # 2026-12-12 (parent): the worker does not serve it and the launcher does not fetch it - prayer times are
    # computed on the device from the selected location (PrayerPlaces/PrayerLocation). build_prayer_times.py writes
    # the file, so it is not a file with no writer; it is a file with no reader over the network. The app's route
    # table lists match_center, match_stats, team_crests, live_ticks, live_digest, news, player_names_ar and
    # channels_frequencies, and this is not one of them. A reader added later is caught by the guard that every
    # published file has one.
    'prayer_times.json': ('none', 'the launcher computes prayer times on the device from the selected location; '
                                  'no reader fetches this file, and the worker does not serve it.'),
    'pair_overlay_v10_sources.json': ('none', 'no write site in the repo, and 0 rows. Unchanged since 2026-12-03.'),
    'pair_overlay_v4_delta.json': ('none', 'no write site in the repo, and 0 rows. Unchanged since 2026-12-03.'),
    'pair_overlay_v6_state.json': ('none', 'no write site in the repo, and 0 rows. Unchanged since 2026-12-03.'),
    'schedule_merge_dec4_7.json': ('none', 'no write site for the root file: pipeline/build_merge.py writes into out/, not here.'),
    'team_country.json': ('none', 'no write site in the repo.'),
    'team_stats.json': ('none', 'no write site in the repo: build_player_stats.py names it in a docstring and never writes it.'),
    'ys_lineups_history.json': ('none', 'no write site in the repo.'),
    # 2026-12-11 (parent): `ys_match_page.json` used to be recorded here as `none` - no write site in the repo -
    # and the writer landed on 2026-12-10 in `d2c0f4e93`: `.github/workflows/read-ys-match-pages.yml` runs
    # `scripts/read_ys_match_pages.py` every 12 hours, 2.5 seconds between pages, and stops on 403 or 429. The
    # table holds files with no writer that runs, so the file is no longer one of them and the record leaves with
    # it. It mattered: `file_manifest_guard` and `publish_integrity` read this table, so a stale `none` here
    # reported a live lane as a file nothing writes.
    'ys_names.json': ('none', 'no write site in the repo: it is read remotely from raw.githubusercontent, not rebuilt here.'),
    # 2026-12-10: the file moved to data/combined_match_table.json; the record keeps the name it was archived
    # under, because a record is history, not a current path.
    'combined_match_table.json': ('manual', 'only writer is the manual script combined_table_build.py, and no workflow runs it. Moved to data/combined_match_table.json on 2026-12-10.'),
    'competition_ids_canonical_map.json': ('manual', 'only writer is the manual script build_competition_ids_map.py, and no workflow runs it.'),
    'crests_by_id.json': ('manual', 'only writer is the manual script apply_alias_ids.py, and no workflow runs it.'),
    'frequencies.json': ('manual', 'only writer is the manual script fix_frequencies_from_verified.py, and no workflow runs it. publish_integrity.py documents the same gap.'),
    'team_canon.json': ('manual', 'only writer is the manual script build_canon.py, and no workflow runs it.'),
    'ys_365_crosswalk.json': ('not-run', 'the builder build_ys_365_crosswalk.py exists in the repo and no workflow runs it.'),
    # 2026-12-12 (parent): a guard that fails because a file is unpublished by decision is a guard that is wrong.
    # The worker hides this one in `__LV_HIDDEN` (added 2026-12-11 after measuring the app: the name appears only in
    # doc comments in Published.kt, never as a load() or a URL), and the last write was 2026-12-08T22:17:12Z. Serving
    # it again would hand the app a four-day-old file as if it were current. It comes back when it has a producer and
    # a reader at the same time; the record leaves with it.
    'ys_cards.json': ('hidden', 'the worker hides it by decision (`__LV_HIDDEN`) because no reader was measured on the app - the name appears only in doc comments in Published.kt, never as a load() or a URL. 2026-12-13 (parent): the writer was still running every cycle after that measurement, so `scripts/live_job.py` no longer writes it; the copy in the tree is kept as the record this table exists for. It returns to the served set when a producer and a reader exist together.'),
    # 2026-12-12 (parent): checked the launcher tree - zero references to this name in any .kt, .java or
    # .json file, and no lane writes it any more; its source (live-feed.net/tv-guide) is closed. The app does
    # not read it, so a lane failing because the worker stopped serving it protects nothing.
    # 2026-12-13 (parent): the predicted-XI history the lineups lane writes. It is a build input, not an app file -
    # `merge_predicted_lineups.py` reads it in the same cycle and the screen reads `expected_lineups.json` only, which
    # the owner's own comment on that lane records. Serving it would hand the app a file no screen asks for; leaving
    # it unrecorded made refresh-stats red on every run with `FAIL not served by the worker`.
    'predicted_lineups_history.json': ('hidden', 'the worker does not serve it: it is the input merge_predicted_lineups.py reads in the lineups lane, and the app reads expected_lineups.json. It returns to the served set when a screen asks for it.'),
    # 2026-12-13 (parent): not `hidden`. The app does not read it, but a live script does:
    # build_match_satellite.py:139 opens it as its INPUT (`ms, sf, mc = load("match_satellite.json"), ...`) and :216
    # writes it back. Its producer stopped on 2026-12-11 when the listing page it read was retired (the workflow's
    # own header says so), so the copy in the tree is frozen and is the reference the script still builds from.
    # "No writer" is not "no use": removing the file would break the script, and the script is what feeds
    # match_satellite_verified.json, which the app does read.
    'match_satellite.json': ('retired_input', 'no producer since 2026-12-11 (the workflow says the listing page it '
                                              'read was retired), and build_match_satellite.py still opens it as its '
                                              'input; the frozen copy is the reference. It leaves this table when a '
                                              'producer returns or the script that reads it goes.'),
}


def is_archived(name):
    return name in ARCHIVED


def state(name):
    return ARCHIVED.get(name, (None, None))[0]


def reason(name):
    return ARCHIVED.get(name, (None, None))[1]


def split(missing):
    """(archived, live) - both sorted. `missing` is repo files the worker does not serve."""
    missing = sorted(missing)
    return ([f for f in missing if f in ARCHIVED], [f for f in missing if f not in ARCHIVED])
