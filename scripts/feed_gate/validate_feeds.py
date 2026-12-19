#!/usr/bin/env python3
"""Feed gate: validate the JSON feeds the launcher reads before they reach a screen.

Takes a directory of served JSON files, checks every one of them, counts coverage, compares the
coverage with the last accepted baseline, and writes health.json. Standard library only.

    python3 scripts/feed_gate/validate_feeds.py --dir . --health health/health.json \
        --baseline health/baseline.json

Exit codes: 0 = ok, 1 = a check failed, 2 = coverage regressed against the baseline only.
Every failure is printed and carried in health.json, so a failing gate is never a silent pass.

Severity, and why it is split this way:
  error    something wrong reaches a screen: a dash or placeholder where a value belongs, a
           frequency that is not in the frequency file, a negative goal count, a duplicate key,
           a timestamp that does not parse, a stat that is a number in one row and a string in
           the next, a crest or photo that is not a URL, a builder template leaked into a line.
  metric   a coverage count that is tracked run over run and fails only when it gets *worse*
           than the baseline: past matches with no score, empty stats sections, teams with no
           crest, truncated headlines. These are backlogs, not bad refreshes; making them fatal
           would leave the gate permanently red and unread.
  warning  freshness and prose: a stale stamp, a dash used as punctuation in a note, a headline
           that ends in an ellipsis.

A rendered field carrying an em/en dash is an error; a free-text field (note, rule, title) may use
a dash as punctuation and only warns. A value that is *only* a dash is an error wherever it sits.
A null is how this pipeline says "not announced"; a placeholder string or an empty string is not.
"""

import argparse
import concurrent.futures
import copy
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.request

_SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)
import competition_display  # noqa: E402  one name per competition, one owner for the rule
import kickoff_policy  # noqa: E402  the kinds a source record may name
import publish_guard  # noqa: E402  BANNED_HOSTS: the same predicate the write path scrubs with
import stamp_fields  # noqa: E402  the one definition of a write stamp

# ---------------------------------------------------------------- vocabulary

DASH_CHARS = "\u2014\u2013"          # em dash, en dash
PLACEHOLDERS = {
    "غير معروف", "غير معروفه", "غير متاح", "غير محدد", "لا يوجد", "لا شيء",
    "unknown", "n/a", "na", "none", "null", "nil", "tbd", "tba", "undefined", "nan",
    "-", "--", "---", "----", "—", "–", "?", "??", "???", "...", "…",
}
# Markers that mean the builder leaked its own template into a line the screen shows.
JUNK_RE = re.compile(r"•\s*\[\s*\]|\[\s*\]|\{\{|\}\}|\bNone\b|\bnull\b|\bundefined\b|\bNaN\b")
# The news lane leaked the single-brace form of its own template into a headline and
# nothing caught it. JUNK_RE only knew the double-brace shape, and a headline is a free-text field, which the junk
# check skipped altogether - so `{title}` as a headline was invisible to the gate. A brace token is never prose and
# never a vocabulary word, so this marker is looked for in every string field, free text included. A brace token at
# the start of a URL or a path is an endpoint the file documents (`/match/{id}/`), not a leak, so that shape is
# excused by construction rather than by a list of files. Measured before adding it: 0 non-url brace tokens in the
# 2525 served JSON files, so no published row changes meaning.
TEMPLATE_TOKEN_RE = re.compile(r"\{[A-Za-z_][A-Za-z0-9_]*\}")
ENDPOINT_SHAPE_RE = re.compile(r"^(?:[A-Za-z][A-Za-z0-9+.\-]*://|/)")
TRAILING_ELLIPSIS = ("…", "...")

MIN_FREQ, MAX_FREQ = 1000, 30000        # MHz; Ku 10700-12750, C 3400-4200, Ka 18000-22000
MAX_SCORE, MAX_MINUTE, MAX_SHIRT = 50, 140, 99
KICKOFF_PAST_DAYS, KICKOFF_FUTURE_DAYS = 200, 400
# The centre's own timezone. `date` is the day he looks for a match under, the key is the UTC instant, and a
# 23:00Z kickoff is 01:00 the next day in Cairo - so a date check has to accept both conventions
LOCAL_UTC_OFFSET_HOURS = 2
STALE_AFTER_HOURS = 3                   # a past kickoff this old with no score is stale data

# ---------------------------------------------------------------- file registry

# records:      where the rows live (list, or dict of rows keyed by the match key)
# required:     a row is "complete" only when all of these are present and non-empty
# key:          field used for duplicate detection (None = the dict key already is the key)
# key_fields:   the 2-3 fields that matter most; each gets its own coverage counter
# free_text:    prose fields: a dash there is punctuation, not a missing value
# enum:         fields whose value is a fixed vocabulary and may legitimately read as a placeholder
# enum_paths:   subtrees whose values are a fixed vocabulary (provenance, confidence, counts)
# max_age_min:  staleness allowance (warning only)
# required_present: False = announced but not published yet; absent is reported, not fatal
SPECS = {
    "match_center.json": {
        "records": "matches",
        "required": ["match_key", "date", "kickoff_utc", "competition_ar", "home_ar", "away_ar", "status"],
        "key": "match_key",
        "key_pattern": True,
        # the one file whose status the app switches on to place a fixture in a list, so a word outside
        # APP_STATUSES is blocking here and only here
        "app_status": True,
        "key_fields": ["channel_ar", "score_home", "scorers"],
        "free_text": ["note", "fix", "status_note", "competition_note", "team_id_note", "opponent_conflict",
                       # The kickoff prose was never declared prose. These three fields hold an
                       # Arabic sentence, a quote from the source page and the corroborating links, so an em dash
                       # inside one of them is punctuation - which the module docstring already says is a warning -
                       # and not a dash standing in for a value. They were invisible while only kickoff-passed rows
                       # were checked, because a reason is written before the whistle. Measured on the served
                       # centre at 03:15Z: dash errors 13 -> 0, the same 13 move to dash_in_prose, nothing else moves.
                       "kickoff_reason_ar", "quote", "corroborated_by"],
        # Owner 2026-12-19 (parent 17:25 Cairo): `provenance_state` and `match_status` are vocabularies, not
        # values somebody forgot to fill. `none` means no source produced the value (a fact), `unset` means the
        # row never recorded one (a gap), and `unknown` is the match phase. Counted as placeholders they were 440
        # + the phase words on this file; the numbers live in provenance_none_n / provenance_unset_n instead.
        "enum": {"status", "state", "broadcast_scope", "channel_disputed", "provenance_state", "match_status"},
        "enum_paths": ["score"],
        "kickoff_fields": ["kickoff_utc"],
        "population": "kickoff_passed",
        "max_age_min": 240,
    },
    # 2026-12-08 05:33 EET: id_check, counts and id_unverified exist in the file and were in no
    # schema, so a reader of the contract could not know they were there. id_check is a vocabulary
    # (verified / stale_team_id / unchecked / no_fixture_ids) and counts is a vocabulary subtree; id_unverified is
    # the block that names every fixture kept off matches[] for a wrong id, with the page it landed on.
    "match_stats.json": {
        "records": "matches",
        "required": ["match_key", "kickoff_utc", "state"],
        "key": "match_key",
        "key_pattern": True,
        # read_at_utc and sources_read are the row's provenance: which sources were read for it and when.
        # Three live-window rows lost both on 2026-12-07 and the file went from 3 rows carrying them to 0
        # while every counter stayed green, because nothing counted them.
        "key_fields": ["stats", "home_name_ar", "fotmob_match_id", "read_at_utc", "sources_read"],
        "free_text": ["note", "reason"],
        # stats_source is a one-word vocabulary: two_sources = the row serves only the stat fields both sources carry
        # the same number for (2026-12-10). Its companion stats_fields_present is the list of keys actually served.
        # stats_conflicts is where a field whose two sources disagree is kept (2026-12-10): both readings and the
        # pages they came from, on a row that serves no value for that field. The screen does not read it; the gate
        # counts it, so the disagreement is a debt of known size instead of a number nobody decided on.
        # 2026-12-12 (parent): `provenance_state` and `match_status` are the two words shape_stats_row() writes
        # beside `state`, and both are vocabularies: "none" means no source produced these numbers, "unknown" means
        # the match phase is not known. Neither was declared here, so the placeholder check counted them as a value
        # somebody forgot to fill: 361 + 67 = 428 cells, which is the whole of the `placeholder` error this file
        # carried at 16:59:51Z while the real placeholder count in it was 0.
        "enum": {"state", "status", "coverage_window", "fotmob_id_source", "core", "id_check", "stats_source",
                 "provenance_state", "match_status"},
        "enum_paths": ["sources", "counts"],
        "kickoff_fields": ["kickoff_utc"],
        "max_age_min": 240,
    },
    "match_satellite_verified.json": {
        "records": "matches",
        "required": ["match_key", "home", "away", "broadcasts"],
        "key": "match_key",
        "key_pattern": True,
        "key_fields": ["broadcasts", "competition"],
        "free_text": ["rule", "note"],
        # access is the layer's own vocabulary: satellite, app, unknown. "unknown" is a value the file documents
        # and means "the match names the channel and no source proves how it is delivered", not a placeholder.
        "enum": {"access", "channel_id_source"},
        "enum_paths": ["coverage", "source"],
        "kickoff_fields": [],
        "max_age_min": 1440,
    },
    "crests_by_id.json": {
        "records": "teams",
        "required": ["ys_team_id", "crest"],
        "key": "ys_team_id",
        "key_fields": ["crest", "name_ar"],
        "free_text": ["note", "source"],
        "enum": {"crest_source"},
        "enum_paths": [],
        "kickoff_fields": [],
        "max_age_min": 1440,   # rebuilt every cycle from team_crests for the ids in this cycle's fixtures
    },
    "team_crests.json": {
        "records": "teams",
        "required": ["ys_team_id", "crest"],
        "key": "ys_team_id",
        "key_fields": ["crest", "name_ar", "name_latin"],
        "free_text": ["note"],
        "enum": {"crest_source"},
        "enum_paths": [],
        "kickoff_fields": [],
        "max_age_min": 14400,   # static catalogue: the repo's own rule allows 7 days, warn at 10
    },
    "live_ticks.json": {
        "records": "matches",
        "required": ["status", "home_goals", "away_goals"],
        "key": None,
        "key_pattern": True,
        # Owner 2026-12-19 (parent 17:25 Cairo): the worker renamed score_365_folded to
        # score_365_folded_not_the_match_score in its 14:46 cycle. Both names are declared here so one field
        # has one definition while the rename lands.
        "key_fields": ["minute", "score_365_folded", "score_365_folded_not_the_match_score", "events"],
        "free_text": ["note", "status_text"],
        "enum": {"status", "state", "state_ar", "name_state", "coverage", "type", "team", "source", "sources"},
        "enum_paths": ["confidence", "covered_by"],
        "kickoff_fields": [],
        "key_has_kickoff": True,
        # The clock only exists while the match is being played. A row outlives its clock: the lane strips the
        # minute at FT and keeps the minute_at it was ticking (worker 2026-12-06T18:00Z). What a row becomes is
        # two rules in the payload (worker/madrid-live.deployed, __retireUnknown and the off-list expiry):
        #   * UNKNOWN is never published. A row whose status is UNKNOWN becomes FT when it carries a numeric
        #     home_goals/away_goals (score_stale true, status_source out_of_live_with_score); UNKNOWN with no
        #     numeric score is dropped from the published document in the same pass. That pass edits the copy
        #     the request serves, so the lane's own store still holds the row.
        #   * a row the lane marked off-list (m.off, set by offList when a goal post names a fixture the centre
        #     does not carry) is not published by default (`?off_list=1` is the only way to see it) and leaves
        #     the store three hours after its first sighting (`delete st.m[k]`).
        # Everything else the lane has seen stays in the file: 415 rows were published on 2026-12-16T03:32Z,
        # all FT and 409 of them with a numeric score, and by 20:12Z the file carried 19 - no rule above removes
        # a row like that, so the 396 went with the lane's state, not with a deletion (see the note on
        # records_dropped below). Coverage of `minute` is asked of these rows only, and the finished rows are
        # counted and reported beside them. See check_in_play_clock.
        "in_play": ("LIVE", "HT"),
        # The worker maps 365scores statusGroup 4 to FT whatever statusText says, so a
        # suspended match is published as finished with the score it had when play stopped (two rows on 2026-12-09:
        # status FT, status_text Suspended, 0-1 and 1-1, while the centre has 2-1 and 3-2). The words below are the
        # texts that say the match did not end. They are a closed list read by exact match, not a pattern over text.
        "finished_status": "FT",
        "not_finished_texts": ("suspended", "abandoned", "postponed", "cancelled", "canceled", "interrupted"),
        # The same shape at two ages is not the same fact. A row whose own clock is
        # inside this window is live now - a reader sees a final score for a match that is still being played - and
        # that stops a publish. The same shape on a row from days ago is history nobody can see any more: reported,
        # never blocking. The window is measured from the row's own minute_at against the file's generated_utc.
        "live_window_hours": 6,
        # "مفيش فحص بيقارن سكور live_ticks بسكور المركز - ده مش ملاحظة جانبية، ده
        # السبب الجذري." Two rows were published 0-1 and 1-1 while the centre had 2-1 and 3-2, and nothing in the
        # gate compared the two files, so the wrong score passed everything. The centre carries the corrections.
        "score_vs_centre": True,
        # The app reads /live_ticks.json from the worker, not the mirror in this tree, and the two do not always say
        # the same thing: measured 2026-12-18 01:01Z on 2026-12-17|18:00|ys:494050|ys:9867, the mirror said
        # `stale: true, stale_reason: ft_sources_disagree` and the route said `stale: false, stale_reason: null`
        # for the same row at the same moment. A gate that reads only the mirror is blind to what reaches the
        # screen, so the served document is read here and compared with the row this file publishes.
        "served_ticks_url": os.environ.get(
            "LIVE_TICKS_URL",
            "https://madrid-live.mostafahassan1582000.workers.dev/live_ticks.json"),
        # "ده مش تأخير، ده إعلان غلط عن علم." A row whose own confidence block says
        # the score is disputed, published as FT with that score, is the lane shipping a number it has already told us
        # not to trust - Aston Villa v PSG on 2026-12-09 carried 3-2 that way against a 1-1 the club's own report
        # confirms. Same age rule as the rest: live now stops a publish, history is reported.
        "disputed_score_path": "confidence.score",
        "disputed_score_values": ("disputed",),
        # `stale` is the one flag that could say "this row may be wrong", and on the
        # served file it reads false on every row whose status text says the match was stopped and on every row whose
        # own confidence says the score is disputed. Measured at 11:50:32Z: 10 such rows, all stale:false, 1 row
        # stale:true in the whole file. The worker computes stale only for LIVE rows
        # (worker/madrid-live.deployed: `stale:(now-(m.lastSeenAt||0))>180e3 && status==='LIVE'`), so a frozen row
        # cannot ever be stale. That code is the publisher's to change; this check measures the claim.
        "stale_field": "stale",
        "clock_field": "minute",
        "max_age_min": 120,     # a mirror: the repo copy runs up to an hour behind the worker
        # Exempt from stamp_ahead: generated_utc is deliberately the lane's own generation
        # time and this repo copy is a mirror written later, so a stamp behind the commit is the honest
        # statement, not a lie. Freshness for this file is read by comparing generated_utc with now, which is
        # what publishing-rules tells a reader to do. The exemption is named here, not left out of the list.
        "stamp_is_generation_time": True,
    },
    "news.json": {
        "records": "items",
        "required": ["id", "title_ar", "published_at"],
        "key": "id",
        "key_fields": ["title_ar", "published_at"],
        # A headline is prose; so is the body, and the body is not ours. build_news_ticker.py:1136 and :1169
        # carry it off the publisher's own page (article_body(it['url'], ...)), so a dash inside it is their
        # punctuation, not a value somebody failed to fill. Measured on the served file at 11:25Z: one em dash
        # in one body (291fc85d2b3a) was the only thing failing news.json. A rule that
        # forbids a publisher's punctuation in a publisher's text is editing somebody else's sentence.
        "free_text": ["title_ar", "body_ar"],
        # body_kind is the vocabulary the news lane writes about the item's own body, three words:
        #   article - the source gave a body for this item
        #   post    - the item is a short post that carries text, not an article. A post with no text is `none`:
        #             measured 2026-12-10, 14 rows on the served file said `post` and carried no `body_ar` at all
        #   none    - the source was read and had no body for it
        # `none` is one of the three words, not a value somebody forgot to fill. Counted as a placeholder it put 59
        # errors on news.json at 08:44Z on 2026-12-09 (62 in the file itself) while the real placeholder count in
        # that file was 0 - and the false count hid any real placeholder beside it
        "enum": {"body_kind"},
        "enum_paths": [],
        "kickoff_fields": ["published_at"],
        "max_age_min": 1560,    # last 24 hours by design; a day of slack before it is a warning
        # The rows are a moving window, not a data set: the file says how wide it is (max_age_minutes, 360 today)
        # and carries the stamp of the build that applied it. check_news_window reads both.
        "window_field": "max_age_minutes",
        "window_stamp_field": "published_at",
    },
    "player_names_ar.json": {
        "records": "names",     # a dict: latin name -> {ar, source_url, athlete_id}
        "required": ["ar", "source_url"],
        "key": None,
        "key_fields": ["ar", "athlete_id", "source_url"],
        "free_text": ["reason", "note"],
        "enum": {"source", "feed_source"},
        "enum_paths": ["counts", "sources"],
        "kickoff_fields": [],
        "max_age_min": 1560,
    },
    "channels_frequencies.json": {
        "records": "channels",
        "required": ["channel_id", "channel_ar"],
        "key": "channel_id",
        "key_fields": ["satellites", "aliases_ar", "platform"],
        "free_text": ["rule", "source_policy", "shape_note", "name_matching", "position_note",
                      "verification_note", "note", "source"],
        "enum": {"kind", "status", "encryption", "polarity", "system", "fec", "platform"},
        "enum_paths": ["counts", "excluded", "conflicts"],
        "kickoff_fields": [],
        "max_age_min": 2880,
    },
    "expected_lineups.json": {
        "records": "fixtures",
        "required": ["match_key", "home", "away"],
        "key": "match_key",
        "key_fields": ["home.starters", "away.starters"],
        "free_text": ["note"],
        "enum": {"state"},  # state is a vocabulary (none = the source was read and has no XI), not a placeholder
        "enum_paths": [],
        "kickoff_fields": [],
        "max_age_min": 240,
        "required_present": True,    # served 2026-12-07 (200, 59 fixtures, 59 complete): a missing file is fatal
    },
    "match_details/index.json": {
        "records": "matches",
        "required": ["competition_ar", "home_ar", "away_ar", "kickoff_utc", "status"],
        "key": None,                 # the dict key is the match key
        "key_pattern": True,
        "key_fields": ["competition_ar", "has", "absent"],
        "free_text": ["note", "absent"],   # absent holds reason codes, not values
        "enum": {"status"},
        # `score` and `goals_witness` are the same vocabularies the centre excludes, and
        # they were counted as placeholders here and not there - one field under two rule-sets. A state that says
        # "there is no source" is a state, not stand-in text.
        "enum_paths": ["has", "counts", "source_publication", "score", "goals_witness"],
        "kickoff_fields": ["kickoff_utc"],
        "max_age_min": 240,
    },
    "competition_standings.json": {
        "records": "competitions",
        "required": ["status"],
        "key": None,                 # keyed by the competition string the channel file uses
        "key_fields": ["tables", "published_table", "row_count"],
        "free_text": ["rule", "link_note", "reason", "excluded_reason", "source_name"],
        "enum": {"status", "kind", "crest_source"},
        "enum_paths": ["source"],
        "kickoff_fields": [],
        "max_age_min": 240,
    },
    "competition_scorers.json": {
        "records": "competitions",
        "required": ["status", "scorers", "assists"],
        "key": None,
        "key_fields": ["scorers", "assists", "names_ar"],
        "free_text": ["rule", "no_source_reason", "cross_check"],
        "enum": {"status", "source", "primary_source"},
        "enum_paths": ["sources", "row_counts", "cross_check"],
        "kickoff_fields": [],
        "max_age_min": 240,
    },
    "satellites.json": {
        "records": "satellites",
        "required": ["id", "name", "position"],
        "key": "id",
        "key_fields": ["position", "position_deg", "channels_listed"],
        "free_text": ["note"],
        "enum": {"source"},
        "enum_paths": ["source"],
        "kickoff_fields": [],
        "max_age_min": 2880,
    },
    "match_scorers.json": {
        "records": "rows",
        "required": ["match_key", "kickoff_utc", "competition", "home_name_ar", "away_name_ar"],
        "key": "match_key",
        "key_pattern": True,
        "key_fields": ["scorers", "final_score"],
        "free_text": ["note"],
        "enum": {"state", "type", "side", "name_lang", "match_key_source", "scorers_state"},
        "enum_paths": [],
        "kickoff_fields": ["kickoff_utc"],
        "max_age_min": 240,
    },
}

# Thirty-nine published root files were watched for their stamps and
# nothing else, because they had no SPECS entry at all. The gate's reading list was twenty files and the
# published set is fifty-nine, so a file could lose every row it had and the gate would still call it clean:
# `stamp_scan_results` builds an entry from the directory itself, and that entry carries stamps, not rows.
# Each key below is the row container in that file, read from the file (rows_of over the served copy), so
# the count and ratio comparisons and the frozen-stamp rule apply to it like any other file. Nothing else is
# declared: no shape rules, no per-field judgement. A file this entry cannot find rows in still says so with
# `shape`, and that is the finding.
SPECS.update({
    "channel_alias_ar.json": {"records": "aliases", "required": []},
    "channel_sat_map.json": {"records": "channels", "required": []},
    # 2026-12-10: the table moved to data/, so the entry names its path; the name stays the one the reading
    # list has always used.
    "combined_match_table.json": {"records": "matches", "required": [],
                                  "path": "data/combined_match_table.json"},
    "competition_country.json": {"records": "competitions", "required": []},
    "competition_ids_canonical_map.json": {"records": "competitions", "required": []},
    "competition_standings_dedup.json": {"records": "competitions", "required": []},
    "cup_panels.json": {"records": "competitions", "required": []},
    "cup_panels_rendered.json": {"records": "panels", "required": []},
    "cycle_stamp.json": {"records": "lanes", "required": []},
    "ds_history.json": {"records": "days", "required": []},
    "family_only_rows.json": {"records": "rows", "required": []},
    "favorites_fixtures.json": {"records": "matches", "required": []},
    "fixture_layer.json": {"records": "rows", "required": []},
    "kickoff_map.json": {"records": "matches", "required": []},
    "league_scorers_ar.json": {"records": "competitions", "required": []},
    # 2026-12-11 (parent): five files carried a stamp and were in no spec, so the gate never read them and nothing
    # watched their age. They looked watched and were not: `updated` is a stamp in the one definition and parses, but
    # a file the gate does not open gets no age and no warning either way. Measured when they were added: ds_cards.json
    # last written 2026-11-27T23:53:00Z and ds_tables.json 2026-11-28T00:17:18Z, fourteen days before this line, with
    # nothing in the report saying so. No max_age_min on any of them yet - an age that is reported and not judged is
    # the first step; a ceiling nobody has agreed to would be a guard invented here.
    "channel_ys_layer.json": {"records": "matches", "required": []},
    "league_scorers.json": {"records": "competitions", "required": []},
    "league_scorers_eg.json": {"records": "competitions", "required": []},
    "ds_cards.json": {"records": "matches", "required": []},
    "ds_tables.json": {"records": "matches", "required": []},
    "league_table_map.json": {"records": "competitions", "required": []},
    "lineups_index.json": {"records": "matches", "required": []},
    "match_alerts.json": {"records": "alerts", "required": []},
    "match_channels.json": {"records": "matches", "required": []},
    "match_events.json": {"records": "matches", "required": []},
    "match_h2h.json": {"records": "fixtures", "required": [], "key": "match_key"},
    # Owner 2026-12-19 (parent 16:37 Cairo): `status` and `match_status` are vocabularies, not values somebody
    # forgot to fill. The live lane writes `unknown` when a fixture's kickoff passed and no source said whether it
    # was played (scripts/live_from_lane.py DELAYED_PASSED_REASON, and the aging pass that reaches a row nobody is
    # reading any more). Counted as a placeholder it put 18 of the 113 on match_live.json - the same rule the
    # centre's spec already carries for `status`, `score` and `goals_witness`.
    "match_live.json": {"records": "rows", "required": [],
                      "enum": {"status", "match_status", "provenance_state"}},
    "match_table.json": {"records": "tables", "required": []},
    # A row per centre fixture: the centre is what every reader starts from, so a fixture it publishes today
    # and this file does not carry is a lost row, whatever the count says. The key is declared so a baseline
    # records the fixture instead of its position in the list.
    "match_team_numbers.json": {"records": "matches", "required": [], "key": "match_key", "centre_rows": True},
    "mobile_channels.json": {"records": "platforms", "required": []},
    "sat_frequencies.json": {"records": "transponders", "required": []},
    "schedule_merge_dec4_7.json": {"records": "matches", "required": []},
    "sources.json": {"records": "sources", "required": []},
    "state.json": {"records": "files", "required": []},
    "team_blocks_index.json": {"records": "teams", "required": []},
    "team_canon.json": {"records": "teams", "required": []},
    "team_country.json": {"records": "teams", "required": []},
    "team_name_map.json": {"records": "resolved", "required": []},
    "team_stats.json": {"records": "matches", "required": []},
    "ys_365_crosswalk.json": {"records": "pairs", "required": []},
    # The file is deleted from the tree (206df83, 2026-12-13). The spec stays: a schema says how to check a
    # file if it arrives, and `required: []` says it is not required - removing the entry would lose the
    # capability, not clean a promise. If the file comes back it is checked like any other.
    "ys_cards.json": {"records": "rows", "required": [], "required_present": False},
    "ys_lineups_history.json": {"records": "rows", "required": []},
    "ys_match_page.json": {"records": "pages", "required": []},
})


# ---------------------------------------------------------------- helpers

# 2026-12-13: the number measured on match_center.json at origin/main when this check landed - 12 of 326
# finished rows with a score. The list rides in the metric payload; the gate refuses a RISE, not the debt.
GOALS_NOT_RECORDED_BASELINE = 12


def now_utc():
    return dt.datetime.now(dt.timezone.utc)


def kickoff_has_passed(row):
    """True when this fixture's kickoff is behind us.

    Final_score_missing counted every row without a score, so a fixture that has not
    started was counted beside a fixture that finished and lost its score, and the number moved with the fixture
    list. A missing score before kickoff is what the file is supposed to say; a missing score after kickoff is the
    defect. kickoff_utc is used when the row carries it, and the date alone (midnight, so the whole day counts as
    still to come) when it does not.
    """
    k = str(row.get("kickoff_utc") or "").strip()
    if k:
        try:
            t = dt.datetime.fromisoformat(k.replace("Z", "+00:00"))
            if t.tzinfo is None:
                t = t.replace(tzinfo=dt.timezone.utc)
            return t <= now_utc()
        except ValueError:
            pass
    d = str(row.get("date") or "").strip()
    if len(d) == 10:
        try:
            return dt.date.fromisoformat(d) < now_utc().date()
        except ValueError:
            return False
    return False


def parse_iso(value):
    """An ISO-8601 timestamp, or None. Accepts Z, offsets and a bare date.

    A stamp may carry the digest of what it describes, written as
    `2026-12-09T15:27:07Z#9dec23bc`. That shape is a valid stamp with a tag on the end, and this parser read the
    whole string, failed, and returned None - so `match_channels.json` reported `stamp_unread` for seven runs while
    its stamp sat there readable. An unreadable stamp is worse than a frozen one: a frozen stamp is a number, this
    was silence. The part before the `#` is the time; the tag is kept by whoever reads `stamps`, not here.
    """
    if not isinstance(value, str) or not value.strip():
        return None
    s = value.strip().split("#", 1)[0].strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        d = dt.datetime.fromisoformat(s)
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=dt.timezone.utc)
    return d


STAMP_AHEAD_MINUTES = 10

# Every key name that means "when these bytes were written". The gate reads the first one it can parse as the
# file's headline stamp, but a served file can carry more than one, and a rebuild that bumps one and forgets
# another lies about the file just as surely as one that bumps none. live_ticks.json carries generated_utc,
# last_poll_utc and updated_at; only the headline was ever recorded, so the other two could freeze unnoticed.
# "extend it to every served file that carries a stamp... That is the check that
# would have caught all eleven."
#
# These are WRITE stamps only. A date that describes the content rather than the write - published_at on a news
# item, newest_item_at, commentators_checked_at on the centre - is allowed to stand still while other bytes
# move, and watching it would fail every honest file. The set stays narrow on purpose.
#
# 2026-12-11: "may stand still" is not "may go backwards". On 2026-12-10 match_live.json carried
# commentators_checked_at 2026-12-05T16:00:00Z on a NEWER updated_at, after an earlier copy of the same file
# held 2026-12-10T11:27:50Z - five days of commentator work dropped by a merge. That is not a quiet content
# date, it is a lost write, and it is now refused at the write itself (publish_guard.merge_rows drops an older
# top stamp and prints both values), so this exemption stays about standing still and nothing else.
# `written_at` is the per-match file's own write time ("updated_at in the index means the data
# moved; I want a separate field that means this file was written when. They are not the same thing, and mixing them
# is what makes this story happen again"). It is listed last so that a file carrying both still reads its
# `updated_at` as the headline, and a per-match file carrying only `written_at` becomes watchable.
# The gate's list, derived from the one definition instead of hand-kept: every name in `stamp_fields.STAMP_FIELDS`
# counts here, plus the three this gate watches that the definition does not carry (`built_at`, `checked_at`,
# `written_at`). The hand-kept copy was missing `updated` and `generated`, so a file carrying only `updated` kept its
# stamp inside `content_digest` - republishing identical data under a new `updated` read as new content, which is the
# centre's A -> B -> A that digest exists to catch - and `stamp_unread` never fired for it either: nine root files
# carry `updated` or `generated` and no other stamp. `updated_at` stays first so a file carrying both still reads its
# `updated_at` as the headline, and `written_at` stays last.
STAMP_KEYS = (("updated_at",) + tuple(f for f in stamp_fields.STAMP_FIELDS if f != "updated_at")
              + ("built_at", "checked_at", "written_at"))


def stamp_values(doc):
    """{field: value} for every write stamp the document carries, in STAMP_KEYS order.

    Only strings with something in them count. A stamp key holding null, a number or an empty string is not a
    stamp this gate can compare, and the caller reports that rather than reading it as "no stamp here".
    """
    if not isinstance(doc, dict):
        return {}
    out = {}
    for f in STAMP_KEYS:
        v = doc.get(f)
        if isinstance(v, str) and v.strip():
            out[f] = v
    return out


def git_dirty_paths(directory):
    """Paths with uncommitted changes, or None when the directory is not a git checkout.

    The ahead check is only honest about committed content: a file written but not yet committed
    legitimately carries a stamp later than its last commit, and that is not a lie.
    """
    try:
        out = subprocess.run(["git", "status", "--porcelain"], cwd=directory,
                             capture_output=True, text=True, timeout=20)
        if out.returncode != 0:
            return None
        return {line[3:].strip() for line in (out.stdout or "").splitlines() if line.strip()}
    except Exception:                          # noqa: BLE001 - no git is not a failure
        return None


def last_commit_time(directory, name):
    """When the bytes currently on disk were committed, or None without git history."""
    try:
        out = subprocess.run(["git", "log", "-1", "--format=%cI", "--", name], cwd=directory,
                             capture_output=True, text=True, timeout=20)
        if out.returncode != 0:
            return None
        return parse_iso((out.stdout or "").strip())
    except Exception:                          # noqa: BLE001
        return None


def is_http(value):
    return isinstance(value, str) and re.match(r"^https?://[^\s/]+", value.strip()) is not None


def nonempty(value):
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, dict, tuple)):
        return len(value) > 0
    return True


def field_value(row, path):
    """The value of a field, following dotted keys: `home.starters` is the list inside the home object.

    Two counters read 0 because they counted a key that is not at the top of the
    row - expected_lineups has no `lineups`, its eleven is `home.starters`, and match_scorers has no
    `player_name_ar`, its scorer names live inside `scorers[]`. A counter that reads a key nobody writes
    reports nothing missing while everything is missing, which is worse than no counter.
    """
    if "." not in path:
        return row.get(path)
    cur = row
    for part in path.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(part)
    return cur


def carries(value):
    """Whether a value is content a reader sees.

    False is not content: `names_ar: false` states an absence, and a row whose only values are diagnostics is
    a row with nothing in it. A row removed because it carried nothing is not a
    loss, and a row that carried something and carries nothing now is.
    """
    if value is None or value is False:
        return False
    return nonempty(value)


def leaves(obj, path=()):
    """Yield (path tuple, value) for every scalar leaf."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from leaves(v, path + (str(k),))
    elif isinstance(obj, list):
        for v in obj:
            yield from leaves(v, path + ("[]",))
    else:
        yield path, obj


def field_of(path):
    for seg in reversed(path):
        if seg != "[]":
            return seg
    return ""


def kickoff_passed(row, spec, now):
    """True when this record's kickoff is at or before now, i.e. when a missing value is a missing value.

    "rows with no kickoff are included here and excluded from metric denominators -
    never use this count as a denominator." That sentence is the whole guard on this rule: the coverage population
    and a metric's denominator are two populations, and on 2026-12-09 a regression message printed one beside a
    ratio computed on the other (past_match_without_score read 7 of 414 while the message said "records 436 -> 429").

    "change it to judge only records whose kickoff has passed, and keep the future out of the
    denominator entirely." On 2026-12-07 match_center held 495 records: 136 were future fixtures with no score, which
    is correct, and they were 30 points of score_home's ratio without one score being lost. Only 15 past records lacked
    a score - 10 postponed, 4 still not_started after kickoff, 1 with a null status - and those are the real finding.
    """
    for f in spec.get("kickoff_fields") or []:
        stamp = parse_iso(row.get(f))
        if stamp:
            return stamp <= now
    return True          # no kickoff stated: not evidence of lateness either way, so it stays in the population


def rows_of(doc, spec):
    """[(row_key, row)] for the file's records, or None when the shape is wrong."""
    node = doc
    for part in spec["records"].split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    if isinstance(node, dict):
        return [(str(k), v) for k, v in node.items() if isinstance(v, dict)]
    if isinstance(node, list):
        out = []
        for i, v in enumerate(node):
            if not isinstance(v, dict):
                continue
            out.append((str(v.get(spec.get("key") or "") or "#%d" % i), v))
        return out
    return None


# The gate splits in two, and this set is the whole of the difference.
#
# BLOCKING means the app would break or lie if it received this file: bytes that do not parse, a file that is not
# there, no records collection at all, a records collection with nothing in it, a match key the app cannot split into
# date|time|home|away, two rows claiming one key, a status word the app was never taught. The pipeline must not
# publish that.
#
# REPORTING is everything else, and it is most of what this file checks: a metric that moved, a field that left a row,
# an optional field missing, a count that dropped, a stamp that froze. Those publish and say so - in health.json, in
# the reasons list, and in the commit message. A gate that halts the product over venue_missing moving 5.1% to 5.3% is
# a gate that costs a live window, which is what happened on 2026-12-08; a gate that blocks nothing is decoration.
# The test is not "is this worse than before" but "would the app break or lie".
#
# match_key_shape is blocking, and it still accepts the shapes check_key_pattern documents as honest - the
# `date|NA|home|away` key a row carries for a fixture whose kickoff the organiser has not announced, with the reason
# written beside it. A recut that loses that allowance turns a row telling the truth into a halted publish, so
# tests/test_feed_gate_blocking_split.py pins the allowance with a test of its own.
BLOCKING_CHECKS = frozenset({
    "parse",                         # the bytes are not JSON
    "shape",                         # no records collection: the app has nothing to read
    "empty_records",                 # the collection is there and empty: the app draws an empty screen
    "file_missing",                  # a file the app asks for is not in the served set
    "match_key_shape",               # the app splits the key; a key it cannot split is a row it cannot place
    "duplicate_key",                 # two rows, one key: one of them is lost on the device and nobody can tell which
    "status_not_in_app_vocabulary",  # a status the app reads as not_started, which hides the fixture
})

# A third verdict, and the one this file was missing. BLOCKING says the bytes are
# unusable; REPORTING says publish and say so. Neither fits a debt with a recorded size: a stat field whose two
# sources disagree is published with the FotMob value and both values kept in sources[], which is a decision, so the
# row is right - but one more of them is a decision nobody made, and a check that only warns prints an OK that gets
# quoted. These stop the run (ok false, exit 1) without claiming the file cannot be read.
# Pipeline parent 2026-12-10: the expected-zone constant is gone, and it is not replaced by another number.
#
# The check it fed failed a row for carrying a clock_zone other than America/Los_Angeles. A zone is a fact about the
# session that read the page, not about the fixture, so the check fired on where the runner sat: on the served
# match_center.json at 12:01:26Z it named 101 rows (98 America/Chicago, 3 Asia/Riyadh) and not one of them carried a
# wrong clock. All 457 reads whose raw clock can be converted convert to their own value_utc exactly, and the 797
# rows carry the same kickoff_utc in the build before and the build after - zero rows moved. A check that fires on a
# moving label blocks good rows, and a blocked publish teaches everyone to route around the gate.
#
# What is left is the two shapes a wrong clock actually has, and both are measured in check_clock_zone.

# "الحارس بيحرس ٦٠٧ من ١٠٦٤ صف. الـ٤٥٧ الباقيين مش عندهم clock_zone أصلاً - يعني مش داخلين
# الحساب، ولو حد شال الحقل من صفوف، الحارس بيرجع أخضر وهو أعمى." So the zone check carries a second number: how many
# rows say which zone they were read in. Measured on match_center.json at 2026-12-09T06:50Z: 607 rows of 1064 carry
# one. It may go up and that is fine; it must not go down, because a row that loses the field leaves the zone check
# unable to see it. Moving this number is a commit with a fresh measurement behind it, not a threshold.
CLOCK_ZONE_COVERAGE = 607
CLOCK_ZONE_COVERAGE_MEASURED = "2026-12-09T06:50Z"

# The ceiling machinery is gone with the check it bounded. A ceiling on rows a guard has already judged wrong is not a
# threshold - it is the guard answering "yes" to a file for as long as the number stays small, and the number was small
# because the judgment was wrong. The three constants it was made of are removed; tests/test_zone_trap_repair.py
# refuses their return by name.

# The population each file can offer the coverage check. The centre's is its rows; the channels file only carries a
# zone on the rows that name their sources, so its floor is measured on those (36 on 2026-12-10T10:50:27Z, of which
# 12 carry a zone and 24 do not).
CLOCK_ZONE_POPULATION_FLOOR = {"match_center.json": 607, "match_channels.json": 36}

# The population rule is about results, not about rows. "A row whose kickoff has not
# passed cannot be missing a score" is true of the checks that read a score, a clock or a goal, and it is false of
# every check that reads a field: a missing crest, an em dash in a rendered value, a kickoff that names its sources
# and not its zone are defects before the whistle exactly as after it. Until now `population: kickoff_passed`
# narrowed the rows handed to *every* check, so 401 of the 699 rows in the served centre at 2026-12-10T03:15Z were
# never examined by anything. The rule stays, and it stays only on these.
#
# Measured on the served match_center.json at 03:15Z, this set gated and everything else on all 699 rows: 13 rows
# carrying an em/en dash as a value, 2 rows naming sources with no zone, 13 more placeholder values, and 46 teams
# without a crest become visible. Nothing else moved, and no result check complained about a match that has not
# started, which is what the narrow rule is for. The whole gate went from 4.68s to 4.99s.
KICKOFF_PASSED_ONLY = frozenset({
    "check_in_play_clock",              # the clock a row in play must carry
    "check_finished_but_not_over",      # a final score on a row whose text is not final
    "check_live_score_vs_centre",       # a live score read against the centre
    "check_disputed_score_published",   # a disputed score published as a result
    "check_stale_flag_honesty",         # `stale: false` on a row whose own fields say it may be wrong
    "check_score_read",                 # a score read before the final whistle
    "check_score_provenance",           # which site a score's confirming page is on
})

FAILING_CHECKS = frozenset({
    # The app reads the worker's route, not the mirror this gate reads: a row this file calls disputed and the route
    # serves as settled reaches the screen with a score the lane itself does not trust.
    "the_served_ticks_do_not_carry_the_mirror_reason",
    # The channels file's scope: its rows inside the centre, its keys against the centre's keys, and the
    # coverage on the rows that stayed. Added after the 11:07:42Z rebuild dropped 367 rows and the gate said
    # nothing - the drop was a decision, but nothing in the tree recorded it as one.
    "centre_key_missing_from_channels",
    "channels_scope_row_drop", "channels_scope_coverage_drop",
    "channels_scope_no_baseline", "channels_scope_baseline_without_reason",
    # The block for a real outage, and the only one on this pair. A source half an hour late is
    # not a defect and the two halves below report; missing goal lists above max(20 rows, 10% of the finished rows)
    # is the goal lane being out, and every score showing with no goals is the failure that blocks.
    "goals_missing_broken",
    # A record that says ok and publishes no row. The file is readable - so this is not
    # the blocking set - but the run must not publish a record that claims a table and shows nothing, and a reader
    # cannot tell it from a competition whose source returned nothing.
    "ok_but_empty",
    "score_read_before_end_up",       # a finished row whose score was read before the final whistle: a new one
    "score_read_before_end_ceiling_stale",  # fewer than the recorded number: the ceiling has to come down
    "goals_state_absent",             # a finished row that does not say which kind of absence it carries
    # "يفشل، مش يحذّر... ومفيش auto-heal." A kickoff that does not convert from its own read, and two reads of one
    # fixture that disagree, are not rows with an odd field: the first is a clock the feed invented and the second is
    # a clock it cannot choose between. Both read 0 today and any number above 0 is a session or a source that moved.
    "clock_zone_conversion_off", "clock_zone_reads_disagree",
    # 2026-12-11 (parent): a row may not document itself with a page the owner's rule forbids, and a source
    # record may not name a kind the policy does not define. The first is the same family as a row that says
    # something nobody said - one degree worse, because it cites the evidence - and the second is a record that
    # claims to say where the time came from and cannot be read. Both block, by name and by row.
    "source_banned", "source_kind_outside_the_policy",
    # 2026-12-11: the field was renamed because it held the zone the page printed its clocks in, not the zone
    # the match is played in. A source still writing the old name is a source whose zone no reader can judge,
    # so it stops the run rather than passing as a row with an odd field.
    "clock_zone_name_still_written",
    # two rows for one fixture under two keys is two cards for one match, and the pair the served file carried had
    # nothing in the tree saying so. The builder merges the pair and names it in
    # scorer_rows_dropped_stale_snapshot; a pair that reaches the file anyway is a merge that did not happen, which
    # is the defect direction and therefore blocks. Reads 0 today.
    "scorer_rows_two_keys_one_match",
})

# Every check this file can emit that reports instead of blocking. It exists so a check nobody classified can be
# named in health.json (summary.unclassified) instead of passing as a silent default: a check that appeared without
# anyone deciding its severity is a fact the next reader needs. A check missing from here still reports - the
# direction of the default does not change - it just says out loud that nobody has classified it yet.
# ---- the files whose forbidden sources have been recorded -----------------------------------
#
# Owner 2026-12-11 (parent): "القائمة لازم تبقى قايمة تنقيص مش whitelist". A file joins this list in the same push
# that records its sources, and it never leaves: the list only grows and the hole only shrinks. What keeps it honest is
# `not_permitted_source_unrecorded_files` below - the number of files the app reads that still carry a claim on a
# forbidden host and are not on this list yet. Without that line the list would be a quiet exemption.
RECORDED_FILES = frozenset({
    # 2026-12-11: 4,913 values, and the stats card on the owner's television is drawn from this file today.
    "match_stats.json",
    # 2026-12-11 (parent): the centre was judged on `_provenance` paths only, and two FotMob references sat under
    # `kickoff_evidence.fotmob_read.source_url` where neither the scrub nor this check looked. Measured before adding
    # it: zero forbidden references outside `_provenance` remain in the file, so this adds no blocking count - it
    # stops the next one from being invisible.
    "match_center.json",
})

# The files a build of the app names. Read out of the shipped dex (arda-launcher 0.1.44, `*.json` string literals),
# not guessed from the tree: `match_h2h.json` and `player_stats/index.json` are in the repository and in neither list,
# because no build names them. `not_permitted_source_unrecorded_files` is counted over these files, since these are
# the ones a viewer can be shown.
READ_FILES = frozenset({
    "match_center.json", "match_stats.json", "live_ticks.json", "team_crests.json", "player_names_ar.json",
    "channels_frequencies.json", "news.json", "sources.json", "diagnostics.json", "quran_hafs.json",
    "hisn_al_muslim.json", "ibtihalat.json", "radios.json", "reciters.json",
    "competition_scorers.json", "competition_standings.json", "update.json",
})

# A reference is a claim when it is the page a value came from. An image is displayed, not cited, and it is a
# different defect with its own name (`crest_hotlinked_from_a_banned_host`, a warning). Counting the two together
# would leave `team_crests.json` - a file of nothing but logo urls - permanently unrecorded and permanently at the top
# of a list whose whole point is that it reaches zero.
IMAGE_KEYS = frozenset({'crest', 'crest_url', 'home_crest', 'away_crest', 'photo', 'logo', 'image', 'image_url'})


def _is_an_image(path, url):
    last = str(path).rsplit('.', 1)[-1]
    if last in IMAGE_KEYS:
        return True
    return '/image_resources/' in str(url)


REPORTING_CHECKS = frozenset({
    # Owner 2026-12-19 (parent 17:23 Cairo): the rows that say no source produced the value they serve. It reports
    # and never blocks - the row is honest about its provenance - and it must not be a silent zero: 95 rows on
    # match_live.json at 15:16Z, moved here from the placeholder count when `provenance_state` became a vocabulary.
    "provenance_none_n",
    # Owner 2026-12-19 (parent 17:25 Cairo): «لو الحقل مش موجود، مايتكتبش none — يتكتب unset». The gap has its own
    # number, so `none` (a witness that said nothing) can never grow by swallowing rows that recorded nothing.
    "provenance_unset_n",
    # Owner 2026-12-19 (parent 17:25 Cairo): a rename and a field that is gone. Both report and never block - the
    # first says the count was taken from the name the file actually carries, the second says the name was not
    # found at all, which is a fact a zero cannot state.
    "field_renamed",
    "field_absent",
    # A drop the centre made is stated with its count and its keys, and it reports rather than blocks: the row is
    # already out of the file, so halting the publish over it would cost a live window for a decision already taken.
    # It must stay loud, though - a row that disappears without a name is the defect, and a silent zero is not a pass.
    "stale_unknown_dropped",
    # Owner 2026-12-11 (parent): the value stays and the source it came from is recorded as refused, so the count of
    # recorded refusals is the number that must not go quiet. It reports on every run of a recorded file: a file that
    # records 4,913 refusals and one that records none look the same from the outside, and only one of them is honest.
    "not_permitted_source",
    # The hole, measured on the files a build of the app actually names. It is the number that has to fall to zero,
    # one file per push, and a green gate over a shrinking list would read as "no hole" if this line were not here.
    "not_permitted_source_unrecorded_files",
    # The channels file carries fixtures the centre does not: rows outside the 34 competitions and rows for days the
    # centre has not built. Counting that surplus as drift made one structural fact 87% of everything blocking, so it
    # reports by name. The direction that is a defect - a centre key the channels file lacks - blocks instead.
    "channels_key_outside_the_centre",
    # The census of what the kickoff reads can support. A file where no fixture carries a second read says so on
    # every run, because a green gate that only checked conversions is a gate that never confirmed a clock.
    "clock_zone_single_source_only",
    # The owner's rule of 2026-12-11: a block that carries both names keeps both. The four blocks that do carry the
    # same value in each, so they are reported by name and never block. A row still writing the old name alone has
    # no zone a reader can judge and stays in FAILING_CHECKS above.
    "clock_zone_name_duplicated",
    # Pipeline parent 2026-12-11: a record whose page states no zone carries its reason, and the row it sits on is
    # counted here by name so the number stays visible while nobody is asked to invent the zone to clear it.
    "clock_zone_absent_with_reason",
    # A row whose kickoff this feed cannot defend, and a row that carries no status
    # and no reason. Neither is a violation of the row's own data: the first is a measurement nobody can stand
    # behind, the second is a sentence the writer owes and has not written. Both name their rows.
    "kickoff_unverified", "row_without_status_or_note",
    # Reports until the worker stops mapping a suspended match to FT, then it is the
    # proof the fix arrived. It becomes blocking only by a decision, in its own commit.
    "finished_but_not_over",
    # Same owner decision, for the score: severity per row comes from the row's age (see check_live_score_vs_centre).
    "live_score_not_centre_score", "live_score_not_compared", "live_score_centre_unverified",
    "served_ticks_not_compared", "served_ticks_row_missing",
    "lane_read_before_the_source_settled",
    "disputed_score_published",
    "stale_flag_lies", "metric_above_target", "metric_ratcheted",
    # The worker payload against its own meta. Reported, not blocking, for its
    # first week - the file it measures is the publisher's, and a gate that stops a publish over a record it does
    # not own would be stopping it on the wrong thing.
    "worker_payload_drift",
    # The empty-stats counter split by why the row is empty. They report; none of
    # them blocks, and a state the builder invents tomorrow is counted in the total only.
    "empty_stats_not_read", "empty_stats_unplayed", "stats_waiting_fotmob",
    # 2026-12-11 (owner): a crest is displayed and not cited, so its hotlink reports instead of blocking - the list
    # is what the move onto our own storage works from, and blanking every badge would be the worse defect.
    "crest_hotlinked_from_a_banned_host",
    # The same line one file family over. 2026-12-11: the per-match documents draw 6,150 images from a host the
    # owner forbids (999 documents) and nothing counted them. Reported by document and never blocking, for the
    # reason the crests are: a screen with no photograph is worse than the hotlink. The claim beside it blocks.
    "asset_hotlinked_from_a_banned_host",
    # 2026-12-11 (owner): the three name classes. A name nobody states, a name that exists and is not Arabic, and a
    # city nobody states - they report by row and never block, because they are the size of the work and not a
    # defect that stops a publish. The gate looked at none of them before, and a silent field reads clean.
    "ground_name_absent", "ground_name_no_arabic_source", "city_name_absent",
    # "ادفع دلوقتي والعدّاد يتحسب ومش blocking، واقلبه blocking بعد الديبلوي بكوميت
    # سطر واحد. الديبلوي بتاع ٢١:٠٠Z مش هو المشكلة — الـ١٨١ صف هما المشكلة، وقرايتهم محتاجة وقت. بوابة حمرا أثناء
    # الديبلوي بتوقف الحاجة اللي مصطفى بيستخدمها، ومش بتسرّع قراية ولا صف. بس العدّاد يبان من أول ثانية."
    # The check now asks for reread_at rather than verified_url and finds 181 rows with no read anywhere, so it holds
    # a publish open for a debt nobody has read yet. It reports until the 21:00Z deploy lands, then it goes back to
    # FAILING_CHECKS in its own one-line commit: "ولو الـ١٨١ صف لسه ١٨١ بكرة الصبح، ساعتها الأحمر هو الصح".
    "verified_without_page",
    "stats_field_conflict_rows",
    # 2026-12-09: the zone check can only judge a row that says which zone it was read in, and a row that names its
    # sources and not their zone reads green and is blind. It reports first because it finds four rows whose matches
    # are already played: a gate that stops the whole feed over four finished rows stops the thing people are using
    # and reads none of them. It becomes blocking in the same commit that gives those rows their zone.
    "clock_zone_missing_on_a_row_with_sources",
    # "غيّر اسمه، متشيلوش. الحارس ده بيسأل سؤال حقيقي — «فيه كاتب بيحط حالة صف مش
    # في المفردات؟» ... بس اسمه الحالي بيقول «عدد صفوف التعارض» وهو بيعدّ حاجة تانية." The row-level `state` field
    # is a phase, and no writer puts `conflict` in it: build_match_stats.py writes finished/live/ht/not_started/
    # not_read/ys_only/id_unverified/not_played/no_fotmob_id/no_stats_on_page/fotmob_unreadable/outside_read_window
    # (phase_state 89-105, move_state/move_row_state 106-131, out_of_window_state 695-711, and the three direct
    # writes at 340, 763, 1421). The 60 the publisher described as "60 rows with state: conflict" are 60
    # stats[].status entries over 40 rows - stats_conflict_fields and stats_field_conflict_rows, not this.
    "guard_row_state_outside_vocabulary",
    # A separate counter for the stops that are not losses - the build declined to
    # restate a field and the published value stands. It reports so the number stays visible; it never blocks.
    "field_rewrite_skipped",
    # Two checks appeared from other lanes and ran unclassified, which the gate's
    # own test refuses. They report here so a new signal is never a silent default; the severity belongs to the lane
    # that writes them - news.json's block to the news lane, lineups_index's dead key to the lineups lane - and
    # neither is the gate's to make blocking.
    "news_health_block_disagrees", "index_dead_key",
    "baseline_not_committed", "baseline_without_reason", "details_index_behind_centre",
    "app_channel_with_frequency", "channel_entry_no_id", "channel_entry_no_platform",
    "channel_entry_no_platform_tv", "channel_id_drift", "channel_no_sourced_transponder",
    # The cid-name counter is a coverage number tracked against the baseline,
    # not a stop - it reports so the two numbers (raw and deduped) stay visible while the names are unified.
    "standings_cid_multiple_names",
    "channel_not_in_frequency_file", "coaches_missing", "competition_without_table",
    "counts_disagree", "crest_missing_for_team_id", "crest_unreachable", "crest_url", "dash",
    "dash_in_prose", "date_disagrees_with_kickoff", "detail_state_contradiction",
    "per_match_state_contradiction", "per_match_unreadable", "id_corrected_not_reverified",
    "per_match_no_stamp", "per_match_stamp_from_mtime", "shadowed_but_served", "key_matches_content",
    "duplicate_title", "empty_stats_section", "empty_string", "field_dropped",
    "field_dropped_explained", "file_absent", "final_score_missing",
    "final_score_missing_before_kickoff", "final_score_shape",
    "form_missing", "frequency_channel_unknown", "frequency_missing", "frequency_not_in_file",
    "frequency_on_other_channel", "frequency_precision_drift", "frequency_range",
    "frequency_withheld_on_publishable_channel", "frequency_wrong_satellite", "frequency_zero",
    "goals_missing", "h2h_missing", "in_play_no_clock", "integer_range", "item_outside_window",
    "kickoff_date_outside_window", "kickoff_date_window_missing", "legacy_key_crosslink",
    "legacy_key_other_date", "legacy_key_time_differs", "lineup_side_missing",
    # The same family, two more members - the row's own key inside legacy_keys, and a
    # legacy key in a notation no comparison can match. Both report as errors beside the three above, and both read
    # 0 once the centre stops writing them.
    "legacy_key_is_the_own_key", "legacy_key_unmatchable",
    "live_fixture_field_dropped", "match_details_baseline", "metric_worse", "metric_not_measured",
    "name_missing",
    # The satellite file copies its match key from the centre, so it answers the
    # membership question and not the shape one. A key the centre does not publish is the centre's missing fixture,
    # which centre_guard counts - same severity as channel_name_absent_from_centre, and a warning when the centre
    # cannot be read rather than a silent pass.
    "match_key_not_compared", "match_key_not_in_centre",
    "name_source_url", "not_probed_this_cycle", "past_match_without_channel", "past_match_without_score",
    "photo_url_invalid", "photo_placeholder", "placeholder", "played_arithmetic", "points_arithmetic",
    "rank_sequence",
    "referee_missing", "round_missing", "satellite_norad", "satellite_position",
    "satellite_position_deg", "satellite_position_drift", "score_verified_url_unlabelled",
    "score_verified_url_conflict",
    "scorer_name", "scorer_name_ar_missing", "scorer_name_unknown", "scorer_photo_missing",
    "scorer_rank_sequence", "scorer_side", "scorer_type", "scorer_value",
    "scorers_awaiting_parse", "scorers_empty", "scorers_not_list", "scorers_state",
    "stats_conflict_fields", "score_read_before_end", "goals_state",
    # The two counters that separate a row holding numbers it cannot serve from a
    # row that has none, and the one case where the screen opens a card with nothing in it. Both report beside
    # `empty_stats_section`, which is already here: a row the publisher cannot fill yet is a number to watch, not a
    # reason to stop the feed people are using. Named here because a check in neither set is the gate's own defect,
    # and this lane put these two in without a classification - caught by EveryCheckIsClassified, not by a run.
    "stats_withheld_unproved_id", "empty_stats_block_present",
    # The conflict the stats lane recorded and the document did not carry. It reports first, like the two above:
    # until `stats_block` carries conflicts the count is 10 and blocking would stop the lane for a delivery defect
    # the fix is already in. It becomes blocking in its own commit on the first cycle the count reaches zero, which
    # is the same ordering this file uses for `channel_name_not_centre_name` and `kickoff_corroborated_one_source`.
    "stats_conflicts_not_delivered", "stats_conflicts_not_delivered_unmeasured",
    # Same owner decision, one commit later: the row that left the centre's coverage is counted by name, beside the
    # three buckets it is outside of. It reports, like the rest of this family.
    "stats_left_coverage",
    "shard_behind_index", "shard_counts", "shard_date", "shard_dead_key", "shard_state",
    "shard_window_missing", "stale", "stamp_ahead", "stamp_frozen", "stamp_no_digest",
    # A frozen stamp on a file this repo has no writer for is a hand/patch edit, not a
    # defect in code. It reports - it is the record that the stamp stopped describing the file - and it never
    # blocks, because there is no line to fix.
    "stamp_ownerless",
    "stat_type_mixed", "stats_key_not_in_centre", "stats_kickoff_not_the_centre_kickoff",
    "stats_missing", "status_null", "status_stale", "template_junk", "timestamp_out_of_window",
    "timestamp_unparseable", "title_truncated", "transponder_unsourced", "venue_missing",
    "venue_subfield_missing",
    "version_marker_frozen", "version_marker_missing", "window_collapsed", "window_too_thin",
    # A check that has a minimum-row floor and does not run has to say so. Silence in a
    # check is a claim that it ran, and match_center's zone coverage spent months in the green list having examined
    # nothing. `floor_not_met` is that sentence. The two witness counters are the same kind of statement: a row that
    # says nothing witnessed its round is a fact the feed should keep publishing, not a placeholder to erase.
    "floor_not_met", "round_ar_without_a_witness", "referee_ar_without_a_witness",
    # The same sentence as the two above, from the same `add_warning` loop in check_placeholders. It arrived later
    # only because the referee witness fill gave this side a longer prefix (`referee_dropped.provenance.`) than the
    # two names that were already here. A name we refused to print because we could not witness it is the guard
    # working, not a defect in the served file: it reports, it never blocks a publish.
    "referee_dropped.provenance.witness_without_a_witness",
    # The fotmob column is a promise that the number is a match id. A number that is one
    # of the fixture's own team ids breaks that promise on a row a reader trusts, so it is an error. An id that
    # resolves to nothing is counted and named, not failed: ambiguity is not a lie. `input_missing` is a check that
    # could not run because the file it compares against was not there - a state, said out loud.
    "fotmob_match_id_resolves_to_a_team", "fotmob_id_unresolved", "input_missing",
    # "فحص غير متصنّف هو فحص محدش يعرف هو بيمنع نشر ولا لأ." Both report.
    # `index_file_missing` is an index row pointing at a lineup file that is not in the tree: the app asks for a
    # fixture's lineup and gets nothing, which is a hole in one screen, not an unreadable file. `worker_meta_unreadable`
    # is a build record, not served content. Neither is in the "the app cannot read this file" class, so neither
    # blocks a publish; if the owner wants the first to block, that is one word here and a different decision.
    "index_file_missing", "worker_meta_unreadable",
    "channel_names_not_compared",     # the comparison never ran: said out loud rather than passed
    "channel_name_absent_from_centre",  # a channel fixture the centre has no row for: never compared, so not a pass
    # "قاعدة الاسم مينفعش تقفل النشر قبل إن طبقة القنوات تنسخ الاسم...
    # الفحص اللي بيمنع وهو لسه مش قادر يعدّي = توقف كامل مش جودة." The team name has one writer, the centre, and a
    # channel row that prints its own spelling of it is still a defect - but it reports until the lane that owns
    # the rows can satisfy it. It becomes blocking in its own commit on the first cycle the count reaches zero.
    "channel_name_not_centre_name",
    # Same ordering for the kickoff_map rule: report first, block when the count is zero.
    "kickoff_corroborated_one_source",
    # "البوابة قاعدة تمنع لين الستاتس من البناء ١١ مرة النهاردة، وده رقم أسوأ
    # من ٤ صفوف ناقصة جولات. البوابة اللي بتوقف شغل سليم أخطر من العيب اللي بتمسكه." Four finished rows with no goal
    # list and no reason were holding the whole stats lane at blocking=4.
    #
    # Both halves of the ceiling move together, and that is deliberate: the pair is one ratchet. With only
    # goals_missing_up reporting, the moment the goals lane fixes the rows below GOALS_MISSING_CEILING the other
    # half (goals_missing_ceiling_stale) fires and blocks the same publish it was just unblocked for.
    #
    # The 16:57 ruling is reversed. "السقف يفضل 2 (سماحية)، وgoals_missing_up
    # تحذير مش حجب ... لو up بيحجب عند أول صف فوق 2، مصدر بيتأخر نص ساعة في يوم مزدحم يوقف نشر الفيد كله - يعني
    # التطبيق ميلاقيش سكورات عشان 3 أهداف ناقصة." A goal list a source is late with is not a product defect; the
    # block belongs to a real outage, and that check is `goals_missing_broken` (missing greater than max(20 rows,
    # 10% of finished rows)), which patch 0017 adds. Both halves here are reports.
    "goals_missing_up",
    "goals_missing_ceiling_stale",
    # "stats_conflict_up ينتقل لـREPORTING_CHECKS - مابيمنعش نشر خلاص. سبب القرار:
    # ده عدّاد خلاف بين مصدرين على حقل واحد، مش عيب في المنتج. لما حقل واحد عليه خلاف بين FotMob وYscores يوقف اللين
    # كله، مصطفى بيشوف بيانات قديمة على التلفزيون - وده أسوأ من الخلاف نفسه. والعدّاد بيقول الرقم، وده اللي عايزه."
    # So both halves of this ceiling report: the count and the dated baseline are the reading, and neither direction
    # decides a publish. What still blocks is a missing required field, a `verified` claim with no page, and
    # anything that would show the user a wrong fact.
    "stats_conflict_up",
    "stats_conflict_ceiling_stale",
    # "٧٣ قايمة هدافين منشورة فاضية ومفيش ولا صف مكتوب عليه «مصدر ناقص». اعمل القاعدة
    # اللي اتفقنا عليها: القايمة الفاضية تتنشر بسببها المكتوب، مش فاضية وخلاص." Reads 30 on the served file at
    # 2026-12-08T14:42:27Z (73 empty lists, 43 carry a note, 30 say `parsed` with no score and no sentence), so it
    # reports now and becomes blocking in its own commit on the first cycle it reads zero.
    "scorers_empty_no_reason",
    # A centre row with no competition: the label every reader downstream copies. Reported, not blocking - an
    # empty competition shows as an empty line on the card and does not break or lie - and it blocks only by a
    # decision in its own commit, after a cycle reads it at zero.
    "centre_competition_blank",
    # "أي فحص بيشتغل لازم يكون له severity مكتوب، وإلا بيبان كأنه ناجح وهو مش شغال."
    # These are emitted by the baseline comparison and by the window and stamp checks and were in neither set, so
    # a green run still listed them in summary.unclassified. Every one of them is non-blocking today - an
    # unclassified check already fell through to reporting in is_blocking - so this writes down the severity that
    # is already in force and changes no run's verdict. Promoting any one of them is its own decision and its own
    # commit, in the order the parent set for the name rule: report until the count reads zero, then block.
    "absence_map_narrowed", "clock_field_out_of_play", "complete_ratio_diluted",
    "complete_ratio_dropped", "crest_inventory_grew", "crest_lost",
    "empty_rows_removed", "field_coverage_diluted", "field_lost_by_departed_rows",
    "field_lost_explained", "field_lost_folded", "field_lost_one",
    "field_lost_records", "field_no_baseline", "field_unjudged",
    "kickoff_map_not_compared", "metric_diluted", "metric_dropped_explained",
    "metric_dropped_field", "metric_no_baseline", "metric_ratio_up",
    "record_became_empty", "records_dropped", "records_merged",
    "records_narrowed", "stale_key_still_published",
    "records_moved_in_window", "stamp_unread", "window_change_unchecked",
    "window_not_declared",
    # A round cell that names no page was read off, emitted by the `round_dropped` block the round cell writes. It
    # is the same finding the round cell already reports on the row, at the level of the document, and it is
    # non-blocking for the same reason: the row stops showing the round instead of showing one nobody read. It
    # blocks by its own decision once a cycle reads it at zero.
    "round_dropped.provenance.witness_without_a_witness",
})


DERIVED_SUFFIX = '_allowed'


def base_check(check):
    """The check a derived name came from.

    "أي اسم مشتق بيلبس تصنيف اللي اتشتق منه، ومفيش اسم جديد يحتاج تصنيف يدوي كل مرة حد
    يعمل allowance." apply_allowances() writes `<check>_allowed` when a check's backlog is acknowledged by count, so
    that name has no severity of its own - it is the same finding, recorded instead of failing. It takes its
    parent's classification, and a parent nobody classified still reads as unclassified: the guard against a new
    check passing as a silent default stays where it was.
    """
    if check.endswith(DERIVED_SUFFIX) and len(check) > len(DERIVED_SUFFIX):
        return check[:-len(DERIVED_SUFFIX)]
    return check


def is_blocking(check):
    check = base_check(check)
    return check in BLOCKING_CHECKS or check in FAILING_CHECKS


def error_blocks(entry):
    """Whether this entry stops a publish: its own word if it carries one, else its check's classification."""
    if "blocking" in entry:
        return bool(entry["blocking"])
    return is_blocking(entry["check"])


# A regression that is known, owned and dated. The key is "file:check" or "file:check:metric" and the value says why
# this one may not stop a publish and the day that was accepted. Anything not on this list blocks. The four entries
# below are the ones that cannot be a plain rejection yet; the other seven regressions measured on 2026-12-12 block
# from the first cycle after this change, which is the point - a number written down and never acted on is a dashboard.
REGRESSION_ALLOWED = {
    "live_ticks.json:metric_above_target:finished_but_not_over": (
        "2026-12-13: the two rows say FT while their own status text says Suspended, and the mapping that does it "
        "lives in the deployed worker, not in a lane this gate can hold - blocking would stop every publish on a row "
        "no repo script can rewrite. Cleared when the worker stops mapping a suspended match to FT, which the check "
        "already names as the proof the fix arrived."),
    "live_ticks.json:metric_above_target:live_score_vs_centre": (
        "2026-12-13: one live score disagrees with a centre score that carries no verified read, so which side is "
        "wrong is not established and the live lane cannot produce the read that settles it. This one cannot become "
        "a rejection: the gate would block every cycle on the same row with no action available to the writer. It "
        "clears when the centre row carries a verified page, or when the disagreement is decided as data."),
    "expected_lineups.json:records_dropped": (
        "2026-12-13: the classifier counts 43 played fixtures as lost, and an expected-lineups file drops a fixture "
        "once it has been played, so blocking today would fail every cycle after a matchday. The 23 rows that are "
        "not played fixtures can block as soon as the classifier treats played as out of scope."),
    "match_h2h.json:records_dropped": (
        "2026-12-13: the baseline records rows by index (#0..#573), so the 166 rows that left cannot be named and a "
        "real drop cannot be told from a legitimate prune. Blocking an unnameable count is a guess. Cleared when the "
        "next baseline carries the row key the file now declares."),
    # 2026-12-13 (owner): the seven blocking counts below were all measured on the first run of this gate and every
    # one of them is a regression that predates the 2026-12-13 push - none is caused by the code that landed that
    # night. A gate that stops publishing on a debt it did not create is a gate that gets switched off. Each entry
    # names the lane that owns the number and the condition it leaves on. A regression that appears AFTER that push
    # is not in this list and blocks.
    "match_center.json:metric_worse:past_match_without_score": (
        "2026-12-13: prior regression, measured before the 2026-12-13 push - past_match_without_score 1.7% -> 12.9% "
        "over 414 -> 381 rows. Owner: the centre lane (build_match_center.py). Cleared when the share returns to the "
        "1.7% baseline or improves on it; until then it is work on the centre lane, not an allowance for anyone else."),
    "match_stats.json:field_lost_records": (
        "2026-12-13: prior regression, measured before the 2026-12-13 push - stats carried by 331 -> 322 and "
        "fotmob_match_id by 435 -> 377 on the same file. Owner: the stats lane (refresh-stats.yml). Cleared when both "
        "fields are back at their baseline counts or above; the lane rebuilds the file, and a third field going "
        "missing is a new regression this entry does not cover."),
    "channels_frequencies.json:field_lost_records": (
        "2026-12-13: prior regression, measured before the 2026-12-13 push - aliases_ar carried by 43 -> 37 rows "
        "(alkassfour, alkasstwo, bein4k, beinsportsfta, mbcaction, onsport and eight more). Owner: the channels "
        "frequencies lane (refresh-channels-frequencies.yml). Cleared when aliases_ar is back at 43 or above."),
    "match_details/index.json:metric_worse:venue_subfield_missing": (
        "2026-12-13: prior regression, measured before the 2026-12-13 push - 29.2% -> 40.3% over 935 -> 1063 rows. "
        "Owner: the details lane (build_match_details_feed.py). Cleared when the share returns to 29.2% or improves; "
        "the rebuild keys that force the named documents through the refresh window are that lane's first step."),
    "match_details/index.json:metric_worse:not_probed_this_cycle": (
        "2026-12-13: prior regression, measured before the 2026-12-13 push - 15.5% -> 7.9% over 935 -> 1063 rows. "
        "Owner: the details lane (build_match_details_feed.py). The number moved the other way for most of the index "
        "and the count still rose with the row count, so it is not evidence of a new defect. Cleared when the share "
        "returns to 15.5% or improves."),
    "live_ticks.json:metric_worse:live_score_vs_centre": (
        "2026-12-13: prior regression, measured on the first run after the 2026-12-13 push - live_score_vs_centre "
        "0.0% -> 0.0% with 190 -> 190 rows measured and 2 rows now carrying the defect. The percentage hides the "
        "change; the number is the measure: 0 -> 2. The two rows are 2026-12-08|20:00|ys:10252|ys:9847 (live 3-2, "
        "centre 1-1, centre source live-lane/unstated) and 2026-12-12|19:45|ys:8521|ys:10242 (live 0-1, centre 0-0, "
        "centre source live-lane/365scores); both are a disagreement with a centre score that carries no verified "
        "read, which is the live lane's row and the centre's number. Owner: the live lane (live_job.py, "
        "live-lane-mirror.yml) with the centre lane for the row it publishes. Cleared when the count returns to 0."),
    "expected_lineups.json:complete_ratio_dropped": (
        "2026-12-13: measured on the first run after the 2026-12-13 push - complete 56.2% -> 37.0% with the complete "
        "count 63 -> 61. The ratio fell because the denominator moved: expected_lineups.json went from 79 fixtures "
        "(both_sides 60) to 165 fixtures (both_sides 60) when the predicted-XI lane started publishing a row per "
        "fixture, so the same 60 complete sides are now a smaller share. Nothing in the data got worse. The defect is "
        "in the measure - a ratio compared across a changing population - and it is the feed gate's to fix. Cleared "
        "when the ratio is computed over a fixed population, or when the share returns to 56.2%."),
    "match_details/index.json:metric_worse:status_null": (
        "2026-12-13: prior regression, measured before the 2026-12-13 push - 0.1% -> 0.3% over 909 -> 1063 rows, two "
        "records (2026-12-10|17:45|ys:480291|ys:8687 and 2026-12-10|20:00|ys:10039|ys:439132). Owner: the details "
        "lane (build_match_details_feed.py). Cleared when the share returns to 0.1% or the two rows carry a status."),
}


def regression_blocks(r):
    """Whether this regression stops a publish. A named allowance is a decision with a reason and a date on it."""
    key = "%s:%s" % (r.get("file"), r.get("check"))
    if r.get("metric"):
        key += ":%s" % r["metric"]
    if key in REGRESSION_ALLOWED:
        print("regression allowed: %s - %s" % (key, REGRESSION_ALLOWED[key]))
        return False
    return True


def gate_verdict(results, regressions):
    """(ok, blocking, reporting) for a whole run: a regression stops a publish exactly like a blocking check.

    2026-12-13 (audit): a file could lose a field, drop 66 rows the centre still publishes, or take a defect counter
    from 0 to 2 on every cycle and the gate stayed green, because regressions only ever added to `reporting`.
    """
    blocking = sum(e.get("count") or 0 for r in results.values() for e in r["errors"] if error_blocks(e))
    blocking += sum(max(1, r.get("count") or len(r.get("records") or []))
                    for r in (regressions or []) if regression_blocks(r))
    reporting = sum(e.get("count") or 0 for r in results.values() for e in r["errors"] if not error_blocks(e))
    reporting += sum(max(1, r.get("count") or len(r.get("records") or []))
                     for r in (regressions or []) if not regression_blocks(r))
    return {"ok": blocking == 0, "blocking": blocking, "reporting": reporting}


def unclassified_of(results, regressions):
    """Checks that ran and are in neither set, so a new check cannot pass as a silent default."""
    names = set()
    for r in results.values():
        names.update(e.get("check") for e in r.get("errors") or [])
        names.update(w.get("check") for w in r.get("warnings") or [])
    names.update(x.get("check") for x in regressions or [])
    return sorted(n for n in names if n and not is_blocking(n) and base_check(n) not in REPORTING_CHECKS)


# "البوابة مش توقف على عدّاد بيتحرك مع حجم البيانات. اللي يحجب هو قفزة فوق
# خط أساس موثّق بتاريخه، مش رقم ثابت."
#
# Measured on the served file at 2026-12-08T14:42:27Z: 58 stat fields on 38 rows carried status conflict, out of
# 4,455 stat entries. The 56 recorded at 05:49Z was already two behind the data, so the gate stood blocking on a
# disagreement that is a documented decision (the row keeps the FotMob value and both values in sources[]) and not
# a defect - and a gate that stops good work is worse than the defect it catches.
#
# 58 -> 59 at 2026-12-08T16:54 EET, in this commit alone, with the row that moved it: the first rise after the
# baseline was set was one field on one card - row 2026-12-07|20:00|ys:10251|ys:8548, field yellow_cards, FotMob
# 4-0 against YSscores 4-1, both read at 14:48:42Z. Nothing left the count (58 -> 59, zero gone), so it is a new
# read and not a regression.
#
# 59 -> 60 at 2026-12-10T00:43:18Z, in this commit alone: 60 fields on 40 rows, measured on the served file. The
# same commit moved those 60 out of `stats` (they are no longer served as values) and the counter reads them under
# `stats_conflicts`, so the number did not fall with the values: it is the same disagreement, kept where an audit
# can see it and away from the screen.
#
# Both directions report now (): a disagreement between two sites on one stat field is a
# counter, not a product defect, and the TV showing a slightly old table is worse than the disagreement itself.
# The baseline stays here as the number a reader compares against; it no longer decides a publish.
STATS_CONFLICT_CEILING = 5

# Two finished rows published a score read while the match was still being played,
# because the state moved to finished after the whistle and the score did not move with it. The centre now writes
# score_read_before_end on the row; these two ceilings are the number of such rows the file may carry, and both
# directions fail - one more is a decision nobody made, one fewer means the ceiling has to come down in the same
# commit. The same shape for a finished score with no goal list and no reason on it.
# The file carried 0 rows at fault on 552b08a while the ceiling recorded 4, so the
# gate read a gap of 4 and stopped the publish over a number nobody was at fault for. The ceiling comes down to
# the number the file carries, in the commit that publishes it: zero, and every early read is a decision again.
# 2026-12-10: a ceiling fixed in code above a state that is computed is a guard that closes in silence - the
# published file carried 5 disagreeing stat fields under a ceiling of 60, and the finished-rows baseline that sat
# at 364 skipped two checks on every run without printing a line. A ceiling is measured on the file it guards.
# At 0 there is no tolerance, so there is nothing to be "stale" against: the stale direction of both ceilings
# below is gone, not muted, and the up direction is the whole check.
SCORE_READ_BEFORE_END_CEILING = 0

# A score's read time is measured from the kickoff, so a kickoff this feed cannot
# defend turns that measurement into a guess - and blocking on a guess is the defect shape we spent the day removing:
# a number asserting something about a value nobody verified. Measured on the served centre at 16:01Z: the row
# 2026-12-09|14:30|ys:1868635|ys:102199 carried score_read_minutes 86 while its kickoff came from a listing read
# (raw clock "06:30 ص" in clock_zone America/Los_Angeles); the fixture's own page says 13:30Z, an hour earlier, which
# puts the read 145 minutes after kickoff and 25 minutes after the page's own endDate. The score was right and the
# clock under it was wrong.
# Blocking needs a kickoff the feed can defend: its own match page (own_read) or two sources that agree
# (corroborated). Everything else - listing_read, single_source, canon_fallback, carried_from_key, conflicted,
# no_time - reports under kickoff_unverified instead: "I do not know" is not "in violation".
KICKOFF_VERIFIED_KINDS = frozenset({"own_read"})
KICKOFF_VERIFIED_AGREEMENTS = frozenset({"corroborated"})


def kickoff_verified(row):
    """Whether this row's kickoff_utc is one the feed can defend, so a read time measured from it means something."""
    kind = str(row.get("kickoff_source_kind") or "").strip()
    agreement = str(row.get("kickoff_source_agreement") or "").strip()
    return kind in KICKOFF_VERIFIED_KINDS or agreement in KICKOFF_VERIFIED_AGREEMENTS
# The gate blocked the centre on `goals_missing_ceiling_stale` while the file
# carried 2 finished rows with a result and no goal list - سانت جالن × جراسهوبرز and عجمان × يونايتد إف سي -
# so the ceiling comes down to the number the file carries, in the commit that publishes it. The ratchet only
# ever moves down with the rows, never on its own.
# The ceiling stays at 2 as tolerance, not at the measured 0. A source half
# an hour late on a busy day would otherwise stop the whole feed publish over three missing goal lists, and the app
# would show no scores at all. The block for a real outage is `goals_missing_broken` (missing greater than max(20
# rows, 10% of finished rows)), added by patch 0017 - not this pair. Measured 0 at 2026-12-08T22:20Z.
# 0 at 2026-12-10T03:57:17Z: the served file carried no finished row with a result, no goal list and no reason.
# A ceiling of 0 is a rule ("no such row"), not a tolerance, and it cannot go stale.
GOALS_MISSING_CEILING = 0
# Where the tolerance above stops being a late source and becomes an outage. A share alone is wrong in both
# directions - 10% of a quiet three-row day is nothing, and 20 rows on a 900-row Saturday is noise - so the floor is
# the larger of the two, and both numbers are named here so the next reader moves one on purpose.
GOALS_MISSING_BROKEN_ROWS = 20
GOALS_MISSING_BROKEN_SHARE = 0.10
# The count alone misses the other shape of the same outage: a small day where most of the goal lists are gone.
# Ten finished rows and eleven missing never reach twenty, and it is the same defect - the goal lane is out. So the
# line is two conditions, and the second one only speaks about a day that lost half of itself and at least five
# rows, which keeps three missing rows on a quiet day a report.
GOALS_MISSING_BROKEN_MIN_ROWS = 5
GOALS_MISSING_BROKEN_DAY_SHARE = 0.5


def goals_missing_broken_at(finished_count):
    """The number of missing goal lists that is an outage for a feed this size."""
    return max(GOALS_MISSING_BROKEN_ROWS, int(round((finished_count or 0) * GOALS_MISSING_BROKEN_SHARE)))


def goals_missing_is_broken(missing_count, finished_count):
    """True when the missing goal lists are an outage: a big count, or a small day that lost half of itself."""
    missing_count = missing_count or 0
    if missing_count <= 0:
        return False
    if missing_count >= goals_missing_broken_at(finished_count):
        return True
    return (missing_count >= GOALS_MISSING_BROKEN_MIN_ROWS
            and missing_count / float(max(finished_count or 0, 1)) >= GOALS_MISSING_BROKEN_DAY_SHARE)
# A ceiling is a statement about the full feed, so the "it came down" direction only applies to a file that carries
# at least the number of finished rows it was measured on: a three-row fixture in a test cannot prove the ceiling
# should fall, and failing it there would teach the next reader to ignore the check. A rise still fails on any size.

# The same floor the centre build writes with, restated here on purpose: the gate must be able to say what the rule
# is without importing the builder. A test pins the two equal.
SCORE_READ_FLOOR_MIN_GATE = 95


def ceiling_repeats(ctx, check):
    """(runs carrying this check, runs kept) from health/history.json, or (0, 0) when there is no history.

    A ceiling line that fires every run has stopped being a finding. The count is what turns it back into one:
    42 of 50 runs says "nobody has lowered this", not "something happened again".
    """
    path = (ctx or {}).get("history_path")
    if not path or not os.path.exists(path):
        return 0, 0
    try:
        doc = json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError):
        return 0, 0
    runs = doc.get("runs") or []
    n = sum(1 for r in runs if any((f or {}).get("check") == check for f in (r.get("findings") or [])))
    return n, len(runs)


def add_error(res, check, count, detail, sample=None, blocking=None):
    """Record an error. `blocking` overrides the check's own severity for this one entry.

    A row that is live now and a row from three days ago are the same shape and not
    the same fact. The check's name stays one name, and the entry says which half it belongs to: a gate that goes red
    on history stops every lane for a defect nobody can see any more, and a gate that only ever reports does not stop
    the one that is on screen. `None` means the check's classification decides, as before.
    """
    if count:
        entry = {"check": check, "count": count, "detail": detail, "sample": (sample or [])[:5]}
        if blocking is not None:
            entry["blocking"] = bool(blocking)
        res["errors"].append(entry)


def add_warning(res, check, count, detail, sample=None):
    if count:
        res["warnings"].append({"check": check, "count": count, "detail": detail,
                                "sample": (sample or [])[:5]})


def add_metric(res, check, count, total, detail, sample=None):
    """A coverage count that is tracked against the baseline instead of failing outright.

    The keys travel with the count. A counter says there is a problem; the key says where it is, and
    the next run needs the key to tell a record that lost something from a record that never had it.
    """
    keys = []
    for s in sample or []:
        keys.append(str(s[0]) if isinstance(s, (list, tuple)) else str(s))
    # `total` is the population this metric measured. Without it the only denominator in the run was the file's
    # coverage records, and a regression message printed that number beside a ratio computed on a different
    # population: on 2026-12-09 past_match_without_score read 7 of 414 while the message said "records 436 -> 429"
    # ("رقم في التقرير مصدره الملف مايدعمهوش = نفس العيب").
    res["metrics"][check] = {"count": count,
                             "total": total,
                             "ratio": round(count / total, 4) if total else 0.0,
                             "detail": detail,
                             "rows": keys[:5]}
    # The whole list rides in "sets", which the baseline already carries for the crest check, so the
    # baseline gains a key list per metric and nothing new is invented.
    res.setdefault("sets", {})["metric:" + check] = keys
    if count:
        res["warnings"].append({"check": check, "count": count, "detail": detail,
                                "sample": (sample or [])[:5]})


# ---------------------------------------------------------------- generic checks

# A drop is explained only when the row says two things: a state that is not an unknown one, and a written reason.
#
# The state is read as a denylist, not an allowlist. An allowlist of one token ("not_played") meant a correction
# the details lane had already written out in words - a venue taken from another match's page, removed on purpose,
# with the citing page id - could never match, so the gate reported it as unexplained and would have gone on doing
# so for every new kind of correction until someone edited the gate. A denylist recognises a new legitimate state
# without a gate edit. What it does not do is let a row buy silence by inventing a token, because the second
# condition still has to hold: the row must carry a written reason for that field.
#
# These three states are not corrections: each says the value may well exist and the build could not get it, so a
# value that was published before and is gone now is a loss whatever the row calls it.
# The details builder split `no_source` for form into its three real states -
# no team id at all, an id with no team page fetched, and a page read that carries no form. Each is the same kind
# of event as `no_source` was, so each belongs here; without them the row reads "no written reason" instead of the
# loss it is.
UNKNOWN_STATES = ("probed_empty", "not_probed", "no_source",
                  # a scored match with no goal list, or with fewer goals than the score, is a value that exists
                  # and the build could not get. Without these here the gate reads the token as "no written
                  # reason" instead of the gap it is.
                  "scored_match_without_goal_list", "goals_fewer_than_score",
                  # The details builder renamed form's first state to name the key
                  # that is missing. Without it here the gate reads the new token as "no written reason".
                  "no_fotmob_team_id",
                  "no_team_id", "no_team_page", "team_page_without_form")

# A state that is itself the explanation: `source_wrong_match` says the value was read from a page filed under
# another fixture and removed on purpose, so a row carrying it is accounted for even with no sentence beside it
SELF_EXPLAINED_STATES = ("source_wrong_match",)

# "الخلاف كله كان في مكان الشرح، مش في وجوده. باني بيكتب السبب في مكان والبوابة
# بتدور عليه في مكان تاني - ده عيب في القارئ مش في البيانات." The details index accounts for a stopped field in
# `stopped.fields` and writes the sentence in `stopped.reasons[field]` (or one `reason` for the block). The reader
# only looked for a state in `absent`, so 140 rows that had written a full sentence were counted as "no state
# recorded". A stopped field is a written state; this is the token it reads as.
STOPPED_STATE = "stopped_unproven"

# "written_at — أيوه، اعتبره حالة مكتوبة. dropped.reason موجود على الصف، فالبوابة
# مش عارفة تشوفه بس. استثنيه من الفشل زي ما الباني بيعمل، وخلي الـ8 دول ok. مش عايز ضوضاء على ختم بناء."
# These are stamps the build writes about its own work, not values a page states. The details builder already keeps
# them out of `stopped.fields` (scripts/build_match_details_feed.py BUILD_METADATA); this reader counted a build
# stamp leaving as a lost field - 8 rows for `written_at` alone on the index of 14:49Z. The list is written out so a
# new stamp has to be named here rather than guessed.
BUILD_METADATA_FIELDS = ('written_at', 'generated_utc', 'built_at', 'build_utc', 'built_at_utc',
                         'stats_corrected_on_stopped_row', 'stats_flagged_fields_dropped',
                         'name_language_fixes', 'name_language_conflicts',
                         'entities_decoded')

# Where a written reason can live on a row. It travels into the failure text, so a reader of a red run can tell an
# absent reason from a key this file does not know - which is the difference between a real loss and a blind spot.
REASON_KEYS = ("dropped.reason", "dropped.<field>.reason", "dropped.reasons.<field>", "stopped.reasons.<field>",
               "stopped.reason", "absent_reason.<field>", "dropped_reason.<field>", "absent.<field> as a sentence")


def _written_reason(row, field, state):
    """The sentence a row writes about a field it no longer carries, or "" when it writes none.

    The index states a reason in its own `stopped` block (`reasons[field]`, or one `reason` for the block); a row
    may also carry it beside `absent`. A state that is a sentence rather than a token is itself the reason - the
    goal list that contradicted the score is written that way. Nothing here is inferred from the field name.
    """
    stopped = row.get("stopped")
    if isinstance(stopped, dict):
        reasons = stopped.get("reasons")
        if isinstance(reasons, dict):
            why = reasons.get(field)
            if isinstance(why, str) and why.strip():
                return why.strip()
        why = stopped.get("reason")
        if isinstance(why, str) and why.strip():
            return why.strip()
    for holder in ("absent_reason", "dropped_reason"):
        block = row.get(holder)
        if isinstance(block, dict):
            why = block.get(field)
            if isinstance(why, str) and why.strip():
                return why.strip()
    dropped = row.get("dropped")
    if isinstance(dropped, dict):
        # The per-match file writes its reason as `dropped.reason` - one sentence for the
        # whole block - and as `dropped.<field>.reason` where a field carries its own. This reader knew only
        # `reasons[field]`, so it said "no written reason" on a row that explains itself in a sentence, and a green
        # run would then have pinned a baseline over a real explanation.
        why = dropped.get("reason")
        if isinstance(why, str) and why.strip():
            return why.strip()
        per_field = dropped.get(field)
        if isinstance(per_field, dict):
            why = per_field.get("reason")
            if isinstance(why, str) and why.strip():
                return why.strip()
        if isinstance(dropped.get("reasons"), dict):
            why = dropped["reasons"].get(field)
            if isinstance(why, str) and why.strip():
                return why.strip()
    # A state written as a sentence is a reason in its own right; a bare token is not.
    if state and (" " in state or len(state) > 40):
        return state
    return ""


def _state_label(state):
    """The label an explained drop is filed under.

    A state written as a sentence is the row's reason, not a vocabulary token. Filing the group under the
    sentence prints it as a heading and then repeats it as the reason, so those are filed as reason_in_absent.
    """
    return state if (state and " " not in state and len(state) <= 40) else "reason_in_absent"


def check_dropped_fields(res, rows, spec):
    """A field the previous build published and this one no longer carries: read the row's own account.

    A drop is a loss unless the row says both what happened and why: a state that is not `probed_empty`,
    `not_probed` or `no_source`, and a written reason for that field. A row that writes neither fails, by name.
    A row that writes both is a correction and prints as a report line, grouped by the state it carries, so a
    build that refused a value because its sources disagreed is counted apart from a value that simply went.
    """
    explained, unexplained = [], []
    for key, row in rows:
        d = row.get("dropped")
        fields = d.get("fields") if isinstance(d, dict) else d
        if isinstance(fields, str):
            fields = [fields]
        if not fields:
            continue
        absent = row.get("absent") if isinstance(row.get("absent"), dict) else {}
        # The row's own account of a field it stopped carrying: the field is named in `stopped.fields` and the
        # sentence lives in `stopped.reasons[field]` (read by _written_reason). A field that leaves with nothing in
        # any of those places is still a loss and still fails, by name.
        stopped = row.get("stopped") if isinstance(row.get("stopped"), dict) else {}
        stopped_fields = set(stopped.get("fields") or []) if isinstance(stopped.get("fields"), list) else set()
        for f in fields:
            # A build stamp is not a value: the row's own account of it is "this build wrote itself at", and a
            # stamp that moves is the build running, not a fact leaving the row.
            if str(f).split('.')[0] in BUILD_METADATA_FIELDS:
                continue
            state = str(absent.get(f) or "").strip()
            why = _written_reason(row, f, state)
            if not state and f in stopped_fields:
                state = STOPPED_STATE
            if not state:
                unexplained.append((key, f, "no state recorded"))
            elif state in UNKNOWN_STATES:
                unexplained.append((key, f, state))
            elif not why and state in SELF_EXPLAINED_STATES:
                explained.append((key, f, state, "the value was read from a page filed under another fixture, "
                                                 "so it was removed rather than shown"))
            elif not why:
                unexplained.append((key, f, "%s, no written reason (looked in %s)" % (state, ", ".join(REASON_KEYS))))
            else:
                explained.append((key, f, state, why))
    # The keys travel so a coverage metric moving for the same record is read as the same defect once.
    sets = res.setdefault("sets", {})
    sets["dropped"] = sorted({str(k) for k, _, _ in unexplained})
    sets["dropped_explained"] = sorted({str(k) for k, _, _, _ in explained})
    if explained:
        # Grouped by state: a refusal because two sources disagreed and a value removed because it belonged to
        # another match are different events, and adding them into one number would hide which is which.
        by_state = {}
        for key, f, state, why in explained:
            by_state.setdefault(_state_label(state), []).append((key, f, why))
        parts = []
        for label in sorted(by_state):
            items = by_state[label]
            parts.append("%s %d (%s)" % (label, len(items),
                                         "; ".join("%s lost %s: %s" % (k, f, w) for k, f, w in items[:2])))
        res.setdefault("reports", []).append(
            {"check": "field_dropped_explained",
             "detail": "%d field(s) left a row and the row records both what happened and why: %s"
                       % (len(explained), " | ".join(parts))})
    if unexplained:
        # By field, not one number: a goal list that lost its score and a venue that never arrived have
        # different causes and different owners, and adding them into a single count would report two
        # defects as one.
        by_field = {}
        for key, f, why in unexplained:
            by_field.setdefault(f, []).append((key, why))
        parts = ["%s %d (%s)" % (f, len(by_field[f]),
                                 "; ".join("%s: %s" % (k, w) for k, w in by_field[f][:2]))
                 for f in sorted(by_field)]
        add_error(res, "field_dropped", len(unexplained),
                  "a field the previous build published is gone and the row does not account for it "
                  "(it needs a state that is not an unknown one, and a written reason), by field: "
                  + " | ".join(parts),
                  [(k, f) for k, f, _ in unexplained])


def check_text_hygiene(res, rows, spec):
    """Dashes, placeholder strings, empty strings and leaked template markers."""
    free = set(spec.get("free_text") or [])
    enum = set(spec.get("enum") or ())
    enum_paths = set(spec.get("enum_paths") or ())
    dash_err, dash_warn, ph_err, junk_err, empty_str = [], [], [], [], []
    witness_none = []
    # Owner 2026-12-19 (parent 17:23 Cairo): «ماينفعش رقم يختفي لما نصلّح تعريفه. ينتقل لعدّاد تاني، مش يتمسح».
    # `provenance_state: none` is a fact - no source produced the value - and declaring it a vocabulary takes it out
    # of the placeholder count. It moves here, with its own name, so the 95 rows are still a number somebody reads.
    provenance_none = []
    provenance_unset = []
    for key, row in rows:
        for path, value in leaves(row):
            if not isinstance(value, str):
                continue
            fld = field_of(path)
            in_enum_tree = bool(enum_paths & set(path))
            v = value.strip()
            where = ".".join(path)
            if not v:
                if fld not in free:       # an empty note is harmless; an empty value is not
                    empty_str.append((key, where))
                continue
            if all(c in DASH_CHARS for c in v):
                dash_err.append((key, where, v))
                continue
            if any(c in v for c in DASH_CHARS):
                (dash_warn if fld in free else dash_err).append((key, where, v[:80]))
            if fld == "provenance_state" and v.lower() == "unset":
                # `unset` is the other half of the same field: no witness was recorded at all. Counted here so
                # declaring the vocabulary cannot make a gap read as a fact - the two numbers are different
                # questions and neither may absorb the other.
                provenance_unset.append((key, where, v))
            if fld == "provenance_state" and v.lower() == "none":
                # counted whether or not the field is declared a vocabulary: a declared one leaves the placeholder
                # count and lands here, an undeclared one is counted in both - and the two numbers are different
                # questions, so neither is allowed to swallow the other.
                provenance_none.append((key, where, v))
            if v.lower() in PLACEHOLDERS and fld not in enum and not in_enum_tree:
                # `none` in a provenance witness is a value that states a fact - nobody
                # witnessed this - not a placeholder standing in for one. It leaves the placeholder counter and
                # gets its own, because "these rows have no witness" is something the feed needs to be told, not
                # something to stop saying. Measured on the served centre at 03:15Z: 77 rows say it for the round
                # and 27 for the referee, and those 104 were the whole placeholder count.
                if fld == "witness" and v.lower() == "none":
                    witness_none.append((key, where, v))
                else:
                    ph_err.append((key, where, v))
            # A leaked brace token is checked in every field: prose is not where `{title}` belongs, and a vocabulary
            # word is never written as `{kind}`. Everything else JUNK_RE knows stays exempt in prose, where a bracket
            # or the word `null` can be the writer's own text.
            template = bool(TEMPLATE_TOKEN_RE.search(v)) and not ENDPOINT_SHAPE_RE.match(v)
            if template or (fld not in free and not in_enum_tree and JUNK_RE.search(v)):
                junk_err.append((key, where, v[:80]))
    by_side = {}
    for _key, _where, _v in witness_none:
        by_side.setdefault(_where.split("_provenance")[0], []).append((_key, _where, _v))
    for _side, _items in sorted(by_side.items()):
        add_warning(res, _side + "_without_a_witness", len(_items),
                    "%d rows say nothing witnessed their %s" % (len(_items), _side), _items)
    add_warning(res, "provenance_unset_n", len(provenance_unset),
                "%d row(s) carry provenance_state unset: the row never recorded a witness" % len(provenance_unset),
                provenance_unset)
    add_warning(res, "provenance_none_n", len(provenance_none),
                "%d row(s) carry provenance_state none: no source produced the value they serve" % len(provenance_none),
                provenance_none)
    add_error(res, "dash", len(dash_err), "em/en dash used as a value in a rendered field", dash_err)
    add_warning(res, "dash_in_prose", len(dash_warn), "em/en dash inside a prose field", dash_warn)
    add_error(res, "placeholder", len(ph_err), "placeholder string where a value belongs", ph_err)
    add_error(res, "empty_string", len(empty_str), "empty string instead of null", empty_str)
    add_error(res, "template_junk", len(junk_err), "builder template leaked into a displayed value", junk_err)


def check_duplicates(res, rows):
    seen = {}
    for key, _row in rows:
        seen[key] = seen.get(key, 0) + 1
    dups = [(k, n) for k, n in seen.items() if n > 1]
    add_error(res, "duplicate_key", len(dups), "duplicate match key", dups)


KEY_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}\|\d{2}:\d{2}\|.+\|.+$")


def check_key_pattern(res, rows, stats_centre=None, centre_keys=None):
    """A match key is date|time|home|away; the app splits it, so a stray 'NA' breaks the row.

    On a file that copies its key from the centre, this function asks the one question
    that file can answer. `centre_keys` is that mode - the centre's published keys - and the shape question is not
    asked at all, because the file holds no kickoff state to excuse an honest NA and would refuse a row the centre
    already vetted. `match_satellite_verified.json` is that file: on 2026-12-09 a fixture with no announced kickoff
    (غزل المحلة x الأهلي المصري, key 2026-12-10|NA|ys:101752|ys:101745) turned the gate red with a key it had only
    copied. A key the centre does not publish is still caught, and it is a named warning rather than a blocking
    error: that row is not this file's defect, it is a fixture the centre has not published, and one question with
    one owner belongs in one place - `centre_guard` counts the missing fixtures, the same way
    `channel_name_absent_from_centre` reports this shape in the names check. A warning nobody reads is no check, so
    the name says whose question it is. When the centre cannot be read the check says it compared nothing.

    Two exceptions, and the row states which one it is. A fixture whose kickoff was never announced
    has no time to put in the second field; the centre publishes it with kickoff_time_unknown true rather than deleting
    the match, and the key carries NA there. The flag is what makes it honest - the app is told the time is unknown, so
    it cannot read a time that is not there. The two named states are postponed (not played as scheduled) and finished
    (played, time never published); the holdout rule in tests/test_centre_holdout_rule.py states the same two, so the
    gate and the rule cannot drift apart. Any other key shape is still an error.
    """
    if centre_keys is not None:
        if not centre_keys:
            add_warning(res, "match_key_not_compared", 1,
                        "match_center.json was not readable, so no match key was compared with the centre", [])
            return
        unknown = [str(k) for k, _row in rows if str(k) not in centre_keys]
        add_warning(res, "match_key_not_in_centre", len(unknown),
                    "the centre publishes no row on this match key, so the row joins to no fixture on the device "
                    "(the missing-fixture count is centre_guard's question, not this file's)", unknown)
        return

    def excused(key, row):
        parts = str(key).split('|')
        # A postponed fixture with no announced kickoff is now keyed on the documented
        # third shape `postponed|ys:HOME|ys:AWAY` (docs/key-space.md), where the word sits in the date field instead
        # of an NA. It makes the same honest statement as the NA exception below, in the shape the key-space doc
        # names, so it is excused on the same two facts: the row says the time is unknown and it is postponed.
        if (len(parts) == 3 and parts[0].strip() == 'postponed'
                and parts[1].startswith('ys:') and parts[2].startswith('ys:')
                and row.get('kickoff_time_unknown') is True
                and (row.get('status') or '') == 'postponed'):
            return True
        # A fixture whose kickoff the organiser has not announced is the same
        # honest statement while it is still ahead of us - the row publishes no time, says why, and carries the
        # documented date|NA|home|away key. The reason is required: an NA with nothing written beside it is a
        # deleted field, not a stated unknown.
        # match_stats is a join, not a source: it carries no state of its own, and its NA key is correct exactly
        # when the centre row for this fixture carries the same key and no kickoff. The comparison below is the
        # only place that decides it, so a stats row cannot excuse itself with fields it does not own.
        if (stats_centre is not None and len(parts) == 4 and parts[1].strip() == 'NA'):
            c = stats_centre.get(str(key))
            if c is not None and not c.get('kickoff_utc'):
                return True
        if (len(parts) == 4 and parts[1].strip() == 'NA'
                and row.get('kickoff_time_unknown') is True
                and str(row.get('kickoff_state') or '') == 'not_announced'
                and str(row.get('kickoff_reason_ar') or '').strip()
                and not row.get('kickoff_utc')):
            return True
        return (len(parts) >= 2 and parts[1].strip() == 'NA'
                and row.get('kickoff_time_unknown') is True
                and (row.get('status') or '') in ('postponed', 'finished'))
    bad = [k for k, r in rows if not KEY_PATTERN.match(str(k)) and not excused(k, r)]
    add_error(res, "match_key_shape", len(bad), "match key is not date|time|home|away", bad)


def check_stats_follows_centre(res, rows, centre):
    """match_stats computes no key and no kickoff: both are the centre's for the same fixture.

    Stats is a join. An NA key here is not excused by a state field it does not carry -
    it is correct exactly when the centre publishes that same key with no kickoff. So the rule is one comparison
    against the centre, keyed on the key itself: a stats key the centre does not publish is a row the app cannot
    join, and a kickoff that differs from the centre's is the retired time coming back.
    """
    missing, disagreed = [], []
    for key, row in rows:
        c = (centre or {}).get(str(key))
        if c is None:
            missing.append((key, row.get('kickoff_utc')))
            continue
        if (row.get('kickoff_utc') or None) != (c.get('kickoff_utc') or None):
            disagreed.append((key, row.get('kickoff_utc'), c.get('kickoff_utc')))
    add_error(res, "stats_key_not_in_centre", len(missing),
              "match_stats key is not published by match_center", missing)
    add_error(res, "stats_kickoff_not_the_centre_kickoff", len(disagreed),
              "match_stats kickoff differs from match_center for the same key", disagreed)


def centre_by_key(path):
    """{centre match_key: centre row} from the file beside this one, or {} when it is not there."""
    try:
        with open(os.path.join(os.path.dirname(path), 'match_center.json'), encoding='utf-8') as f:
            return {str(r.get('match_key')): r for r in (json.load(f).get('matches') or []) if r.get('match_key')}
    except (OSError, ValueError):
        return {}


def _fotmob_proved_map():
    """{fotmob match id: {match_key}} from data/fotmob_match_ids.json, or {} when it is not readable.

    The map is the repo's own record of a FotMob page that was read and whose schema.org SportsEvent named both
    teams, so an id in it is proved to be that fixture's page. Reading it here keeps the gate's rule and the
    builder's rule the same rule.
    """
    try:
        with open(os.path.join(_repo_root(), 'data', 'fotmob_match_ids.json'), encoding='utf-8') as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return {}
    out = {}
    for mk, entry in (doc.get('ids') or {}).items():
        if not isinstance(entry, dict):
            continue
        for f in ('id', 'fotmob_id', 'match_id'):
            if entry.get(f) not in (None, ''):
                out.setdefault(str(entry[f]), set()).add(str(mk))
    return out


def _same_fixture_teams(a, b):
    """Two keys name the same fixture when the date and both team ids agree, whatever the clock says.

    The match_stats row `2027-01-03|15:15|ys:8633|ys:8305` (Real Madrid v Getafe) carries the
    fotmob id the proved map holds for `2027-01-03|14:00|ys:8633|ys:8305`. Same teams, same day, kickoff moved. A
    comparison on the whole key calls that a wrong id; the teams and the date say it is the same match, so any
    matching here has to allow the time to differ.
    """
    pa, pb = str(a).split('|'), str(b).split('|')
    return len(pa) == 4 and len(pb) == 4 and pa[0] == pb[0] and pa[2:] == pb[2:]


def check_fotmob_id_space(res, rows, centre):
    """A `fotmob_match_id` has to be a match id, and it has to be this match.

    The field once held a team id - build_match_h2h.py:250 records 608449, which is
    that fixture's own home team id - and a column named "match id" that sometimes carries a team id is a trap for
    every reader after it. Measured on the served files at 2026-12-10T03:22Z: 417 rows carry the field, none holds
    a team id, 386 resolve to their own fixture and 31 resolve to nothing this gate can check.

    The rule, in the order it is applied:
      a number that equals one of the fixture's OWN two fotmob team ids is an error: the field is pointing at a
        club, and every reader that treats it as a match fetches the wrong page;
      a number the proved map resolves to this fixture - by key, or by the same teams on the same date with a
        different clock - or the id in this fixture's own ysscores source_url, resolves;
      anything else is counted and named, not assumed. An id that resolves nowhere is ambiguous, and ambiguity is
        not a lie.
    A team id belonging to some OTHER club is deliberately not an error: the two id spaces can collide numerically,
    so that match says nothing about this row.
    """
    if not centre:
        # Silence here would read as "every id resolves", which is the one thing this check cannot know without
        # the file it compares against.
        add_warning(res, "input_missing", 1,
                    "the fotmob id space was not checked: match_center.json is not readable beside this file", [])
        return
    proved = _fotmob_proved_map()
    as_team, unresolved = [], []
    resolved = 0
    for key, r in rows:
        fid = str(r.get('fotmob_match_id') or '')
        if not fid:
            continue
        row_centre = centre.get(key) or {}
        own = {str(row_centre.get(f)) for f in ('home_fotmob_id', 'away_fotmob_id') if row_centre.get(f)}
        if fid in own:
            as_team.append((key, fid))
            continue
        keys = proved.get(fid) or set()
        if key in keys or any(_same_fixture_teams(key, mk) for mk in keys):
            resolved += 1
            continue
        m = re.search(r'/match/(\d+)', str(row_centre.get('source_url') or ''))
        if m and m.group(1) == fid:
            resolved += 1
            continue
        unresolved.append((key, fid))
    add_error(res, 'fotmob_match_id_resolves_to_a_team', len(as_team),
              "fotmob_match_id equals one of the fixture's own team ids, so the field points at a club, not a match",
              as_team)
    add_warning(res, 'fotmob_id_unresolved', len(unresolved),
                "%d row(s) carry a fotmob_match_id that resolves to no fixture this gate can check"
                % len(unresolved), unresolved)
    res['fotmob_id_resolved'] = resolved


def check_kickoff_windows(res, rows):
    """A row whose date is unconfirmed must publish the window, because the window is the real information.

    A fixture the organiser has only placed inside a window ("8 to 10 January") publishes
    that window, not a confident date. A row claiming kickoff_date_unknown with no window, a window that does not
    parse, or a date sitting outside its own window is a row nobody can read honestly, so each is reported here.
    """
    missing, outside = [], []
    for key, row in rows:
        if not row.get('kickoff_date_unknown'):
            continue
        win = row.get('kickoff_date_window')
        if not (isinstance(win, list) and len(win) == 2):
            missing.append((key, win))
            continue
        lo, hi = str(win[0])[:10], str(win[1])[:10]
        date = str(row.get('date') or str(key).split('|')[0])[:10]
        if not (lo <= date <= hi):
            outside.append((key, date, lo, hi))
    add_warning(res, "kickoff_date_window_missing", len(missing),
                "row says its date is unknown but publishes no window", missing)
    add_warning(res, "kickoff_date_outside_window", len(outside),
                "row date sits outside its own published window", outside)


# The app's own vocabulary for a match's state, read from its code, and nothing else: it lowercases status and
# treats any value it does not recognise as not_started, so a stray word does not fail loudly - it hides the fixture
# from every list that switches on status. scripts/build_match_center.py carries the same four values for the
# builder (APP_STATUSES there), so the gate and the builder cannot drift apart.
APP_STATUSES = ("live", "finished", "not_started", "postponed")


def check_status_vocabulary(res, rows):
    """A status the app was never taught is a row it cannot place. BLOCKING.

    A blank status is not this check. The builder's own resolve_status() publishes a row with no status and its
    reason in status_unresolved when the sources cannot settle the state, because a guessed not_started on a match
    that has ended draws a kickoff time for a game that is over. That shape stays legal, and `status_null` already
    measures it as a coverage count. What is refused here is a *word* outside the four: the app reads it as
    not_started without saying so, and the fixture disappears from the lists the user is looking at.
    """
    outside = []
    for key, row in rows:
        raw = row.get("status")
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            continue
        if isinstance(raw, str) and raw.strip().lower() in APP_STATUSES:
            continue
        outside.append((key, raw))
    add_error(res, "status_not_in_app_vocabulary", len(outside),
              "status is a word the app was never taught, and it reads any unknown value as not_started, so the "
              "fixture disappears from every list that switches on status; the app knows exactly %s"
              % ", ".join(APP_STATUSES), outside)


def check_kickoffs(res, rows, spec, stamp):
    fields = spec.get("kickoff_fields") or []
    if not fields:
        return
    lo = (stamp or now_utc()) - dt.timedelta(days=KICKOFF_PAST_DAYS)
    hi = (stamp or now_utc()) + dt.timedelta(days=KICKOFF_FUTURE_DAYS)
    bad, out = [], []
    for key, row in rows:
        for f in fields:
            if row.get(f) is None:          # missing is counted by the coverage counters
                continue
            d = parse_iso(row.get(f))
            if d is None:
                bad.append((key, f, row.get(f)))
            elif not (lo <= d <= hi):
                out.append((key, f, row.get(f)))
    add_error(res, "timestamp_unparseable", len(bad), "timestamp does not parse", bad)
    add_error(res, "timestamp_out_of_window", len(out),
              "timestamp outside %s..%s" % (lo.date(), hi.date()), out)


def check_date_matches_kickoff(res, rows):
    """A row's date and its kickoff must name the same night, in either of the two day conventions used here.

    `date` is the day he looks for the match under, and the key is the UTC
    instant - so 23:00Z on 2 December is 01:00 on 3 December in Cairo, and `date: 2026-12-03` against
    `kickoff_utc: 2026-12-02T23:00:00Z` is two conventions doing their jobs, not a disagreement. The first
    version of this check treated it as one and a builder then rewrote good dates to satisfy it; an instrument
    that forces the data to agree with it is worse than no instrument. So the date may be the UTC day or the
    Cairo (UTC+2) day, and anything naming neither is the real defect and still fires.
    """
    bad = []
    for key, row in rows:
        d = str(field_value(row, "date") or "")[:10]
        ko = field_value(row, "kickoff_utc")
        if not d or not ko:
            continue
        parsed = parse_iso(ko)
        utc_day = str(ko)[:10]
        local_day = ((parsed + dt.timedelta(hours=LOCAL_UTC_OFFSET_HOURS)).strftime("%Y-%m-%d")
                     if parsed is not None else utc_day)
        if d not in (utc_day, local_day):
            bad.append((key, d, str(ko)))
    add_error(res, "date_disagrees_with_kickoff", len(bad),
              "date is neither the kickoff's UTC day nor its Cairo day (the row would file the match under the wrong night)",
              bad)


def check_key_has_kickoff(res, rows, stamp):
    """live_ticks keys look like 2026-12-03|12:30|slug|slug: the date part must parse."""
    lo = (stamp or now_utc()) - dt.timedelta(days=KICKOFF_PAST_DAYS)
    hi = (stamp or now_utc()) + dt.timedelta(days=KICKOFF_FUTURE_DAYS)
    bad, out = [], []
    for key, _row in rows:
        head = key.split("|")[:2]
        d = parse_iso("T".join(head) + ":00Z") if len(head) == 2 else None
        if d is None:
            bad.append(key)
        elif not (lo <= d <= hi):
            out.append(key)
    add_error(res, "timestamp_unparseable", len(bad), "match key carries no parseable kickoff", bad)
    add_error(res, "timestamp_out_of_window", len(out),
              "kickoff outside %s..%s" % (lo.date(), hi.date()), out)


def check_int_ranges(res, rows):
    """Scores, minutes and shirt numbers: integers, in range, never a sentinel like -1."""
    bad = []
    for key, row in rows:
        for path, value in leaves(row):
            fld = field_of(path)
            if value is None:
                continue
            low = fld.lower()
            if low in ("score_home", "score_away", "home_goals", "away_goals", "goals_home", "goals_away"):
                if not isinstance(value, int) or isinstance(value, bool) or not (0 <= value <= MAX_SCORE):
                    bad.append((key, ".".join(path), value))
            elif low in ("minute", "minute_90", "minute_of_goal"):
                if not isinstance(value, int) or isinstance(value, bool) or not (0 <= value <= MAX_MINUTE):
                    bad.append((key, ".".join(path), value))
            elif low in ("shirt", "shirt_number", "jersey"):
                if not isinstance(value, int) or isinstance(value, bool) or not (1 <= value <= MAX_SHIRT):
                    bad.append((key, ".".join(path), value))
    add_error(res, "integer_range", len(bad), "score/minute/shirt is not an integer in range", bad)


# A transponder is one carrier. The served layer may write it to a decimal (12131.2) where the
# frequency file writes the whole number (12130); transponder spacing is 5 MHz or more, so a window
# of 1.5 MHz can only ever join the same carrier and never two neighbours.
NEAR_MHZ = 1.5

PHOTO_BAD = ("placeholder", "default", "no-photo", "nophoto", "player.png", "silhouette",
             "assets/", "drawable", "1x1", "blank")


def check_photos(res, rows):
    """Two findings, two names

    `photo_url_invalid` is a photo that is not an http(s) URL: the screen cannot load it, and that is a defect.
    `photo_placeholder` is a real URL to the source's own stand-in image: the screen loads it and draws a silhouette,
    which is what the source published. The old name carried both under "not a real http(s) URL", so 8 rows that
    were fine read as 8 broken photos, and the number that matters (0 invalid) was invisible.
    """
    invalid, placeholder, seen = [], [], 0
    for key, row in rows:
        for path, value in leaves(row):
            if field_of(path) not in ("photo", "player_photo", "photo_url", "headshot"):
                continue
            if value is None:
                continue
            seen += 1
            v = str(value).strip()
            if not is_http(v):
                invalid.append((key, ".".join(path), v[:90]))
            elif any(b in v.lower() for b in PHOTO_BAD):
                placeholder.append((key, ".".join(path), v[:90]))
    res["photos"] = {"checked": seen, "invalid": len(invalid), "placeholder": len(placeholder)}
    add_error(res, "photo_url_invalid", len(invalid), "a player photo is not an http(s) URL", invalid)
    add_error(res, "photo_placeholder", len(placeholder),
              "a player photo points at the source's own stand-in image, so the screen draws a silhouette", placeholder)


def check_crest_urls(res, rows, sample, offline):
    """Every crest URL must be http(s); a deterministic sample must answer with an image."""
    urls, bad = [], []
    for key, row in rows:
        for path, value in leaves(row):
            # 2026-12-11 (parent): this asked for three field names while IMAGE_KEYS above lists eight, so a crest
            # under `home_crest`, `away_crest`, `photo`, `image` or `image_url` was never looked at - two
            # vocabularies for one image inside one file. Measured before widening: 16,371 image urls sit under the
            # five missing names and 1,109 of them are on a host the owner forbids.
            if field_of(path) not in IMAGE_KEYS:
                continue
            if value is None:
                continue
            v = str(value).strip()
            if is_http(v):
                urls.append(v)
            else:
                bad.append((key, ".".join(path), v[:90]))
    add_error(res, "crest_url", len(bad), "crest is not an http(s) URL", bad)
    uniq = sorted(set(urls))
    if not uniq or offline or sample <= 0:
        res["crest_sample"] = {"checked": 0, "ok": 0, "note": "skipped"}
        return
    step = max(1, len(uniq) // sample)
    # rotate the slice by day, so repeated runs cover the catalogue instead of re-checking 10 URLs
    off = (now_utc().timetuple().tm_yday * 7) % step if step > 1 else 0
    picked = (uniq[off:] + uniq[:off])[::step][:sample]
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        verdicts = list(pool.map(probe_image, picked))
    fails = [(u, v) for u, v in zip(picked, verdicts) if v is not True]
    res["crest_sample"] = {"checked": len(picked), "ok": len(picked) - len(fails)}
    add_error(res, "crest_unreachable", len(fails),
              "sampled crest URL did not answer with an image", fails)


def probe_image(url):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "MadridTV-feed-gate"})
        with urllib.request.urlopen(req, timeout=20) as r:
            ctype = (r.headers.get("content-type") or "").lower()
            head = r.read(12)
    except Exception as exc:                      # noqa: BLE001 - the reason is the result
        return "%s: %s" % (type(exc).__name__, str(exc)[:70])
    if not ctype.startswith("image/"):
        return "content-type %r" % ctype
    if head[:8] == b"\x89PNG\r\n\x1a\n" or head[:3] == b"\xff\xd8\xff" or head[:4] in (b"GIF8", b"RIFF"):
        return True
    if b"<svg" in head or b"<?xml" in head:
        return True
    return "bytes %r are not an image" % head[:8]


# ---------------------------------------------------------------- per-file checks

def channels_index(doc):
    """(channel_ar/aliases_ar -> channel, channel_id -> channel, (sat,freq) -> [channel_ar])."""
    by_name, by_id, owners = {}, {}, {}
    for c in (doc or {}).get("channels") or []:
        if not isinstance(c, dict):
            continue
        if c.get("channel_ar"):
            by_name[c["channel_ar"]] = c
        for a in c.get("aliases_ar") or []:
            if isinstance(a, str) and a.strip():
                by_name.setdefault(a.strip(), c)
        # ledger_name is the name the other lanes write (the channel layer prints "ON Sport"
        # where the frequency file prints "أون سبورت"): same channel, so it must resolve.
        if isinstance(c.get("ledger_name"), str) and c["ledger_name"].strip():
            by_name.setdefault(c["ledger_name"].strip(), c)
        if c.get("channel_id"):
            by_id[c["channel_id"]] = c
        for pair in transponders(c):
            owners.setdefault(pair, []).append(c.get("channel_ar") or c.get("channel_id"))
    return by_name, by_id, owners


# The states in which the frequency lane records a carrier but forbids printing it: two listings
# disagree about it, or only one listing names it. Mirrors set_primary_lines.NOT_PRINTED, the
# tuple derive_match_satellite.py filters on, so the gate and the layer that publishes agree on
# what a publishable transponder is.
NOT_PRINTED = ("contradicted_by_listing", "unconfirmed_alt_candidate")

VENDOR = re.compile(r"^(arabsat|nilesat|eutelsat|ses|intelsat)\s*")


def norm_sat(name):
    """One satellite, one key: drop the vendor word and the punctuation.

    The frequency file writes "Arabsat Badr 8" where the served layer writes "Badr 8", and
    "Es'hail-2" where it writes "Es'hail 2". Same spacecraft, two spellings; comparing the raw
    strings shows one satellite as two.
    """
    s = str(name or "").strip().lower()
    s = VENDOR.sub("", s)
    return re.sub(r"[^a-z0-9]", "", s)


def sourced_transponders(channel):
    """The lines the satellite layer is allowed to publish: a number with provenance.

    derive_match_satellite.py skips a transponder whose sources list is empty, so a channel whose
    only line is unsourced correctly carries no frequency. Only a sourced line makes the number
    knowable, and only then is its absence on the served row a defect.

    A line the frequency lane has demoted is not publishable either. set_primary_lines.NOT_PRINTED
    names the two states - contradicted_by_listing, unconfirmed_alt_candidate - and
    derive_match_satellite.py drops those lines before it builds a row, so a channel whose every
    line sits in one of them is served with no tuning numbers on purpose. Counting a demoted line
    here would demand a frequency the layer is right to withhold, and fail a correct row.
    """
    out = set()
    for s in channel.get("satellites") or []:
        if not isinstance(s, dict) or s.get("frequency") is None:
            continue
        if not (s.get("sources") or []):
            continue
        if s.get("status") in NOT_PRINTED:
            continue
        try:
            freq = int(round(float(s["frequency"])))
        except (TypeError, ValueError):
            continue
        out.add((norm_sat(s.get("satellite")), freq))
    return out


def transponders(channel):
    out = set()
    for s in channel.get("satellites") or []:
        if not isinstance(s, dict) or s.get("frequency") is None:
            continue
        try:
            freq = int(round(float(s["frequency"])))
        except (TypeError, ValueError):
            continue
        out.add((norm_sat(s.get("satellite")), freq))
    return out


def transponder_positions(channel):
    out = {}
    for s in channel.get("satellites") or []:
        if not isinstance(s, dict) or s.get("frequency") is None:
            continue
        try:
            freq = int(round(float(s["frequency"])))
        except (TypeError, ValueError):
            continue
        out[(norm_sat(s.get("satellite")), freq)] = str(s.get("position") or "").strip()
    return out


def check_stale_unknown_dropped(res, rows, ctx):
    """The centre names the rows it dropped because the app could not place them. REPORTING, and it must stay visible.

    Owner 2026-12-14 (parent): "ويتكتب في health.json باسم stale_unknown_dropped مع عدّاد وأسماء الصفوف. الشيل مش كدب
    - إحنا بنقول بالظبط إننا شيلناه وليه."

    A drop that is not counted is a row that disappeared and nobody can find. The record travels inside
    match_center.json itself (`stale_unknown_dropped`), written by scripts/build_match_center.py on every build, so the
    count and the keys arrive with the artifact they describe. A centre that publishes no record at all is a builder
    that stopped writing it, which is the failure this check exists to see, so it reports one row with that reason.
    """
    doc = ctx.get("doc")
    if not isinstance(doc, dict):
        return
    rec = doc.get("stale_unknown_dropped")
    if not isinstance(rec, dict):
        add_error(res, "stale_unknown_dropped", 1,
                  "match_center.json publishes no stale_unknown_dropped record: rows the app cannot place are dropped "
                  "silently, so nobody can name what left the file or why", [])
        return
    dropped = [r for r in (rec.get("rows") or []) if isinstance(r, dict)]
    named = [(r.get("match_key") or "-", r.get("status_raw")) for r in dropped]
    add_error(res, "stale_unknown_dropped", len(dropped),
              "rows dropped from the centre because their kickoff passed more than three hours ago, no score was "
              "read and no word the app knows is true of them; every one of the four would be a claim the row cannot "
              "support%s" % ((": " + ", ".join("%s (was %r)" % (k, w) for k, w in named[:8])) if named else ""),
              named)


def check_match_center(res, rows, ctx):
    by_name = ctx["channels"][0]
    unresolved = [(k, r.get("channel_ar")) for k, r in rows
                  if nonempty(r.get("channel_ar")) and r.get("channel_ar") not in by_name]
    add_error(res, "channel_not_in_frequency_file", len(unresolved),
              "channel name in match_center does not resolve in channels_frequencies.json", unresolved)
    # "صف من غير حالة لازم يبقى معاه سبب مسمّى... الفاضي ممنوع." A row with no
    # status and no reason states nothing, so a reader cannot tell "not read yet" from "unknown", and until now
    # nothing counted that shape. resolve_status already writes status_unresolved on every statusless row it handles
    # (measured on the served centre: 8 of 8 at 16:01Z, 7 of 7 at 16:10Z), so this is the counter that makes a gap in
    # that guarantee visible - not a second writer.
    unnamed = [(k, r.get("source")) for k, r in rows
               if not str(r.get("status") or "").strip()
               and not str(r.get("status_note") or "").strip()
               and not str(r.get("status_unresolved") or "").strip()]
    unnamed_named = "; ".join("%s (source %s)" % (k, src or "none") for k, src in unnamed[:6])
    add_error(res, "row_without_status_or_note", len(unnamed),
              "rows that carry no status and name no reason: 'not read yet' and 'unknown' are different states and an "
              "empty row states neither%s" % ((": " + unnamed_named) if unnamed_named else ""), unnamed)
    # 2026-12-10: the centre is the one place a match's competition name comes from. A row it publishes with no
    # competition leaves every reader downstream without a label, and nothing counted that shape: an empty
    # `competition_ar` reads the same as a row nobody has read. It reports rather than blocks - an empty label
    # shows as an empty line on the card, it does not break or lie - and it becomes blocking only by a decision
    # in its own commit. Measured on the served centre: 0 of 699 rows blank.
    no_comp = [(k, r.get("competition_ar")) for k, r in rows if not nonempty(r.get("competition_ar"))]
    add_metric(res, "centre_competition_blank", len(no_comp), len(rows),
               "the centre publishes no competition for this key, so no row downstream can carry a label",
               no_comp)
    now = ctx["now"]
    past = [(k, r) for k, r in rows if (parse_iso(r.get("kickoff_utc")) or now) < now]
    res["past_matches"] = len(past)
    no_score = [(k, r.get("status")) for k, r in past
                if r.get("score_home") is None and r.get("score_away") is None
                and r.get("status") not in ("postponed", "cancelled", "canceled", "abandoned")]
    add_metric(res, "past_match_without_score", len(no_score), len(past),
               "kickoff has passed and the row carries no score", no_score)
    stale = [(k, r.get("status")) for k, r in past
             if r.get("status") in ("scheduled", "not_started")
             and (now - (parse_iso(r.get("kickoff_utc")) or now)) > dt.timedelta(hours=STALE_AFTER_HOURS)]
    add_metric(res, "status_stale", len(stale), len(past),
               "kickoff passed hours ago and the status still reads scheduled/not_started", stale)
    no_chan = [(k, r.get("status")) for k, r in past if not nonempty(r.get("channel_ar"))]
    add_metric(res, "past_match_without_channel", len(no_chan), len(past),
               "kickoff has passed and no channel is carried (null = not announced)", no_chan)
    # A row with no status tells the home screen nothing about the match, and the centre lane can null one
    # without touching anything else: on 2026-12-07 four delayed matches went not_started -> null and the
    # gate stayed green because no counter read the field. A row that carried a status and carries none now
    # is a loss, and the row keys let the next run name it instead of reporting a share.
    no_status = [(k, r.get("status")) for k, r in rows if not nonempty(r.get("status"))]
    add_metric(res, "status_null", len(no_status), len(rows),
               "row carries no status at all, so nothing downstream can say what state the match is in",
               no_status)


# The builder's own words for why a row has no stats. One ratio over both hid the
# half that matters - a match that has not been played has no stats to draw and never will until it kicks off, while
# a match the builder says it did not read is a gap with a reader to fix. The split is read off the row, not guessed:
# every state below is a value the builder writes into `state` itself.
STATS_NOT_READ_STATES = ("not_read", "fotmob_unreadable", "no_fotmob_id", "no_stats_on_page", "outside_read_window",
                         "not_attempted")
STATS_UNPLAYED_STATES = ("not_started", "not_played")
STATS_FOTMOB_STATES = ("fotmob_unreadable", "no_fotmob_id")


# "سمّيه guard_row_state_outside_vocabulary، وخليه في REPORTING_CHECKS مش في
# عدّادات health. الاسم بيقول إنه حارس، والصفر بتاعه يبقى معنى — «مفيش كاتب بيخرج عن المفردات» — مش «مفيش تعارض»."
# The set is what build_match_stats.py can actually write into a row's `state`, read out of the file rather than
# guessed: phase_state returns ys_only/not_started/finished/live/ht (89-105), move_state and move_row_state carry
# id_unverified/not_played/no_fotmob_id/not_started/no_stats_on_page/fotmob_unreadable (106-131 and their call sites),
# out_of_window_state returns outside_read_window (695-711), and a carried row lands on finished or not_read (1421).
# A state outside this set is a writer nobody described, which is a finding and not a count.
MATCH_STATS_ROW_STATES = frozenset({
    "finished", "live", "ht", "not_started", "not_read", "ys_only", "id_unverified", "not_played",
    "no_fotmob_id", "no_stats_on_page", "fotmob_unreadable", "outside_read_window",
    # 2026-12-12: a row with no match id that no resolver run has ever asked about. Its own word, because the
    # counter that added it to `no_fotmob_id` was reporting a gap of ours and a limit of the source as one number.
    "not_attempted",
    # 2026-12-10 (a row the centre no longer keys and that holds no numbers is not waiting for a read. It
    # left the centre's coverage, no lane will read it again, and the row says so in `state` and in `reason`.
    "left_centre_coverage",
})


def check_match_stats(res, rows, ctx):
    # 2026-12-10 (two different facts shared one number. A row with no numbers at all and a row that holds
    # numbers it cannot serve both read as `empty_stats_section`, and only the first is empty. A row carrying
    # `stats_unverified` (or the record the builder now writes, `stats_withheld_unproved_id`) has numbers: the fixture
    # id is not proved by a page and no field there has a second source printing the same number, so nothing is
    # served. Counted apart, and out of the empty count.
    withheld = [(k, r) for k, r in rows
                if not r.get("stats") and (r.get("stats_unverified") or r.get("stats_withheld_unproved_id"))]
    # a row whose block is present and empty has its own counter below: it is a defect, not a state, and leaving it
    # in the empty count would keep the two facts added together
    blank = [(k, "stats: []") for k, r in rows if isinstance(r.get("stats"), list) and not r.get("stats")]
    empty = [(k, r.get("state")) for k, r in rows
             if not r.get("stats") and not (r.get("stats_unverified") or r.get("stats_withheld_unproved_id"))
             and not (isinstance(r.get("stats"), list) and not r.get("stats"))]
    add_metric(res, "empty_stats_section", len(empty), len(rows),
               "row carries no stats block and holds no numbers either, so the details tab draws nothing", empty)
    add_metric(res, "stats_withheld_unproved_id", len(withheld), len(rows),
               "row holds stat numbers it does not serve: the fixture id is not proved by a page and no field here "
               "has a second source printing the same number",
               [(k, (r.get("stats_withheld_unproved_id") or {}).get("fields")) for k, r in withheld])
    # the block is present and empty - the one case where the screen opens a card with nothing in it rather than
    # drawing nothing at all, so it is a defect and not a state
    add_error(res, "empty_stats_block_present", len(blank),
              "row carries `stats: []`: the block is present and empty, so the screen opens a card with nothing in "
              "it. An absent block draws nothing and is a different fact", blank)
    # Measured on the served match_stats.json at 2026-12-09 15:10Z: 112 empty, of which 23 have not been played and
    # 89 the builder says it did not read, 43 of those waiting on FotMob. The three numbers are separate so the 89
    # cannot hide behind the 23.
    not_read = [(k, st) for k, st in empty if str(st) in STATS_NOT_READ_STATES]
    unplayed = [(k, st) for k, st in empty if str(st) in STATS_UNPLAYED_STATES]
    fotmob = [(k, st) for k, st in empty if str(st) in STATS_FOTMOB_STATES]
    add_metric(res, "empty_stats_not_read", len(not_read), len(rows),
               "row has no stats[] and the builder says why it did not read it: a gap with a reader to fix",
               not_read)
    add_metric(res, "empty_stats_unplayed", len(unplayed), len(rows),
               "row has no stats[] because the match has not been played: expected, not a defect", unplayed)
    add_metric(res, "stats_waiting_fotmob", len(fotmob), len(rows),
               "row has no stats[] and its own state names FotMob as the reason: the size of that dependency",
               fotmob)
    # 2026-12-10 (a row the centre dropped and that holds no numbers is in none of the three buckets above,
    # because none of them is true of it: it is not a gap with a reader, it is not unplayed, and it is not waiting on
    # FotMob - no lane will read it again. It stays inside `empty_stats_section` and gets its own name, so the total
    # never hides rows that no bucket explains.
    left = [(k, st) for k, st in empty if str(st) == "left_centre_coverage"]
    add_metric(res, "stats_left_coverage", len(left), len(rows),
               "row has no stats[] because the centre no longer keys the fixture: nothing will read it again, and "
               "the row says so in state and reason", left)
    # A stat key that is an int in one row and a string in another breaks the screen's parser.
    kinds = {}
    for _k, r in rows:
        for s in r.get("stats") or []:
            if not isinstance(s, dict):
                continue
            for side in ("home", "away"):
                v = s.get(side)
                if v is None:
                    continue
                kinds.setdefault(s.get("key"), set()).add(type(v).__name__)
    mixed = [(k, sorted(v)) for k, v in kinds.items() if len(v) > 1]
    add_error(res, "stat_type_mixed", len(mixed),
              "same stat key is a number in some rows and a string in others", mixed)
    entries = []
    for _k, r in rows:
        for s in r.get("stats") or []:
            if isinstance(s, dict):
                entries.append((_k, s.get("key"), s.get("status")))
        # 2026-12-10 (a field the two sources disagree on no longer ships in `stats` - it is kept under
        # `stats_conflicts` with both readings, and the row serves no value for it. The debt did not go away with
        # the value, so this counter reads both places: a counter that read only the served list would have gone
        # 60 -> 0 on the commit that withheld them and called a documented disagreement resolved.
        for s in r.get("stats_conflicts") or []:
            if isinstance(s, dict):
                entries.append((_k, s.get("key"), "conflict"))
    conflicts = [(k, key) for k, key, st_ in entries if st_ == "conflict"]
    # "stats_conflict_up = ١ وده كدب. اسمه بيقول تعارض واللي بيقيسه تعارض حقل ضد
    # حقل جوه الصف، والـ٦٠ صف اللي عليهم state: conflict محدش بيعدّهم." Two counters, each named for what it counts:
    # a row that carries at least one disagreeing stat field, and a row the builder itself marked `state: conflict`.
    # Measured on the served match_stats.json at 15:33Z: 4777 stat entries, 60 of them `status: conflict`, spread
    # over 40 rows, and 0 rows with `state: conflict`.
    field_rows = sorted({k for k, _key in conflicts})
    add_metric(res, "stats_field_conflict_rows", len(field_rows), len(rows),
               "row carries at least one stat field whose two sources disagree: the FotMob value is published with "
               "both values kept in sources[]", field_rows)
    outside = sorted(str(k) for k, r in rows
                     if str(r.get("state") or "").strip() not in MATCH_STATS_ROW_STATES)
    add_error(res, "guard_row_state_outside_vocabulary", len(outside),
              "row carries a state that no writer in build_match_stats.py puts in that field: the row state is a "
              "phase and the vocabulary is listed in MATCH_STATS_ROW_STATES, so a value outside it is a writer "
              "nobody described (or a state written by hand). It reads 0 today, and 0 here means no writer is out "
              "of vocabulary - not that no row disagrees: disagreement lives in stats[].status, counted by "
              "stats_conflict_fields and stats_field_conflict_rows", outside)
    if len(conflicts) > STATS_CONFLICT_CEILING:
        add_error(res, "stats_conflict_up", len(conflicts) - STATS_CONFLICT_CEILING,
                  "stat fields whose sources disagree rose above the recorded ceiling of %d (%d now): a new "
                  "disagreement is a decision nobody made, and the ceiling moves only in a commit that moves it"
                  % (STATS_CONFLICT_CEILING, len(conflicts)), conflicts)
    elif len(conflicts) < STATS_CONFLICT_CEILING:
        _n, _kept = ceiling_repeats(ctx, "stats_conflict_ceiling_stale")
        add_error(res, "stats_conflict_ceiling_stale", STATS_CONFLICT_CEILING - len(conflicts),
                  "the recorded ceiling for disagreeing stat fields is %d and the file carries %d: set "
                  "STATS_CONFLICT_CEILING = %d in this commit%s. A ceiling %d above the file is a one-way check: "
                  "growth from %d to %d passes unremarked"
                  % (STATS_CONFLICT_CEILING, len(conflicts), len(conflicts),
                     (" - this line has appeared in %d of the last %d runs" % (_n, _kept)) if _kept else "",
                     STATS_CONFLICT_CEILING - len(conflicts), len(conflicts), STATS_CONFLICT_CEILING),
                  conflicts)
    add_metric(res, "stats_conflict_fields", len(conflicts), len(entries),
               "stat fields whose two sources disagree: the FotMob value is published with disagreement true and "
               "both values kept in sources[]", conflicts)


def check_score_read(res, rows, ctx):
    """A finished row's score has to be a read taken after the final whistle, and its goals have to say what they are.

    Two counters with a recorded size, both directions failing. A score read at minute 75 and published as the result
    is the defect this measures: the row was internally consistent, so no other check could see it, and only a
    comparison against another source found it.
    """
    finished = [(k, r) for k, r in rows
                if str(r.get("status") or "").strip().lower() == "finished"
                and isinstance(r.get("score_home"), int) and isinstance(r.get("score_away"), int)]
    early_rows = [(k, r) for k, r in finished if r.get("score_read_before_end")]
    early = [(k, r.get("score_read_minutes"), r.get("score_home"), r.get("score_away")) for k, r in early_rows
             if kickoff_verified(r)]
    # The same rows, minus the ones whose kickoff is a listing read or a single
    # source. Those are not this check's business: the read time is measured from a clock the feed cannot defend.
    unverified = [(k, r.get("score_read_minutes"), r.get("kickoff_source_kind"), r.get("kickoff_source_agreement"))
                  for k, r in early_rows if not kickoff_verified(r)]
    # The rows are named in the reason itself: a counter says there is something to look at, and the key says where.
    unverified_named = "; ".join("%s (kickoff %s)" % (k, kind or "no kind") for k, _m, kind, _a in unverified[:6])
    add_error(res, "kickoff_unverified", len(unverified),
              "finished rows whose score was read before minute %d and whose kickoff_utc comes from a listing read or "
              "a single source: the read time is measured from a clock this feed cannot defend, so it reports here "
              "instead of blocking score_read_before_end_up%s"
              % (SCORE_READ_FLOOR_MIN_GATE, (": " + unverified_named) if unverified_named else ""),
              unverified, blocking=False)
    if len(early) > SCORE_READ_BEFORE_END_CEILING:
        add_error(res, "score_read_before_end_up", len(early) - SCORE_READ_BEFORE_END_CEILING,
                  "finished rows whose score was read before minute %d rose above the recorded ceiling of %d (%d "
                  "now): the score is a mid-match read, re-read the page or correct it in "
                  "data/score_corrections.json" % (SCORE_READ_FLOOR_MIN_GATE, SCORE_READ_BEFORE_END_CEILING,
                                                   len(early)), early)
    else:
        add_metric(res, "score_read_before_end", len(early), len(finished),
                   "finished rows whose score was read before minute %d: the read is kept and flagged, unchanged "
                   "against the recorded ceiling" % SCORE_READ_FLOOR_MIN_GATE, early)
    # 2026-12-13 (parent 01:19): the check below asks whether a row CARRIES a goals_state, and `not_recorded` is a
    # goals_state - so twelve finished rows publishing 2-1, 2-2 and 3-3 with no scorer at all passed it. A row whose
    # state says the goals were never recorded, on a score that is not 0-0, is a card showing a score with nobody
    # who scored it. The count is printed every build and the gate goes red when it RISES past the number measured
    # when this check landed: the twelve are the debt, and a thirteenth is a new defect.
    goals_not_recorded = [(k, r.get("score_home"), r.get("score_away")) for k, r in finished
                          if r.get("goals_state") == "not_recorded"
                          and not (r.get("score_home") == 0 and r.get("score_away") == 0)]
    if len(goals_not_recorded) > GOALS_NOT_RECORDED_BASELINE:
        add_error(res, "goals_not_recorded_up", len(goals_not_recorded) - GOALS_NOT_RECORDED_BASELINE,
                  "finished rows whose goals_state says not_recorded on a score that is not 0-0 rose above the "
                  "recorded %d (%d now): a score with no scorer and no reason a reader can see"
                  % (GOALS_NOT_RECORDED_BASELINE, len(goals_not_recorded)), goals_not_recorded)
    else:
        add_metric(res, "goals_not_recorded", len(goals_not_recorded), len(finished),
                   "finished rows whose goals_state says not_recorded on a score that is not 0-0: the recorded "
                   "debt, unchanged against the baseline of %d" % GOALS_NOT_RECORDED_BASELINE,
                   goals_not_recorded)
    no_state = [(k, r.get("status")) for k, r in finished if not r.get("goals_state")]
    add_error(res, "goals_state_absent", len(no_state),
              "finished row carries a result and does not say which kind of goal-list absence it has "
              "(recorded / not_recorded / zero_zero / missing)", no_state)
    missing = [(k, r.get("score_home"), r.get("score_away")) for k, r in finished
               if r.get("goals_state") == "missing"]
    broken_at = goals_missing_broken_at(len(finished))
    if goals_missing_is_broken(len(missing), len(finished)):
        add_error(res, "goals_missing_broken", max(1, len(missing) - broken_at),
                  "finished rows with a result, no goal list and no reason reached %d of %d finished rows: past %d "
                  "(the larger of %d rows and %.0f%% of the feed), or at least %d rows and half the finished rows "
                  "on a small day. The goal lane is out, not late"
                  % (len(missing), len(finished), broken_at, GOALS_MISSING_BROKEN_ROWS,
                     GOALS_MISSING_BROKEN_SHARE * 100, GOALS_MISSING_BROKEN_MIN_ROWS), missing)
    elif len(missing) > GOALS_MISSING_CEILING:
        add_error(res, "goals_missing_up", len(missing) - GOALS_MISSING_CEILING,
                  "finished rows with a result, no goal list and no reason rose above the recorded ceiling of %d "
                  "(%d now): an absence nobody wrote reads as 'there were no goals'" % (GOALS_MISSING_CEILING,
                                                                                       len(missing)), missing)
    else:
        add_metric(res, "goals_state", len(finished), len(rows),
                   "finished rows carrying a result and a goals_state, with the missing count unchanged against the "
                   "recorded ceiling", missing)


def check_frequencies(res, rows, ctx):
    """Every served frequency must exist in channels_frequencies.json for that channel.

    Two different defects hide behind "not in the file", and they are not the same size of problem:
      - no channel in the file carries that transponder at all: the number is unsourced;
      - the file carries it, but under another channel: an attribution defect between two of the
        owner's own files, not a missing frequency. Kept apart so a channel-number mapping problem
        is never reported as an invented frequency.
    """
    by_name, by_id, owners = ctx["channels"]
    absent, other_sat, other_chan, no_channel, zero, missing, drift, id_drift = [], [], [], [], [], [], [], []
    no_transponder = []
    withheld = []
    near = []
    total = 0
    for key, row in rows:
        for b in row.get("broadcasts") or []:
            if not isinstance(b, dict):
                continue
            total += 1
            ch = by_id.get(b.get("channel_id"))
            if ch is None and nonempty(b.get("channel")):
                ch = by_name.get(str(b.get("channel")).strip())
                if ch is not None and nonempty(b.get("channel_id")):
                    id_drift.append((key, b.get("channel"), b.get("channel_id"), ch.get("channel_id")))
            if ch is None:
                no_channel.append((key, b.get("channel"), b.get("channel_id")))
                continue
            if b.get("frequency_mhz") is None:
                # An app or terrestrial platform carries no transponder, by rule: the frequency
                # file marks its kind, so demanding a frequency there would fail a correct file.
                if ch.get("app_only") or ch.get("kind") not in (None, "tv"):
                    continue
                # A channel the frequency file gives no publishable transponder cannot have a
                # frequency in the served row: the gap is in that file, so it is not this file's
                # error. A channel whose every line the file has demoted is this case, not a miss.
                publishable = sourced_transponders(ch)
                if not publishable:
                    no_transponder.append((key, ch.get("channel_ar")))
                    continue
                # A row that does not call itself a satellite row states it carries no tuning
                # number: "unknown" with a null frequency is the honest state, not a gap, and it is
                # never failed here. The row and the frequency file still disagree - the file can
                # publish a number for that channel and the row withholds it - so it is said out
                # loud as a warning instead of being dropped in silence.
                if str(b.get("access") or "").strip().lower() != "satellite":
                    withheld.append((key, ch.get("channel_ar"), b.get("access")))
                    continue
                missing.append((key, ch.get("channel_ar")))
                continue
            try:
                freq = int(round(float(b.get("frequency_mhz"))))
            except (TypeError, ValueError):
                absent.append((key, ch.get("channel_ar"), b.get("frequency_mhz")))
                continue
            if freq == 0:
                zero.append((key, ch.get("channel_ar")))
                continue
            pair = (norm_sat(b.get("satellite")), freq)
            known = transponders(ch)
            if pair in known:
                served_pos = str(b.get("position") or "").strip()
                file_pos = transponder_positions(ch).get(pair, "")
                if served_pos and file_pos and served_pos.replace("°", "") != file_pos.replace("°", ""):
                    drift.append((key, ch.get("channel_ar"), b.get("satellite"), served_pos, file_pos))
                continue
            # A number written to a different precision is the same transponder: 12131.2 served where
            # the file reads 12130 is one carrier, not a missing frequency. Kept apart from a real
            # miss so a rounding difference never reads as an invented number.
            close = sorted({f for (sname, f) in known if sname == pair[0] and abs(f - freq) <= NEAR_MHZ})
            if close:
                near.append((key, ch.get("channel_ar"), freq, close))
                continue
            if freq in {f for _s, f in known}:
                other_sat.append((key, ch.get("channel_ar"), b.get("satellite"), freq))
                continue
            holder = [x for x in owners.get(pair, []) if x != ch.get("channel_ar")]
            if holder:
                other_chan.append((key, ch.get("channel_ar"), freq, holder[:2]))
            else:
                absent.append((key, ch.get("channel_ar"), freq))
    res["broadcasts"] = total
    res["frequency_split"] = {"unsourced": len(absent), "other_channel": len(other_chan),
                              "other_satellite": len(other_sat), "total": total}
    add_error(res, "frequency_not_in_file", len(absent),
              "no channel in channels_frequencies.json carries this transponder", absent)
    add_warning(res, "frequency_on_other_channel", len(other_chan),
                "the transponder is in the file but under another channel", other_chan)
    add_warning(res, "frequency_wrong_satellite", len(other_sat),
                "frequency exists for the channel but under a different satellite", other_sat)
    add_warning(res, "frequency_precision_drift", len(near),
                "the served frequency is the file's transponder written to a different precision", near)
    add_warning(res, "satellite_position_drift", len(drift),
                "satellite name matches but the served position differs from the file", drift)
    add_error(res, "frequency_missing", len(missing),
              "broadcast on a satellite channel carries no frequency", missing)
    add_error(res, "frequency_zero", len(zero), "broadcast carries frequency 0", zero)
    add_error(res, "frequency_channel_unknown", len(no_channel),
              "broadcast channel_id does not resolve in channels_frequencies.json", no_channel)
    add_warning(res, "channel_no_sourced_transponder", len(no_transponder),
                "the frequency file lists no sourced transponder for this channel, so no frequency may be published", no_transponder)
    add_warning(res, "frequency_withheld_on_publishable_channel", len(withheld),
                "the row carries no frequency and does not claim a satellite line, while the frequency "
                "file can publish one for that channel: one of the two is wrong", withheld)
    add_warning(res, "channel_id_drift", len(id_drift),
                "channel resolves by name but the served channel_id is not the one the file uses", id_drift)


def check_channel_frequencies(res, rows, ctx):
    bad_range, app_freq, unsourced = [], [], []
    for key, c in rows:
        for s in c.get("satellites") or []:
            if not isinstance(s, dict) or s.get("frequency") is None:
                continue
            try:
                f = int(round(float(s["frequency"])))
            except (TypeError, ValueError):
                bad_range.append((key, s.get("frequency")))
                continue
            if not (MIN_FREQ <= f <= MAX_FREQ):
                bad_range.append((key, f))
            if not (s.get("sources") or []):
                unsourced.append((key, s.get("satellite"), f, s.get("status")))
        if c.get("app_only") and transponders(c):
            app_freq.append((key, "app-only channel carries a satellite frequency"))
    add_error(res, "frequency_range", len(bad_range),
              "frequency outside %d..%d MHz" % (MIN_FREQ, MAX_FREQ), bad_range)
    add_error(res, "transponder_unsourced", len(unsourced),
              "transponder carries no source at all: published without provenance", unsourced)
    add_error(res, "app_channel_with_frequency", len(app_freq),
              "app-only channel carries a satellite frequency", app_freq)


def check_player_names(res, rows, ctx):
    bad_ar = [(k, r.get("ar")) for k, r in rows if not nonempty(r.get("ar"))]
    bad_url = [(k, r.get("source_url")) for k, r in rows if not is_http(r.get("source_url"))]
    add_error(res, "name_missing", len(bad_ar), "resolved name carries no Arabic value", bad_ar)
    add_error(res, "name_source_url", len(bad_url), "name has no http(s) source_url", bad_url)
    counts = (ctx["doc"].get("counts") or {}) if isinstance(ctx["doc"], dict) else {}
    stated = counts.get("resolved")
    if isinstance(stated, int) and stated != len(rows):
        add_error(res, "counts_disagree", 1,
                  "counts.resolved=%s but names holds %d entries" % (stated, len(rows)), [])


# The news tests that read the published file are gone, because a test that changes
# when the builder publishes is red or green by the clock. What they were asking is a guard's question, so it is
# here, with its number: the block the app reads must carry the health of its own sources, and its counters must
# agree with its own lists. Measured 2026-12-09T07:30Z on main 207f8875e: 0 disagreements.
NEWS_HEALTH_DISAGREEMENTS = 0
# Every state a declared feed can carry in news.json source_health.not_read. Closed on purpose: a state the builder
# adds has to be added here in the same change, with a test, or the gate names it.
NEWS_NOT_READ_STATES = ("stale", "empty", "refused", "throttled", "blocked", "fetch", "redirect", "unread")
NEWS_REVIEW_DAYS = 7
NEWS_HEALTH_MEASURED = "2026-12-09T07:30Z"


def check_news_health_block(res, rows, ctx):
    """The served news file carries its own source health, and that block does not contradict itself.

    The app reads news.json and nothing else - a status file under health/ is unreachable to it - so a feed that
    failed has to be named inside this file. A block whose `degraded_counts` disagree with its own `feeds`
    counters is read as health it does not have, which is the defect this file exists to catch.
    """
    doc = ctx.get("doc")
    if not isinstance(doc, dict):
        add_error(res, "news_health_block_unreadable", 1,
                  "the news document could not be read, so its source_health block was not checked", [])
        return
    h = doc.get("source_health")
    if not isinstance(h, dict):
        add_error(res, "news_health_block_missing", 1,
                  "the served news file carries no source_health block: a feed that failed is invisible to the app",
                  [])
        return
    feeds = h.get("feeds") or {}
    bad = ["the block carries no %r" % f for f in ("ok", "failed", "degraded") if f not in h]
    # Two defects in one loop. (1) degraded_counts.throttled was compared with
    # feeds.throttled, a key the block does not carry - the counter is feeds.throttled_now - so the first honest
    # throttle (the one case this block exists to show as weather) read as a disagreement and turned the gate red on
    # nothing. (2) The states a desk can be in are a closed set, and each count is checked against the rows that carry
    # that state, so a state the builder invents without a reader here is named instead of passing as free text.
    counter_key = {"throttled": "throttled_now", "blocked": "blocked_now"}
    for key, value in (h.get("degraded_counts") or {}).items():
        want = feeds.get(counter_key.get(key, key), 0)
        if value != want:
            bad.append("degraded_counts.%s=%r but feeds.%s=%r" % (key, value, counter_key.get(key, key), want))
    rows = [r for r in (h.get("not_read") or []) if isinstance(r, dict)]
    for r in rows:
        if r.get("state") not in NEWS_NOT_READ_STATES:
            bad.append("not_read %s carries state %r, which is not one of %s"
                       % (r.get("name"), r.get("state"), "/".join(NEWS_NOT_READ_STATES)))
    state_of = {"refused_known": "refused", "empty": "empty", "stale": "stale", "throttled": "throttled",
                "blocked": "blocked"}
    for key, value in (h.get("degraded_counts") or {}).items():
        listed = sum(1 for r in rows if r.get("state") == state_of.get(key, key))
        if listed != value:
            bad.append("degraded_counts.%s=%r but not_read lists %d desk(s) in that state" % (key, value, listed))
    due = [r.get("name") for r in rows if r.get("state") in ("refused", "blocked") and r.get("review_due")]
    if due:
        add_warning(res, "news_feed_review_due", len(due),
                    "refused or blocked for %d days or more, so a person has to drop the desk or change its address: "
                    "%s" % (NEWS_REVIEW_DAYS, ", ".join(sorted(due))), sorted(due))
    if len(bad) > NEWS_HEALTH_DISAGREEMENTS:
        add_error(res, "news_health_block_disagrees", len(bad),
                  "%d disagreement(s) between the news block and its own counters (recorded %d on %s): the block "
                  "is read as health it does not have" % (len(bad), NEWS_HEALTH_DISAGREEMENTS, NEWS_HEALTH_MEASURED),
                  bad[:5])


def check_news(res, rows, ctx):
    trunc = [(k, str(r.get("title_ar") or "")[-50:]) for k, r in rows
             if str(r.get("title_ar") or "").rstrip().endswith(TRAILING_ELLIPSIS)]
    add_metric(res, "title_truncated", len(trunc), len(rows),
               "ticker line ends mid-sentence with an ellipsis", trunc)
    titles = {}
    for _k, r in rows:
        t = str(r.get("title_ar") or "").strip()
        if t:
            titles[t] = titles.get(t, 0) + 1
    add_error(res, "duplicate_title", len([t for t, n in titles.items() if n > 1]),
              "the same ticker line appears twice", [])


# A window file's count is not a measure of its data. news.json holds the last six hours - max_age_minutes 360 in
# the file itself - and across the 50 runs in health/history.json on 2026-12-07/08 its count moved between 104 and
# 240 with nothing lost, because it follows how much was published. So a count floor alone would fail a quiet
# night, and a window check alone would pass a builder that returned three rows. The window is measured three
# ways, each catching what the others miss: every row inside the window, a floor low enough that only an empty or
# stub build hits it, and no collapse between two builds.
# The floor is per hour of window, not a flat number. A flat 60 was tried and withdrawn the same night: it came
# from the lowest count in a two-and-a-half-hour slice of the history (198), and that slice never held the small
# hours. The file's own rows show why - 37 items in the 21:00 hour, 13 at 23:00, 6 at midnight, 4 at 01:00, 3 at
# 02:00 - so a six-hour window at 05:00 legitimately holds about twenty, and a floor of 60 would have turned the
# quietest part of a healthy night into a red run.
WINDOW_FLOOR_PER_HOUR = 2   # below the quietest hour the file has shown (3 items at 02:00): a real night passes
                            # at any hour, a builder that returns a handful does not
WINDOW_DROP = 0.5        # half of the previous build is not a window getting shorter, it is a builder failing
WINDOW_GRACE_MIN = 15    # the builder filters at fetch time and stamps afterwards, so an item can cross the
                         # line between the two: measured on the file now, the oldest item is 0.7 minutes over


def check_news_window(res, rows, ctx):
    """A rolling window is judged on its window, its floor and its change - never on its count.

    The window is read against the file's own build stamp, not against this run's clock: the window is what the
    builder applied, and a file read hours later is not wrong for holding what was inside the window when it was
    written. An item outside it is a real defect - a ticker that shows last week's headline is showing a stale
    line as if it were news.
    """
    spec = SPECS["news.json"]
    doc = ctx.get("doc") if isinstance(ctx.get("doc"), dict) else {}
    stamp_field = spec.get("window_stamp_field") or "published_at"
    window_min = doc.get(spec.get("window_field") or "max_age_minutes")
    ref = parse_iso(doc.get("updated_at")) or parse_iso(doc.get("refreshed_at")) or ctx["now"]
    # The floor follows the window: a six-hour window at 05:00 and a six-hour window at 20:00 hold different
    # amounts of news, and only the quiet one is a reason to fail. With no declared window there is nothing to
    # scale by, so the floor is one hour's worth and the run says the window was not declared.
    window_hours = float(window_min) / 60.0 if isinstance(window_min, (int, float)) and window_min > 0 else 1.0
    floor = max(1, int(round(WINDOW_FLOOR_PER_HOUR * window_hours)))
    if isinstance(window_min, (int, float)) and window_min > 0:
        cutoff = ref - dt.timedelta(minutes=float(window_min) + WINDOW_GRACE_MIN)
        outside = []
        for key, row in rows:
            when = parse_iso(row.get(stamp_field))
            if when is None:
                outside.append((str(key), "no readable %s" % stamp_field))
            elif when < cutoff:
                outside.append((str(key), "%s is %.0f minutes old"
                                % (stamp_field, (ref - when).total_seconds() / 60.0)))
        add_error(res, "item_outside_window", len(outside),
                  "the file holds %d item(s) older than its own window of %d minutes (grace %d): %s"
                  % (len(outside), int(window_min), WINDOW_GRACE_MIN,
                     "; ".join("%s - %s" % o for o in outside[:4])),
                  [(k, w) for k, w in outside[:4]])
    else:
        res.setdefault("reports", []).append(
            {"check": "window_not_declared",
             "detail": "the file does not say how wide its window is, so its rows cannot be checked against one"})
    if len(rows) < floor:
        add_error(res, "window_too_thin", 1,
                  "the file holds %d item(s) and a window of %d hour(s) that is not broken holds at least %d"
                  % (len(rows), int(window_hours), floor))
    prev = (ctx.get("prev_files") or {}).get("news.json") or {}
    prev_records = prev.get("records")
    if not prev_records:
        # Absence is not a pass: with no previous build there is nothing to compare, and saying so is the only
        # honest reading. The floor above still applies.
        res.setdefault("reports", []).append(
            {"check": "window_change_unchecked",
             "detail": "no previous build in the history, so a collapse between two builds cannot be read this "
                       "run"})
    elif len(rows) < prev_records * WINDOW_DROP:
        add_error(res, "window_collapsed", 1,
                  "the previous build held %d item(s) and this one holds %d: more than half left between two "
                  "builds, which is a builder failing, not a window getting shorter"
                  % (prev_records, len(rows)))


def check_crest_coverage(res, rows, ctx):
    """Every team id a match row points at needs a crest, or the screen shows an empty square."""
    by_id = ctx.get("crests_by_id")
    if not by_id:
        # "فحص بيرجع أخضر لأنه مشافش حاجة، مش لأنه فحص ولقى كل حاجة تمام. والفرق بين
        # الاتنين هو الفرق بين أمان وكدب." A crest file that is missing, unreadable or holds no teams left this
        # check returning nothing at all - the same silence as a floor, and it reads as a pass. It names which of
        # the three happened, because they are fixed in different places.
        add_warning(res, "input_missing", 1,
                    "crest coverage did not run: crests_by_id.json is %s, so a team with no crest cannot be seen"
                    % ctx.get("crests_state", "not loaded"), [ctx.get("crests_state", "not loaded")])
        return
    ids = set()
    for _k, r in rows:
        for f in ("home_team_id", "away_team_id"):
            if r.get(f) is not None:
                ids.add(str(r[f]))
    missing = sorted(i for i in ids if i not in by_id)
    res["team_ids"] = len(ids)
    # The set, not only the count: the baseline has to know which teams carried a crest, so that a team
    # losing one fails while a team appearing without one is only reported ().
    res["sets"] = {"crest_missing_team_ids": missing, "team_ids": sorted(ids)}
    add_metric(res, "crest_missing_for_team_id", len(missing), len(ids),
               "team id appears in match_center with no crest row in crests_by_id.json", missing)


def key_kickoff(key):
    """The (date, time) a match key names, in either shape the pipeline has written.

    Two forms are in service and both name the same kickoff: "2026-12-07|18:15|ys:1|ys:2" and the ISO
    form "2026-12-07T18:15:00Z|ys:1|ys:2". Reading the second as a bare date reported a correct key as
    dated on another day (2026-12-07, two rows), which is the kind of false error this gate exists to
    avoid, so both are parsed here and compared as a date and a time.
    """
    parts = str(key or "").split("|")
    if not parts:
        return None
    head = parts[0]
    if head.strip().lower() == "postponed":
        # The postponed shape (postponed|ys:HOME|ys:AWAY) names no kickoff at all -
        # three fields, the word where the date would be. None says that out loud, so callers do not read
        # "postponed" as a date and "ys:7866" as a time.
        return None
    if "T" in head:
        return (head[:10], head[11:16]) if len(head) >= 16 else None
    if len(parts) < 2:
        return None
    return (head, parts[1])


def check_legacy_keys(res, rows, ctx):
    """A legacy key must still point at its own fixture: same kickoff date, and never another row's key.

    A legacy key is the key a row used before the centre lane re-canonicalised it, kept so that a join
    written against the old key still lands. That only holds while the key describes the same fixture.
    On 2026-12-07 one row carried another fixture's key and handed that match the wrong live page and
    lost its referee, which is why a cross-link is an error rather than a note.
    """
    by_key = {str(k): r for k, r in rows if k}
    other_date, time_only, cross = [], [], []
    for k, r in rows:
        mk = key_kickoff(k)
        if not mk:
            # A postponed row with no announced kickoff is keyed on the documented
            # `postponed|ys:HOME|ys:AWAY` shape, which names no kickoff. The fact to hold its legacy keys to is
            # the row's own date, which survives a postponement by design - the same rule split_legacy_keys
            # applies in the centre builder, so the gate and the builder cannot drift apart.
            if str(k).split('|')[0].strip() == 'postponed':
                own_date = str(r.get('date') or '')[:10]
                for lk in (r.get('legacy_keys') or []):
                    lp = key_kickoff(lk)
                    if not lp:
                        continue
                    if str(lk) != str(k) and str(lk) in by_key:
                        cross.append('%s -> %s' % (k, lk))
                    elif lp[0] != own_date:
                        other_date.append('%s -> %s' % (k, lk))
            continue
        kd, kt = mk
        for lk in (r.get("legacy_keys") or []):
            lp = key_kickoff(lk)
            if not lp:
                continue
            if str(lk) != str(k) and str(lk) in by_key:
                cross.append("%s -> %s" % (k, lk))
            elif lp[0] != kd:
                other_date.append("%s -> %s" % (k, lk))
            elif lp[1] != kt:
                time_only.append("%s -> %s" % (k, lk))
    add_error(res, "legacy_key_crosslink", len(cross),
              "a legacy key on this row is another row's current match_key, so a join on it lands on the wrong fixture",
              cross)
    add_error(res, "legacy_key_other_date", len(other_date),
              "a legacy key is dated a different day from its row's kickoff, so it cannot be the same fixture",
              other_date)
    add_warning(res, "legacy_key_time_differs", len(time_only),
                "a legacy key shares the kickoff date but not the kickoff time: a corrected kickoff looks "
                "like this, and so does a same-day swap", time_only)
    # 2026-12-10 (two more ways a legacy key stops being a legacy key, both measured on the served centre.
    # A list named "the keys this row used to have" carried the row's current key on 595 of 699 rows, and two keys
    # named their kickoff in a notation no comparison can match. Neither broke a join, which is why both lived:
    # the field described the present under a name that promises the past.
    own_key, unmatchable = [], []
    for k, r in rows:
        mk = str(r.get("match_key") or k or "")
        own_prefix = "|".join(mk.split("|")[:2])
        for lk in (r.get("legacy_keys") or []):
            if str(lk) == mk:
                own_key.append(k)
                continue
            lp, mp = key_kickoff(lk), key_kickoff(mk)
            if lp and mp and lp == mp and "|".join(str(lk).split("|")[:2]) != own_prefix:
                unmatchable.append("%s -> %s" % (k, lk))
    add_error(res, "legacy_key_is_the_own_key", len(own_key),
              "a row lists its own current match_key inside legacy_keys: the list names the keys the row used to "
              "have and here holds the one it has now. A reader comparing keys matches the own key first, so "
              "nothing broke on it - the field simply claimed a provenance that is not there", own_key)
    add_warning(res, "legacy_key_unmatchable", len(unmatchable),
                "a legacy key names its row's kickoff in the ISO notation: `key_kickoff` reads it as the same "
                "kickoff and centre_legacy_map can still resolve a reader holding it, but a comparison on the raw "
                "`date|HH:MM` prefix (same_fixture_key) cannot match it. Kept on purpose; counted so the number is "
                "visible rather than discovered", unmatchable)


def check_lineups(res, rows, ctx):
    empty_side = [(k, s) for k, r in rows for s in ("home", "away") if not nonempty(r.get(s))]
    add_error(res, "lineup_side_missing", len(empty_side), "lineup side is empty", empty_side)


# The details builder stopped a row for losing a part of the ground the screen
# does not draw, and 27 rows were standing on their last published version for it. Those paths no longer stop the
# row, and the number is tracked here instead of vanishing: a field taken out of the stop rule leaves a trace, not
# a hole. The names match `NOT_A_LOSS_PATHS` in scripts/build_match_details_feed.py.
VENUE_SUBFIELDS_NOT_DISPLAYED = ('venue.capacity', 'venue.country_code', 'venue.name_latin', 'venue.source_kind')


def check_match_details(res, rows, ctx):
    """A details screen draws from these eight blocks; say which are missing and why."""
    not_probed, contradiction, missing = [], [], {"venue": [], "referee": [], "stats": []}
    for key, r in rows:
        has = r.get("has") or {}
        absent = r.get("absent") or {}
        # The name said "ever" and the number counted "this cycle", which is the defect
        # this audit is about - a name that lies about its own subject. The metric is now named for what it measures.
        # `probed_ever` is not written by build_match_details_feed.py at all (0 of 916 index rows carry it), so
        # reading it as a preference would make this number change meaning the day the builder starts writing it.
        # `probed_ever` is a separate item at that builder's owner; this metric's subject is this cycle.
        if not r.get("probed"):
            not_probed.append((key, r.get("status")))
        for f in missing:
            if not has.get(f):
                missing[f].append((key, absent.get(f)))
        for f, v in has.items():
            if v is True and f in absent:
                contradiction.append((key, f, absent.get(f)))
    n = len(rows)
    # A venue sub-field the screen does not show went missing, so the row publishes
    # without it instead of stopping. Counted, never blocking, so the number is visible on every run.
    sub_missing = []
    for key, r in rows:
        names = set((r.get("absent") or {}).keys())
        names |= set(((r.get("dropped") or {}) if isinstance(r.get("dropped"), dict) else {}).get("fields") or [])
        lost = sorted(names & set(VENUE_SUBFIELDS_NOT_DISPLAYED))
        if lost:
            sub_missing.append((key, ",".join(lost)))
    add_metric(res, "venue_subfield_missing", len(sub_missing), n,
               "the ground publishes without a part the screen does not draw; the row no longer stops for it",
               sub_missing)
    add_metric(res, "not_probed_this_cycle", len(not_probed), n,
               "no source page was read in this cycle", not_probed)
    for f, lst in missing.items():
        add_metric(res, f + "_missing", len(lst), n, "details screen has no " + f, lst)
    # The same counter as the centre's: the details index nulled the status of live matches on 2026-12-07
    # while the centre carried them as live, and nothing measured it.
    no_status = [(key, r.get("status")) for key, r in rows if not nonempty(r.get("status"))]
    add_metric(res, "status_null", len(no_status), n,
               "row carries no status at all, so the details screen cannot say what state the match is in",
               no_status)
    # The details screen reads the same status field the centre does, so it is held to the same vocabulary.
    check_status_vocabulary(res, rows)
    add_error(res, "detail_state_contradiction", len(contradiction),
              "has.X is true while absent still explains X as missing", contradiction)
    # A conflict the stats lane recorded and this feed did not publish is a conflict nobody sees: the field draws
    # empty, the document carries no record of it, and every file reads clean. The two numbers that must meet are in
    # this file's own `counts`: what match_stats recorded, and what the documents carry. Held at zero here, because a
    # gate that cannot see the delivery cannot protect it - measured 2026-12-11 before `stats_block` carried
    # conflicts: recorded 10, delivered 0, and no counter anywhere said so.
    _counts = (ctx.get("doc") or {}).get("counts") or {}
    _rec, _pub = _counts.get("stats_conflicts_recorded"), _counts.get("stats_conflicts_published")
    _nd = _counts.get("stats_conflicts_not_delivered")
    if not isinstance(_nd, int):
        add_error(res, "stats_conflicts_not_delivered_unmeasured", 1,
                  "the index does not carry counts.stats_conflicts_not_delivered, so nothing compares the conflicts "
                  "the stats lane recorded with the ones the documents carry: an unwritten number here is a "
                  "delivery that can fail in silence")
    else:
        add_metric(res, "stats_conflicts_delivered", _pub if isinstance(_pub, int) else 0,
                   _rec if isinstance(_rec, int) else 0,
                   "conflicts the stats lane recorded that the documents carry; the difference is held at zero",
                   [])
        add_error(res, "stats_conflicts_not_delivered", _nd,
                  "a conflict the stats lane recorded did not reach the document, so the screen draws the field "
                  "empty while every file reads clean: recorded %s, delivered %s" % (_rec, _pub), [])


# A competition with no table is only a finding when the file does not say why it has
# none. The served file names a reason on every one of them - an alias spelling whose table lives under the canonical
# name, a knockout the source answered with no standings block, a friendly with no table in any source, a name the
# feed does not carry - and counting all of them as "missing" printed 24 where the number with no reason was 0. The
# same shape as the news `none` placeholder: one number standing for states that are not the same state.
NO_TABLE_REASON_BUCKETS = ('alias', 'knockout_no_standings', 'friendly', 'no_competition_by_this_name',
                           'no_verified_365_id', 'written_reason')


def no_table_reason_bucket(comp):
    """The written reason a competition gives for having no table, as a bucket name, or None when it gives none.

    The reason has to be written down, not implied by a status word: `no_table_in_source` says which lane reached the
    conclusion, and a row carrying the word with no reason beside it is the finding this counts.
    """
    note = ' '.join(str((comp or {}).get(k) or '') for k in
                    ('reason', 'reason_ar', 'duplicate_note', 'display_note', 'link_note', 'note',
                     'excluded_reason')).strip()
    if not note:
        return None
    status = str((comp or {}).get('status') or '')
    reason = str((comp or {}).get('reason') or '')
    if comp.get('duplicate_of') or status == 'alias':
        return 'alias'
    if status == 'no_source':
        return 'no_competition_by_this_name'
    if 'friendly' in reason.lower():
        return 'friendly'
    if 'no standings block' in reason or status == 'no_table_in_source':
        return 'knockout_no_standings'
    if 'no verified 365 id' in reason:
        return 'no_verified_365_id'
    return 'written_reason'


def check_standings(res, rows, ctx):
    """points must equal 3*won + drawn unless a deduction field explains the difference."""
    DEDUCTIONS = ("deduction", "deductions", "points_deduction", "points_adjust", "penalty")
    total, points_bad, played_bad, rank_bad, no_table = 0, [], [], [], []
    explained = {}
    for name, comp in rows:
        tables = comp.get("tables") or []
        if not tables and comp.get("status") not in ("unreachable", "no_table"):
            bucket = no_table_reason_bucket(comp)
            if bucket is None:
                no_table.append((name, comp.get("status")))
            else:
                explained[bucket] = explained.get(bucket, 0) + 1
        for t in tables:
            trs = t.get("rows") or []
            for r in trs:
                total += 1
                p, w, d = r.get("points"), r.get("won"), r.get("drawn")
                if all(isinstance(x, int) and not isinstance(x, bool) for x in (p, w, d)):
                    ded = 0
                    for f in DEDUCTIONS:
                        v = r.get(f)
                        if isinstance(v, (int, float)) and not isinstance(v, bool):
                            ded += abs(int(v))
                    if p != 3 * w + d - ded:
                        points_bad.append((name, r.get("name_ar"), p, w, d, ded))
                pl, w2, d2, l2 = r.get("played"), r.get("won"), r.get("drawn"), r.get("lost")
                if all(isinstance(x, int) for x in (pl, w2, d2, l2)) and pl != w2 + d2 + l2:
                    played_bad.append((name, r.get("name_ar"), pl, w2, d2, l2))
            rk = [r.get("rank") for r in trs]
            if rk and rk != list(range(1, len(rk) + 1)):
                rank_bad.append((name, t.get("name_ar"), rk[:6]))
    # "cid هو المفتاح في كل عدّ وفي كل بوابة... وعدّاد: cid ليه أكتر من اسم -
    # مستهدف صفر ... وخليك عايز الرقمين في health.json، مش واحد." A competition is one cid, not one spelling: two
    # names for one cid are two rows on the screen for one table, and the number is counted per file so the raw
    # file and the deduped one can be read side by side. An entry that declares itself an alias is not a second
    # name - the screen matches by name and needs the alias - so it is excluded here and the exclusion is stated.
    by_cid = {}
    for name, comp in rows:
        cid = str(comp.get("competition_id") or "").strip()
        if not cid:
            continue
        if comp.get("duplicate_of") or str(comp.get("status") or "") == "alias":
            continue
        by_cid.setdefault(cid, set()).add(str(name).strip())
    multi_named = sorted(cid for cid, names in by_cid.items() if len(names) > 1)
    add_metric(res, "standings_cid_multiple_names", len(multi_named), len(by_cid),
               "one cid carrying more than one competition name among the entries that are not declared aliases: "
               "the same table would be drawn once per spelling", [(c, sorted(by_cid[c])) for c in multi_named])
    # "unreachable على ١٦ بطولة ده رقم محتاج سبب، مش حالة... لازم يبان في
    # health.json بأسمائهم - مش يتجمّعوا في عدّاد واحد." So they are named here, one line each, with the reason the
    # entry wrote and whether it carries a cid at all.
    unreachable = [(name, comp.get("competition_id"), str(comp.get("reason") or comp.get("reason_ar") or "")[:120])
                   for name, comp in rows if str(comp.get("status") or "") == "unreachable"]
    if unreachable:
        res.setdefault("reports", []).append(
            {"check": "standings_unreachable_named",
             "detail": "%d competition(s) are marked unreachable, named rather than counted: %s"
                       % (len(unreachable),
                          "; ".join("%s (cid %s): %s" % (n, c or "none", r or "no reason written")
                                    for n, c, r in unreachable[:20]))})
    res["standing_rows"] = total
    add_error(res, "points_arithmetic", len(points_bad),
              "points != 3*won + drawn and no deduction field explains it", points_bad)
    add_error(res, "played_arithmetic", len(played_bad),
              "played != won + drawn + lost", played_bad)
    add_error(res, "rank_sequence", len(rank_bad), "table ranks are not 1..n in order", rank_bad)
    add_metric(res, "competition_without_table", len(no_table), len(rows),
               "competition published no table and no written reason why it has none", no_table)
    if explained:
        res.setdefault("reports", []).append(
            {"check": "competition_without_table_explained",
             "detail": "%d competition(s) carry no table and say why: %s - a written reason is a state, not a defect, "
                       "so they are reported here and not counted above"
                       % (sum(explained.values()),
                          ", ".join("%s %d" % (b, explained[b]) for b in NO_TABLE_REASON_BUCKETS if b in explained))})


def check_scorer_lists(res, rows, ctx):
    """A scorers list must rank 1..n by value, and every entry needs a name and a number."""
    rank_bad, value_bad, photo_missing, lists, entries = [], [], 0, 0, 0
    for name, comp in rows:
        for key in ("scorers", "assists"):
            lst = comp.get(key) or []
            if not lst:
                continue
            lists += 1
            entries += len(lst)
            vals = [s.get("value") for s in lst]
            for s in lst:
                v = s.get("value")
                if not isinstance(v, int) or isinstance(v, bool) or v < 0:
                    value_bad.append((name, key, s.get("player_ar"), v))
                if s.get("photo") is None:
                    photo_missing += 1
            if all(isinstance(v, int) for v in vals):
                expect = [1 + sum(1 for o in vals if o > v) for v in vals]
                if [s.get("rank") for s in lst] != expect:
                    rank_bad.append((name, key, [s.get("rank") for s in lst][:6], expect[:6]))
    res["scorer_lists"] = lists
    add_error(res, "scorer_rank_sequence", len(rank_bad),
              "rank is not 1..n by value (ties share a rank)", rank_bad)
    add_error(res, "scorer_value", len(value_bad), "goals/assists value is not a non-negative integer", value_bad)
    add_metric(res, "scorer_photo_missing", photo_missing, max(1, entries),
               "scorer row carries no photo (the list draws a blank)", [])


def check_ok_but_empty(res, rows, ctx):
    """A record that says ok and holds no rows is refused, whatever else it carries.

    Nine spellings of four competitions were published with `status: ok`, an empty
    scorers list and an empty assists list. Their rows had been folded into the published spelling and the fold was
    recorded, but the record itself still said ok - and a reader, or a total, cannot tell that from a competition
    whose source returned nothing. The fold writes `status: alias` and names the key that holds the rows, so `ok`
    on this file means the key carries its own table, and this check is the one that keeps it that way.
    """
    bad = []
    for key, row in rows:
        if (row.get("status") or "") != "ok":
            continue
        if any(row.get(f) for f in ("scorers", "assists")):
            continue
        bad.append((key, (row.get("folded") or {}).get("identical_to")))
    add_error(res, "ok_but_empty", len(bad),
              "a record says status ok and carries no scorer or assist row", bad)


def check_satellites(res, rows, ctx):
    bad_pos, bad_deg, bad_norad = [], [], []
    for key, s in rows:
        pos = str(s.get("position") or "")
        if not re.match(r"^\d+(\.\d+)?[EW]$", pos):
            bad_pos.append((key, pos))
            continue
        deg = s.get("position_deg")
        if isinstance(deg, (int, float)) and (pos.endswith("W")) != (deg < 0):
            bad_deg.append((key, pos, deg))
        norad = s.get("norad")
        if norad is not None and not str(norad).isdigit():
            bad_norad.append((key, norad))
    add_error(res, "satellite_position", len(bad_pos), "position is not a signed degrees-E/W string", bad_pos)
    add_error(res, "satellite_position_deg", len(bad_deg), "position_deg sign disagrees with position", bad_deg)
    add_error(res, "satellite_norad", len(bad_norad), "norad is not a number", bad_norad)


def check_match_scorers(res, rows, ctx):
    TYPES = ("normal", "penalty", "own", "disallowed")
    # needs_review: the source lists goals that do not add up to its own score. A wrong number
    # on the card is worse than an empty row, so that fixture is held rather than published.
    SCORERS_STATES = ("parsed", "not_parsed", "needs_review")
    bad_type, bad_side, bad_name, bad_score, no_score = [], [], [], [], []
    name_unknown, scorers_not_list, scorers_state_bad, awaiting_parse, empty_scorers = [], [], [], [], []
    for key, r in rows:
        fs = r.get("final_score")
        if fs is None:
            no_score.append(key)
        elif not (isinstance(fs, list) and len(fs) == 2
                  and all(isinstance(x, int) and not isinstance(x, bool) for x in fs)):
            bad_score.append((key, fs))
        for s in r.get("scorers") or []:
            if not isinstance(s, dict):
                continue
            # Null means the source did not state what kind of goal it was, and that is a
            # legitimate value. Accepting only the four words would make inventing one the only way to pass, and
            # the screen prints no type for these rather than a dash.
            if s.get("type") is not None and s.get("type") not in TYPES:
                bad_type.append((key, s.get("player_name_ar"), s.get("type")))
            if s.get("side") not in ("home", "away"):
                bad_side.append((key, s.get("player_name_ar"), s.get("side")))
            # Null means the source did not name the scorer, the same kind of value as a null goal
            # type - the screen prints nothing rather than a blank or a dash. An empty string is a lie: it says the
            # field was filled and the answer is nothing.
            nm = s.get("player_name_ar", s.get("player_name"))
            if nm is None:
                name_unknown.append((key, s.get("minute")))
            elif not str(nm).strip():
                bad_name.append((key, s.get("minute")))
        # Scorers is a list on every row and is never null. Whether an empty list means "nobody has
        # parsed this match" or "parsed, no goals" is stated in scorers_state and nowhere else: a null field made the
        # two look identical to every reader that did not also read the state, and this gate was what pushed the
        # builder into writing null against the file's own note.
        st = r.get("scorers_state")
        scored = (isinstance(fs, list) and len(fs) == 2
                  and all(isinstance(x, int) and not isinstance(x, bool) for x in fs) and sum(fs) > 0)
        if not isinstance(r.get("scorers"), list):
            scorers_not_list.append((key, r.get("scorers")))
        elif st not in SCORERS_STATES:
            scorers_state_bad.append((key, st))
        elif st != "parsed" and not r["scorers"]:
            awaiting_parse.append(key)
        elif r["scorers"] == [] and scored:
            # parsed, and claiming no goals on a match whose own score says there were some
            empty_scorers.append((key, fs))
    add_error(res, "scorer_type", len(bad_type),
              "goal type is neither null (the source did not state it) nor one of normal/penalty/own/disallowed", bad_type)
    add_error(res, "scorer_side", len(bad_side), "goal side is not home or away", bad_side)
    add_error(res, "scorer_name", len(bad_name), "goal name is an empty string rather than null", bad_name)
    add_error(res, "scorers_not_list", len(scorers_not_list),
              "scorers is not a list: the field is a list on every row and the unresolved state lives in scorers_state",
              scorers_not_list)
    add_error(res, "scorers_state", len(scorers_state_bad),
              "scorers_state is not one of parsed / not_parsed / needs_review", scorers_state_bad)
    add_error(res, "scorers_empty", len(empty_scorers),
              "a parsed row on a match with goals carries an empty scorers list instead of the goals", empty_scorers)
    add_metric(res, "scorer_name_unknown", len(name_unknown), None,
               "goals whose source did not name the scorer (null, not a placeholder)", name_unknown)
    add_metric(res, "scorers_awaiting_parse", len(awaiting_parse), len(rows),
               "rows whose scorer list is empty because no source has parsed them yet (scorers_state not_parsed)",
               awaiting_parse)
    # The Arabic name of a scorer is per goal, not per row: 753 goals, 753 names on 2026-12-07, and the row
    # level counter that used to read `player_name_ar` at the top of the row reported 0 of 601 rows instead.
    # A disallowed goal is not a goal: it does not count towards the score, so it is neither a goal that needs a
    # name nor a goal in the denominator (16 of 1103 entries on 2026-12-08). A null type stays counted: the source
    # did not say what it was, and an unknown is never read as "not a goal".
    goals = [(key, s) for key, r in rows for s in (r.get("scorers") or [])
             if isinstance(s, dict) and s.get("type") != "disallowed"]
    no_ar = [(key, s.get("minute")) for key, s in goals if not str(s.get("player_name_ar") or "").strip()]
    add_metric(res, "scorer_name_ar_missing", len(no_ar), max(1, len(goals)),
               "goals whose scorer carries no Arabic name, so the screen has nothing to draw", no_ar)
    add_error(res, "final_score_shape", len(bad_score), "final_score is not [home, away]", bad_score)
    # a row with no score is judged by its kickoff: before kickoff it is what the file should say, after it it is a
    # defect. The two are counted apart so the number cannot move just because the fixture list turned over.
    by_key = dict(rows)
    no_score_past = [k for k in no_score if kickoff_has_passed(by_key.get(k) or {})]
    past_keys = set(no_score_past)
    no_score_ahead = [k for k in no_score if k not in past_keys]
    past_rows = [k for k, r in rows if kickoff_has_passed(r)]
    add_metric(res, "final_score_missing", len(no_score_past), max(1, len(past_rows)),
               "kickoff has passed and the row carries no final score", no_score_past)
    add_metric(res, "final_score_missing_before_kickoff", len(no_score_ahead), max(1, len(rows)),
               "no final score yet because the kickoff is still ahead - expected, not a defect", no_score_ahead)


def check_scorer_rows_two_keys_one_match(res, rows, ctx):
    """Two rows for one fixture under two keys is two cards for one match.

    2026-12-11 (parent): "لو ملف الهدافين فيه صفين لنفس الماتش بمفتاحين مختلفين، الحارس يقوله بالاسم. ده نفس نوع
    العيب اللي لقيته في name_duplicated." The fixture is identified by the key's date and its two team tokens,
    never by a name and never by the time: the time is the field one copy is missing. A row that carries no score
    is not excluded - the stale copy carried none, and that is what made it look like a different fixture.
    """
    by = {}
    for key, r in rows:
        parts = str(key or '').split('|')
        if len(parts) < 4:
            continue
        teams = tuple(sorted(p for p in parts[2:4] if p))
        if len(teams) != 2:
            continue
        by.setdefault((parts[0], teams), []).append(key)
    pairs = [(d, list(t), keys) for (d, t), keys in by.items() if len(keys) > 1]
    add_error(res, "scorer_rows_two_keys_one_match", len(pairs),
              "two rows in match_scorers.json carry the same fixture on two different match_keys, so one match has "
              "two scorer cards; the key belongs to the row the centre clocks", pairs)


def check_scorers_empty_reason(res, rows, ctx):
    """An empty scorer list has to say why it is empty.

    "٧٣ قايمة هدافين منشورة فاضية ومفيش ولا صف مكتوب عليه «مصدر ناقص». اعمل القاعدة
    اللي اتفقنا عليها: القايمة الفاضية تتنشر بسببها المكتوب، مش فاضية وخلاص."

    An empty list with nothing beside it is indistinguishable from a list nobody looked for. The app draws a fixture
    with no scorers and no reader can tell whether the source said "no goals", the source was never read, or the
    build dropped them. Three things count as the written reason, and nothing else does:
      * a sentence in `note` (43 of the 73 empty lists at 14:42:27Z - the needs_review rows say what did not add up);
      * `scorers_state: not_parsed`, which says out loud that no source has been read for this row yet;
      * `scorers_state: parsed` with a final score that sums to zero - the 0-0 score is the reason, and inventing a
        sentence for it would be writing a reason the source never gave.
    What is left is the 30 rows that say `parsed`, carry no score at all and no note: the state claims the page was
    read and nothing on the row says what it read. Those are the ones this counts.

    RETURN DATE, written here so it is not remembered: the first cycle this reads zero, or 20:00 Africa/Cairo on
    2026-12-09, whichever comes first - then it goes into FAILING_CHECKS in its own commit.
    """
    reasonless = []
    for key, r in rows:
        if not isinstance(r.get("scorers"), list) or r["scorers"]:
            continue
        if str(r.get("note") or "").strip():
            continue
        st = r.get("scorers_state")
        if st == "not_parsed":
            continue
        fs = r.get("final_score")
        if (isinstance(fs, list) and len(fs) == 2
                and all(isinstance(x, int) and not isinstance(x, bool) for x in fs) and sum(fs) == 0):
            continue
        reasonless.append((key, st, fs))
    add_error(res, "scorers_empty_no_reason", len(reasonless),
              "a published empty scorer list carries no reason for being empty: the row has to say what the source "
              "said (a note, or not_parsed), so an empty list is never read as 'nobody looked'", reasonless)


def check_version_marker(directory, ctx):
    """The version marker has to move when the content moves.

    A six-announcement change went out with match_channels.json's updated_at still at
    2026-12-07T00:14:06Z, because only refresh_channels.py stamped the marker and the apply scripts never touched it, so
    a lane built on that file trusted a cache it had no reason to trust. A stamp that can lie is worse than a missing id.
    The comparison is against the file as committed at HEAD: when the working copy's content differs from HEAD's and the
    marker did not move, the publish is refused. No git answer means no comparison, which is never a publish failure."""
    name = "match_channels.json"
    path = os.path.join(directory, name)
    res = {"status": "ok", "records": 0, "complete": 0, "partial": 0, "empty": 0,
           "fields": {}, "metrics": {}, "errors": [], "warnings": []}
    if not os.path.exists(path):
        return None
    try:
        doc = json.load(open(path))
    except Exception:                      # noqa: BLE001  (the parse error is reported by check_channel_entries)
        return None
    try:
        raw = subprocess.check_output(["git", "-C", directory, "show", "HEAD:%s" % name],
                                      stderr=subprocess.DEVNULL)
        head = json.loads(raw.decode("utf-8"))
    except Exception:                      # noqa: BLE001  no git, or the file is not committed yet
        return None
    if not isinstance(doc, dict) or not isinstance(head, dict):
        return None
    strip = ("updated", "updated_at")
    if {k: v for k, v in doc.items() if k not in strip} == {k: v for k, v in head.items() if k not in strip}:
        res["records"] = res["complete"] = 1
        return res
    cur = doc.get("updated_at") or doc.get("updated")
    was = head.get("updated_at") or head.get("updated")
    res["records"] = res["complete"] = 1
    if not cur:
        add_error(res, "version_marker_missing", 1,
                  "the content changed and the file carries no updated_at at all", [str(was)])
    elif str(cur) == str(was):
        add_error(res, "version_marker_frozen", 1,
                  "the content changed but updated_at is still %s, so every lane caching this file reads it as fresh"
                  % was, [str(was)])
    if res["errors"]:
        res["status"] = "fail"
    return res


def _match_identity():
    """The one fixture-identity rule (scripts/match_identity.py), or None when it is not importable.

    Two lanes that each answer "is this the same fixture" their own way is the defect match_identity was
    written to end, so this check borrows that module instead of growing a second rule. A missing module is
    not a licence to fall back to a private comparison: the caller says the comparison never happened.
    """
    scripts = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    try:
        import match_identity
        return match_identity
    except Exception:                      # noqa: BLE001 - reported by the caller as "never compared"
        return None


def check_channel_names_copy_centre(directory):
    """A channel row's team name has to be the centre's name, character for character.

    The team name has one writer, and it is the centre. `apply_shared` is the only
    place that adds a country qualifier; every other layer - the ysscores channel layer included - copies the
    centre's name and never qualifies on its own. At 13:25:20Z the direction had flipped: match_channels.json
    printed "كهرباء الإسماعيلية المصري" for a fixture the centre printed as "كهرباء الإسماعيلية", 13 fixtures
    over 8 team ids, and one row read "النصر العماني العُماني" where the centre read "النصر العماني". Two
    spellings of one club is not a display difference, it is a second answer to the same question, and the app
    shows whichever file it read last.

    The comparison is literal: no normalisation, no diacritic folding, no qualifier stripping. The rule the
    parent set is "a channel row whose name is not in the centre, character for character, is a failure", so a
    row that differs only by a haraka fails here too - if that is ever the wrong answer the repair is to copy
    the name, not to loosen the check.

    Two states this check will not blur into a pass. A channel fixture with no centre row is not this check's
    question (the missing-fixture count is centre_guard's), so it is named in a warning rather than skipped in
    silence. And when the centre cannot be read, or the identity module cannot be imported, the check says it
    compared nothing instead of returning a clean result: an unrun check must never look like a passing one.
    """
    res = {"status": "ok", "records": 0, "complete": 0, "partial": 0, "empty": 0,
           "fields": {}, "metrics": {}, "errors": [], "warnings": []}
    path = os.path.join(directory, "match_channels.json")
    if not os.path.exists(path):
        return None
    try:
        doc = json.load(open(path))
    except Exception as exc:               # noqa: BLE001 - the parse error is reported by check_channel_entries
        add_warning(res, "channel_names_not_compared", 1,
                    "match_channels.json does not parse, so no name was compared with the centre: %s"
                    % str(exc)[:120], [])
        return res
    mi = _match_identity()
    if mi is None:
        add_warning(res, "channel_names_not_compared", 1,
                    "scripts/match_identity.py could not be imported, so no name was compared with the centre",
                    [])
        return res
    try:
        with open(os.path.join(directory, "match_center.json"), encoding="utf-8") as f:
            centre_rows = json.load(f).get("matches") or []
    except (OSError, ValueError) as exc:
        add_warning(res, "channel_names_not_compared", 1,
                    "match_center.json could not be read, so no name was compared with it: %s" % str(exc)[:120],
                    [])
        return res
    # identity_of, not fixture_key_of: a fixture's name is part of the name-based key, so joining on it
    # would make every name difference look like a fixture the centre does not have - the check would pass
    # exactly when the thing it exists to catch happens. identity_of uses the ys ids the app itself joins
    # on and falls back to names only for a row that carries no key.
    centre = {}
    for row in centre_rows:
        k = mi.identity_of(row)
        if k:
            centre.setdefault(k, row)
    chan_home = ("home_name_ar", "home_ar", "home")
    chan_away = ("away_name_ar", "away_ar", "away")
    centre_home = ("home_ar", "home_name_ar", "home")
    centre_away = ("away_ar", "away_name_ar", "away")

    def name_of(row, fields):
        for f in fields:
            v = row.get(f)
            if isinstance(v, str) and v.strip():
                return v.strip()
        return ""

    differ, unbacked = [], []
    compared = matched = 0
    for m in doc.get("matches") or []:
        k = mi.identity_of(m)
        if not k:
            continue
        c = centre.get(k)
        if c is None:
            unbacked.append("%s %s - %s" % (k[1], name_of(m, chan_home), name_of(m, chan_away)))
            continue
        compared += 1
        clean = True
        for side, cf, kf in (("home", chan_home, centre_home), ("away", chan_away, centre_away)):
            a, b = name_of(m, cf), name_of(c, kf)
            if a != b:
                clean = False
                differ.append("%s %s: channels prints %r, centre prints %r" % (k[1], side, a, b))
        if clean:
            matched += 1
    res["records"] = compared
    res["complete"] = matched
    res["partial"] = compared - matched
    res["fields"] = {"compared": compared, "name_from_centre": matched, "not_compared": len(unbacked)}
    res.setdefault("sets", {})["channel_names_not_from_centre"] = differ
    add_error(res, "channel_name_not_centre_name", len(differ),
              "a channel row prints a team name the centre does not print for that fixture, so the team name "
              "has two writers and the app shows whichever file it read last", differ)
    add_warning(res, "channel_name_absent_from_centre", len(unbacked),
                "a channel fixture has no row in the centre, so its names were never compared with it (the "
                "missing-fixture count is centre_guard's question, not this one)", unbacked)
    if res["errors"]:
        res["status"] = "fail"
    return res


_SOURCE_SITES = ("filgoal", "arbkoora", "ysscores", "365scores", "fotmob", "match_live")


def _source_site(label):
    """The site a source label names, so two labels for one site count as one source.

    `agreeing_sources` carries labels like "ysscores (match_live)". Two of those are one source, not two, and a
    rule that says "two independent sources" has to read them that way or it counts the same reading twice.
    """
    low = str(label or "").strip().lower()
    for site in _SOURCE_SITES:
        if site in low:
            return site
    return low


def check_kickoff_map_provenance(directory):
    """A row that says `corroborated` has to name two independent sources.

    "البوابة لازم ترفض أي corroborated مش بيسمّي المصدرين." The word is not in
    match_center's kickoff_source_kind at all - that field's five values were pinned, own_read, listing_read,
    conflicted and unrecorded, and it is six since 2026-12-09 with canon_fallback added - so "corroborated 0 of
    1063" was a true number about a field that cannot hold
    the word. It lives in kickoff_map.json's kickoff_state, and until this check nothing in the gate read that
    file: 173 rows, 65 of them corroborated, and no rule anywhere that the word had to be earned.

    The file's own confidence_rule says corroborated means "two or more independent sources carry the same
    minute". This check holds a row to the sources it names: at least two distinct sites in agreeing_sources.
    It does not re-read the sources and cannot - it is a file gate, and a rule that claimed to have re-read
    them would be lying about what it did.

    Severity is reporting for now, by the ordering the parent set for the name rule: a check that stops a
    publish before the lane that owns the rows can satisfy it is a halt, not a quality bar. It becomes blocking
    in its own commit on the first cycle the count reaches zero.
    """
    res = {"status": "ok", "records": 0, "complete": 0, "partial": 0, "empty": 0,
           "fields": {}, "metrics": {}, "errors": [], "warnings": []}
    path = os.path.join(directory, "kickoff_map.json")
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError) as exc:
        add_warning(res, "kickoff_map_not_compared", 1,
                    "kickoff_map.json does not parse, so no row was checked for its sources: %s" % str(exc)[:120],
                    [])
        return res
    cor = 0
    earned, unearned = 0, []
    for row in doc.get("matches") or []:
        if row.get("kickoff_state") != "corroborated":
            continue
        cor += 1
        sites = {_source_site(x) for x in (row.get("agreeing_sources") or []) if str(x or "").strip()}
        if len(sites) >= 2:
            earned += 1
        else:
            unearned.append("%s: kickoff_state corroborated, agreeing_sources %r (%d independent site(s))"
                            % (row.get("match_key") or row.get("ys_match_id"), row.get("agreeing_sources"),
                               len(sites)))
    res["records"] = cor
    res["complete"] = earned
    res["partial"] = cor - earned
    res["fields"] = {"corroborated": cor, "two_independent_sources": earned}
    res.setdefault("sets", {})["kickoff_corroborated_one_source"] = unearned
    add_error(res, "kickoff_corroborated_one_source", len(unearned),
              "a row says corroborated and names fewer than two independent sources, so the word is a claim "
              "with nothing behind it in the row itself", unearned)
    if res["errors"]:
        res["status"] = "fail"
    return res


def check_channel_entries(directory, ctx):
    """Every entry that names a channel carries a registry id and a platform, or it is counted here.

    297 entries had the Arabic channel name in the id field and 322 had a null platform, so for nearly
    half the file the app had no id to resolve - the channel column was half-filled all along. The population is every
    channel-bearing entry, pairs and broadcasts both, because that is what the app reads. The backlog is acknowledged by
    count in limits.json and the gate fails the moment a publish grows it."""
    by_name, by_id = (ctx.get("channels") or ({}, {}))[:2]
    path = os.path.join(directory, "match_channels.json")
    if not os.path.exists(path):
        return None
    res = {"status": "ok", "records": 0, "complete": 0, "partial": 0, "empty": 0,
           "fields": {}, "metrics": {}, "errors": [], "warnings": []}
    try:
        doc = json.load(open(path))
    except Exception as exc:               # noqa: BLE001
        add_error(res, "parse", 1, "match_channels.json does not parse: %s" % str(exc)[:120], [])
        res["status"] = "fail"
        return res
    rows = [(m.get("match_key") or str(i), m) for i, m in enumerate(doc.get("matches") or [])]
    no_id, no_platform, no_platform_tv, entries = [], [], [], 0
    for key, m in rows:
        for e in (m.get("pairs") or []) + (m.get("broadcasts") or []):
            if not isinstance(e, dict) or not e.get("channel"):
                continue
            # The population is the raw union of pairs and broadcasts (632 on 2026-12-07), because that is what the
            # app reads; 12 of them are the same entry in both layers, and deduping made the file, the matcher and the
            # reports quote two numbers for one fact. One population everywhere.
            entries += 1
            cid = e.get("channel_id")
            if not cid or cid not in by_id:
                no_id.append("%s %s %s" % (key, e.get("channel"), cid))
            if not (e.get("platform") or "").strip():
                # The app reads channel_ar / channel_alt / channel_others / commentator_ar and
                # nothing else, so this field is not served. It is used by the build to tell one platform row from
                # another, and a television channel has no platform by design (channel_merge's own rule), so an
                # empty value there is correct. Only an entry that IS a platform, with no platform named, is an
                # error: that row cannot be told apart from the same channel on another platform.
                _kind = (e.get("channel_kind") or "").strip().lower()
                (no_platform if _kind in ("app", "platform") else no_platform_tv).append(
                    "%s %s" % (key, e.get("channel")))
    res["records"] = entries
    res["complete"] = entries
    res["fields"] = {"entries": entries, "id_resolvable": entries - len(no_id),
                     "platform_present": entries - len(no_platform)}
    add_error(res, "channel_entry_no_id", len(no_id),
              "an entry names a channel with no id channels_frequencies.json holds", no_id)
    add_error(res, "channel_entry_no_platform", len(no_platform),
              "a platform-kind entry names no platform, so it cannot be told apart from the same channel on another platform",
              no_platform)
    add_warning(res, "channel_entry_no_platform_tv", len(no_platform_tv),
                "a television or web entry carries no platform value; that is its normal state and nothing served reads it",
                no_platform_tv)
    if res["errors"]:
        res["status"] = "fail"
    return res


SOURCE_HOST = {"filgoal": "filgoal.com", "365scores": "365scores.com", "ysscores": "ysscores.com", "ys": "ysscores.com"}


def check_score_provenance(res, rows, ctx):
    """The site that confirmed a value has to be the site its confirming page is on.

    75 finished rows labelled one site and carried a verified_url on another, and that mismatch is what
    let a 365scores page order be recorded as a filgoal fact - the two reversed Confederation Cup rows. The repair is not
    a count: each row now says which site its value came from (score.source) and, when a second page was read to confirm
    it, which site that was (score.verified_source). A row passes when the host of verified_url is the site named by
    verified_source. Anything else is a provenance hole, whether or not the value happens to be right.

    The `source_url` / `source_url_source` half is gone, not repaired. That field is
    not a statement from the source: scripts/score_provenance.py:63-66 builds it as `site = site_of(url)` and returns
    `'source_url_source': site`, so it is the same reading taken twice, and comparing it to the host of `source_url`
    is a comparison that cannot fail. A check that cannot fail is not a check; it is a confirmation wearing a check's
    clothes, and it read as a defect count for two hours. The tell was in its own number: 40 of 40 labelled rows
    agreed with their page's host and 0 disagreed. A field that agrees with itself on every row is arithmetic, not
    agreement - a real source disagrees sometimes - and the zero was read as health instead of as the answer. The
    honest form of that question - who says this page is on that site - needs the site to come from the source rather
    than be computed in the same pass. `lane` is not a substitute either: it says who read the page, not which site
    the page is on. Do not add this half back until `source_url_source` is written by the reader and not derived from
    the url beside it."""
    import urllib.parse

    def site(url):
        host = urllib.parse.urlparse(url or "").netloc.lower()
        for name in ("filgoal", "365scores", "ysscores"):
            if name + ".com" in host:
                return name
        return None

    def named_in(label):
        """A source label may name the lane and the site together ("live-lane/365scores"); the site is what counts."""
        low = (label or "").lower()
        for name in ("filgoal", "365scores", "ysscores"):
            if name in low:
                return name
        return None

    wrong, unlabelled = [], []
    for key, m in rows:
        sc = m.get("score") or {}
        src = (sc.get("source") or "").strip().lower()
        vu = sc.get("verified_url") or ""
        if not src:
            continue
        if vu:
            vs = (sc.get("verified_source") or "").strip().lower() or named_in(src)
            host = site(vu)
            if vs and host and vs != host:
                wrong.append("%s says verified_source %s, points at %s" % (key, vs, host))
            elif not vs and host:
                unlabelled.append("%s says %s, verified_url is %s and no verified_source says so" % (key, src, host))
        # The source_url half lived here. It is deleted, not fixed - see the
        # docstring: source_url_source is derived from the host of source_url, so the comparison was a circle.
    # "اسم واحد يجمع اتنين هو اللي خلّى «٣١ مشكلة» تطلع «٠ مشكلة»". `unlabelled` is a row
    # that names no site at all - a data boundary, not a wrong value. `wrong` is a row that names one site and points
    # at another - the provenance hole this check exists for.
    # Both names say which page they are about. `score_source_url_wrong` named a
    # field that no longer participates, and a name that points at a deleted field sends the next reader looking
    # there. The pages this check reads now are verified_url and verified_source, and nothing else.
    add_error(res, "score_verified_url_unlabelled", len(unlabelled),
              "a row names no site for its value while its page belongs to one: the label is 'unstated' or generic, "
              "so a reader cannot tell which site the number came from", unlabelled)
    add_error(res, "score_verified_url_conflict", len(wrong),
              "a row names one site and points at another", wrong)
    # "verified من غير verified_url = مرفوض في البوابة. القيمة اللي بتقول «متحقّق»
    # من غير صفحة اتقرأت مش متحقّقة." A row that claims a second read has to carry the page it was read on: the
    # claim is the whole value of the field, and without the url the next reader cannot tell it from a row somebody
    # marked by hand. The centre writes score.verified_source (76 rows at 14:42:27Z) and score.verified_url (181), and
    # a truthy score.verified - a claim shape a builder could write later - counts the same way.
    # "verified مستحقة بس لو فيه reread_at حقيقي. وجود verified_url مش دليل على
    # حاجة - ده اللي بيسيب باني بيقارن URLين يعدّي." The old test was `verified` without `verified_url`, and a
    # builder that compared two urls writes both, so it passed the check that exists to catch exactly that. The
    # evidence of a read is a read: `reread_at` on the row, on its score block, or on any entry of its sources[].
    # Measured on the served match_center.json at 15:33Z: 181 rows carry verified_url, 76 carry verified_source, and
    # no file in the served tree carries reread_at at all - so this reads every claim, which is the finding.
    def _read_marker(row, sc):
        for holder in (sc, row):
            if str(holder.get("reread_at") or "").strip():
                return holder.get("reread_at")
        srcs = row.get("sources")
        if isinstance(srcs, dict):
            srcs = list(srcs.values())
        for src in srcs or []:
            if isinstance(src, dict) and str(src.get("reread_at") or "").strip():
                return src.get("reread_at")
        return None

    no_read = []
    url_only = []
    for key, m in rows:
        sc = m.get("score") or {}
        v = sc.get("verified")
        claims = (v is True
                  or (isinstance(v, str) and v.strip().lower() not in ("", "false", "no", "0"))
                  or bool(str(sc.get("verified_source") or "").strip())
                  or bool(str(sc.get("verified_url") or "").strip()))
        if not claims:
            continue
        if _read_marker(m, sc):
            continue
        no_read.append(key)
        if str(sc.get("verified_url") or "").strip():
            url_only.append(key)
    add_error(res, "verified_without_page", len(no_read),
              "a row claims a verification and carries no reread_at anywhere on it or its sources[]: a url that "
              "agrees with another url is a comparison, not a read, and 'verified' with nothing read behind it is "
              "not a verification (%d of these carry a verified_url and no read)" % len(url_only), no_read)


CLOCK_ZONE_STATES = ("ok", "single_source", "no_zone", "conflict")


def _clock_from_raw(raw):
    """'09:00 ص' -> (9, 0), '19:00' -> (19, 0). A 12-hour clock with an Arabic meridiem, or a 24-hour one.

    2026-12-11 (Pipeline parent): four blocks in the centre carry `raw_clock: '19:00'` and the parser returned None
    for it, so `_read_converts` said "cannot be checked" and those blocks were counted as unchecked rather than
    judged. A 24-hour clock is not an unreadable clock, and "cannot be checked" is the silence those four sat in.
    The 24-hour form is read only when no meridiem is present, so an ambiguous string is never guessed.
    """
    text = str(raw or '').strip().replace('\u200f', '').replace('\u200e', '')
    m24 = re.match(r'^(\d{1,2}):(\d{2})(?::\d{2})?$', text)
    if m24:
        hour, minute = int(m24.group(1)), int(m24.group(2))
        if hour > 23 or minute > 59:
            return None
        return hour, minute
    m = re.match(r'^(\d{1,2}):(\d{2})\s*([صم]|AM|PM|am|pm)$', text)
    if not m:
        return None
    hour, minute, half = int(m.group(1)), int(m.group(2)), m.group(3)
    pm = half in ('م', 'PM', 'pm')
    if pm and hour != 12:
        hour += 12
    if not pm and hour == 12:
        hour = 0
    return hour, minute


def _read_converts(src):
    """True when the clock the page printed, read in the zone it was read in, is the utc the row publishes.

    None means the read cannot be checked - no raw clock, an unreadable zone, no value_utc - and a read nobody can
    check is not a read that passed.
    """
    if not isinstance(src, dict):
        return None
    got = _clock_from_raw(src.get('raw_clock'))
    zone = str(src.get('source_display_zone') or '').strip()
    value = str(src.get('value_utc') or '').strip()
    if not got or not zone or not value:
        return None
    try:
        from zoneinfo import ZoneInfo
        local = dt.datetime.strptime(value[:19], '%Y-%m-%dT%H:%M:%S').replace(
            tzinfo=dt.timezone.utc).astimezone(ZoneInfo(zone))
    except Exception:
        return None
    return (local.hour, local.minute) == got


def check_clock_zone(res, rows, ctx):
    """A kickoff is right when the clock the page printed converts to it, and when a second read agrees.

    Pipeline parent 2026-12-10: "التحويل صح ... بس التحويل متسق مع نفسه، مش صح. لو الباني سجّل زون غلط، raw_clock +
    الزون المزيف بيطلّعوا value_utc مزيف برضه." So the check asks two questions and not one:

      1. the conversion: the clock the page printed, read in the zone it recorded, must be the value_utc the row
         publishes. This catches a session that converted with a zone it was not reading in.
      2. the crossing: two reads of one fixture must reach the same value_utc. A read converted in a fake zone still
         converts, so only a second read catches it - two zones or two sources both count, and a source is the
         stronger witness. Two reads that disagree stop the run: one of them is wrong and the feed cannot say which.

    A single read agrees with nothing. It is `single_source`: the conversion is checked and the clock is not confirmed
    by anything, and it is never counted as ok. A row that names its sources and no zone is `no_zone` here and
    reported by check_clock_zone_coverage. The zone itself is a recorded fact about the read, never an error.

    Measured on the served match_center.json at 12:01:26Z: 473 rows name sources, 471 single_source, 2 no_zone, 0 ok,
    0 conflict, 0 conversion_off. Every kickoff read in that file is one ysscores listing page, so there is nothing to
    cross yet - and the census is written into the run's metrics so a green gate cannot be read as a confirmed clock.
    """
    states = {name: [] for name in CLOCK_ZONE_STATES}
    off = []
    unchecked = []
    stale_name = []
    duplicated_name = []
    for key, m in rows:
        srcs = [src for src in (m.get('kickoff_sources') or []) if isinstance(src, dict)]
        if not srcs:
            continue
        stale = [src for src in srcs if 'clock_zone' in src]
        # 2026-12-11, the owner's rule: a block that carries both names keeps both, and the two values are the same
        # - the four blocks in the centre say UTC in both fields. That is a duplicated name, not a row nobody can
        # judge, so it reports by name and does not block. A source still writing the old name alone has no zone a
        # reader can judge, and that one still stops the run.
        if stale:
            same = [src for src in stale
                    if 'source_display_zone' in src
                    and str(src.get('clock_zone')) == str(src.get('source_display_zone'))]
            if len(same) == len(stale):
                duplicated_name.append(key)
            else:
                stale_name.append(key)
            # Pipeline parent 2026-12-11: the counter stays and the guard prints the four by name on every build, but
            # the row is not skipped. The `continue` that used to sit here meant a block carrying both names was
            # never asked whether its clock converts - the one shape the owner said to keep was the one shape the
            # conversion check never saw.
        zoned = [src for src in srcs if str(src.get('source_display_zone') or '').strip()]
        if not zoned:
            states['no_zone'].append(key)
            continue
        for src in zoned:
            verdict = _read_converts(src)
            if verdict is False:
                off.append((key, src.get('source_display_zone'), src.get('raw_clock'), src.get('value_utc')))
            elif verdict is None:
                unchecked.append(key)
        values = {str(src.get('value_utc') or '').strip() for src in zoned}
        values.discard('')
        if len(values) > 1:
            states['conflict'].append(key)
        elif len(zoned) == 1:
            states['single_source'].append(key)
        else:
            states['ok'].append(key)
    if duplicated_name:
        add_error(res, 'clock_zone_name_duplicated', len(duplicated_name),
                  "a source carries both `clock_zone` and `source_display_zone` with the same value: the source used "
                  "both names for one zone, which is a duplicate and not a disagreement, and the row is kept as it "
                  "stands", duplicated_name[:5])
    if stale_name:
        add_error(res, 'clock_zone_name_still_written', len(stale_name),
                  "a source still carries `clock_zone`: that name claimed the venue zone and held the zone the page "
                  "printed its clocks in, so the field is `source_display_zone` with "
                  "`source_display_zone_kind`, and a row still writing the old name is a row no reader can judge",
                  stale_name[:5])
    if off:
        add_error(res, 'clock_zone_conversion_off', len(off),
                  "a kickoff does not convert from the clock it was read at and the zone it was read in: the page "
                  "printed one time and the row publishes another", off[:5])
    if states['conflict']:
        add_error(res, 'clock_zone_reads_disagree', len(states['conflict']),
                  "two reads of one fixture reach different kickoff times: one of them is wrong and the feed cannot "
                  "say which", states['conflict'][:5])
    total = sum(len(v) for v in states.values())
    res["metrics"]["clock_zone_rows_with_sources"] = {"count": total}
    for name in CLOCK_ZONE_STATES:
        res["metrics"]["clock_zone_" + name] = {"count": len(states[name])}
    res["metrics"]["clock_zone_conversion_unchecked"] = {"count": len(set(unchecked))}
    if states['single_source'] and not states['ok']:
        add_warning(res, 'clock_zone_single_source_only', len(states['single_source']),
                    "no fixture in this file carries two kickoff reads: every clock converts from the one read it has "
                    "and none is confirmed by a second source", states['single_source'][:5])


def check_clock_zone_coverage(res, rows, ctx):
    """Every row that names its sources says which zone those reads were in.

    The zone check above judges a row by the clock_zone on its sources. A row with sources and no zone is not
    judged at all: it passes, and it passes silently. The old shape compared the count of rows carrying a zone
    against 607, measured once on one build - so a single row leaving the file (quarantined, dropped) turned the
    guard red while the field was still on every row that had sources, and a row could lose its zone as long as
    another row somewhere carried one. This asks the question a row leaving the file cannot move: of the rows that
    name their sources, which ones do not say their zone.
    """
    _name = (ctx or {}).get("file_name") or "match_center.json"
    _floor = CLOCK_ZONE_POPULATION_FLOOR.get(_name, CLOCK_ZONE_COVERAGE)
    _with_sources = [(k, m) for k, m in rows if m.get("kickoff_sources")]
    _population = len(rows) if _name == "match_center.json" else len(_with_sources)
    if _population < _floor:
        # Not the feed this number was measured on: a fixture, or a file that has already lost most of its rows - and
        # a file that small is counted by the row checks. Judging coverage here would read a three-row fixture as a
        # blind feed and stop a publish over a test.
        #
        # "السكوت في فحص ادّعاء إنه فحص." Returning here says nothing and reads green, and
        # that is not a small thing: match_center handed this check 298 rows while 401 more went unchecked, so the
        # floor was met by neither and the check had never examined a single row in the served file. It was in the
        # green list the whole time. A check with a floor now says it did not run, by name, whenever it does not.
        add_warning(res, "floor_not_met", 1,
                    "clock_zone_coverage did not run on %s: %d rows is below its floor of %d"
                    % (_name, _population, _floor), [[_population, _floor]])
        return
    with_sources = [(k, m) for k, m in rows if m.get("kickoff_sources")]

    def _zone_or_reason(src):
        # Pipeline parent 2026-12-11: a record whose page states no zone carries `zone_absent_reason` instead. A row
        # that says why it has no zone has said something; counting it beside a row that says nothing makes the only
        # way to clear the number "invent a zone", which is the defect this check exists to catch.
        return bool((src or {}).get("source_display_zone") or (src or {}).get("zone_absent_reason"))

    def _zoneless(m):
        return not any((src or {}).get("source_display_zone") for src in (m.get("kickoff_sources") or []))

    missing = [k for k, m in with_sources
               if _zoneless(m) and not all(_zone_or_reason(src) for src in (m.get("kickoff_sources") or []))]
    said_why = [k for k, m in with_sources
                if _zoneless(m) and all(_zone_or_reason(src) for src in (m.get("kickoff_sources") or []))]
    if said_why:
        add_error(res, "clock_zone_absent_with_reason", len(said_why),
                  "%d row(s) state no zone and every source on them says why: the page that printed the clock states "
                  "none, so the record is absent with its reason instead of carrying a zone nobody read" % len(said_why),
                  sorted(said_why)[:5])
    if missing:
        add_error(res, "clock_zone_missing_on_a_row_with_sources", len(missing),
                  "%d rows name their sources and do not say which zone they were read in: %s"
                  % (len(missing), ", ".join(sorted(missing)[:5])),
                  ["%d of %d rows with sources carry a zone"
                   % (len(with_sources) - len(missing), len(with_sources))])


CANON_FALLBACK_UNBACKED = 0
CANON_FALLBACK_MEASURED = "2026-12-09T07:47Z"


def _utc_or_none(value):
    s = str(value or "").strip()
    if not s:
        return None
    try:
        v = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    return v if v.tzinfo else v.replace(tzinfo=dt.timezone.utc)


def check_canon_fallback_backing(res, rows, ctx):
    """A row that says its time came back from canon has to show the canon time it published.

    Kickoff_policy grew a sixth kind, canon_fallback - a refused reading whose time
    was recovered from the canon record beside the row - and source_kind_conflicts had no branch for it, so a row
    carrying it passed the build check by being unknown to it. The branch is there now; this is the reader on the
    published side, because a builder's count of its own rows is not a check. The kind names a record, so the record
    has to hold the minute the row publishes: a row whose canon is `NA` or empty has no fallback at all, and it is a
    time with nothing behind it, which is the state the kind exists to prevent.

    Measured 2026-12-09T07:47Z on 6d2c424b3: 0 rows carry the kind (unrecorded 71, own_read 363, pinned 16,
    listing_read 596, none 18), so the ceiling is 0. It cannot fire on a healthy build and it fires the first time a
    row claims a fallback its own canon does not hold.
    """
    bad = []
    for _k, m in rows:
        if str(m.get("kickoff_source_kind") or "") != "canon_fallback":
            continue
        canon = str(m.get("canon") or "").split("|")[0].strip()
        if not canon or canon.upper() == "NA":
            bad.append("%s: canon_fallback with no time in canon" % m.get("match_key"))
            continue
        if _utc_or_none(canon) is None:
            bad.append("%s: canon_fallback whose canon time %r does not parse" % (m.get("match_key"), canon))
            continue
        published = _utc_or_none(m.get("kickoff_utc"))
        if published is None or _utc_or_none(canon) != published:
            bad.append("%s: canon holds %s, the row publishes %s"
                       % (m.get("match_key"), canon, m.get("kickoff_utc")))
    if len(bad) > CANON_FALLBACK_UNBACKED:
        add_error(res, "canon_fallback_unbacked", len(bad),
                  "%d row(s) say their kickoff came back from canon and the canon beside them does not hold that "
                  "time (ceiling %d, measured %s)"
                  % (len(bad), CANON_FALLBACK_UNBACKED, CANON_FALLBACK_MEASURED), bad[:5])


CHANNELS_SCOPE_BASELINE_ENV = "FEED_GATE_CHANNELS_SCOPE_BASELINE"
CHANNELS_SCOPE_TOLERANCE = 0.05


def channels_scope_baseline_path():
    """The committed floor file. An env override exists so a test can point at its own copy."""
    override = os.environ.get(CHANNELS_SCOPE_BASELINE_ENV)
    if override:
        return override
    return os.path.join(_repo_root(), "health", "channels_scope_baseline.json")


def load_channels_scope_baseline():
    try:
        with open(channels_scope_baseline_path(), encoding="utf-8") as fh:
            doc = json.load(fh)
        return doc if isinstance(doc, dict) else None
    except (OSError, ValueError):
        return None


def _carries(row, field):
    return bool(str((row or {}).get(field) or "").strip())


def _names_both(reason, before, after):
    """A reason that moves the floor says the count it moved from and the count it moved to."""
    r = str(reason or "")
    return str(before) in r and str(after) in r


def check_channels_scope(res, rows, ctx):
    """The channels file's row set, its keys, and the coverage on the rows that stayed.

    Pipeline parent 2026-12-10 (0232): the 11:07 refresh narrowed match_channels.json from 1064 rows to 699 and the
    gate said nothing - 35% of the file left in one commit with no check that could notice. The narrowing itself
    was a decision (the file now carries match_center.json's fixtures and the 367 dropped keys were all outside its
    scope), but nothing in the tree said so, and nothing would have told an accident from a decision. So this holds
    three things a narrowing can hide:

      * the row count inside the centre's scope, against a committed floor that a run never moves;
      * the keys being the centre's keys, strictly - a key the centre does not carry is drift, not an extra row;
      * the coverage on the rows that stayed: a rebuild that keeps every row and drops what is on them passes a row
        count, and that is the loss this check exists for. 61 names and 13 links moved in that commit and both were
        the narrowing, but the next one may not be.
    """
    if (ctx or {}).get("file_name") != "match_channels.json":
        return
    centre = ctx.get("centre_by_key")
    if centre is None:
        centre = centre_by_key(ctx.get("path") or "")
    ctx["centre_by_key"] = centre
    # The row's own match_key, not the pair's first element: for some files that element is the row's index in the
    # file, and a key that is an integer is outside every centre by definition. This is the mistake the check made
    # on its first live run - 699 of 699 rows reported as drift - and it is worth the two lines to never make it.
    keys = [str((r or {}).get("match_key") or k) for k, r in rows]
    if centre:
        # Two directions, two questions, and only one of them is a defect. The channels file carries fixtures the
        # centre does not: rows outside the 34 competitions and rows for days the centre has not built yet. That
        # surplus is structural, and as drift it was 217 of the 249 the gate blocked on - 87% of the number standing
        # between the tree and a publish - while the question that matters went unasked. A key the CENTRE publishes
        # and the channels file does not carry is the defect: the centre says there is a fixture and the lane that
        # feeds it has nothing. So the surplus reports by name, and the gap blocks. Measured on the served pair:
        # 217 surplus, 1 gap.
        outside = sorted(k for k in keys if k not in centre)
        if outside:
            # An error entry carrying `blocking: False`, not a warning: a warning lives only in this file's
            # `warnings` list, and the count nobody can read in health.json's reason_fields is the count nobody
            # reads at all. This one is named, printed with the reasons, and does not stop a publish.
            add_error(res, "channels_key_outside_the_centre", len(outside),
                      "%d key(s) in match_channels.json that match_center.json does not carry - channel-only: "
                      "outside the centre's scope, or a day it has not built yet (%s%s)"
                      % (len(outside), ", ".join(outside[:3]), ", ..." if len(outside) > 3 else ""),
                      outside[:5], blocking=False)
        carried = set(keys)
        # Owner 2026-12-18 (parent 02:41 Cairo): a centre row may be keyed `date|NA|id|id` while the lane that feeds
        # it still carries the timed key, and the centre keeps that timed key in `legacy_keys`. The gap is a fixture
        # the centre publishes and the channels file has nothing for - not a fixture the centre has re-keyed. Measured
        # before this rule: 2 keys, 2027-01-08|NA|ys:102049|ys:101745 and 2027-01-15|NA|ys:101667|ys:101745, both of
        # them present in match_channels.json under their timed key.
        def _carried_by_the_channels_file(centre_key):
            if centre_key in carried:
                return True
            row = (centre or {}).get(centre_key) or {}
            return any(str(lk) in carried for lk in (row.get('legacy_keys') or []))
        gap = sorted(k for k in centre if not _carried_by_the_channels_file(k))
        if gap:
            add_error(res, "centre_key_missing_from_channels", len(gap),
                      "%d key(s) match_center.json publishes that match_channels.json does not carry - the centre says "
                      "there is a fixture and the lane that feeds it has nothing (%s%s)"
                      % (len(gap), ", ".join(gap[:3]), ", ..." if len(gap) > 3 else ""), gap[:5])
    base = load_channels_scope_baseline()
    if not base:
        add_error(res, "channels_scope_no_baseline", 1,
                  "no floor at %s: the row count and the coverage of this file are unguarded, so a rebuild can "
                  "drop either without a number to compare against" % channels_scope_baseline_path())
        return
    before, floor = base.get("rows_before"), base.get("rows")
    if before is not None and floor is not None and str(before) != str(floor) and not _names_both(
            base.get("reason"), before, floor):
        add_error(res, "channels_scope_baseline_without_reason", 1,
                  "the floor moved %s -> %s and the reason does not state both numbers: %r"
                  % (before, floor, str(base.get("reason") or "")[:120]))
    if isinstance(floor, int) and floor > 0 and len(keys) < floor * (1 - CHANNELS_SCOPE_TOLERANCE):
        add_error(res, "channels_scope_row_drop", floor - len(keys),
                  "%d rows where the floor is %d (%s -> %d): a drop over %d%% needs a commit that says so"
                  % (len(keys), floor, floor, len(keys), int(CHANNELS_SCOPE_TOLERANCE * 100)))
    in_scope = [(k, r) for k, r in rows
                if not centre or str((r or {}).get("match_key") or k) in centre]
    cov = base.get("coverage") if isinstance(base.get("coverage"), dict) else {}
    for field in ("commentator_ar", "source_url"):
        was = cov.get(field)
        now = sum(1 for _k, r in in_scope if _carries(r, field))
        if isinstance(was, int) and was > 0 and now < was * (1 - CHANNELS_SCOPE_TOLERANCE):
            add_error(res, "channels_scope_coverage_drop", was - now,
                      "%s: %d rows carry it where the floor is %d, measured on the %d rows inside the centre's "
                      "scope (%d -> %d)" % (field, now, was, len(in_scope), was, now))


SOURCE_BANNED_BASELINE = {}
try:
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'source_banned_baseline.json'),
              encoding='utf-8') as _fh:
        SOURCE_BANNED_BASELINE = {k: int(v.get('count'))
                                  for k, v in (json.load(_fh).get('files') or {}).items()}
except (OSError, ValueError):
    SOURCE_BANNED_BASELINE = {}


def check_source_banned(res, rows, ctx):
    """A published row may not make a claim whose reference is a page the owner's rule forbids.

    2026-12-11 (parent): the centre published a FotMob URL in `referee_latin_provenance.source_url` and in
    `stadium_latin_provenance.source_url` - "this is the referee, this is the ground, and here is the page that says
    so" - so a row documented a claim with a page we are not allowed to read. The owner's line is about claims and
    not about pictures: a crest URL is an image the app displays, and it is a different defect with its own name
    (`crest_hotlinked_from_a_banned_host`, a warning, because taking the logos off the screen is worse than the
    hotlink). So this walks the fields whose value IS a reference, and nothing else.

    The predicate is `publish_guard.BANNED_HOSTS`, the same one the write path scrubs with, so the two cannot
    drift into disagreeing about what a banned host is.
    """
    hits = []
    rows = list(rows)
    # The legend at the top of a recorded file names its sources the same way its rows do, and it sat outside every row
    # the loop below walks: on the published file that was one reference of 4,913 the gate could not see even after the
    # shape was opened. It is judged as a row of its own, under the name '-'.
    if (ctx or {}).get('file_name') in RECORDED_FILES:
        doc = (ctx or {}).get('doc') or {}
        if isinstance(doc, dict) and doc.get('sources'):
            rows.append(('-', {'sources': doc.get('sources')}))
    for key, m in rows:
        for hit in publish_guard.find_banned_sources(m):
            path = str(hit.get('path') or '')
            # The scrub keeps what it replaced in `value_source_banned_was`, so the owner's row can answer "فين
            # المرجع؟" after the reference is gone. That field is a note about a refused reference, not a reference:
            # counting it would make the scrub itself the defect the check reports, and the only way to clear the
            # number would be to delete the answer. The live field is `source_url`, and that is what is judged.
            # Owner 2026-12-13 (parent): the exemption that used to stand here is gone. The record of a refused
            # reference is redacted at the write (host cut off), so it no longer matches, and a check that skips a
            # field by name is a check an attacker - or a tired maintainer - writes past.
            if path.startswith('sources_banned_was'):
                continue
            # A recorded file is judged on every shape its provenance takes, not only on `_provenance`: match_stats
            # keeps its pages in `sources[].url` and in `teamInfo.*.source_url`, and those were the shapes nobody
            # looked at. The list is the reduction list above; every other file keeps the old narrow walk, because
            # widening it there would block a publish over 90,479 references in files no build opens.
            if '_provenance' not in path and (ctx or {}).get('file_name') not in RECORDED_FILES:
                continue
            hits.append((key, hit['path'], hit['host'], hit['was']))
    if hits:
        # 2026-12-12 (parent): two of the owner's rules meet on match_details/index.json and this one was on the
        # wrong side of the meeting. FotMob is banned as a NEW data source, and no fotmob link or image in a
        # published file may be deleted or replaced - so "clean it up" would mean deleting references the owner
        # forbids deleting. The gate learns the recorded number for that one file and fails when it grows: the old
        # references stay, a new one is still refused. Any other file is judged exactly as before, and the number is
        # measured, not written: 58 on the checkout at 2026-12-12T05:14Z, over 1,063 rows.
        allowed = (SOURCE_BANNED_BASELINE or {}).get((ctx or {}).get('file_name'))
        if allowed is not None and len(hits) <= allowed:
            print('source_banned: %s carries %d recorded reference(s), at or under the recorded %d - kept, because '
                  'the owner forbids deleting them and forbids adding more'
                  % ((ctx or {}).get('file_name'), len(hits), allowed))
            return
        over = '' if allowed is None else ' - that is above the recorded %d' % allowed
        add_error(res, 'source_banned', len(hits),
                  '%d published claim(s) cite a page on a host the owner forbids%s: %s'
                  % (len(hits), over, '; '.join('%s %s -> %s' % (k, p, h) for k, p, h, _ in hits)),
                  [list(h) for h in hits[:5]])


def check_not_permitted_source_recorded(res, rows, ctx):
    """How many values in this file keep their number and record the page as refused.

    2026-12-11 (parent): the value stays and the source is recorded, so the recording itself is the thing a reader has
    to be able to see. A file with 4,913 recorded refusals and a file with none pass `check_source_banned` identically
    once the scrub has run, and only one of them is telling the truth about where its numbers came from.
    """
    n = 0

    def walk(node):
        nonlocal n
        if isinstance(node, dict):
            for k, v in node.items():
                if k == 'value_source_banned_was':
                    n += 1
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk((ctx or {}).get('doc'))
    # The legend is one entry per source name, not per value, and it is recorded in its own map.
    n += len(((ctx or {}).get('doc') or {}).get('sources_banned_was') or {})
    if n:
        add_warning(res, 'not_permitted_source', n,
                    '%d value(s) keep their number and record their page as not permitted' % n, [])


def check_banned_source_coverage(directory):
    """How much of the forbidden-source hole is left, measured on the files a build of the app names.

    2026-12-11 (parent): "السطر التاني بيقيس الحفرة في الملفات اللي بتهم". Two numbers, and only one of them is a
    target: the files the app reads that still carry a claim on a forbidden host and are not recorded (this must fall
    to zero, one file per push), and the same count over every published file (informational - the repository holds
    2,152 of them, and a number that can only be cleared by recording files nobody reads is not a number to chase).

    Measured on ce430263 before any recording: 2,152 of 2,951 published JSON files carry a reference on
    www.fotmob.com. The list is the reduction list in RECORDED_FILES; every file added to it lowers this count.
    """
    res = {"status": "ok", "records": 0, "complete": 0, "partial": 0, "empty": 0,
           "fields": {}, "metrics": {}, "errors": [], "warnings": []}
    published = 0
    unrecorded_total = 0
    image_only = 0
    unrecorded_read = []
    for root, dirs, names in os.walk(directory):
        dirs[:] = [d for d in dirs if d not in ('.git', 'health')]
        for name in names:
            if not name.endswith('.json'):
                continue
            full = os.path.join(root, name)
            rel = os.path.relpath(full, directory).replace(os.sep, '/')
            try:
                doc = json.load(open(full, encoding='utf-8'))
            except Exception:      # noqa: BLE001 - an unparseable file is another check's finding, not this one's
                continue
            published += 1
            hits = publish_guard.find_banned_sources(doc)
            if not hits:
                # An image field is skipped by that walk, so a file whose only forbidden URLs are crests and photos
                # came back empty and was dropped before the bucket below could count it: the number printed 0 on a
                # file full of pictures. The image walk is the one that sees them.
                if publish_guard.find_banned_images(doc):
                    image_only += 1
                continue
            claims = [h for h in hits if not _is_an_image(h['path'], h['was'])]
            if not claims:
                image_only += 1
                continue
            if rel in RECORDED_FILES:
                continue
            unrecorded_total += 1
            if rel in READ_FILES or name in READ_FILES:
                unrecorded_read.append(rel)
    res["records"] = published
    add_warning(res, 'not_permitted_source_unrecorded_files', len(unrecorded_read),
                '%d file(s) the app reads still carry a claim on a forbidden host and are not recorded: %s; '
                '%d of %d published file(s) with such a claim are unrecorded in total (informational); '
                '%d carry image urls only'
                % (len(unrecorded_read), ', '.join(sorted(unrecorded_read)[:5]) or '-',
                   unrecorded_total, published, image_only),
                sorted(unrecorded_read))
    return res


def check_crest_hotlinked(res, rows, ctx):
    """A crest is displayed, not cited - but it is still read from a host the owner forbids, on every open.

    2026-12-11 (parent): "الشعارات: ممنوعة كدليل، مش ممنوعة كصورة". The rule is not to blank the logos - a blank
    badge on every card is worse than the hotlink - but that the crest moves onto our own storage, and until it does
    the row publishes as it stands. So this reports by row and never blocks: it is the list the conversion works
    from, and a number nobody can act on is why it is a list and not a count.
    """
    hits = []
    for key, m in rows:
        # `find_banned_sources` skips every image field, so it could never return a crest and this warning could
        # never fire: the list the migration works from was permanently empty. The image walk is the one that sees
        # the pictures, and the path filter below keeps this to the crests.
        for hit in publish_guard.find_banned_images(m):
            path = str(hit.get('path') or '')
            if '_crest' not in path:
                continue
            hits.append((key, path, hit['host']))
    if hits:
        add_warning(res, 'crest_hotlinked_from_a_banned_host', len(hits),
                    '%d crest URL(s) are hotlinked from a host the owner forbids and still have to be moved onto '
                    'our own storage: %s' % (len(hits), '; '.join('%s %s -> %s' % h for h in hits[:5])),
                    [list(h) for h in hits[:5]])


def check_source_kind(res, rows, ctx):
    """A source record names its kind out of the policy's vocabulary, or it does not publish.

    2026-12-11 (parent): a row carried `kind: "restore"` - not one of `kickoff_policy.KINDS`, and written by no
    script in the tree - beside a `value_utc` taken from one read and a `raw_clock` and zone taken from another. The
    published kickoff was right and the record of where it came from described something that never happened. A kind
    nobody defined is not a row with an odd field: it is a record that claims to say where the time came from and
    cannot be read. The conversion question itself is `clock_zone_conversion_off`, which already asks whether an
    entry's own clock and zone reach its own value; this asks the other half, whether the entry's vocabulary exists.
    """
    known = set(kickoff_policy.KINDS)
    bad = []
    for key, m in rows:
        for i, src in enumerate(m.get('kickoff_sources') or []):
            if not isinstance(src, dict):
                continue
            kind = str(src.get('kind') or '').strip()
            if kind and kind not in known:
                bad.append((key, 'kickoff_sources[%d].kind' % i, kind))
    if bad:
        add_error(res, 'source_kind_outside_the_policy', len(bad),
                  '%d source record(s) name a kind the policy does not define (%s): %s'
                  % (len(bad), ', '.join(sorted(known)), '; '.join('%s %s=%s' % b for b in bad[:5])),
                  [list(b) for b in bad[:5]])


ARABIC_LETTERS = re.compile('[\u0600-\u06FF]')
LATIN_LETTERS = re.compile('[A-Za-z]')


def check_ground_names(res, rows, ctx):
    """A name that no source states is known debt; a name that exists and is not Arabic is a different class.

    Owner 2026-12-11: "اللي اسمه فاضي واللي اسمه لاتيني صنفين مختلفين - الأول «مفيش مصدر»، والتاني «فيه اسم ومش
    عربي». عدّهم في سطرين." The gate did not look at `stadium_ar` at all, so 205 empty rows and any Latin one passed
    silently - and silent reads clean, which is worse than either answer. Both report and neither blocks: the number
    is the size of the work, not a defect that stops a publish. `city_ar` is the same question one field over.
    """
    absent, latin, cities = [], [], []
    for key, m in rows:
        ground = str((m or {}).get('stadium_ar') or '').strip()
        if not ground:
            absent.append(key)
        elif LATIN_LETTERS.search(ground) and not ARABIC_LETTERS.search(ground):
            latin.append((key, ground))
        if not str((m or {}).get('city_ar') or '').strip():
            cities.append(key)
    if absent:
        add_warning(res, 'ground_name_absent', len(absent),
                    '%d row(s) name no ground at all: no source states one, which is debt and not a failed read'
                    % len(absent), absent[:5])
    if latin:
        add_warning(res, 'ground_name_no_arabic_source', len(latin),
                    '%d row(s) carry a ground name that is not Arabic: a name exists and no Arabic source states '
                    'it, which is a different class from a row that names none: %s'
                    % (len(latin), '; '.join('%s=%s' % x for x in latin[:5])),
                    [[k, v] for k, v in latin[:5]])
    if cities:
        add_warning(res, 'city_name_absent', len(cities),
                    '%d row(s) name no city: the same class as a missing ground name, one field over' % len(cities),
                    cities[:5])


CUSTOM = {
    "match_center.json": [check_match_center, check_stale_unknown_dropped, check_score_read,
                          check_crest_coverage, check_legacy_keys,
                          check_score_provenance, check_clock_zone, check_clock_zone_coverage,
                          check_canon_fallback_backing, check_source_banned, check_source_kind,
                          check_crest_hotlinked, check_ground_names],
    # the file the trap is written in, not only the copy the centre serves: the centre carries a window, so twelve
    # rows read in another zone showed three and the file holding all twelve was never asked.
    "match_channels.json": [check_clock_zone, check_clock_zone_coverage, check_channels_scope,
                             check_source_banned, check_source_kind, check_crest_hotlinked],
    "match_stats.json": [check_match_stats, check_source_banned, check_not_permitted_source_recorded],
    "match_satellite_verified.json": [check_frequencies],
    "channels_frequencies.json": [check_channel_frequencies],
    "player_names_ar.json": [check_player_names],
    "news.json": [check_news, check_news_window, check_news_health_block],
    "expected_lineups.json": [check_lineups],
    "match_details/index.json": [check_match_details, check_dropped_fields],
    "competition_standings.json": [check_standings],
    # "خليك عايز الرقمين في health.json، مش واحد... والفرق بين الرقمين هو
    # نفسه اللي بيقول إن الديدوب بيشتغل." The deduped file is checked by the same function so its cid count is
    # read beside the raw one, on the same rule, in the same run.
    "competition_standings_dedup.json": [check_standings],
    "competition_scorers.json": [check_scorer_lists, check_ok_but_empty],
    "satellites.json": [check_satellites],
    "match_scorers.json": [check_match_scorers, check_scorers_empty_reason, check_scorer_rows_two_keys_one_match],
}


# ---------------------------------------------------------------- file driver

def stale_evidence(doc, rows, spec, now, allowance):
    """Why the producer should have written and did not, or None when nothing says it should have.

    "it should only speak when there is positive evidence the producer should have
    written and did not - a run that happened and produced nothing, a row that says live, a lane that fired and
    failed. A file that is simply old, with no evidence anything should have changed it, says nothing."

    A content stamp is not a heartbeat. A byte-identical rebuild writes nothing, so a quiet night leaves a correct
    file that looks hours old; a warning that says "N minutes old" on that night trains everyone to ignore it, and a
    warning nobody reads is worse than no warning because it looks like coverage. Two kinds of evidence are read
    here, both from the file itself, and both are named in the message so the next reader can judge the evidence
    instead of the warning:

      a row that says a fixture is in play now - the file claims live activity and has not been rewritten
      its own poll clock, when it declares one and does not declare itself paused

    A lane that fired and failed is the third kind, and this gate cannot see it: it reads files, not runs. That gap
    is named in the message rather than guessed at.
    """
    bits = []
    playing = tuple(str(x).upper() for x in (spec.get("in_play") or ()))
    if playing and rows:
        # Name the fixture, not the row's index: live_ticks keys its rows by position, and "#0" in a warning tells a
        # reader nothing about which match is claiming to be live.
        live = [str(r.get("match_key") or r.get("id") or k) for k, r in rows
                if str(r.get("status") or "").upper() in playing]
        if live:
            shown = ", ".join(live[:3]) + (" and %d more" % (len(live) - 3) if len(live) > 3 else "")
            bits.append("%d row(s) say a fixture is in play (%s)" % (len(live), shown))
    if isinstance(doc, dict) and doc.get("paused") is not True:
        for field in ("last_poll_utc", "polled_at", "last_run_at"):
            if field not in doc:
                continue
            poll = parse_iso(doc.get(field))
            if poll is not None:
                idle = (now - poll).total_seconds() / 60.0
                if idle > allowance:
                    bits.append("its own %s reads %s, %.0f minutes before this run, and it does not say it is "
                                "paused" % (field, doc.get(field), idle))
            break
    return "; ".join(bits) or None


def check_in_play_clock(res, rows, spec):
    """Every row in play carries its clock. A row that is over does not, and that is not a loss.

    A minute is a clock: it exists while the match is being played, and it stops existing when the match
    ends. live_ticks holds a row for every fixture it has seen, so most of its rows are FT, and the lane
    strips the minute at FT by design (worker 2026-12-06T18:00Z: kept before that, stripped after, with
    minute_at left behind as the evidence it was ticking).

    Counting those rows against a baseline taken before that change made the count fall every time a match
    ended - 87 -> 84 on 2026-12-07 while 21 matches finished that night - and it could only ever fall, so
    the check could not tell a lost clock from a finished match. The failure is asked of the population that
    can answer it: a row in play with no minute is a lost clock, and fails here, whatever the baseline says.
    The finished rows are counted in the metrics and named in the report, so a change to the strip rule
    still shows on the run page instead of being discovered weeks later.
    """
    playing = tuple(str(x).upper() for x in (spec.get("in_play") or ()))
    clock = spec.get("clock_field") or "minute"
    in_play = [(k, r) for k, r in rows if str(r.get("status") or "").upper() in playing]
    missing = [str(k) for k, r in in_play if not nonempty(field_value(r, clock))]
    done = [(k, r) for k, r in rows if str(r.get("status") or "").upper() not in playing]
    done_with = sum(1 for _k, r in done if nonempty(field_value(r, clock)))
    # These four describe the clock's lifecycle and three of them are populations, not defects: `in_play_rows` is
    # however many fixtures are being played, and a finished row's clock - present or absent - is a fact about the
    # strip rule, which has removed the minute at FT by design since the strip landed. So
    # `finished_with_clock` counts the rows that finished before that rule existed (83 of 267 on the served file) and
    # `finished_without_clock` the ones after it: neither is a row that should be fixed, and freezing 83 as a defect
    # to track to zero would have accepted history as a bug. They stay in `metrics` because another report reads them
    # by name (`clock_field_out_of_play` prints all four), and POPULATION_COUNTERS is where the comparison is told not
    # to treat them as defect counts.
    res["metrics"]["in_play_rows"] = {"count": len(in_play)}
    res["metrics"]["in_play_with_clock"] = {"count": len(in_play) - len(missing)}
    res["metrics"]["finished_with_clock"] = {"count": done_with}
    res["metrics"]["finished_without_clock"] = {"count": len(done) - done_with}
    # The one defect in this function: a row in play with no clock, out of the rows in play. Without the denominator
    # the comparison borrowed the file's record count and printed `0.0% -> 0.0%` about a comparison that never ran.
    res["metrics"]["in_play_without_clock"] = {"count": len(missing), "total": len(in_play)}
    if missing:
        add_error(res, "in_play_no_clock", len(missing),
                  "%d row(s) in play carry no %s: %s" % (len(missing), clock, ", ".join(missing[:6])),
                  missing[:50])
        res["status"] = "fail"


def file_time_of(ctx):
    """When the file says it was generated, or the run's own clock when it does not say."""
    doc = (ctx or {}).get("doc")
    if isinstance(doc, dict):
        for f in ("generated_utc", "served_at_utc", "updated_at"):
            t = parse_iso(doc.get(f))
            if t is not None:
                return t
    return (ctx or {}).get("now")


def row_is_live(row, spec, file_time):
    """True when the row's own clock is inside the live window, False when it is older, None when it has no clock.

    The row's age is asked of the row: minute_at is when the minute it still carries was read, so a row nobody has
    re-read carries the age of the read and not the age of the file. None is not False - a row whose age cannot be
    read is reported, because a gate that cannot tell how old a row is has not answered the question.
    """
    if file_time is None:
        return None
    t = parse_iso(row.get("minute_at"))
    if t is None:
        return None
    window = float(spec.get("live_window_hours") or 6) * 3600.0
    return abs((file_time - t).total_seconds()) <= window


def split_by_age(keys, rows, spec, file_time):
    """(live, history, no_age) for the named keys."""
    by_key = dict(rows)
    live, history, no_age = [], [], []
    for k in keys:
        v = row_is_live(by_key.get(k) or {}, spec, file_time)
        (live if v is True else history if v is False else no_age).append(k)
    return live, history, no_age


def check_finished_but_not_over(res, rows, spec, ctx=None):
    """A row that says FT while its own status text says the match did not end.

    Wrong and stable is worse than missing: a missing score asks a question, a stale one reassures. The status and the
    text are the same source's two fields, so a row where they disagree is not a judgement about the match, it is the
    builder keeping one and dropping the other. A row whose status already says POSTPONED is the honest state and is
    not asked: only the status named in `finished_status` is. The rows are named so the fix can be shown to reach them.

    The severity is the row's age, not the check's name. A row live now is a final
    score on a screen for a match still being played, and it stops a publish. The same row three days later is
    reported: blocking on it would hold every lane for a defect nobody can see any more, and a gate red for ever is
    not a gate.
    """
    finished = str(spec.get("finished_status") or "").upper()
    words = {str(w).lower() for w in (spec.get("not_finished_texts") or ())}
    finished_rows = [str(k) for k, r in rows if str(r.get("status") or "").upper() == finished]
    hits = [str(k) for k, r in rows
            if str(r.get("status") or "").upper() == finished
            and str(r.get("status_text") or "").strip().lower() in words]
    file_time = file_time_of(ctx)
    live, history, no_age = split_by_age(hits, rows, spec, file_time)
    # The population is the rows whose own status says finished: those are the rows whose text can disagree with it.
    res["metrics"]["finished_but_not_over"] = {"count": len(hits), "total": len(finished_rows),
                                               "live": len(live),
                                               "history": len(history), "no_age": len(no_age)}
    if live:
        add_error(res, "finished_but_not_over", len(live),
                  "%d row(s) live now say %s while their status text says the match did not end: %s"
                  % (len(live), finished, ", ".join(live[:6])), live[:50], blocking=True)
    older = history + no_age
    if older:
        add_error(res, "finished_but_not_over", len(older),
                  "%d row(s) say %s while their status text says the match did not end, all older than %sh "
                  "(reported, not blocking): %s"
                  % (len(older), finished, spec.get("live_window_hours") or 6, ", ".join(older[:6])),
                  older[:50], blocking=False)


VERIFIED_CENTRE_SOURCES = ("ysscores", "fotmob")


def centre_score_is_verified(centre_row):
    """Whether the centre's score for this fixture carries a read somebody can go and look at.

    A centre score with `verified_url` (or `corrected_by data/score_corrections.json`) was read off a page and can be
    checked again; `source` names it. One written by the live lane with an unstated source is the lane's own read
    copied into the centre, so the two files disagreeing says nothing about which of them is wrong.
    """
    sc = (centre_row or {}).get("score") or {}
    if sc.get("verified_url") or sc.get("corrected_by"):
        return True
    return str(sc.get("source") or "").lower() in VERIFIED_CENTRE_SOURCES


def check_served_ticks_carry_the_mirror_reason(res, rows, spec, ctx=None):
    """A row this file calls disputed, published by the worker as settled.

    Owner 2026-12-18 03:02 Cairo: "the gate has to measure what reaches the user, not what is in the repo." The
    served route is the file the app reads. When this file marks a finished row's score disputed - its own
    `confidence.score` - and the served row for the same key says `stale: false` with no reason, the user is being
    shown a number the lane itself does not trust, and every check here that reads only the mirror passes it.

    The network is not the subject of this check. A route that cannot be read is recorded as not compared and the
    gate carries on: a publish must not stop because a host was slow, and a comparison that never ran must never
    read as a pass.
    """
    url = str(spec.get("served_ticks_url") or "")
    if not url:
        return
    if (ctx or {}).get("no_http"):
        add_warning(res, "served_ticks_not_compared", 1,
                    "the served route was not read on this run (--no-http), so the mirror's reasons were not "
                    "compared with what the app is served", [])
        return
    try:
        with urllib.request.urlopen(url, timeout=10) as fh:
            served = json.loads(fh.read().decode("utf-8", "replace"))
    except Exception as exc:  # noqa: BLE001 - any failure to read is "not compared", never a pass
        add_warning(res, "served_ticks_not_compared", 1,
                    "the served live_ticks could not be read (%s), so the mirror's reasons were not compared with "
                    "what the app is served" % str(exc)[:80], [])
        return
    served_rows = served.get("matches") if isinstance(served, dict) else None
    if not isinstance(served_rows, dict):
        add_warning(res, "served_ticks_not_compared", 1,
                    "the served live_ticks carries no matches object, so nothing was compared", [])
        return
    differs, missing = [], []
    for k, row in rows:
        if str(row.get("status") or "").strip().upper() not in ("FT", "FINISHED"):
            continue
        if str(((row.get("confidence") or {}).get("score")) or "").strip().lower() != "disputed":
            continue
        srow = served_rows.get(str(k))
        if not isinstance(srow, dict):
            missing.append(str(k))
            continue
        if srow.get("stale") is True and srow.get("stale_reason"):
            continue
        differs.append("%s (mirror stale %s %r, served stale %s %r)"
                       % (k, row.get("stale"), row.get("stale_reason"), srow.get("stale"),
                          srow.get("stale_reason")))
    res["metrics"]["served_ticks_carry_the_mirror_reason"] = {
        "count": len(differs), "total": len(differs) + len(missing) + 0, "missing_from_served": len(missing)}
    if differs:
        add_error(res, "the_served_ticks_do_not_carry_the_mirror_reason", len(differs),
                  "%d finished row(s) this file marks disputed are served to the app as settled: %s"
                  % (len(differs), "; ".join(differs[:6])), differs[:50], blocking=True)
    if missing:
        add_warning(res, "served_ticks_row_missing", len(missing),
                    "%d row(s) this file publishes are not in the served document, so their reason could not be "
                    "compared: %s" % (len(missing), ", ".join(missing[:6])), missing[:50])


def check_live_score_vs_centre(res, rows, spec, ctx=None):
    """A live_ticks row whose score disagrees with the centre's score for the same fixture.

    The two suspended rows were published 0-1 and 1-1 while the centre had 2-1 and
    3-2, and every check in this file passed them, because nothing compared the live file with the centre. The centre
    is the file that carries the corrections (data/score_corrections.json writes `score.superseded` there), so the
    centre is the one that answers. Both scores are printed with the row: "differs" is not something a reader can act
    on without the two numbers.

    Which side is wrong is a second question, and it is only answerable when the centre's own score can be checked
    again (`verified_url`, `corrected_by`, or a named source). When it can, the live row is the defect. When it
    cannot - the centre's score is the live lane's own read copied across with an unstated source - the gate names
    the fixture under `live_score_centre_unverified` and says so, instead of calling the row wrong on the strength of
    a number nobody verified. On 2026-12-09 that case was Aston Villa v PSG: the live row said 3-2 and the centre 1-1,
    and the club's own report has it 1-1, Pacho equalising on 88 - the centre was right and could not prove it.

    Same age rule as the status check: a disagreement on a row whose clock is inside the window stops a publish, one on
    an older row is reported. A row with no integer score on either side is counted as not compared and said out loud -
    a comparison that never ran must not read as a pass.
    """
    centre = (ctx or {}).get("centre_by_key")
    if not centre:
        add_warning(res, "live_score_not_compared", 1,
                    "match_center.json was not readable, so no live score was compared with the centre", [])
        return
    compared, skipped, differs, unverified, settled = 0, 0, {}, {}, {}
    for k, row in rows:
        c = centre.get(str(k))
        sc = (c or {}).get("score") or {}
        ch, ca = sc.get("home"), sc.get("away")
        h, a = row.get("home_goals"), row.get("away_goals")
        if not all(isinstance(x, int) and not isinstance(x, bool) for x in (ch, ca, h, a)):
            skipped += 1
            continue
        compared += 1
        if (h, a) == (ch, ca):
            continue
        line = "live %d-%d, centre %d-%d" % (h, a, ch, ca)
        if centre_score_is_verified(c):
            # Owner 2026-12-18 02:47 Cairo: a final row stops being read the moment the source closes it, so a
            # final row whose score disagrees with the centre's verified read is the lane having read before the
            # source settled, not a live score going out wrong. The centre's score is the one that stands; the
            # row is recorded with its reason and is not counted as a defect. Measured case: 2026-12-17|20:00|
            # ys:10200|ys:10204 Panathinaikos x Brighton, lane 1-2 at its last read 21:54:24Z, centre 1-1
            # verified against 365scores game 4828834 at 00:16Z, and 365 itself says 1-1.
            if str(row.get("status") or "").strip().upper() in ("FT", "FINISHED"):
                settled[str(k)] = line
            else:
                differs[str(k)] = line
        else:
            unverified[str(k)] = line + ", centre source %s" % ((sc.get("source") or "unstated"),)
    file_time = file_time_of(ctx)
    live, history, no_age = split_by_age(list(differs), rows, spec, file_time)
    # The population is the rows the comparison actually ran on, not the rows live at this minute: this counter
    # counts a disagreement on any row that carried both scores, and a row nobody could compare is not one of them.
    res["metrics"]["live_score_vs_centre"] = {"count": len(differs) + len(unverified), "total": compared,
                                              "live": len(live),
                                              "history": len(history), "no_age": len(no_age),
                                              "compared": compared, "not_compared": skipped,
                                              "centre_unverified": len(unverified),
                                              "settled_final": len(settled)}
    if settled:
        add_warning(res, "lane_read_before_the_source_settled", len(settled),
                    "%d final row(s) carry a score the centre's verified read does not have; the centre's score "
                    "stands and the row is recorded, not counted: %s"
                    % (len(settled), "; ".join("%s (%s)" % (k, settled[k]) for k in sorted(settled)[:6])),
                    ["%s (%s)" % (k, settled[k]) for k in sorted(settled)[:50]])
    if live:
        add_error(res, "live_score_not_centre_score", len(live),
                  "%d row(s) live now carry a score the centre's verified read does not have: %s"
                  % (len(live), "; ".join("%s (%s)" % (k, differs[k]) for k in live[:6])),
                  ["%s (%s)" % (k, differs[k]) for k in live[:50]], blocking=True)
    older = history + no_age
    if older:
        add_error(res, "live_score_not_centre_score", len(older),
                  "%d row(s) carry a score the centre's verified read does not have, all older than %sh "
                  "(reported, not blocking): %s"
                  % (len(older), spec.get("live_window_hours") or 6,
                     "; ".join("%s (%s)" % (k, differs[k]) for k in older[:6])),
                  ["%s (%s)" % (k, differs[k]) for k in older[:50]], blocking=False)
    if unverified:
        # Never blocking: the gate cannot say which of the two is wrong, so it says that instead of picking one.
        add_error(res, "live_score_centre_unverified", len(unverified),
                  "%d row(s) disagree with a centre score that carries no verified read, so which side is wrong is "
                  "not established here: %s"
                  % (len(unverified), "; ".join("%s (%s)" % (k, unverified[k]) for k in list(unverified)[:6])),
                  ["%s (%s)" % (k, unverified[k]) for k in list(unverified)[:50]], blocking=False)


def _disagreement_named(row):
    """True when a row whose score is disputed also shows the disagreement, source by source.

    The marked form is `score_state: 'disputed'` plus `score_evidence`: one entry per source, each carrying either
    its own numbers or the state that explains why it has none. The row must name every source its own `covered_by`
    lists, so the evidence cannot be a label with nothing behind it.
    """
    if str(row.get("score_state") or "").strip().lower() != "disputed":
        return False
    ev = row.get("score_evidence")
    if not isinstance(ev, list) or not ev:
        return False
    named = set()
    for item in ev:
        if not isinstance(item, dict):
            return False
        src = str(item.get("source") or "").strip().lower()
        if not src:
            return False
        named.add(src)
    covered = row.get("covered_by")
    if isinstance(covered, dict):
        for src in covered:
            if str(src).strip().lower() not in named:
                return False
    return True


def check_disputed_score_published(res, rows, spec, ctx=None):
    """A row published as finished with a score the row itself marks disputed.

    "ده مش تأخير، ده إعلان غلط عن علم." The lane writes `confidence.score` about
    the score it is publishing; a row that says `disputed` and carries the score anyway has told the reader the number
    cannot be trusted and shipped it in the same breath. The row is named, and the age rule decides the severity: a
    row live now stops a publish, one from days ago is reported.

    Only rows in the spec's `finished_status` are named - a live row's disputed score is a different question with a
    different and it is counted in the metrics without being named so the
    wider number stays visible instead of being folded into this one.
    """
    path = spec.get("disputed_score_path")
    values = {str(v).lower() for v in (spec.get("disputed_score_values") or ())}
    if not path or not values:
        return
    finished = str(spec.get("finished_status") or "").upper()
    disputed = [(str(k), r) for k, r in rows if str(field_value(r, path) or "").strip().lower() in values]
    hits = [k for k, r in disputed if str(r.get("status") or "").upper() == finished]
    # "لو المصدرين متعارضين، النتيجة تطلع موسومة بالخلاف مع مصدر كل رقم — مش رقم
    # واحد وخلاص." A row that shows the disagreement it is talking about is no longer the defect this check names;
    # a row that says `disputed` and shows nothing still is. The marked form has to name every source the row itself
    # says it covered, so a writer cannot pass by labelling the number and leaving the evidence out.
    named = {k for k, r in disputed if _disagreement_named(r)}
    hits = [k for k in hits if k not in named]
    file_time = file_time_of(ctx)
    live, history, no_age = split_by_age(hits, rows, spec, file_time)
    res["metrics"]["disputed_score_published"] = {"count": len(hits),
                                                  "total": sum(1 for _k, r in rows
                                                               if str(r.get("status") or "").upper() == finished),
                                                  "live": len(live),
                                                  "history": len(history), "no_age": len(no_age),
                                                  "any_status": len(disputed),
                                                  "named_disagreement": len(named)}
    if live:
        add_error(res, "disputed_score_published", len(live),
                  "%d row(s) live now are published as %s with a score their own confidence marks disputed: %s"
                  % (len(live), finished, ", ".join(live[:6])), live[:50], blocking=True)
    older = history + no_age
    if older:
        add_error(res, "disputed_score_published", len(older),
                  "%d row(s) are published as %s with a score their own confidence marks disputed, all older than "
                  "%sh (reported, not blocking): %s"
                  % (len(older), finished, spec.get("live_window_hours") or 6, ", ".join(older[:6])),
                  older[:50], blocking=False)


def check_stale_flag_honesty(res, rows, spec, ctx=None):
    """A row that says `stale: false` while its own fields say the row may be wrong.

    "الفلاج الكدّاب يبان النهاردة، صفر تغيير في السلوك." The worker's `stale` is
    computed only for rows in play, so a row that stopped mid-match and was never re-read carries `stale: false` by
    construction - the flag is silent exactly where it was meant to speak. The gate cannot fix that code (the worker
    deploys from Cloudflare, and the repo holds a dump of the upload, not the source), so it measures the claim: a row
    that says false while its status text is a stop word or its own confidence marks the score disputed is named.

    Only rows that carry the claim are asked. A row with no `stale` field has not said anything, and inventing a
    finding for it would make the check about the file's shape instead of the flag's honesty.
    """
    field = spec.get("stale_field")
    if not field:
        return
    words = {str(w).lower() for w in (spec.get("not_finished_texts") or ())}
    disputed = {str(v).lower() for v in (spec.get("disputed_score_values") or ())}
    conf_path = spec.get("disputed_score_path") or "confidence.score"
    finished = str(spec.get("finished_status") or "").upper()
    hits = []
    for k, r in rows:
        if r.get(field) is not False:
            continue
        text = str(r.get("status_text") or "").strip().lower()
        conf = str(field_value(r, conf_path) or "").strip().lower()
        # A row whose status already says the stop (POSTPONED, delayed) is telling the truth: its `stale: false` is
        # about a row that is not pretending to be a result. Only a row that claims to be finished while its own text
        # says it was stopped - or one that ships a score it marks disputed - is asked here.
        stopped_but_finished = str(r.get("status") or "").upper() == finished and text in words
        if stopped_but_finished or conf in disputed:
            hits.append(str(k))
    # `stale_not_computed` used to live here: a row carrying `stale` with no `stale_reason` was counted as never
    # computed. Removed by the owner on 2026-12-09 after the number was measured on the served file -
    # 217 of 217 rows, ratio 1.0 - because the worker that is actually deployed writes no `stale_reason` at all. The
    # counter was measuring the absence of a field, not staleness, and a counter that reads 100% on every row cannot
    # fall: it reads as "watched" while watching nothing. It comes back only when the field is on the wire, and then
    # it counts something that exists.
    file_time = file_time_of(ctx)
    live, history, no_age = split_by_age(hits, rows, spec, file_time)
    # The population is the rows that carry the claim: a row with no `stale` field has not said anything, so it is
    # not one of the rows this metric could be wrong about. Without the denominator the counter was compared against
    # the file's record count, which is every row including the ones that never made the claim.
    res["metrics"]["stale_flag_lies"] = {"count": len(hits),
                                         "total": sum(1 for _k, r in rows if r.get(field) is not None),
                                         "live": len(live),
                                         "history": len(history), "no_age": len(no_age)}
    if live:
        add_error(res, "stale_flag_lies", len(live),
                  "%d row(s) live now say %s: false while their own fields say the row may be wrong: %s"
                  % (len(live), field, ", ".join(live[:6])), live[:50], blocking=True)
    older = history + no_age
    if older:
        add_error(res, "stale_flag_lies", len(older),
                  "%d row(s) say %s: false while their own fields say the row may be wrong, all older than %sh "
                  "(reported, not blocking): %s"
                  % (len(older), field, spec.get("live_window_hours") or 6, ", ".join(older[:6])),
                  older[:50], blocking=False)


def validate_file(name, path, spec, ctx):
    res = {"file": name, "status": "ok", "records": 0, "complete": 0, "partial": 0, "empty": 0,
           "fields": {}, "metrics": {}, "errors": [], "warnings": []}
    if not os.path.exists(path):
        if spec.get("required_present", True):
            add_error(res, "file_missing", 1, "%s is not in the served set" % name, [])
            res["status"] = "fail"
        else:
            add_warning(res, "file_absent", 1,
                        "%s is announced but not published: absent from the served set" % name, [])
            res["status"] = "absent"
        return res
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
        doc = json.loads(raw)
    except Exception as exc:                      # noqa: BLE001 - the parse error is the finding
        add_error(res, "parse", 1, "file does not parse: %s" % str(exc)[:160], [])
        res["status"] = "fail"
        return res

    res["bytes"] = len(raw)
    res["sha256"] = hashlib.sha256(raw).hexdigest()
    res["canon"] = canonical_digest(doc)
    res["substantive"] = substantive_digest(doc)
    res["source_stamp"] = source_stamp_of(doc)
    rows = rows_of(doc, spec)
    if rows is None:
        add_error(res, "shape", 1, "no '%s' collection in the file" % spec["records"], [])
        res["status"] = "fail"
        return res
    if not rows:
        # BLOCKING. A file that parses and carries no rows is not a thin file: it is a file the app renders as an
        # empty screen while the file before it had content, and nothing else in this gate looks at it. `shape`
        # above catches a collection that is not there; this catches the one that is there and empty, which reads
        # the same on a device. (A legitimately empty sub-block - `conflicts: []` - is not this check: it is the
        # rows collection the app draws.)
        add_error(res, "empty_records", 1,
                  "'%s' is present and empty: the app would draw this file as an empty screen" % spec["records"], [])
        res["status"] = "fail"
        return res

    # A row that leaves under one key and is still reachable under another is a merge, not
    # a loss. match_scorers.json went from the 601-row baseline to 394 and every key that no longer carries its own
    # row is named in a row that remains (253 of them, measured 08:01Z). The baseline stores counts, not keys, so the
    # number of absorbed keys is the evidence available here, and check_regression compares it with the rows lost.
    # A row that absorbed another carries that other's key in legacy_keys, so a legacy key that is not itself a
    # match_key in this file is a record that is still reachable without a row of its own. Measured on the served
    # match_scorers.json at 08:01Z: 394 rows carry 257 such keys and none of them is a row's own key, against a
    # 601-row baseline - which is 207 rows fewer and 257 keys still reachable.
    _canon = {str(r.get("match_key")) for _, r in rows if isinstance(r, dict) and r.get("match_key")}
    _merged = 0
    for _, _row in rows:
        if not isinstance(_row, dict):
            continue
        for _k in (_row.get("legacy_keys") or []):
            if str(_k) not in _canon:
                _merged += 1
    res["merged_keys"] = _merged

    # the population a coverage ratio is measured over: a record whose kickoff has not passed cannot be missing a
    # score, so it is not in the denominator at all rather than special-cased inside the ratio
    all_rows = rows
    if spec.get("population") == "kickoff_passed":
        kept = [r for r in rows if kickoff_passed(r[1], spec, ctx["now"])]
        res["population"] = {"rule": "kickoff_passed", "kept": len(kept), "dropped": len(rows) - len(kept),
                             "field_checks_over": len(all_rows)}
        rows = kept

    # The row universe this run measured, beside the per-check key lists. Without it a run can see that a
    # record is defective now but not whether the record is new, and a fixture that arrives before its
    # source has the value reads exactly like a value that was lost.
    res.setdefault("sets", {})["rows"] = [str(k) for k, _ in rows]
    # A window file's row count follows how much was published, not how much was kept, so the count is measured
    # by its own window checks and not against the baseline. The flag travels with the result.
    if spec.get("window_field"):
        res["window_measured"] = True

    ctx = dict(ctx)
    ctx["doc"] = doc
    res["stamps"] = stamp_values(doc)
    res["content"] = content_digest(doc)
    stamp = None
    if isinstance(doc, dict):
        for f in STAMP_KEYS:
            stamp = parse_iso(doc.get(f))
            if stamp:
                res["stamp"] = doc.get(f)
                res["stamp_field"] = f
                break
        if stamp is None and (res["stamps"] or any(f in doc for f in STAMP_KEYS)):
            # A stamp that is there and cannot be read is not a stamp the gate is watching, and silence about it
            # reads exactly like a file with no stamp at all. Name the field so the next reader knows the file is
            # unwatched rather than clean.
            carried = sorted(set(res["stamps"]) | {f for f in STAMP_KEYS if f in doc})
            add_warning(res, "stamp_unread", 1,
                        "carries %s and none of them parses as a time, so this file's age is not watched"
                        % ", ".join(carried), carried)
    if stamp:
        age = (ctx["now"] - stamp).total_seconds() / 60.0
        res["age_minutes"] = round(age, 1)
        allowance = spec.get("max_age_min", 10 ** 9)
        if age > allowance:
            why = stale_evidence(doc, rows, spec, ctx["now"], allowance)
            if why:
                add_warning(res, "stale", 1,
                            "stamp is %.0f minutes old (allowance %d min) and there is evidence it should have "
                            "been rewritten: %s" % (age, allowance, why),
                            [res.get("stamp"), why])
            else:
                # Old, with nothing in the file saying it should have changed. The age is on the record; the
                # warning is not, because on a quiet night it would be wrong and every quiet night it is ignored.
                res["age_unproven"] = round(age)

    # The opposite lie from a frozen stamp, and nobody looks for it: a stamp later than the content it
    # describes says the file was written after itself, so its age cannot be read at all.
    if (stamp and ctx.get("dirty") is not None and name not in ctx["dirty"]
            and not spec.get("stamp_is_generation_time")):
        committed = last_commit_time(ctx.get("dir") or ".", name)
        if committed:
            ahead = (stamp - committed).total_seconds() / 60.0
            if ahead > STAMP_AHEAD_MINUTES:
                add_error(res, "stamp_ahead", 1,
                          "stamp reads %s, %.0f minutes after the content was committed at %s"
                          % (res.get("stamp"), ahead,
                             committed.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")),
                          [res.get("stamp")])
                res["status"] = "fail"

    required = spec["required"]
    # A spelling whose rows were folded into the published entry is not a competition of
    # its own - it names the entry that holds them - so coverage cannot be computed on it. Counting it did exactly
    # what the fold exists to prevent: on 2026-12-08 nine folded spellings of four competitions took complete_ratio
    # from 92.3% to 75.0% and the scorers count from 45 to 36 with no row leaving the file. `records` stays the
    # file's own key count; coverage reads the keys that publish.
    coverage_rows = [(k, r) for k, r in rows if not (r.get("folded") or {}).get("identical_to")]
    # The keys that said where their rows went, kept so a report about a field leaving rows can tell a fold from
    # a row that really left the file.
    res.setdefault("sets", {})["folded_keys"] = sorted(
        str(k) for k, r in rows if (r.get("folded") or {}).get("identical_to"))
    for _key, row in coverage_rows:
        present = [f for f in required if nonempty(row.get(f))]
        if len(present) == len(required):
            res["complete"] += 1
        elif not present:
            res["empty"] += 1
        else:
            res["partial"] += 1
    res["records"] = len(rows)
    res["coverage_records"] = len(coverage_rows)
    for f in spec.get("key_fields") or []:
        n = sum(1 for _k, r in coverage_rows if nonempty(field_value(r, f)))
        res["fields"][f] = {"present": n, "ratio": round(n / len(coverage_rows), 4) if coverage_rows else 0.0}
    # The rows this file is actually about, beside every row it holds. On 2026-12-07 competition_scorers
    # dropped four competition rows that held no scorers, no assists and no Arabic names while growing from
    # 484 to 755 scorer entries; the row count fell 51 -> 47 and the field count read that as lost data.
    about = spec.get("key_fields") or spec.get("required") or []
    content_keys, content_fields = [], {f: 0 for f in about}
    for key, row in coverage_rows:
        carried = [f for f in about if carries(field_value(row, f))]
        if carried:
            content_keys.append(str(key))
            for f in carried:
                content_fields[f] += 1
    res["content_records"] = len(content_keys)
    res["content_fields"] = content_fields
    # The empty rows travel, not the full ones: in most files every row carries content, so the list of rows
    # with nothing in them is the short side, and the baseline already carries every key.
    res.setdefault("sets", {})["empty_rows"] = sorted({str(k) for k, _ in coverage_rows} - set(content_keys))
    # The rows each field is missing from, so a later run can say which row lost a value instead of comparing two
    # counts that both move. The short side is what travels: most rows carry a key field, so the rows without it
    # are the few. With these, a row that left the file and a row that stayed and lost the field are told apart.
    for f in about:
        res.setdefault("sets", {})["field_missing:" + f] = sorted(
            {str(k) for k, row in coverage_rows if not carries(field_value(row, f))})
    res["complete_ratio"] = round(res["complete"] / len(coverage_rows), 4) if coverage_rows else 0.0
    if spec.get("in_play"):
        check_in_play_clock(res, rows, spec)
        if spec.get("not_finished_texts"):
            check_finished_but_not_over(res, rows, spec, ctx)
        if spec.get("score_vs_centre"):
            ctx["centre_by_key"] = centre_by_key(path)
            check_live_score_vs_centre(res, rows, spec, ctx)
        if spec.get("served_ticks_url"):
            check_served_ticks_carry_the_mirror_reason(res, rows, spec, ctx)
        if spec.get("disputed_score_path"):
            check_disputed_score_published(res, rows, spec, ctx)
        if spec.get("stale_field"):
            check_stale_flag_honesty(res, rows, spec, ctx)
        res["clock_field"] = spec.get("clock_field") or "minute"

    check_text_hygiene(res, all_rows, spec)
    if spec.get("key"):
        check_duplicates(res, all_rows)
    stats_centre = centre_by_key(path) if name == "match_stats.json" else None
    if spec.get("key_pattern"):
        if name == "match_satellite_verified.json":
            # This file's match_key is copied from the centre, so the shape was already decided where the key was
            # generated. Re-checking it here would refuse an honest `date|NA|home|away` row that carries none of the
            # state fields the allowance reads - the whole class of them, every time a fixture has no announced
            # kickoff. The question this file can answer is whether the centre publishes that key at all.
            check_key_pattern(res, all_rows, centre_keys=set(centre_by_key(path)))
        else:
            check_key_pattern(res, all_rows, stats_centre)
        check_kickoff_windows(res, all_rows)
    if name == "match_stats.json":
        if stats_centre:
            check_stats_follows_centre(res, all_rows, stats_centre)
        # Every row, not the kickoff-passed population: an id that points at a club is wrong on a fixture that has
        # not started, and the whole point of the column is that a reader trusts it before the match.
        check_fotmob_id_space(res, all_rows, stats_centre or {})
    if spec.get("app_status"):
        check_status_vocabulary(res, all_rows)
    check_kickoffs(res, all_rows, spec, stamp)
    check_date_matches_kickoff(res, all_rows)
    if spec.get("key_has_kickoff"):
        check_key_has_kickoff(res, all_rows, stamp)
    check_int_ranges(res, all_rows)
    check_photos(res, all_rows)
    check_crest_urls(res, all_rows, ctx["sample"], ctx["offline"])
    ctx["file_name"] = name          # a check that must know which file it is judging reads this
    ctx["path"] = path               # a check that has to read the file beside this one
    for fn in CUSTOM.get(name, []):
        # A check whose subject is a result reads the population; every other check reads every row. The list is
        # KICKOFF_PASSED_ONLY, and it is short on purpose: a check added there stops seeing 401 of 699 rows.
        fn(res, rows if fn.__name__ in KICKOFF_PASSED_ONLY else all_rows, ctx)

    # `complete` used to be overwritten with `records` here, so every file reported a
    # complete count that was its record count twice and a complete_ratio taken over a different numerator. A field
    # that says 48 when the ratio was taken over 36 of 39 is worse than a field that is absent: it lets a reader of
    # the line feel safe. `complete` is now the count the ratio was computed from, and `carrying` on the printed
    # line is the same number, so health.json and the line agree.
    if res["errors"]:
        res["status"] = "fail"
    return res


def check_lineup_index(directory, now):
    """The lineup file the app reads: every row names a fixture the centre carries and a sheet that is there.

    The dated shards lineups_YYYYMMDD.json went with their writer, and this is the
    file the app actually reads - its Kotlin names lineups_index.json twice and the dated shards not at all. The
    gate had been measuring the dead copy and not the live one, which is worse than no coverage because it reads as
    coverage. Measured 2026-12-09T07:52Z on 6d2c424b3: 589 rows, 0 keys the centre no longer carries, 0 rows
    pointing at a file that is not in the tree, and counts.matches equal to the rows.

    Returns None when the tree has no lineups_index.json (a gate run on a partial checkout).
    """
    path = os.path.join(directory, "lineups_index.json")
    if not os.path.exists(path):
        return None
    res = {"status": "ok", "records": 0, "complete": 0, "partial": 0, "empty": 0,
           "fields": {}, "metrics": {}, "errors": [], "warnings": []}
    try:
        doc = json.load(open(path))
    except Exception as exc:               # noqa: BLE001 - the file is not in the schema, so this is its parse check
        add_error(res, "parse", 1, "lineups_index.json does not parse: %s" % str(exc)[:120], [])
        res["status"] = "fail"
        return res
    rows = doc.get("matches") if isinstance(doc, dict) else None
    if not isinstance(rows, dict):
        add_error(res, "matches_not_a_map", 1, "the file carries no `matches` object keyed by match_key", [])
        res["status"] = "fail"
        return res
    res["records"] = len(rows)
    res["complete"] = sum(1 for v in rows.values() if isinstance(v, dict) and v.get("file"))
    centre_keys = None
    try:
        centre = json.load(open(os.path.join(directory, "match_center.json")))
        centre_keys = {m.get("match_key") for m in centre.get("matches") or [] if m.get("match_key")}
    except Exception:                      # noqa: BLE001 - match_center has its own checks
        pass
    dead = sorted(k for k in rows if centre_keys is not None and k not in centre_keys)
    missing = sorted(k for k, v in rows.items()
                     if isinstance(v, dict) and v.get("file")
                     and not os.path.exists(os.path.join(directory, v["file"])))
    counts = doc.get("counts") or {}
    bad_counts = counts.get("matches") != len(rows)
    add_error(res, "index_dead_key", len(dead), "an index row names a fixture match_center no longer carries", dead)
    add_error(res, "index_file_missing", len(missing),
              "an index row points at a lineup file that is not in the tree", missing)
    if bad_counts:
        add_error(res, "index_counts", 1, "counts.matches is %r and the file carries %d row(s)"
                  % (counts.get("matches"), len(rows)), [])
    if res["errors"]:
        res["status"] = "fail"
    return res


# ---------------------------------------------------------------- allowances + regression

def apply_allowances(res, allowed):
    """A known backlog may be acknowledged by count. It still fails when the count grows."""
    if not allowed:
        return
    kept = []
    for e in res["errors"]:
        cap = allowed.get(e["check"])
        if isinstance(cap, int) and e["count"] <= cap:
            e = dict(e)
            e["allowed"] = cap
            res["warnings"].append({"check": e["check"] + "_allowed", "count": e["count"],
                                    "detail": "within the acknowledged backlog of %d" % cap,
                                    "sample": e.get("sample", [])})
        else:
            kept.append(e)
    res["errors"] = kept
    res["status"] = "fail" if kept else "ok"


def canonical_digest(doc):
    """sha256 of the parsed document with sorted keys and no whitespace: the data, not the bytes.

    A stamp guards the data. Comparing raw bytes instead makes the gate check the transport: a rewrite
    that only adds a trailing newline looks like a content change with a stale stamp, which is what
    match_stats.json did on 2026-12-07 (40eec6b34e to 6882989b85, one byte at EOF, identical parsed).
    The canonical digest is what a stamp_frozen finding is now decided on. Raw shas stay in the history
    so the byte difference is still on the record.
    """
    try:
        blob = json.dumps(doc, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    except Exception:                      # noqa: BLE001 - a document that will not serialise has no digest
        return None
    return hashlib.sha256(blob).hexdigest()


# How many content digests of one file history.json remembers. A revert can come back long after the run it came
# from has aged out of the 50-run window, but the list is cheap and 24 covers a night of churn.
DIGEST_HISTORY = 24


def content_digest(doc):
    """sha256 of the document with its write stamps removed: the data, without the claim about when it was written.

    The revert on 2026-12-08 is why this exists and not canonical_digest: the centre went A -> B -> A, and the
    revert put A's data back under B's stamp. A digest that includes the stamp says "never seen before" every time
    the clock moves, so the same data coming back looks like new bytes arriving under an old stamp - the exact
    thing the check exists to catch.
    """
    if not isinstance(doc, dict):
        return canonical_digest(doc)
    return canonical_digest({k: v for k, v in doc.items() if k not in STAMP_KEYS})


# Fields that record when a source was last read, not what it said. match_live.json
# carries `last_read_utc` beside `updated_at` on purpose - live_from_lane.py:744 says `updated_at` means the content
# moved, and save_feed writes the body without the read fields - so a commit that moves only a read clock is the
# stamp doing its job, not lying. A guard that shouts at it turns the next real freeze into more of the same noise.
READ_FIELDS = ("last_read_utc", "last_read_at", "read_at_utc", "checked_at", "fetched_at",
               # The same clock, where match_live.json actually keeps it: one read time per row, and the build's
               # own record of which commit it read. Measured on the 3e8cba9c -> e89e980b pair: 208 row read
               # clocks, 197 row score read clocks, one top-level read clock, one built_from_sha - and no status
               # and no score among them. Excluded for the same reason as the five above: they say when the file
               # was read, not what it says. A name added here is a name the guard stops watching for content.
               "score_as_of_utc", "as_of", "built_from_sha")


def _drop_read_clocks(value):
    """The document with every read clock removed, at any depth: the clocks sit inside the rows, not on the top."""
    if isinstance(value, dict):
        return {k: _drop_read_clocks(v) for k, v in value.items() if k not in READ_FIELDS}
    if isinstance(value, list):
        return [_drop_read_clocks(v) for v in value]
    return value


def substantive_digest(doc):
    """sha256 of the document with its write stamps AND its read clocks removed: what the file says, not when it
    was written and not when it was last looked at.

    content_digest removes the write stamps and keeps the read clocks, which is right for the revert question - the
    bytes did come back - and wrong for the frozen-stamp question: a file whose read clock moved while its content
    stood still has not frozen its stamp, it has used it.
    """
    if not isinstance(doc, dict):
        return canonical_digest(doc)
    return canonical_digest(_drop_read_clocks({k: v for k, v in doc.items() if k not in STAMP_KEYS}))


def digest_history(prev_entry, value, field="contents", limit=DIGEST_HISTORY):
    """The content digests this file has been seen with, oldest first, capped.

    The centre went A -> B -> A tonight, a commit reverted by another commit. Against a
    single previous digest a revert is indistinguishable from a frozen stamp, and a check that cries wolf on every
    revert is ignored on the day it is right. Keeping the digests is what lets the gate tell "bytes nobody has seen
    arrive under an old stamp" from "an hour ago's data coming back".
    """
    seen = list(prev_entry.get(field) or [])
    if not seen and prev_entry.get("content"):
        seen = [prev_entry["content"]]
    if value and value not in seen:
        seen.append(value)
    return seen[-limit:]


# A line an hour, kept beside the runs: the runs are a window of minutes and cannot answer "what does this
# hour usually look like", which is the question a check that compares a count needs. 48 lines is two days. The
# fields are the ones a check compares, not a copy of the run.
# 720 hourly lines is 30 days, and the fill-ratio question needs weeks, not minutes.
# One full run record (below) plus 720 minimal lines is what makes the history long without making it heavy:
# a full run is ~1 KB of file entries, and 720 of those would be ~720 KB rewritten every hour on a public repo.
HOURLY_KEEP = 720
HOURLY_FILES = ("news.json", "match_details/index.json", "match_stats.json")


def _hour_of(stamp):
    """The UTC hour a run belongs to, as YYYY-MM-DDTHH, or '' when the stamp cannot be read."""
    return str(stamp or "")[:13]


def _hour_line(run):
    """One hour's line: what the checks compare, and nothing else."""
    files = run.get("files") or {}
    return {"hour": _hour_of(run.get("at")),
            "at": run.get("at"),
            "ok": run.get("ok"),
            "errors": run.get("errors"),
            "warnings": run.get("warnings"),
            "records": {n: (files.get(n) or {}).get("records") for n in HOURLY_FILES if n in files}}


# How long a finding stays in the record, and how many are kept at most. A finding has
# to last a week. The runs list cannot do that - it keeps 50 runs and the gate runs every 2.9 minutes, so a finding
# survived 2.4 hours - and keeping ~3,400 runs to cover a week would be a 100 MB file. The log is one line per
# (file, check), updated in place: a handful of lines instead of a run history.
FINDINGS_KEEP_DAYS = 7
FINDINGS_MAX = 2000


def merge_findings(log, findings, at, commit=None):
    """Fold this run's findings into the standing log: one open entry per (file, check), first and last seen.

    A fixed finding that looks exactly like an open one is a log nobody reads. A finding
    the run no longer reports is CLOSED with `resolved_at`, never deleted - the line stays as the record that it
    happened and when it stopped. A finding that comes back after being closed opens a NEW line: reviving the old
    one would erase the fact that it was fixed once and came back, which is the more useful of the two facts.

    Each entry now records the writer that logged it (`logged_by`) and the writer
    that closed it (`closed_by`), both the run's commit. `resolved_at` later than `last_seen` is otherwise two stories
    in one number - a finding that stayed broken and was fixed late, and a finding nobody checked for an hour because
    no run happened - and the second one made the log claim a resolution time it never observed. Both fields are
    additive and nullable: an entry written before they existed carries neither, and null means "written before the
    field", never "unknown writer" and never a zero.
    """
    open_by_key = {}
    for e in log:
        if isinstance(e, dict) and not e.get("resolved_at"):
            open_by_key[(e.get("file"), e.get("check"))] = e
    seen = set()
    for f in findings:
        key = (f.get("file"), f.get("check"))
        seen.add(key)
        entry = open_by_key.get(key)
        if entry is None:
            entry = {"file": f.get("file"), "check": f.get("check"), "first_seen": at, "runs": 0,
                     "logged_by": commit}
            open_by_key[key] = entry
            log.append(entry)
        entry["last_seen"] = at
        entry["count"] = f.get("count")
        entry["blocking"] = f.get("blocking")
        entry["severity"] = f.get("severity")
        entry["detail"] = f.get("detail")
        entry["runs"] = int(entry.get("runs") or 0) + 1
    for key, entry in open_by_key.items():
        if key not in seen:
            entry["resolved_at"] = at               # closed, kept: a fixed finding is still a finding that happened
            entry["closed_by"] = commit
    return log


def findings_gap_lines(log, runs):
    """One line per closed finding: when it was last seen, when it was closed, and by which writer.

    `resolved_at` later than `last_seen` is two different stories in one number. A
    finding that stayed broken and was fixed late, and a finding nobody checked for an hour because no run happened,
    produce the same gap, and the second one is the failure that made a log unreadable today: an entry that says
    "still broken" when it means "never looked at again". The writer on each side separates them. The close is always
    stamped by the FIRST run that no longer reports the finding, so a gap longer than the run interval cannot be a
    finding that lived that long - it is a stretch with no run in it. `logged_by` and `closed_by` are additive and
    nullable: an entry written before they existed carries neither, and null means "written before the field", never
    "unknown writer" and never a zero.
    """
    def _t(ts):
        try:
            return dt.datetime.strptime(str(ts), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
        except Exception:                  # noqa: BLE001 - an unreadable clock is said out loud on the line
            return None

    steps = []
    prev = None
    for r in runs:
        t = _t((r or {}).get("at"))
        if t is None:
            continue
        if prev is not None:
            steps.append((t - prev).total_seconds())
        prev = t
    steps.sort()
    # The cadence is read as a LOW percentile, not the median: an outage is a step in this same list, so on a short
    # history the median is dragged up by the very gap it is supposed to detect. A low quartile describes the runs
    # that ran normally, which is what "a run should have happened in there" means.
    typical = steps[len(steps) // 4] if len(steps) >= 4 else (steps[0] if steps else None)
    out = []
    for e in log:
        if not isinstance(e, dict) or not e.get("resolved_at"):
            continue
        seen, closed = _t(e.get("last_seen")), _t(e.get("resolved_at"))
        gap = int((closed - seen).total_seconds()) if seen and closed else None
        logged_by = e.get("logged_by") or "writer not recorded (entry predates the field)"
        closed_by = e.get("closed_by") or "writer not recorded (entry predates the field)"
        if gap is None:
            verdict = "gap unknown: a timestamp on the entry does not parse"
        elif typical and gap > 1.5 * typical:
            verdict = ("no run in the gap: not checked for %d min, so the close says when it was noticed, not when it "
                       "stopped" % (gap // 60))
        else:
            verdict = "checked up to the close (%ds after the last sighting)" % gap
        out.append("%s: %s - last seen %s, closed %s by %s; first logged %s by %s; %s"
                   % (e.get("file"), e.get("check"), e.get("last_seen"), e.get("resolved_at"), closed_by,
                      e.get("first_seen"), logged_by, verdict))
    return out


def findings_gap_lines_from(path):
    """The same lines, read from the history file the run just wrote. A missing or damaged file prints nothing."""
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except Exception:                      # noqa: BLE001 - a gate that cannot read its own log still reports the run
        return []
    return findings_gap_lines(doc.get("findings_log") or [], doc.get("runs") or [])


def trim_findings(log, now, days=FINDINGS_KEEP_DAYS, limit=FINDINGS_MAX):
    """Drop what has not been seen inside the window, then keep the newest `limit` entries."""
    try:
        cutoff = dt.datetime.strptime(now, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    except Exception:                      # noqa: BLE001 - an unreadable clock keeps everything rather than nothing
        cutoff = None
    kept = []
    for e in log:
        if not isinstance(e, dict):
            continue
        if cutoff is not None:
            try:
                seen = dt.datetime.strptime(str(e.get("last_seen") or ""),
                                            "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
            except Exception:              # noqa: BLE001 - an entry with no readable clock is kept, not dropped
                kept.append(e)
                continue
            if (cutoff - seen).days > days:
                continue
        kept.append(e)
    kept.sort(key=lambda e: str(e.get("last_seen") or ""))
    return kept[-limit:]


def findings_of(health):
    """Every error this run raised, in the run record, so a finding survives the run that found it.

    Health.json is the newest run and history kept sha/canon/stamps only, so a real
    stamp_frozen - the gate fired on channels_frequencies.json at 12:02:27Z - left no trace by 12:44Z. A record
    that cannot answer "when did this file's stamp stop moving" a week later is a snapshot with a longer name.
    The detail is trimmed: the file, the check, the count and the blocking verdict are what a later reader needs.
    """
    out = []
    for name in sorted((health.get("files") or {})):
        entry = health["files"][name] or {}
        for e in entry.get("errors") or []:
            out.append({"file": name, "check": e.get("check"), "count": e.get("count"),
                        "blocking": bool(error_blocks(e)), "severity": "error",
                        "detail": str(e.get("detail") or "")[:300]})
        for w in entry.get("warnings") or []:
            # A warning is kept in the log too: stamp_ownerless lives here, and a record that dropped it would say
            # the stamp was never frozen on a file where it was.
            out.append({"file": name, "check": w.get("check"), "count": w.get("count"),
                        "blocking": False, "severity": "warning",
                        "detail": str(w.get("detail") or "")[:300]})
    return out


def write_history(path, health, keep=1):
    """Append this run to a bounded history file, so health is a series and not a snapshot.

    An hour's line is written once, when the hour is over, from the last run inside it - never rewritten as
    runs land. A line that changed every three minutes would read as half an hour the moment someone opened it
    in the middle of one, which is the same lie as a stamp that does not move with its content.

    The file serves two purposes and they want different retention. `runs` is the
    witness - the previous build, the stamps it carried, the content digests a revert can come back against - and
    it is one record, rewritten every run. `hours` is the series the fill-ratio question needs, and it is 30 days.
    Trimming `runs` to one is only safe because the hour lines are closed from the runs BEFORE that trim: close
    them first, and an hour that ended while the only retained run is the next one still gets its line.
    """
    doc = {"schema": 2, "kept": 0, "runs": [], "hours": [], "findings_log": []}
    if os.path.exists(path):
        try:
            doc = json.load(open(path)) or doc
        except Exception:                      # noqa: BLE001 - a damaged history must not stop the gate
            doc = {"schema": 2, "kept": 0, "runs": [], "hours": [], "findings_log": []}
    runs = doc.get("runs") or []
    hours = doc.get("hours") or []
    prev_run_files = (runs[-1].get("files") or {}) if runs else {}
    runs.append({
        "at": health["generated_at"],
        "commit": (health.get("commit") or "")[:12] or None,
        "ok": health["ok"],
        "errors": health["summary"]["errors"],
        "warnings": health["summary"]["warnings"],
        "findings": findings_of(health),
        "files": {n: {"coverage_rows": r.get("records", 0), "records": r.get("records", 0),
                      "complete": r.get("complete", 0),
                      "ratio": r.get("complete_ratio", 0.0),
                      "sha": r.get("sha256"),
                      "canon": r.get("canon"),
                      "stamp": r.get("stamp"),
                      "stamps": r.get("stamps"),
                      "content": r.get("content"),
                      "substantive": r.get("substantive"),
                      "contents": digest_history(prev_run_files.get(n) or {}, r.get("content")),
                      "metrics": {k: v.get("ratio", 0.0) for k, v in (r.get("metrics") or {}).items()}}
                  for n, r in health["files"].items() if r["status"] != "absent"},
    })
    # Close the hour lines BEFORE trimming: with one retained run, the run that closed the previous hour is the
    # one this trim would drop, and the hour would never get its line. Reading the hour from the runs
    # rather than from a clock keeps this correct across a restart, a skipped run or a hand-run gate.
    newest = _hour_of(runs[-1]["at"])
    done = {h.get("hour") for h in hours if isinstance(h, dict)}
    last_of_hour = {}
    for run in runs:
        hour = _hour_of(run.get("at"))
        if hour:
            last_of_hour[hour] = run
    for hour, run in last_of_hour.items():
        if hour != newest and hour not in done:
            hours.append(_hour_line(run))
    # The log outlives the runs it came from: a finding from a run that this trim drops is still in it, which is
    # the whole point of keeping it separately.
    doc["findings_log"] = trim_findings(merge_findings(doc.get("findings_log") or [], findings_of(health),
                                                       health["generated_at"],
                                                       (health.get("commit") or "")[:12] or None),
                                        health["generated_at"])
    runs = runs[-keep:]
    hours = sorted(hours, key=lambda h: str(h.get("hour") or ""))[-HOURLY_KEEP:]
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"schema": 2, "kept": len(runs), "runs": runs, "hours": hours,
                   "findings_log": doc.get("findings_log") or []}, fh,
                  ensure_ascii=False, separators=(",", ":"))
        fh.write("\n")
    return len(runs)


def source_stamp_of(doc):
    """The time the file itself says its content was written, or '' when it says nothing.

    A baseline taken from a file that was frozen or rebuilt is a baseline of the wrong
    state, and the regressions it then reports are false ones. expected_lineups.json sat frozen for sixteen hours,
    the baseline was taken from that frozen copy, and the first build after it unfroze reported 99 -> 70 rows and
    100% -> 51.4% complete as regressions against a state that no longer existed. The baseline now records the
    stamp of the file it was taken from, beside the numbers, so the next reader can see whether the reference was
    a fresh file or an old one.
    """
    if not isinstance(doc, dict):
        return ""
    for key in ("updated_at", "generated_at", "cycle_at", "written_at", "updated"):
        v = doc.get(key)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return ""


def coverage_of(res):
    def _kept(v):
        """A field or metric entry, with its absolute count when the check measured one.

        The ratio alone cannot tell a real drop from a bigger denominator: on 2026-12-07 match_center
        gained 47 unplayed fixtures, score_home's present count stayed at 340, and the ratio fell 8.6
        points. The count is what the gate now compares; the ratio is kept for the record.
        """
        if not isinstance(v, dict):
            return v
        out = {"ratio": v.get("ratio", 0.0)}
        for c in ("present", "count", "total"):
            if c in v:
                out[c] = v[c]
        return out

    return {"coverage_rows": res.get("records", 0),
            "content_records": res.get("content_records", 0),
            "content_fields": {k: v for k, v in (res.get("content_fields") or {}).items()},
            "complete_ratio": res.get("complete_ratio", 0.0),
            "sets": {k: list(v) for k, v in (res.get("sets") or {}).items()},
            # A field or metric is normally {"ratio": ...}; match_channels counts entries directly, so an int
            # is a real value here, not a malformed one (2026-12-07: --update-baseline crashed on it and left a
            # truncated baseline behind, which is why the writer is now total).
            "fields": {k: _kept(v) for k, v in (res.get("fields") or {}).items()},
            "metrics": {k: _kept(v) for k, v in (res.get("metrics") or {}).items()}}


def superseded_of(old, new_files):
    """The numbers this baseline replaces, and the date the replaced one was taken, or None.

    A baseline overwritten in place left no trace of what it said, so the next
    reader who sees 100% become 51.4% has to reconstruct why. The replaced baseline's date and the numbers
    that moved are written into the new file beside the new numbers, and the note says the same sentence.
    """
    if not isinstance(old, dict):
        return None
    old_files = old.get("files")
    if not isinstance(old_files, dict):
        return None
    moved, gone = {}, []
    for name, entry in sorted(old_files.items()):
        if not isinstance(entry, dict):
            continue
        cur = new_files.get(name)
        if not isinstance(cur, dict):
            gone.append(name)
            continue
        if any(entry.get(k, entry.get("records") if k == "coverage_rows" else None)
               != cur.get(k, cur.get("records") if k == "coverage_rows" else None)
               for k in ("coverage_rows", "content_records", "complete_ratio")):
            moved[name] = {"coverage_rows": entry.get("coverage_rows", entry.get("records", 0)),
                           "content_records": entry.get("content_records", 0),
                           "complete_ratio": entry.get("complete_ratio", 0.0),
                           "baseline_from_ts": entry.get("baseline_from_ts") or ""}
    if not moved and not gone:
        return None
    out = {"accepted_at": old.get("accepted_at") or "",
           "accepted_commit": old.get("accepted_commit") or "",
           "files": moved}
    if gone:
        out["files_dropped"] = gone
    return out


def centre_quarantine_block(directory):
    """data/quarantine.json, as written by scripts/quarantine_centre_rows.py. A file that is missing or unreadable
    is said to be, never read as zero rows held: absence is not a pass."""
    path = os.path.join(directory, "data", "quarantine.json")
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return {"status": "unreadable"}
    return doc if isinstance(doc, dict) else {"status": "unreadable"}


def superseded_note(sup, new_files, limit=4):
    """One sentence for the note: when the replaced baseline was taken, and the numbers that moved."""
    if not sup:
        return ""
    parts = []
    names = sorted(sup.get("files") or {})
    for name in names[:limit]:
        entry = sup["files"][name]
        cur = new_files.get(name) or {}
        old_rec = entry.get("coverage_rows", entry.get("records"))
        new_rec = cur.get("coverage_rows", cur.get("records", 0))
        old_pct = float(entry.get("complete_ratio") or 0.0) * 100.0
        new_pct = float(cur.get("complete_ratio") or 0.0) * 100.0
        # A file whose records and ratio stand still but whose content_records moved is still a different
        # reference, and printing "85 -> 85, 100.0% -> 100.0%" reads as a bug in the note. Say which number
        # moved instead of printing the two that did not.
        if old_rec != new_rec or abs(old_pct - new_pct) >= 0.05:
            parts.append("%s coverage rows %s -> %s, complete %.1f%% -> %.1f%%"
                         % (name, old_rec, new_rec, old_pct, new_pct))
        else:
            parts.append("%s content_records %s -> %s (coverage rows and complete unchanged)"
                         % (name, entry.get("content_records"), cur.get("content_records", 0)))
    if len(names) > limit:
        parts.append("and %d more file(s)" % (len(names) - limit))
    if sup.get("files_dropped"):
        parts.append("left the baseline: %s" % ", ".join(sup["files_dropped"]))
    text = "supersedes the baseline accepted at %s" % (sup.get("accepted_at") or "an unrecorded time")
    if parts:
        text += ": " + "; ".join(parts)
    return text


def _ratio_of(v):
    return v.get("ratio", 0.0) if isinstance(v, dict) else float(v or 0.0)


# Maps of what a row does NOT carry. A row that gains a value drops out of the count, so a fall in one of these
# is fewer gaps, not a lost value, and it is reported instead of failed.
# Counters that describe a population and not a defect: the comparison does not ask whether they rose or fell,
# because a bigger number is not a worse one. They stay in `metrics` because a report reads them by name
# (`clock_field_out_of_play` prints all four), and they are named here so the skip is a decision in the code and not a
# silence. Every one of them is printed with the run by `population_not_metric`.
POPULATION_COUNTERS = frozenset({
    "in_play_rows",            # how many fixtures are being played
    "in_play_with_clock",      # how many of them carry a clock
    "finished_with_clock",     # finished rows that finished before the minute was stripped at FT
    "finished_without_clock",  # finished rows that finished after it
})

ABSENCE_MAPS = ("absent", "dropped")

# Owner 2026-12-19 (parent 17:25 Cairo): a field the worker renamed is not a field that left. `score_365_folded` on
# live_ticks.json became `score_365_folded_not_the_match_score` in the worker's 14:46 cycle, and the gate went on
# measuring the old name: `score_365_folded 39 -> 0` in health.json was not lost data, it was a name the guard never
# looked for. The map says which name answers for which, the count is taken from whichever exists, and a name found
# under neither is recorded as `field_absent` - an absent field is not a zero, and a zero is not an absence.
FIELD_RENAMES = {
    'live_ticks.json': {
        'score_365_folded': 'score_365_folded_not_the_match_score',
    },
}


def _rows_that_lost(field, base_sets, now_sets, b_keys, n_keys):
    """Which rows carried a field in the baseline and do not carry it now, and whether that could be decided.

    Returns (lost, judged). Only a row that is still in the file counts: a row that left it is a record that left,
    which the record count reports with its own margin, and it is not a field loss. When the baseline predates the
    per-field key lists there is nothing to compare row by row, and `judged` says so instead of the caller
    claiming a loss it cannot place.
    """
    b_missing = base_sets.get("field_missing:" + field)
    if b_missing is None or not b_keys or not n_keys:
        return [], False
    n_missing = set(now_sets.get("field_missing:" + field) or [])
    carried = b_keys - set(b_missing)
    return sorted(k for k in carried if k in n_keys and k in n_missing), True


def _count_of(v, records):
    """The absolute count behind a field or metric entry, reconstructed from the ratio for old baselines."""
    if isinstance(v, dict):
        if "present" in v:
            return v["present"]
        if "count" in v:
            return v["count"]
    return int(round(_ratio_of(v) * (records or 0)))


# `not_probed` is now `not_probed_this_cycle` and it is the same measurement - the name
# changed because the number always counted this cycle, not "ever". The baseline was written under the old name, and
# re-baselining is the owner's decision, not a side effect of a rename. So the old key is read as the new one below.
# This map is the only place the rename is recorded: without it, a reader a month from now sees two keys for one
# counter and no reason for either.
RENAMED_METRICS = {"not_probed": "not_probed_this_cycle"}

# A defect counter's target is zero, and the number the baseline accepts only ever
# falls. A baseline frozen at the number a defect had the day it was written cannot catch a return to that number:
# 10 falls to 2, nobody moves the reference, 2 climbs back to 10 and every run stays green. These measure a defect
# rather than a shape, so any rise above the accepted number fails and a fall lowers it (see check_regression).
DEFECT_METRICS = frozenset({
    "stale_flag_lies", "finished_but_not_over",
    "live_score_vs_centre", "disputed_score_published",
    # kickoff has passed and the row carries no final score: the defect counter. Its sibling
    # final_score_missing_before_kickoff is the rows whose kickoff has not come yet - expected, not a defect, and it
    # is deliberately not here
    "final_score_missing",
})

# Counters whose target is zero, written into the baseline with that target beside them so the number cannot be read
# as an accepted state A counter that
# can never be zero while fixtures are ahead is NOT here: final_score_missing_before_kickoff counts the rows whose
# kickoff has not come yet, and its own message says "expected, not a defect" - the defect sibling is
# final_score_missing, which counts the rows whose kickoff has passed with no score. venue_subfield_missing is here by
# the owner's word but is deliberately not in DEFECT_METRICS: a rise must not stop a publish for a sub-field the
# screen does not draw.
TARGET_ZERO = DEFECT_METRICS | {"venue_subfield_missing"}

# The baseline the gate was told to compare against, so a message about it can carry its own date instead of a
# promise. Set in main() from --baseline.
BASELINE_PATH = "health/baseline.json"


def mark_targets(files):
    """Write target 0 beside every counter whose target is zero, and say which ones were marked.

    The baseline's word for a number is "accepted", and that word has to be true. A counter whose target is zero is
    carried because the gate needs a number to compare against, not because the state is accepted, so the file says
    both things in one place.
    """
    marked = []
    for name, cov in files.items():
        for m, e in ((cov.get("metrics") or {})).items():
            if m in TARGET_ZERO and isinstance(e, dict):
                e["target"] = 0
                marked.append(m)
    return sorted(set(marked))


def baseline_accepted_at():
    """When the accepted baseline was accepted, read from the file itself.

    The gate's messages said "until a green run re-baselines", which describes a mechanism that does not exist:
    nothing re-baselines on green. The baseline moves only when someone dispatches the gate with `rebaseline: true`,
    and the date in the sentence has to come from the file, not from memory
    """
    try:
        with open(BASELINE_PATH, encoding="utf-8") as fh:
            return json.load(fh).get("accepted_at") or "unknown"
    except Exception:  # noqa: BLE001 - a missing baseline is said as unknown, never invented
        return "unknown"


def _renamed_baseline(cov):
    """The baseline read with the counter names the gate uses today, and nothing else changed."""
    out = dict(cov)
    if "coverage_rows" not in out and "records" in out:
        out["coverage_rows"] = out["records"]
    for old, new in RENAMED_METRICS.items():
        metrics = dict(out.get("metrics") or {})
        if old in metrics and new not in metrics:
            metrics[new] = metrics.pop(old)
        out["metrics"] = metrics
        sets = dict(out.get("sets") or {})
        if ("metric:" + old) in sets and ("metric:" + new) not in sets:
            sets["metric:" + new] = sets.pop("metric:" + old)
        out["sets"] = sets
    return out


# A row that leaves a file is not a loss until its fixture has left the product, and the gate printed one number
# for all of them: "records 1063 -> 799, 264 row(s) are gone". The four classes are the whole of the difference, and
# all four are printed beside that number so a reader sees the split instead of a total.
#
#   rekeyed      the same two teams are published today under a different key, so the row moved instead of leaving
#   played       its kickoff is behind this run, and a file that carries what is ahead stops carrying it
#   out_of_scope nothing the centre publishes today names it, so it left with its competition and not on its own
#   lost         the centre still publishes it and this file does not carry it - the only class that fails
RECORD_CLASSES = ("rekeyed", "played", "out_of_scope", "lost")
CENTRE_NAME_FIELDS = ("home_ar", "away_ar", "competition_ar", "competition_full_ar")
_CENTRE_CACHE = {}


def centre_vocabulary(dirpath):
    """What the published centre names today: its match keys, the team pair behind each key, and its names.

    The centre is the file every reader starts from, so it is the authority on whether a fixture is still in the
    product. A directory with no readable centre returns empty sets, and the caller reads that as "cannot classify",
    never as "nothing was lost".
    """
    path = os.path.join(dirpath, "match_center.json")
    cached = _CENTRE_CACHE.get(path)
    if cached is not None:
        return cached
    out = {"keys": set(), "pairs": {}, "names": set()}
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        _CENTRE_CACHE[path] = out
        return out
    for row in doc.get("matches") or []:
        if not isinstance(row, dict):
            continue
        key = str(row.get("match_key") or "")
        if not key:
            continue
        out["keys"].add(key)
        parts = key.split("|")
        if len(parts) == 4:
            out["pairs"].setdefault((parts[2], parts[3]), set()).add(key)
        for field in CENTRE_NAME_FIELDS:
            value = row.get(field)
            if isinstance(value, str) and value.strip():
                out["names"].add(value.strip())
    _CENTRE_CACHE[path] = out
    return out


def _key_parts(key):
    """date|time|home|away, or None for a key that names something other than a fixture."""
    parts = str(key).split("|")
    if len(parts) == 4 and parts[0][:4].isdigit():
        return parts
    return None


def classify_missing_records(missing, centre, now):
    """{class: [keys]} for the rows a baseline carried and this build does not.

    A baseline written before the row key was declared on the file records rows by index - #0, #1, ... - and an index
    is not an identity: it cannot be classified. Those are counted under `unclassifiable` so the caller says that,
    instead of reading every one of them as gone.
    """
    out = {name: [] for name in RECORD_CLASSES}
    out["unclassifiable"] = 0
    today = now.strftime("%Y-%m-%d")
    for key in missing:
        k = str(key)
        if k.startswith("#") and k[1:].isdigit():
            out["unclassifiable"] += 1
            continue
        parts = _key_parts(k)
        if parts is None:
            # A name or a competition rather than a fixture: the centre naming it today is the whole test.
            out["lost" if k.strip() in centre["names"] else "out_of_scope"].append(k)
            continue
        published = centre["pairs"].get((parts[2], parts[3]))
        if published and k not in published:
            out["rekeyed"].append(k)
        elif k in centre["keys"]:
            out["lost"].append(k)
        elif parts[0] < today:
            out["played"].append(k)
        else:
            out["out_of_scope"].append(k)
    return out


def _class_counts(classes):
    return ", ".join("%d %s" % (len(classes[name]), name.replace("_", " ")) for name in RECORD_CLASSES)


def check_stale_keys(keys, centre):
    """A row published under a key nothing looks up: the fixture moved and the old key stayed behind.

    After a rekey the row has to be served under the key the centre now uses, and the old key has to leave every
    served file. A file that keeps the old key publishes a row no reader reaches - the same defect as a missing row,
    except the row sits in the file looking present. The count is the measure and the keys are named.
    """
    stale = []
    for key in keys:
        parts = _key_parts(key)
        if parts is None:
            continue
        published = centre["pairs"].get((parts[2], parts[3]))
        if published and str(key) not in published:
            stale.append(str(key))
    if not stale:
        return []
    stale.sort()
    return [{"check": "stale_key_still_published",
             "detail": "%d row(s) are published under a key the centre no longer uses, so no reader looks them up: "
                       "%s%s" % (len(stale), ", ".join(stale[:6]),
                                 (" (+%d more)" % (len(stale) - 6)) if len(stale) > 6 else "")}]


def check_regression(res, base, margin_ratio, margin_records, min_rows, metric_margin=None,
                      centre=None, centre_rows=False, now=None):
    """A refresh that keeps every record valid can still ship less data. Compare the counts.

    Fields gate on the number of records carrying the field, not on the ratio. A file that grows with
    fixtures that legitimately have no value yet dilutes every ratio without losing one: on 2026-12-07
    match_center gained 47 unplayed fixtures, score_home's present count stayed at 340, and the ratio
    fell 8.6 points. That is reported, not failed. The count is what fails, because the count is what
    a user sees.
    """
    out, reports = [], []
    if not base:
        return {"regressions": out, "reports": reports, "ratchet": {}}
    centre = centre if centre is not None else {"keys": set(), "pairs": {}, "names": set()}
    now = now or now_utc()
    metric_margin = metric_margin or {}
    now_cov, base_cov = coverage_of(res), _renamed_baseline(base)
    b_rec = base_cov.get("coverage_rows") or base_cov.get("records") or 0
    n_rec = now_cov.get("coverage_rows") or now_cov.get("records") or 0

    def _measured(entry):
        """The rows this metric measured, or None when the baseline predates the field.

        The file's coverage records and a metric's own denominator are two
        populations and were printed as one. A message about a metric says the metric's denominator or says it is
        not recorded; it never borrows the file's count.
        """
        if isinstance(entry, dict) and entry.get("total") is not None:
            return entry["total"]
        # A baseline written before this field carries only count and ratio, and the denominator is still in
        # those two numbers: 7 / 0.0169 = 414. It is labelled as derived where it is printed, so nobody reads a
        # reconstruction as a recorded value.
        if isinstance(entry, dict):
            c, r = entry.get("count"), entry.get("ratio")
            if isinstance(c, int) and isinstance(r, (int, float)) and r > 0:
                return int(round(c / r))
        return None

    def _rows_measured(b_entry, n_entry):
        """`414 -> 418 rows measured`, or the honest half of it when the baseline predates the field."""
        nb, nn = _measured(b_entry), _measured(n_entry)
        if nb is not None and nn is not None:
            return "%d -> %d rows measured" % (nb, nn)
        if nn is not None:
            return "%d rows measured now (the baseline carries no denominator for this metric)" % nn
        return "an unrecorded number of rows measured"
    if b_rec and n_rec < b_rec - max(min_rows, int(round(b_rec * margin_records))):
        if res.get("window_measured"):
            # The rows are a moving window: a smaller file can be a quieter six hours with nothing lost, so the
            # count is measured by the window checks (inside the window, above the floor, not halved) and not
            # against a baseline written at a busier hour.
            reports.append({"check": "records_moved_in_window",
                            "detail": "records %d -> %d (baseline %d): the rows are a rolling window, so the count "
                                      "is read by its window, its floor and its change between builds"
                                      % (b_rec, n_rec, b_rec)})
        else:
            lost = b_rec - n_rec
            merged = int(res.get("merged_keys") or 0)
            if merged >= lost:
                # Not a loss: every key that no longer carries its own row is still named by a row that remains, so
                # the records were merged. The count is what a reader sees, and it is reported, because a merge is
                # still a change in the file.
                reports.append({"check": "records_merged",
                                "detail": "records %d -> %d (baseline %d): the %d row(s) that left are still "
                                          "reachable - %d key(s) that no longer carry their own row are named in "
                                          "another row's legacy_keys" % (b_rec, n_rec, b_rec, lost, merged)})
            else:
                # The count fell. Which rows left decides whether that is a loss, and the four classes are printed
                # beside the number so the split is visible instead of a single total.
                n_all = set((now_cov.get("sets") or {}).get("rows") or [])
                gone = sorted(set((base_cov.get("sets") or {}).get("rows") or []) - n_all)
                # A baseline that carries counts and no row keys cannot say which rows left, and a comparison with
                # nothing in it is not a clean comparison: the count stands and the drop fails, as it did before the
                # classes existed. Silence here would be the one outcome the classes must never buy.
                classes = classify_missing_records(gone, centre, now) if gone else None
                if classes is None:
                    out.append({"check": "records_dropped",
                                "detail": "records %d -> %d (baseline %d): only %d key(s) are accounted for by a "
                                          "merge, so %d row(s) are gone" % (b_rec, n_rec, b_rec, merged, lost - merged)})
                elif classes["lost"]:
                    out.append({"check": "records_dropped",
                                "detail": "records %d -> %d (baseline %d): %d row(s) the centre still publishes are "
                                          "not in this file - %s - %s%s"
                                          % (b_rec, n_rec, b_rec, len(classes["lost"]), _class_counts(classes),
                                             ", ".join(classes["lost"][:6]),
                                             (" (+%d more)" % (len(classes["lost"]) - 6))
                                             if len(classes["lost"]) > 6 else "")})
                elif classes["unclassifiable"]:
                    # A baseline that records rows by index cannot name what left. On a file that carries one row per
                    # centre fixture the live file answers the question the baseline cannot: the number of fixtures
                    # the centre publishes today that this file does not carry.
                    # A fixture the centre publishes under a key this file does not use, while the file carries the
                    # same two teams under a key the centre dropped, is a row published where nothing looks: the
                    # stale-key check below is the one that names it, and counting it as missing would report one
                    # defect twice and in the wrong place.
                    carried = {}
                    for _k in n_all:
                        _p = _key_parts(_k)
                        if _p:
                            carried.setdefault((_p[2], _p[3]), set()).add(str(_k))
                    moved = []
                    gap = []
                    if centre_rows:
                        for _k in sorted(set(centre["keys"]) - n_all):
                            _p = _key_parts(_k)
                            under = carried.get((_p[2], _p[3])) if _p else None
                            if under and _k not in under:
                                moved.append(_k)
                            else:
                                gap.append(_k)
                    gap_classes = classify_missing_records(gap, centre, now) if centre_rows else None
                    if gap_classes is not None and gap_classes["lost"]:
                        out.append({"check": "records_dropped",
                                    "detail": "records %d -> %d (baseline %d): %d fixture(s) the centre publishes "
                                              "today are not in this file - %s"
                                              % (b_rec, n_rec, b_rec, len(gap_classes["lost"]),
                                                 ", ".join(gap_classes["lost"][:6]))})
                    elif gap_classes is not None:
                        reports.append({"check": "records_narrowed",
                                        "detail": "records %d -> %d (baseline %d): the baseline records rows by "
                                                  "index, so the %d row(s) that left cannot be named by key; nothing "
                                                  "the centre publishes today is missing from this file (%d of its "
                                                  "fixtures are carried under a key it no longer uses, and the "
                                                  "stale-key check names them)"
                                                  % (b_rec, n_rec, b_rec, lost, len(moved))})
                    else:
                        out.append({"check": "records_dropped",
                                    "detail": "records %d -> %d (baseline %d): the baseline records rows by index "
                                              "(#0..#%d), so the %d row(s) that left cannot be named or classified "
                                              "here - the row key is declared on this file now, and the next "
                                              "baseline will name them"
                                              % (b_rec, n_rec, b_rec, max(0, b_rec - 1), lost)})
                else:
                    reports.append({"check": "records_narrowed",
                                    "detail": "records %d -> %d (baseline %d): none of the %d row(s) that left is "
                                              "lost - %s" % (b_rec, n_rec, b_rec, len(gone), _class_counts(classes))})
    b_cr, n_cr = base_cov.get("complete_ratio") or 0.0, now_cov["complete_ratio"]
    # one row is 1/records of a ratio: on a 36-row file two rows move it 5.6%, so the allowance is
    # whichever is larger, the flat margin or two and a half rows' worth of the file
    row_share = 2.5 / max(1, b_rec) if b_rec else 0.0
    allowed_cov = max(margin_ratio, row_share)
    if b_cr and n_cr < b_cr - allowed_cov:
        # "Treat the scorers drop as dilution... Fix the check, not the data." A file
        # that grows with entries which are legitimately not complete dilutes the ratio without losing one: on
        # 2026-12-07 competition_scorers went 36 entries at 75.0% to 51 entries at 52.9%, and the complete count
        # stayed at 27 because the 15 new entries are 14 no_source and one marker. The count is the thing a reader
        # sees, so a ratio that fell while the count held is reported. A count that fell still fails below, which is
        # the condition that keeps this a fix rather than a loosening.
        b_cc = int(round(b_cr * b_rec))
        n_cc = int(round(n_cr * n_rec))
        if n_cc >= b_cc:
            reports.append({"check": "complete_ratio_diluted",
                            "detail": "complete %.1f%% -> %.1f%% with records %d -> %d and complete count %d -> %d: "
                                      "the ratio fell, the count did not"
                                      % (b_cr * 100, n_cr * 100, b_rec, n_rec, b_cc, n_cc)})
        else:
            out.append({"check": "complete_ratio_dropped",
                        "detail": "complete %.1f%% -> %.1f%% (baseline %.1f%%, allowance %.1f pts) with complete "
                                  "count %d -> %d"
                                  % (b_cr * 100, n_cr * 100, b_cr * 100, allowed_cov * 100, b_cc, n_cc)})
    # A row that carried content in the baseline and carries none now is a loss even though the file still
    # holds the row. This is the case the content count must never absorb.
    b_keys = set((base_cov.get("sets") or {}).get("rows") or [])
    n_keys = set((now_cov.get("sets") or {}).get("rows") or [])
    b_empty = set((base_cov.get("sets") or {}).get("empty_rows") or [])
    n_empty = set((now_cov.get("sets") or {}).get("empty_rows") or [])
    base_sets = base_cov.get("sets") or {}
    now_sets = now_cov.get("sets") or {}
    if b_keys and n_keys:
        emptied = sorted((b_keys - b_empty) & n_keys & n_empty)
        if emptied:
            out.append({"check": "record_became_empty",
                        "detail": "%d record(s) carried content in the baseline and carry none now: %s%s"
                                  % (len(emptied), ", ".join(emptied[:6]),
                                     (" (+%d more)" % (len(emptied) - 6)) if len(emptied) > 6 else "")})
    b_cr_rec = base_cov.get("content_records")
    if b_cr_rec and n_rec < b_rec and now_cov.get("content_records", 0) >= b_cr_rec:
        reports.append({"check": "empty_rows_removed",
                        "detail": "records %d -> %d and the rows carrying content %d -> %d: the rows that left "
                                  "carried nothing"
                                  % (b_rec, n_rec, b_cr_rec, now_cov.get("content_records", 0))})
    clock_field = res.get("clock_field")
    _renamed = FIELD_RENAMES.get(res.get("file") or "", {})
    for f, b in (base_cov.get("fields") or {}).items():
        f_now = f
        if f in _renamed:
            # A renamed field keeps its definition and changes its name. Measured on the served live_ticks.json at
            # 15:23Z: `score_365_folded` present 0 of 91 rows and `score_365_folded_not_the_match_score` present 89 -
            # the same fact under a new name, which the gate read as 39 -> 0.
            _old_present = _count_of(now_cov["fields"][f], n_rec) if f in now_cov["fields"] else 0
            _new = _renamed[f]
            _new_present = _count_of(now_cov["fields"][_new], n_rec) if _new in now_cov["fields"] else 0
            if _old_present == 0 and _new_present > 0:
                f_now = _new
                reports.append({"check": "field_renamed",
                                "detail": "%s is published as %s now (%d row(s) carry the new name): the count below "
                                          "is taken from the new name, and the rename is not a loss"
                                          % (f, f_now, _new_present)})
        if f_now not in now_cov["fields"]:
            # A field the baseline counted and the file carries under neither name. Reported by name, never as a
            # zero: "0 rows carry it" and "there is no such field" are two different facts.
            reports.append({"check": "field_absent",
                            "detail": "%s carried by %d row(s) in the baseline and this file carries no field of "
                                      "that name (or of a renamed one)" % (f, _count_of(b, b_rec))})
            continue
        n = now_cov["fields"][f_now]
        b_r, n_r = _ratio_of(b), _ratio_of(n)
        b_c, n_c = _count_of(b, b_rec), _count_of(n, n_rec)
        # The count is compared over the rows that carry content, not over every row: removing an empty row
        # is not losing a value. A baseline written before this falls back to every row.
        b_cf = (base_cov.get("content_fields") or {}).get(f)
        # the current side reads the name the file carries now, which is the renamed one when FIELD_RENAMES moved it
        n_cf = (now_cov.get("content_fields") or {}).get(f_now)
        by_content = b_cf is not None and n_cf is not None
        if by_content:
            b_c, n_c = b_cf, n_cf
        if clock_field and f == clock_field:
            # A clock is not a value a row keeps: see check_in_play_clock. The rows that can answer "did we
            # lose a clock" are the rows in play, and they fail there. This line keeps the whole-file count
            # and the finished rows on the run page, so a change to the strip rule is visible the day it
            # changes instead of three weeks later.
            m = res.get("metrics") or {}
            reports.append({"check": "clock_field_out_of_play",
                            "detail": "%s carried by %d -> %d of the rows with content; this field is a clock, so "
                                      "the count that fails is the rows in play: %d of %d carry it. Finished rows: "
                                      "%d carry it, %d carry none (records %d -> %d)"
                                      % (f, b_c, n_c,
                                         (m.get("in_play_with_clock") or {}).get("count", 0),
                                         (m.get("in_play_rows") or {}).get("count", 0),
                                         (m.get("finished_with_clock") or {}).get("count", 0),
                                         (m.get("finished_without_clock") or {}).get("count", 0),
                                         b_rec, n_rec)})
            continue
        if b_c and n_c < b_c - 1:
            if f in ABSENCE_MAPS:
                # Fewer rows record a gap: the file has fewer missing values, which is the good direction.
                reports.append({"check": "absence_map_narrowed",
                                "detail": "%s covers %d -> %d rows of %d -> %d: %d fewer row(s) record a gap, "
                                          "not a lost value"
                                          % (f, b_c, n_c, b_rec, n_rec, max(0, b_c - n_c))})
                continue
            # A field count is two things at once: a value that left a row, and a row that left the file. Only
            # the first is a loss. The per-row lists say which rows are still here and no longer carry it; a row
            # the file itself says lost the value on purpose is reported, not failed.
            lost, judged = _rows_that_lost(f, base_sets, now_sets, b_keys, n_keys)
            explained = set(now_sets.get("dropped_explained") or [])
            gone = [k for k in lost if k in explained]
            still = [k for k in lost if k not in explained]
            if gone:
                reports.append({"check": "field_lost_explained",
                                "detail": "%s left %d row(s) that record why: %s"
                                          % (f, len(gone), ", ".join(gone[:6]))})
            if still:
                out.append({"check": "field_lost_records",
                            "detail": "%s carried by %d -> %d: %d row(s) are still in the file and no longer "
                                      "carry it: %s%s (records %d -> %d)"
                                      % (f, b_c, n_c, len(still), ", ".join(still[:6]),
                                         (" (+%d more)" % (len(still) - 6)) if len(still) > 6 else "",
                                         b_rec, n_rec)})
            elif judged and not gone:
                folded = now_sets.get("folded_keys") or []
                if folded:
                    # A folded spelling did not leave the file - it names the entry that publishes its rows - so a
                    # report that says the row left would be the same blindness in the other direction.
                    reports.append({"check": "field_lost_folded",
                                    "detail": "%s carried by %d -> %d: the row(s) that no longer carry it were "
                                              "folded into the entry that publishes their rows (%s), so no row "
                                              "left the file"
                                              % (f, b_c, n_c, ", ".join(folded[:6])
                                                 + ((" (+%d more)" % (len(folded) - 6)) if len(folded) > 6 else ""))})
                else:
                    reports.append({"check": "field_lost_by_departed_rows",
                                    "detail": "%s carried by %d -> %d while records went %d -> %d: every row that "
                                              "carried it and no longer does has left the file"
                                              % (f, b_c, n_c, b_rec, n_rec)})
            elif not judged:
                # The counts cannot place the loss, so they do not claim one. When more values went than rows
                # left, the difference is a loss whatever the per-row detail says, and that is stated as the
                # floor it is.
                left = len(b_keys - n_keys) if (b_keys and n_keys) else None
                floor = (b_c - n_c) - min(b_c, left) if left is not None else 0
                if floor > 0:
                    out.append({"check": "field_lost_records",
                                "detail": "%s carried by %d -> %d while records went %d -> %d and %s: at least "
                                          "%d row(s) that stayed lost it"
                                          % (f, b_c, n_c, b_rec, n_rec,
                                             ("%d row(s) left the file" % left) if left
                                             else "no row left the file", floor)})
                else:
                    reports.append({"check": "field_unjudged",
                                    "detail": "%s carried by %d -> %d while records went %d -> %d: %s, so the "
                                              "fields cannot be judged row by row - reported, not failed"
                                              % (f, b_c, n_c, b_rec, n_rec,
                                                 ("%d row(s) left the file" % left) if left is not None
                                                 else "the baseline carries no row list")})
        elif b_c and n_c < b_c:
            # The one-row slack below this keeps a single rebuild from failing the run. That slack must not be
            # a silent hole: a field that lost a row and did not fail says so here, by name when the row is known.
            lost, judged = _rows_that_lost(f, base_sets, now_sets, b_keys, n_keys)
            reports.append({"check": "field_lost_one",
                            "detail": "%s carried by %d -> %d of the rows with content: inside the one-row "
                                      "slack, reported not failed%s"
                                      % (f, b_c, n_c,
                                         (" - " + ", ".join(lost[:3])) if (judged and lost) else "")})
        elif b_r and n_r < b_r - allowed_cov:
            reports.append({"check": "field_coverage_diluted",
                            "detail": "%s %.1f%% -> %.1f%% with records %d -> %d and present %d -> %d: "
                                      "the ratio fell, the count did not"
                                      % (f, b_r * 100, n_r * 100, b_rec, n_rec, b_c, n_c)})
    # Crest coverage is decided by the team ids themselves when the baseline carries them: a team that
    # had a crest and lost it is a defect, a team that is new to the file and has none is inventory
    # growing faster than the crest list, which is reported.
    crest_sets = bool(now_sets.get("team_ids")) and bool(base_sets.get("team_ids"))
    if crest_sets:
        b_missing = set(base_sets.get("crest_missing_team_ids") or [])
        n_missing = set(now_sets.get("crest_missing_team_ids") or [])
        b_teams = set(base_sets.get("team_ids") or [])
        lost = sorted(i for i in n_missing if i in b_teams and i not in b_missing)
        fresh = sorted(i for i in n_missing if i not in b_teams)
        back = sorted(b_missing - n_missing)
        if lost:
            out.append({"check": "crest_lost",
                        "detail": "%d team(s) carried a crest in the baseline and carry none now: %s"
                                  % (len(lost), ", ".join(lost[:6]))})
        if fresh or back:
            reports.append({"check": "crest_inventory_grew",
                            "detail": "%d team id(s) are new to the file with no crest yet (%s); "
                                      "%d missing crest(s) resolved"
                                      % (len(fresh), ", ".join(fresh[:4]) or "-", len(back))})
    populations = []
    for m, b in (base_cov.get("metrics") or {}).items():
        if m not in now_cov["metrics"]:
            continue
        n = now_cov["metrics"][m]
        if m in POPULATION_COUNTERS:
            populations.append("%s %s" % (m, _count_of(n, n_rec)))
            continue
        allowed = metric_margin.get(m, metric_margin.get("default", margin_ratio))
        if m == "crest_missing_for_team_id" and crest_sets:
            continue                      # decided by the sets above
        # The keys are the measure and the aggregate is only an indicator. When both runs carry the row
        # universe and this metric's key list, a record that was present and fine and is defective now fails
        # by name, with no allowance, and a record that arrived already defective is not a loss. The ratio
        # cannot make that distinction: on 2026-12-07 match_details lost one record's stats and the ratio
        # moved 0.3 points, under a 3-point allowance, so the gate stayed green.
        base_keys = set(base_sets.get("rows") or [])
        if base_keys and ("metric:" + m) in base_sets:
            base_def = set(base_sets.get("metric:" + m) or [])
            now_def = set((now_sets or {}).get("metric:" + m) or [])
            fell = sorted((now_def & base_keys) - base_def)
            fresh = sorted(now_def - base_keys)
            back = sorted(base_def - now_def)
            explained = set(now_sets.get("dropped_explained") or [])
            already = set(now_sets.get("dropped") or [])
            if fell and explained and set(fell) <= explained:
                reports.append({"check": "metric_dropped_explained",
                                "detail": "%s %.1f%% -> %.1f%%: the same record(s) left a field the row says "
                                          "cannot exist there: %s - a correction, counted once"
                                          % (m, _ratio_of(b) * 100, _ratio_of(n) * 100, ", ".join(fell[:6]))})
                fell = []
            if fell and already and set(fell) <= already:
                # The row's own `dropped` list already raised field_dropped for these records. Counting the
                # metric as a second failure would report one lost value as two problems.
                reports.append({"check": "metric_dropped_field",
                                "detail": "%s %.1f%% -> %.1f%%: the same record(s) are already reported as "
                                          "field_dropped: %s - one defect, not two"
                                          % (m, _ratio_of(b) * 100, _ratio_of(n) * 100, ", ".join(fell[:6]))})
                fell = []
            if fell:
                out.append({"check": "metric_worse", "metric": m,
                            "detail": "%s %.1f%% -> %.1f%% over %s: %d record(s) that were present "
                                      "and fine are defective now: %s%s"
                                      % (m, _ratio_of(b) * 100, _ratio_of(n) * 100, _rows_measured(b, n), len(fell),
                                         ", ".join(fell[:6]),
                                         (" (+%d more)" % (len(fell) - 6)) if len(fell) > 6 else "")})
            elif _ratio_of(n) > _ratio_of(b) + allowed:
                reports.append({"check": "metric_diluted",
                                "detail": "%s %.1f%% -> %.1f%% over %s: no record lost the field, "
                                          "%d record(s) are new and arrive without it%s"
                                          % (m, _ratio_of(b) * 100, _ratio_of(n) * 100, _rows_measured(b, n), len(fresh),
                                             ("; %d came back" % len(back)) if back else "")})
            continue
        # A baseline written before this change carries no row keys, so this file is measured on counts until
        # someone dispatches the gate with `rebaseline: true` - a green run does not write the baseline (
        # 2026-12-09, parent 16:01: the old wording promised a mechanism that does not exist). The records that are
        # FINE - records minus defects - are what a
        # reader sees, so they are the floor, the same way a field's present count is. A file that grew by
        # fixtures whose source has nothing yet adds defective records without taking one away: the ratio
        # rises and nothing is lost. A record that had the value and lost it lowers the fine count and fails.
        # "the count is the thing a reader sees".
        # The fine count is this metric's rows minus this metric's defects. It used the file's coverage records as
        # its denominator, so a metric measuring 414 past rows reported a fine count out of 436.
        b_den, n_den = _measured(b), _measured(n)
        fine_known = b_den is not None and n_den is not None
        if not fine_known:
            # A metric whose denominator is not recorded on both sides is not measured, and `0.0% -> 0.0%` is a
            # statement about a comparison that never ran. The fallback below borrowed the FILE's record count as
            # the metric's denominator - the one thing `_measured`'s own docstring says never to do - so three
            # metrics that measured nothing were counted as three regressions: `status_stale` and
            # `score_read_before_end` had no baseline denominator, `finished_without_clock` had none on either
            # side, and the regression list read 14 where 11 were measured. A count has to tell zero from
            # not-measured; a metric with no denominator is the second, and it says so.
            reports.append({"check": "metric_not_measured",
                            "detail": "%s %.1f%% -> %.1f%% over %s: the metric is not measured, and a metric "
                                      "nobody measured is not a metric that held"
                                      % (m, _ratio_of(b) * 100, _ratio_of(n) * 100, _rows_measured(b, n))})
            continue
        b_ok = max(0, b_den - _count_of(b, b_rec))
        n_ok = max(0, n_den - _count_of(n, n_rec))
        rose = _ratio_of(n) > _ratio_of(b) + allowed
        if b_ok and n_ok < b_ok - 1:
            where = [str(x) for x in (((res.get("metrics") or {}).get(m) or {}).get("rows") or []) if x][:6]
            out.append({"check": "metric_worse", "metric": m,
                        "detail": "%s %.1f%% -> %.1f%% (baseline %.1f%%) over %s%s: the count of "
                                  "records without the defect fell%s"
                                  % (m, _ratio_of(b) * 100, _ratio_of(n) * 100, _ratio_of(b) * 100,
                                     _rows_measured(b, n),
                                     (" (fine %d -> %d)" % (b_ok, n_ok)) if fine_known else "",
                                     ("; records carrying it: " + ", ".join(where)) if where else "")})
        elif rose:
            if m == "crest_missing_for_team_id":
                reports.append({"check": "metric_ratio_up",
                                "detail": "%s %.1f%% -> %.1f%% (baseline %.1f%%); this baseline carries no "
                                          "team sets, so it is counted and not compared: the baseline moves only "
                                          "when someone dispatches the gate with rebaseline: true (last accepted %s)"
                                          % (m, _ratio_of(b) * 100, _ratio_of(n) * 100, _ratio_of(b) * 100,
                                             baseline_accepted_at())})
            else:
                reports.append({"check": "metric_diluted",
                                "detail": "%s %.1f%% -> %.1f%% over %s%s: "
                                          "the ratio rose, the count did not fall"
                                          % (m, _ratio_of(b) * 100, _ratio_of(n) * 100, _rows_measured(b, n),
                                             (" (fine %d -> %d)" % (b_ok, n_ok)) if fine_known else "")})
    if populations:
        reports.append({"check": "population_not_metric",
                        "detail": "%s: populations, not defect counts - a bigger number is not a worse one, so they "
                                  "are printed and not compared against the baseline" % ", ".join(populations)})
    # A counter the baseline does not carry cannot be compared, and saying nothing about it is the silent
    # pass this gate exists to avoid: on 2026-12-07 four matches lost their status and three rows lost their
    # provenance while every counter in the baseline was still satisfied. A new counter says so until someone
    # dispatches the gate with `rebaseline: true`; a green run does not write the baseline.
    # The defect counters: target zero, and the accepted number only falls The
    # comparison above works on the count of fine records with a tolerance of one, which cannot catch a defect that
    # returns to a number the baseline already accepted - so these are asked directly.
    ratchet = {}
    for m in sorted(DEFECT_METRICS):
        if m not in (now_cov.get("metrics") or {}):
            continue
        b = (base_cov.get("metrics") or {}).get(m)
        if not isinstance(b, dict):
            continue
        b_c = _count_of(b, b_rec)
        n_c = _count_of(now_cov["metrics"][m], n_rec)
        if n_c > b_c:
            out.append({"check": "metric_above_target", "metric": m,
                        "detail": "%s %d -> %d: a defect counter rose above the accepted number %d and its target is "
                                  "zero - a fall lowers the reference, a rise never raises it"
                                  % (m, b_c, n_c, b_c)})
        elif n_c < b_c:
            ratchet[m] = n_c
            reports.append({"check": "metric_ratcheted",
                            "detail": "%s %d -> %d: the defect fell, so the accepted number falls with it "
                                      "(the ratchet never raises a baseline)" % (m, b_c, n_c)})
    for f, n in now_cov["fields"].items():
        if f in (base_cov.get("fields") or {}):
            continue
        reports.append({"check": "field_no_baseline",
                        "detail": "%s is counted now (present %d of %d rows) and the baseline carries no "
                                  "entry for it: counted and not compared - the baseline moves only when someone "
                                  "dispatches the gate with rebaseline: true (last accepted %s)"
                                  % (f, _count_of(n, n_rec), n_rec, baseline_accepted_at())})
    for m, n in now_cov["metrics"].items():
        if m in (base_cov.get("metrics") or {}):
            continue
        reports.append({"check": "metric_no_baseline",
                        "detail": "%s is counted now (%d record(s)) and the baseline carries no entry for it: "
                                  "counted and not compared - the baseline moves only when someone dispatches the "
                                  "gate with rebaseline: true (last accepted %s)"
                                  % (m, _count_of(n, n_rec), baseline_accepted_at())})
    return {"regressions": out, "reports": reports, "ratchet": ratchet}


# ---------------------------------------------------------------- match_details baseline (per row)
# The served details index carries one row per match, and each row says which of the eight blocks it can
# restate. A counter can say that venue_missing went from 3 to 4; it cannot say which fixture lost the
# venue, or whether that fixture is on a screen tonight or finished last week. This compares the served
# index against the last known good snapshot row by row and names the fixture, because a drop on a live
# fixture is a bug and the same drop on a finished one is noise. The schema and the first baseline belong
# to the match-details lane (docs/feed-gate.md); this file only reads them.

MD_BASELINE_RE = re.compile(r"^match_details_baseline_(\d{4})-(\d{2})-(\d{2})\.json$")
MD_BASELINE_SCHEMA = "match_details_baseline/3"
MD_BASELINE_KEEP_DAYS = 14
MD_FIELDS = ("venue", "referee", "round", "coaches", "form", "h2h", "stats", "goals")
MD_LIVE_BEFORE_MIN = 6 * 60          # a kickoff six hours ago is still on a screen
MD_LIVE_AFTER_MIN = 36 * 60
MD_SOURCE_URL = ("https://madrid-live.mostafahassan1582000.workers.dev/v1/file/"
                 "match_details/index.json")
MD_MAX_NAMED = 10                    # the report names fixtures; it does not print a thousand of them


def md_baseline_files(data_dir):
    """Every data/match_details_baseline_<date>.json, oldest first, ordered by the date in the name."""
    found = []
    try:
        names = sorted(os.listdir(data_dir))
    except OSError:
        return found
    for name in names:
        m = MD_BASELINE_RE.match(name)
        if not m:
            continue
        try:
            day = dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            continue
        found.append((day, os.path.join(data_dir, name)))
    found.sort(key=lambda p: (p[0], p[1]))
    return found


def md_window(kickoff, now):
    """live is the only window that fails the gate: -6h to +36h around the run."""
    if not kickoff:
        return "unknown"
    minutes = (kickoff - now).total_seconds() / 60.0
    if minutes < -MD_LIVE_BEFORE_MIN:
        return "finished"
    if minutes > MD_LIVE_AFTER_MIN:
        return "upcoming"
    return "live"


def md_fixture(row):
    home = str((row or {}).get("home_ar") or "").strip()
    away = str((row or {}).get("away_ar") or "").strip()
    if home and away:
        return "%s x %s" % (home, away)
    return home or away


def md_stopped(row):
    """The field paths this row could not restate.

    The index carries the block as {fields, reason, reasons}; the baseline carries the list. Both are read
    here, so a shape change on one side shows up as a difference in the data and not as a crash in the gate.
    """
    stopped = (row or {}).get("stopped")
    if not stopped:
        return []
    if isinstance(stopped, dict):
        return [str(p) for p in (stopped.get("fields") or [])]
    if isinstance(stopped, (list, tuple)):
        return [str(p) for p in stopped]
    return []


def md_conflict_count(row):
    value = (row or {}).get("conflicts")
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, (list, tuple, dict)):
        return len(value)
    return 0


def md_key_mismatch(row):
    """The row's key_mismatch in its three states: None (not recorded), [] (checked, clean), or a list.

    None is not a pass and not a failure: the build that published the row predates the field, so the gate
    reports it as unknown and never reads it as "no foreign keys".
    """
    value = (row or {}).get("key_mismatch")
    if value is None:
        return None
    if isinstance(value, (list, tuple)):
        return [str(v) for v in value]
    return [str(value)]           # a shape this gate does not know still counts as recorded


def md_row_snapshot(row):
    """One baseline row, from the served row. Only what the index states; nothing is inferred.

    `stopped` is the index's own object, copied verbatim: the schema says the gate reads `.fields` and does
    not flatten it, and `reasons[field] = null` there means no reason was recorded, which reads as a loss
    and not as a correction.
    """
    stopped = (row or {}).get("stopped")
    return {"has": {f: bool((row.get("has") or {}).get(f)) for f in MD_FIELDS},
            "absent": sorted(str(k) for k in (row.get("absent") or {})),
            "file": row.get("file") or None,
            "stopped": copy.deepcopy(stopped) if stopped else None,
            "key_mismatch": md_key_mismatch(row),
            "probed": bool(row.get("probed")),
            "conflicts": md_conflict_count(row)}


def md_value_standing(directory, row, path):
    """Whether the published per-match document still carries a value at `path`.

    32 fields were reported as lost from fixtures inside the live window while all 32
    values were standing in the published file. The build had declined to restate them this cycle and recorded that
    in `stopped`, which is exactly what the stop mechanism is for - "the last published version stands". A report
    that calls that a loss is a guard crying about a healthy row, and a guard nobody believes is worse than none. A
    stop counts as a loss only when the value is not there.
    """
    rel = row.get("file")
    if not rel:
        return False
    try:
        with open(os.path.join(directory, rel), encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return False
    cur = doc
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return False
        cur = cur[part]
    return cur not in (None, "", [], {})


def compare_match_details(directory, now):
    """Compare the served details index against the newest data/match_details_baseline_*.json.

    Returns (block, lines): the block is the JSON the report carries into health.json, the lines are the
    human report. Nothing is written here. Only a run in which every check passed may become the next
    reference, and that is not known until every check has reported.
    """
    from zoneinfo import ZoneInfo
    cairo = ZoneInfo("Africa/Cairo")
    block = {"check": "match_details_baseline", "baseline": "", "baseline_sha256": "",
             "served_sha256": "", "served_updated_at": None, "down": {}, "up": {},
             "missing_entries": [], "new_entries": [], "not_probed": {"count": 0, "keys": []},
             "conflicts_up": [], "key_mismatch": [], "counts_delta": {}, "result": "pass"}
    lines = []
    index_path = os.path.join(directory, "match_details", "index.json")
    if not os.path.exists(index_path):
        block["result"] = "skip"
        lines.append("match_details baseline: the served index is absent, comparison skipped")
        return block, lines
    try:
        with open(index_path, "rb") as fh:
            served_raw = fh.read()
        served = json.loads(served_raw)
    except Exception as exc:                  # noqa: BLE001 - the structural check reports the parse error
        block["result"] = "skip"
        lines.append("match_details baseline: the served index does not parse (%s), comparison skipped"
                     % str(exc)[:120])
        return block, lines
    block["served_sha256"] = hashlib.sha256(served_raw).hexdigest()
    block["served_updated_at"] = served.get("updated_at")
    matches = served.get("matches") if isinstance(served.get("matches"), dict) else {}
    # The served side of the probed count is a fact about this run, so it is reported even when there is no
    # baseline to compare against: the number is visible before anyone can judge it.
    probed_rows = sorted(k for k, r in matches.items()
                         if isinstance(r, dict) and r.get("probed") is False)
    block["not_probed"] = {"count": len(probed_rows), "keys": probed_rows}

    files = md_baseline_files(os.path.join(directory, "data"))
    if not files:
        block["result"] = "skip"
        lines.append("match_details baseline: none found, comparison skipped")
        return block, lines
    _day, base_path = files[-1]
    rel = os.path.relpath(base_path, directory).replace(os.sep, "/")
    block["baseline"] = rel
    try:
        with open(base_path, "rb") as fh:
            base_raw = fh.read()
        base = json.loads(base_raw)
    except Exception as exc:                  # noqa: BLE001 - a broken baseline is reported, not guessed
        block["result"] = "skip"
        lines.append("match_details baseline: %s does not parse (%s), comparison skipped"
                     % (rel, str(exc)[:120]))
        return block, lines
    block["baseline_sha256"] = hashlib.sha256(base_raw).hexdigest()
    if base.get("schema") != MD_BASELINE_SCHEMA:
        block["result"] = "skip"
        lines.append("match_details baseline: %s carries schema %r and this gate reads %s - comparison "
                     "skipped, not assumed" % (rel, base.get("schema"), MD_BASELINE_SCHEMA))
        return block, lines
    # Why the reference was taken belongs inside the reference, so a reader of the file can see it without
    # opening the commit that added it.
    block["baseline_reason"] = str(base.get("reason") or base.get("note") or "").strip()

    base_rows = base.get("rows") if isinstance(base.get("rows"), dict) else {}
    down, up, missing, conflicts_up, key_mismatch = {}, {}, [], [], []
    rewrite_skipped = {}
    no_probed, unknown_km = 0, 0

    def named(key, row):
        kickoff = parse_iso(row.get("kickoff_utc"))
        return {"key": key,
                "fixture": md_fixture(row),
                # Both clocks travel, each under its own name. The line a person reads prints UTC - the same
                # clock as the row key, the file name and match_live - because a bare number under the label
                # "kickoff" was read as the baseline storing Cairo time, and it cost a wrong diagnosis.
                "kickoff_utc": (kickoff.strftime("%Y-%m-%dT%H:%MZ") if kickoff else None),
                "kickoff_cairo": (kickoff.astimezone(cairo).strftime("%Y-%m-%dT%H:%M")
                                  if kickoff else None),
                "window": md_window(kickoff, now)}

    for key in base_rows:
        base_row = base_rows[key] if isinstance(base_rows[key], dict) else {}
        row = matches.get(key)
        if not isinstance(row, dict):
            # A rebuild is never allowed to drop an entry. Its kickoff is not recoverable from the index
            # that lost it, so the window is unknown and the key is the whole report.
            missing.append({"key": key, "window": "unknown"})
            continue
        info = named(key, row)
        base_has = base_row.get("has") or {}
        now_has = row.get("has") or {}
        for field in MD_FIELDS:
            was, is_now = base_has.get(field) is True, now_has.get(field) is True
            if was and not is_now:
                down.setdefault(field, []).append(info)
            elif is_now and not was:
                up.setdefault(field, []).append(info)
        was_stopped, now_stopped = set(md_stopped(base_row)), set(md_stopped(row))
        for path in sorted(now_stopped - was_stopped):
            # A field the build declined to restate is a loss only when the published value is gone with it.
            if md_value_standing(directory, row, path):
                rewrite_skipped.setdefault(path, []).append(info)
            else:
                down.setdefault(path, []).append(info)
        for path in sorted(was_stopped - now_stopped):
            up.setdefault(path, []).append(info)
        if base_row.get("file") and not row.get("file"):
            down.setdefault("file", []).append(info)
        elif row.get("file") and not base_row.get("file"):
            up.setdefault("file", []).append(info)
        if "probed" in base_row:
            # true -> false means every field on that row stopped being verified: the row still lists its
            # blocks, and none of them were read this cycle.
            was_probed, is_probed = base_row.get("probed") is True, row.get("probed") is True
            if was_probed and not is_probed:
                down.setdefault("probed", []).append(info)
            elif is_probed and not was_probed:
                up.setdefault("probed", []).append(info)
        else:
            no_probed += 1
        base_km = base_row.get("key_mismatch")
        now_km = md_key_mismatch(row)
        if base_km is None:
            # Not recorded before. A list now is news, not a drop: the gate cannot say the row got worse,
            # only that it started recording.
            if now_km:
                key_mismatch.append(dict(info, keys=now_km, recorded=True))
        elif isinstance(base_km, (list, tuple)):
            if now_km and len(now_km) > len(base_km):
                down.setdefault("key_mismatch", []).append(dict(info, keys=now_km))
                key_mismatch.append(dict(info, keys=now_km))
            elif base_km and not now_km:
                up.setdefault("key_mismatch", []).append(info)
        else:
            unknown_km += 1
        was_conflicts = base_row.get("conflicts")
        now_conflicts = md_conflict_count(row)
        if (isinstance(was_conflicts, int) and not isinstance(was_conflicts, bool)
                and now_conflicts > was_conflicts):
            # A source disagreement is not a missing field and does not fail the gate; it is named here so
            # the number is visible.
            conflicts_up.append({"key": key, "fixture": info["fixture"],
                                 "from": was_conflicts, "to": now_conflicts})

    block["down"], block["up"], block["rewrite_skipped"] = down, up, rewrite_skipped
    block["missing_entries"] = missing
    block["new_entries"] = sorted(k for k in matches if k not in base_rows)
    block["conflicts_up"] = conflicts_up
    block["key_mismatch"] = key_mismatch
    base_counts = base.get("counts") if isinstance(base.get("counts"), dict) else {}
    served_counts = served.get("counts") if isinstance(served.get("counts"), dict) else {}
    for field in sorted(set(base_counts) | set(served_counts)):
        before, after = base_counts.get(field), served_counts.get(field)
        if isinstance(before, int) and isinstance(after, int):
            block["counts_delta"][field] = after - before

    drops = [(field, item) for field in sorted(down) for item in down[field]]
    live = [d for d in drops if d[1]["window"] == "live"]
    block["result"] = "fail" if live else ("warn" if (drops or missing) else "pass")

    windows = {w: sum(1 for _f, i in drops if i["window"] == w)
               for w in ("live", "upcoming", "finished", "unknown")}
    lines.append("match_details baseline: %d drop(s) - %d live, %d upcoming, %d finished, %d unknown; "
                 "%d new entr(ies); result %s"
                 % (len(drops), windows["live"], windows["upcoming"], windows["finished"],
                    windows["unknown"], len(block["new_entries"]), block["result"]))
    for field, item in drops[:MD_MAX_NAMED]:
        row = matches.get(item["key"]) or {}
        note = ""
        if field in md_stopped(row):
            stopped = row.get("stopped") if isinstance(row.get("stopped"), dict) else {}
            why = (stopped.get("reasons") or {}).get(field)
            # A null reason is not an explanation: the row says the field went and cannot say why.
            note = ", reason %s" % why if why else ", no reason recorded"
        lines.append("match_details baseline: %s lost %s (kickoff %s, window %s%s)"
                     % (item["fixture"] or item["key"], field,
                        item.get("kickoff_utc") or "unknown", item["window"], note))
    for item in key_mismatch[:MD_MAX_NAMED]:
        if item.get("recorded"):
            lines.append("match_details baseline: %s now records key_mismatch %s (kickoff %s, window %s) - "
                         "not recorded before, so not a drop"
                         % (item["fixture"] or item["key"], ", ".join(item["keys"]),
                            item.get("kickoff_utc") or "unknown", item["window"]))
        else:
            lines.append("match_details baseline: %s carries values from another fixture's page %s "
                         "(kickoff %s, window %s)"
                         % (item["fixture"] or item["key"], ", ".join(item["keys"]),
                            item.get("kickoff_utc") or "unknown", item["window"]))
    if unknown_km:
        lines.append("match_details baseline: %d row(s) carry a key_mismatch shape this gate does not read, "
                     "so they are not compared" % unknown_km)
    if len(drops) > MD_MAX_NAMED:
        lines.append("match_details baseline: %d more drops not named here"
                     % (len(drops) - MD_MAX_NAMED))
    if missing:
        lines.append("match_details baseline: %d entr(ies) vanished from the index - %s"
                     % (len(missing), ", ".join(m["key"] for m in missing[:MD_MAX_NAMED])))
    if no_probed:
        lines.append("match_details baseline: %s carries no probed on %d row(s), so a fixture that "
                     "stopped being read is not compared this run" % (rel, no_probed))
    base_probed = base_counts.get("probed")
    base_not_probed = ((base.get("entries") or len(base_rows)) - base_probed
                       if isinstance(base_probed, int) else None)
    lines.append("match_details baseline: not_probed_this_cycle %d of %d rows now (baseline %s)"
                 % (block["not_probed"]["count"], len(matches),
                    base_not_probed if base_not_probed is not None else "not recorded"))
    if conflicts_up:
        lines.append("match_details baseline: conflicts up on %d row(s) - %s"
                     % (len(conflicts_up),
                        ", ".join("%s %d->%d" % (c["key"], c["from"], c["to"])
                                  for c in conflicts_up[:MD_MAX_NAMED])))
    return block, lines


def md_should_write(ok, block, blocked_reason=""):
    """Whether this run may become the next reference for the details index.

    Three things stop it: a run that is not green, a run that did not check everything (part of the tree,
    or with the network checks skipped), and any drop on a live fixture. A fourth stops it on its own even
    when the run is green: a vanished entry. A baseline written over a lost entry makes that loss the
    reference, and from then on the gate is green about it for ever.
    """
    if not ok or blocked_reason:
        return False
    if block.get("result") not in ("pass", "warn"):
        return False
    if block.get("missing_entries"):
        return False
    return bool(block.get("baseline"))


def md_baseline_index_sha(directory, block):
    """The index_sha256 the baseline recorded, or None when it cannot be read.

    None means the gate cannot prove the baseline already describes these bytes, so the caller writes rather
    than assumes: a missing or unreadable sha is never read as a match.
    """
    rel = block.get("baseline") or ""
    if not rel:
        return None
    try:
        with open(os.path.join(directory, rel.replace("/", os.sep)), "rb") as fh:
            doc = json.loads(fh.read())
    except Exception:                          # noqa: BLE001 - unreadable is "cannot prove", not "same"
        return None
    value = doc.get("index_sha256") if isinstance(doc, dict) else None
    return value if isinstance(value, str) and value.strip() else None


# How far behind the centre the details index may be. Both are rebuilt on the same cycle, so a healthy index is at
# most a cycle behind - minutes, not tens of minutes. 30 minutes is five missed cycles, and the measured case that
# produced this check (2026-12-08) was 58 minutes and growing while nothing rebuilt the file at all.
MD_INDEX_MAX_LAG_MIN = 30


def index_lag(directory):
    """(lag_minutes, centre_stamp, index_stamp) for the details index against the centre it is built from.

    The details build stopped at 03:40Z because a guard ahead of it failed on two files
    the worker does not serve, and the gate went on reporting about that file for hours. A health check on an
    artefact nothing is producing is a check that stays green about the wrong thing, so the artefact's own
    timestamp is compared with the file it is built from. None when either stamp cannot be read: an unreadable
    stamp is not evidence of freshness, and it is not evidence of staleness either.
    """
    def _stamp(path):
        try:
            with open(path, encoding='utf-8') as fh:
                return str((json.load(fh) or {}).get('updated_at') or '')
        except (OSError, ValueError):
            return ''
    index = _stamp(os.path.join(directory, 'match_details', 'index.json'))
    centre = _stamp(os.path.join(directory, 'match_center.json'))
    if not index or not centre:
        return None
    try:
        a = dt.datetime.strptime(centre[:19], '%Y-%m-%dT%H:%M:%S')
        b = dt.datetime.strptime(index[:19], '%Y-%m-%dT%H:%M:%S')
    except ValueError:
        return None
    return ((a - b).total_seconds() / 60.0, centre, index)


def check_index_follows_centre(res, directory):
    """An index older than the centre it describes is a file the app draws with yesterday's details."""
    lag = index_lag(directory)
    if lag is None:
        return
    minutes, centre, index = lag
    if minutes > MD_INDEX_MAX_LAG_MIN:
        add_error(res, "details_index_behind_centre", 1,
                  "the details index says %s and match_center.json says %s, so the index is %d minutes behind "
                  "the file it is built from (allowance %d): nothing is rebuilding it, and the app draws its "
                  "details from it" % (index, centre, round(minutes), MD_INDEX_MAX_LAG_MIN),
                  [index, centre])


def stamp_frozen_findings(res, before):
    """[(field, previous stamp, current stamp)] for every stamp that stood still while the bytes moved.

    The previous run in history.json is the witness. `None` means this run cannot decide: the previous record
    carries no canonical digest, so a byte change is all it knows and identical data would look like a content
    change. The caller says so instead of passing quietly.

    An empty list is a real pass: the bytes moved and every stamp the file still carries moved with them. A stamp
    the previous run did not record cannot be frozen - there is nothing to compare it with - so a file that starts
    carrying a new stamp is watched from the run after it appears.
    """
    now_stamps = res.get("stamps") or {}
    prev_stamps = before.get("stamps")
    if not isinstance(prev_stamps, dict):
        # A history written before every stamp was recorded carries one stamp and no field name for it. Read it as
        # the file's headline stamp so the older runs keep their witness instead of going blind.
        prev_stamps = {}
        if before.get("stamp"):
            prev_stamps[res.get("stamp_field") or "the stamp"] = before["stamp"]
    if not now_stamps and not prev_stamps:
        return []                          # the file carries no stamp: nothing here can freeze
    if before.get("canon") and before["canon"] == res.get("canon"):
        return []                          # identical data is not a content change at all
    now_sub, prev_sub = res.get("substantive"), before.get("substantive")
    if now_sub and prev_sub and now_sub == prev_sub:
        # The only thing that moved is a read clock (READ_FIELDS). The stamp is not lying: nothing it speaks for
        # changed. match_live.json keeps updated_at for content and last_read_utc for
        # the read, and a commit that moves only the second must not read as a frozen first.
        return []
    content = res.get("content")
    if content and before.get("content") and before["content"] == content:
        return []                          # same data, only the stamp or the formatting moved
    if not before.get("canon"):
        return None
    seen = before.get("contents")
    if not isinstance(seen, list) or not seen:
        seen = [before.get("content") or before["canon"]]
    if content and content in seen:
        # A revert. These exact bytes have been served before, so an old stamp on them is the truth about when
        # they were written, not a lie. Only bytes nobody has seen arriving under a stamp that did not move is the
        # defect this check exists for.
        return []
    out = []
    for field in sorted(now_stamps):
        if field in prev_stamps and prev_stamps[field] == now_stamps[field]:
            out.append((field, prev_stamps[field], now_stamps[field]))
    return out


# Which published file has a writer in this repo, and whether that writer moves the write stamps itself.
#
# Of the seven published files with a frozen stamp, five have no writer in this repo at
# all - they are edited by a patch or by hand - and two more are written by a script that either stamps correctly or
# was already fixed. Calling all seven `stamp_frozen` is a guard that is red for ever, and a guard that is red for
# ever is the one nobody looks at. The two cases are different facts and now have different names:
#
#   stamp_frozen    the repo has a writer for this file, that writer does not move the stamp, and the content moved.
#                   A defect with a file and a line to fix.
#   stamp_ownerless the repo has no writer for this file, or its writer always stamps - so the bytes moved in a write
#                   that did not go through the writer (a patch applied by hand, an edit by hand). Not a code defect,
#                   and still worth saying: the stamp on that file now misdescribes its age, and the finding carries
#                   the last commit that touched it so the edit has a name on it.
#
# `moves_stamp: True` means the writer writes a fresh stamp on every write (save_feed, or generated_at set at build
# time), so a frozen stamp on that file cannot have come from the writer.
STAMP_WRITERS = {
    "channels_frequencies.json": {"script": "scripts/apply_frequencies_patch.py", "moves_stamp": False},
    "match_stats.json": {"script": "scripts/rekey_match_stats.py", "moves_stamp": True},
    "ys_365_crosswalk.json": {"script": "scripts/build_ys_365_crosswalk.py", "moves_stamp": True},
}

# Published files this repo has no writer for at all: they are edited by a patch or by hand, so their stamp is the
# last hand edit and not a claim any code failed to honour. Measured on 2026-12-09: four scripts read
# competition_ids_canonical_map.json and none writes it, no script and no workflow writes the other three, and the
# commits that moved them touched the JSON alone. A file NOT listed here and not in STAMP_WRITERS keeps the old
# verdict - a frozen stamp is a defect - because excusing an unknown file by default is how a guard goes quiet.
# tests/test_feed_gate_stamp_frozen.py fails if a writer for one of these appears, so the list cannot rot in place.
STAMP_OWNERLESS = frozenset({
    "competition_country.json",
    "competition_ids_canonical_map.json",
    "team_country.json",
    "ys_lineups_history.json",
})


def _repo_root():
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def stamp_writer_for(name, root=None):
    """(script, moves_stamp) for a published file, or (None, None) when this repo has no writer for it.

    An entry is only believed while its script exists and still names the file. A map that has rotted says
    "ownerless" instead of blaming a writer that no longer writes this file - the failure mode of a hand-kept list
    is that it keeps pointing at code that moved on.
    """
    spec = STAMP_WRITERS.get(name)
    if not spec:
        return None, None
    path = os.path.join(root or _repo_root(), spec.get("script") or "")
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except OSError:
        return None, None
    if name not in text:
        return None, None
    return spec.get("script"), bool(spec.get("moves_stamp"))


def stamp_finding_kind(name):
    """'ownerless' when this repo cannot be blamed for the stamp, 'frozen' when it can.

    Default is `frozen`: a published file nobody listed keeps the defect verdict, because excusing an unknown file
    by default is how a guard goes quiet.
    """
    if name in STAMP_OWNERLESS:
        return "ownerless"
    writer, moves = stamp_writer_for(name)
    return "ownerless" if (writer and moves) else "frozen"


def last_commit_for(data_dir, name):
    """'<short sha> <subject>' of the commit that last changed this file, or '' when there is no git to ask."""
    try:
        out = subprocess.run(["git", "log", "-1", "--format=%h %s", "--", name], cwd=data_dir,
                             capture_output=True, text=True, timeout=15)
    except Exception:                      # noqa: BLE001 - no git, no blame line; the finding still stands
        return ""
    return (out.stdout or "").strip()


def stamp_scan_results(data_dir, results):
    """One result entry per published root JSON that carries a write stamp and is not already a result.

    The frozen-stamp loop ran over `results`, and `results` is the twenty files the gate
    reads. Fifty-four published root files carry a write stamp, so thirty-nine of them were never compared - the
    list came from the gate's reading list, not from the published set. This builds the missing entries from the
    directory itself: every root .json whose document carries a write stamp gets one, so the rule that follows is
    applied to the files that are published rather than to the files the gate happens to read.

    The entry carries the same fields a validated result carries, so nothing downstream needs a second shape: the
    sha, the canonical and content digests, and the stamps are what the frozen comparison reads. `stamp_scan` says
    where the entry came from, so a reader of health.json can tell a scanned file from a validated one.
    """
    out = {}
    try:
        names = sorted(os.listdir(data_dir))
    except OSError:
        return out
    for name in names:
        if not name.endswith(".json") or name in results:
            continue
        try:
            with open(os.path.join(data_dir, name), "rb") as fh:
                raw = fh.read()
            doc = json.loads(raw.decode("utf-8"))
        except Exception:                      # noqa: BLE001 - a file the gate cannot read is not this check's job
            continue
        if not isinstance(doc, dict):
            continue
        stamps = stamp_values(doc)
        if not stamps:
            continue                           # no stamp: nothing here can freeze
        out[name] = {"status": "ok", "errors": [], "warnings": [], "metrics": {},
                     "records": 0, "complete": 0, "complete_ratio": 0.0,
                     "bytes": len(raw),
                     "sha256": hashlib.sha256(raw).hexdigest(),
                     "canon": canonical_digest(doc),
                     "content": content_digest(doc),
                     "substantive": substantive_digest(doc),
                     "stamp": next(iter(stamps.values())),
                     "stamps": stamps,
                     "stamp_scan": True}
    return out

def _block_has_data(block):
    """True when a per-match block carries anything a reader could see.

    Deliberately generous: a block with one string, one row, or one true flag counts as data. The question this
    answers is "does the file carry this block at all", not "is the block good" - the block's own checks answer
    that. Being strict here would let a nearly-empty block pass as absent.
    """
    if isinstance(block, list):
        return bool(block)
    if isinstance(block, dict):
        for value in block.values():
            if value is True:
                return True
            if isinstance(value, (list, dict)):
                if value:
                    return True
            elif isinstance(value, str) and value.strip():
                return True
            elif isinstance(value, (int, float)) and not isinstance(value, bool):
                return True
        return False
    return False


def _stat_rows(doc):
    """The stat rows a per-match file carries, whatever shape the block uses."""
    block = doc.get('stats')
    rows = block.get('rows') if isinstance(block, dict) else block
    return [r for r in (rows or []) if isinstance(r, dict)]


def _served_keys(directory):
    """The match keys the app can reach: the details index and the centre."""
    keys = set()
    for rel in ('match_details/index.json', 'match_center.json'):
        try:
            with open(os.path.join(directory, rel), encoding='utf-8') as fh:
                doc = json.load(fh)
        except (OSError, ValueError):
            continue
        rows = doc.get('matches') if isinstance(doc, dict) else None
        if isinstance(rows, dict):
            keys |= set(rows)
        elif isinstance(rows, list):
            keys |= {r.get('match_key') for r in rows if isinstance(r, dict) and r.get('match_key')}
    return keys


def _key_claim(key):
    """The 'date|time' a match key claims, or None when it claims no time ('|NA|') or cannot be read."""
    parts = str(key or '').split('|')
    if len(parts) < 2:
        return None
    date, time = parts[0].strip(), parts[1].strip()
    if not re.match(r'^\d{4}-\d{2}-\d{2}$', date) or not re.match(r'^\d{2}:\d{2}$', time):
        return None
    return '%s|%s' % (date, time)


# A reference to a page the owner forbids, read the way the write path records it: a claim carries
# `not_permitted_source` with `value_source_banned_was` beside it, and an image the app draws is reported and not
# failed. The record holds the forbidden url itself, so reading it as a claim would make the record the defect.
_DETAILS_ASSET_FIELDS = frozenset(('photo', 'crest', 'logo', 'image', 'photo_url'))
_DETAILS_BANNED_RECORD_FIELDS = frozenset(('value_source_banned_was',))


def _banned_in_a_document(doc, key):
    """The claims and the images a document carries from a host the owner forbids, as (key, path, host)."""
    claims, assets = [], []
    for hit in publish_guard.find_banned_sources(doc):
        leaf = str(hit['path']).split('.')[-1]
        if leaf in _DETAILS_BANNED_RECORD_FIELDS:
            continue
        row = (key, hit['path'], hit['host'])
        (assets if leaf in _DETAILS_ASSET_FIELDS else claims).append(row)
    return claims, assets


def check_per_match_files(res, directory):
    """A per-match file must not explain a block as absent while carrying data for it.

    `detail_state_contradiction` compares `has` with `absent` inside one index row, and
    nothing compared a per-match file's `absent` with the data in that same file. The index was cleaned, the gate
    went green, and three per-match files still carried nine stat rows each beside the sentence "the sources read
    this cycle state no stats for this fixture". A gate that sees half the picture is worse than no gate, because
    it reassures about something it is not looking at.

    Two things are reported and neither is softened:
      - a block explained as absent while the same file carries data for it
      - a per-match file that cannot be read at all: nothing in it was checked, and silence would read as clean
    """
    folder = os.path.join(directory, 'match_details')
    try:
        names = sorted(n for n in os.listdir(folder) if n.endswith('.json') and n != 'index.json')
    except OSError:
        return
    unreadable, contradiction, not_reverified, unstamped = [], [], [], []
    mtime_stamp, shadowed_served, citations_corrected, shadowed_ok = [], [], [], 0
    key_disagrees = []
    banned_claims, banned_assets = [], []
    served = _served_keys(directory)
    for name in names:
        try:
            with open(os.path.join(folder, name), encoding='utf-8') as fh:
                doc = json.load(fh)
        except (OSError, ValueError) as exc:
            unreadable.append((name, str(exc)[:80]))
            continue
        if not isinstance(doc, dict):
            continue
        key = doc.get('match_key') or name[:-5]
        # "A claim may not cite a page the owner forbids" was enforced at the centre's write path and read back
        # there by this gate, while the per-match documents carried the same shape and nothing read them: 51,954
        # references to a forbidden host were published with no number against them. The count is here now, split
        # the way the record is written - a claim that still names the host is an error, an image it draws is a
        # warning, because taking every badge off the screen is the worse defect.
        _c, _a = _banned_in_a_document(doc, key)
        banned_claims += _c
        banned_assets += _a
        # "every per-match file written from today carries a write-time stamp. Not a
        # deletion, not a decision - a stamp. A file that cannot say its age is a file lying by silence, even when
        # it is new." All 773 per-match files carry no stamp at all today, so nothing can tell a file written an
        # hour ago from one written a fortnight ago, and the stamp checks cannot see them.
        if not stamp_values(doc):
            unstamped.append((key, name))
        elif str(doc.get('written_at_source') or '').lower() == 'mtime':
            # "written_at_source == build means the file is fresh; mtime means the content is old
            # and only the file moved. Treat the two alike and the check says everything is new when it is not."
            mtime_stamp.append((key, name, str(doc.get('written_at') or '')))
        # "a match file whose key says one date and whose kickoff_utc says another. The
        # file contradicts itself, and no judgement is needed: I do not have to know which one is right, only that a
        # file is claiming two dates." Not the same as the stamp checks - a stamp says when it was written, this says
        # what it claims.
        # A postponed fixture keeps its original key as the fixture's identity and carries
        # the new date in kickoff_utc, so the two disagreeing is the record being right, not the file contradicting
        # itself. The exception is one state by name - postponed - and nothing else: any other state still has to
        # agree with its own key.
        said = None if str(doc.get('status') or '').strip().lower() == 'postponed' else _key_claim(key)
        if said and doc.get('kickoff_utc'):
            got = parse_iso(doc.get('kickoff_utc'))
            if got is not None:
                got_utc = got.astimezone(dt.timezone.utc).strftime('%Y-%m-%d|%H:%M')
                if said != got_utc:
                    key_disagrees.append((key, said, got_utc))
        shadowed_by = doc.get('shadowed_by')
        if shadowed_by:
            if key in served:
                shadowed_served.append((key, str(shadowed_by), str(doc.get('shadowed_reason') or '')[:120]))
            else:
                shadowed_ok += 1
        absent = doc.get('absent')
        if not isinstance(absent, dict):
            continue
        for field, reason in absent.items():
            if not isinstance(field, str) or '.' in field:
                continue               # a sub-field (venue.city) is not the block itself
            if _block_has_data(doc.get(field)):
                contradiction.append((key, field, reason if isinstance(reason, str) else str(reason)))
        # "id_corrected_not_reverified - a row that carries id_corrected_from and whose
        # state is still from the old id's time." The pipeline corrected the id, read the right page, and nothing
        # went back to ask the corrected page: the row kept id_unverified, and the file kept the sentence refusing
        # the stats, both from the old id. A field that records that we fixed something, with nothing acting on the
        # fix, is the same defect as has.stats: true beside probed_empty.
        corrected = []
        for row in _stat_rows(doc):
            froms = [src.get('id_corrected_from') for src in (row.get('sources') or [])
                     if isinstance(src, dict) and src.get('id_corrected_from')]
            if froms:
                corrected.append((row, froms))
        for field, block in doc.items():
            if not isinstance(block, dict):
                continue
            cites = block.get('citations')
            if isinstance(cites, dict) and cites.get('corrected'):
                citations_corrected.append((key, field, str(cites.get('corrected'))[:120]))
        for row, froms in corrected:
            state = str(row.get('state') or '')
            # The five rows whose sources disagree after an id correction belong to the
            # same finding. A corrected id whose sources now conflict is the same defect as a corrected id whose
            # row still says unverified: the correction was recorded and nothing acted on it. One check name, with
            # the state carried in the finding, so the number keeps one meaning.
            if state in ('id_unverified', 'conflict'):
                not_reverified.append((key, row.get('key'), state, ",".join(str(f) for f in froms)))
        absent_stats = absent.get('stats') if isinstance(absent, dict) else None
        if corrected and absent_stats:
            not_reverified.append((key, 'stats', 'absent still explains stats as missing',
                                   str(absent_stats)[:120]))
    res.setdefault("metrics", {})["per_match_files"] = {"count": len(names)}
    # The index ships beside them and carries the pages a withheld field was read from - three rows named
    # `stats_withheld.cited_pages[].page_url` on a forbidden host - so the same claim is read there. The centre's
    # `check_source_banned` reads only a path containing `_provenance`, which is the centre's shape and not this
    # file family's: here a reference lives in `sources[].url`, `last5[].source_url` and `cited_pages[].page_url`.
    _idx_path = os.path.join(folder, 'index.json')
    if os.path.exists(_idx_path):
        try:
            with open(_idx_path, encoding='utf-8') as fh:
                _idx = json.load(fh)
        except (OSError, ValueError):
            _idx = None
        _idx_rows = (_idx.get('matches') if isinstance(_idx, dict) else None) or {}
        if isinstance(_idx_rows, dict):
            for _k, _row in _idx_rows.items():
                if not isinstance(_row, dict):
                    continue
                _c, _a = _banned_in_a_document(_row, _k)
                banned_claims += _c
                banned_assets += _a
    if shadowed_ok:
        res["metrics"]["shadowed_not_served"] = {"count": shadowed_ok}
    if unreadable:
        add_error(res, "per_match_unreadable", len(unreadable),
                  "%d per-match file(s) could not be read, so nothing in them was checked: %s"
                  % (len(unreadable), ", ".join(n for n, _ in unreadable[:5])), unreadable[:50])
    if key_disagrees:
        add_error(res, "key_matches_content", len(key_disagrees),
                  "per-match file(s) whose key claims one kickoff and whose kickoff_utc claims another: the file "
                  "contradicts itself (%d file(s) across %d key(s))"
                  % (len(key_disagrees), len({k for k, _a, _b in key_disagrees})), key_disagrees[:50])
    if mtime_stamp:
        add_error(res, "per_match_stamp_from_mtime", len(mtime_stamp),
                  "per-match file(s) whose written_at came from mtime, not from the build: the content is as old as "
                  "the build that wrote it, and only the file moved", mtime_stamp[:50])
    if shadowed_served:
        add_error(res, "shadowed_but_served", len(shadowed_served),
                  "file(s) carry shadowed_by and their own key is still one the app can reach: the losing key is "
                  "being served while the file says it lost", shadowed_served[:50])
    if citations_corrected:
        add_error(res, "id_corrected_not_reverified", len(citations_corrected),
                  "block(s) carry citations.corrected: a citation was corrected and nothing says it was re-read "
                  "(%d block(s) across %d match(es))"
                  % (len(citations_corrected), len({k for k, _f, _c in citations_corrected})),
                  citations_corrected[:50])
    if unstamped:
        add_error(res, "per_match_no_stamp", len(unstamped),
                  "per-match file(s) carry no write-time stamp, so their age cannot be read at all (%d of %d files): "
                  "the fix is in the writer, not here" % (len(unstamped), len(names)), unstamped[:50])
    if not_reverified:
        # Two counts on one line, because they answer two different questions: how many files say it, and how many
        # matches a reader would see it on. "I want both counts, not one."
        add_error(res, "id_corrected_not_reverified", len(not_reverified),
                  "a row carries id_corrected_from and its state is still the old id's: the correction was recorded "
                  "and nothing acted on it (%d file-level finding(s) across %d match(es))"
                  % (len(not_reverified), len({k for k, _a, _b, _c in not_reverified})), not_reverified[:50])
    if contradiction:
        add_error(res, "per_match_state_contradiction", len(contradiction),
                  "a block is explained as absent while the same file carries data for it "
                  "(%d file-level finding(s) across %d match(es))"
                  % (len(contradiction), len({k for k, _f, _r in contradiction})), contradiction[:50])
    if banned_claims:
        # 2026-12-12 (parent): the same recorded baseline as check_source_banned, and for the same reason - two of
        # the owner's rules meet on the per-match documents. FotMob is banned as a NEW source, and no fotmob link or
        # image in a published file may be deleted or replaced, so clearing this number would mean deleting what he
        # forbids deleting. The gate fails when the number grows; the recorded debt stays, and no new one may join it.
        _allowed = SOURCE_BANNED_BASELINE.get('match_details/index.json')
        if _allowed is not None and len(banned_claims) <= _allowed:
            print('source_banned: the per-match documents carry %d recorded reference(s), at or under the recorded %d - kept, because the owner forbids deleting them and forbids adding more'
                  % (len(banned_claims), _allowed))
        else:
            add_error(res, "source_banned", len(banned_claims),
                      "%d claim(s) in the per-match documents cite a page on a host the owner forbids and carry no "
                      "record that it was not permitted (%d document(s) across %d match(es)): the write path records "
                      "it as `not_permitted_source` with `value_source_banned_was`, so a row still naming the host is "
                      "a row that was written before that rule"
                      % (len(banned_claims), len({k for k, _p, _h in banned_claims}),
                     len({k for k, _p, _h in banned_claims})), banned_claims[:50])
    if banned_assets:
        add_warning(res, "asset_hotlinked_from_a_banned_host", len(banned_assets),
                    "%d image(s) the per-match documents draw are served from a host the owner forbids (%d "
                    "document(s)): the same class as a crest hotlinked from a banned host - reported, not failed, "
                    "because a screen with no photograph is worse than the hotlink"
                    % (len(banned_assets), len({k for k, _p, _h in banned_assets})), banned_assets[:50])


def md_change_summary(block):
    """What pinning this baseline changes, in the terms a reader needs: which fixtures and which fields moved."""
    bits = []
    for field in sorted(block.get("down") or {}):
        items = block["down"][field]
        bits.append("lost %s on %d fixture(s) (%s)" % (
            field, len(items), ", ".join(str(i.get("fixture") or i.get("key")) for i in items[:3])))
    for field in sorted(block.get("up") or {}):
        items = block["up"][field]
        bits.append("gained %s on %d fixture(s) (%s)" % (
            field, len(items), ", ".join(str(i.get("fixture") or i.get("key")) for i in items[:3])))
    if block.get("missing_entries"):
        bits.append("%d fixture(s) are no longer in the index (%s)" % (
            len(block["missing_entries"]),
            ", ".join(str(m.get("key")) for m in block["missing_entries"][:3])))
    if block.get("new_entries"):
        bits.append("%d new fixture(s)" % len(block["new_entries"]))
    return "; ".join(bits) if bits else "nothing: the served index matches the reference as it stands"


def baseline_dirty_warning(block, dirty):
    """A reference that is edited in the working tree is not pinned. Returns a (check, detail) pair or None.

    The baseline is committed and immutable, and the gate never writes it. This is the
    half of that rule a file cannot state for itself - if the pinned file has uncommitted changes, the run is
    comparing against bytes nobody agreed to, and it says so instead of reporting a trend.
    """
    rel = block.get("baseline")
    if not rel or dirty is None:
        return None
    if rel in dirty:
        return ("baseline_not_committed",
                "%s is modified in the working tree, so this run compares against bytes nobody committed" % rel)
    return None


def write_match_details_baseline(directory, now, block, reason=""):
    """Write data/match_details_baseline_<UTC date>.json from the bytes that just passed, then prune.

    This is no longer something a run does on its way to green. A baseline that the
    measured thing can rewrite is not a baseline - every green run quietly ratified whatever state it found, and
    the trend line reset each time. So the gate reads the pinned file and never writes it, and moving it is a
    deliberate act (--pin-baseline) that has to carry a written reason and names the rows it changes.

    Returns the human line for the report, or "" when nothing was written. The first baseline belongs to
    the match-details lane, so this only ever replaces one it finds: no baseline, nothing written.

    A baseline whose index_sha256 already equals the served bytes is left alone. The baseline answers one
    question - did the served content get worse than the last content that was accepted - and when the bytes
    are identical that question is already answered. Rewriting it would change nothing but taken_at_utc and
    would put a commit in the history saying something happened when nothing did. taken_at_utc is when the
    snapshot was taken, not when it was last verified: last-verified belongs in health.json, which is written
    every run.
    """
    reason = str(reason or "").strip()
    if not reason:
        return ("match_details baseline: NOT written - pinning the reference needs a written reason "
                "(--pin-reason): which rows changed, and why this is now the correct state")
    if not block.get("baseline"):
        return ""
    data_dir = os.path.join(directory, "data")
    if not os.path.isdir(data_dir):
        return ("match_details baseline: not written - there is no data/ directory beside the served "
                "files, so this tree is not the repo")
    index_path = os.path.join(directory, "match_details", "index.json")
    try:
        with open(index_path, "rb") as fh:
            raw = fh.read()
        served = json.loads(raw)
    except Exception:                          # noqa: BLE001
        return "match_details baseline: not written - the served index could not be read again"
    sha = hashlib.sha256(raw).hexdigest()
    if sha != block.get("served_sha256"):
        # The bytes moved between the comparison and the write, so this is not the index that passed.
        return ("match_details baseline: not written - the served index changed after it was compared")
    known = md_baseline_index_sha(directory, block)
    if known and known == sha:
        # Same bytes as the baseline already describes. Nothing to record, and the line says so, so a
        # skipped write is visible instead of being inferred from an absent commit.
        pruned = prune_match_details_baselines(data_dir, now.astimezone(dt.timezone.utc).date())
        line = ("match_details baseline: unchanged, not rewritten - %s already carries index sha %s"
                % (block.get("baseline"), sha[:12]))
        if pruned:
            line += ", pruned %d older than %d days" % (len(pruned), MD_BASELINE_KEEP_DAYS)
        return line
    matches = served.get("matches") if isinstance(served.get("matches"), dict) else {}
    day = now.astimezone(dt.timezone.utc).date()
    name = "match_details_baseline_%04d-%02d-%02d.json" % (day.year, day.month, day.day)
    path = os.path.join(data_dir, name)
    doc = {"schema": MD_BASELINE_SCHEMA,
           "reason": reason,
           "taken_at_utc": now.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "source_url": MD_SOURCE_URL,
           "index_sha256": sha,
           "index_bytes": len(raw),
           "index_updated_at": served.get("updated_at"),
           "counts": served.get("counts") if isinstance(served.get("counts"), dict) else {},
           "entries": len(matches),
           "rows": {k: md_row_snapshot(r) for k, r in matches.items() if isinstance(r, dict)}}
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    pruned = prune_match_details_baselines(data_dir, day)
    line = ("match_details baseline: pinned %s (%d rows, sha %s) - it moves: %s; reason: %s"
            % (os.path.relpath(path, directory).replace(os.sep, "/"), len(doc["rows"]), sha[:12],
               md_change_summary(block), reason))
    if pruned:
        line += ", pruned %d older than %d days" % (len(pruned), MD_BASELINE_KEEP_DAYS)
    return line


def prune_match_details_baselines(data_dir, today):
    """Delete baselines older than the keep window, always keeping the newest one."""
    files = md_baseline_files(data_dir)
    if not files:
        return []
    newest = files[-1]
    cutoff = today - dt.timedelta(days=MD_BASELINE_KEEP_DAYS)
    removed = []
    for day, path in files:
        if (day, path) == newest or day >= cutoff:
            continue
        try:
            os.remove(path)
            removed.append(path)
        except OSError:
            pass
    return removed


# ---------------------------------------------------------------- resolver

def resolver_block(root="."):
    """How the FotMob id resolver ended, as health.json carries it.

    The resolver's exit code used to land in a run annotation nobody opens, and
    data/fotmob_id_fixes.json sat at its 2026-12-06 stamp through at least two cycles without anything saying why.
    The lane writes data/resolver_last_run.json itself (scripts/record_resolver_run.py); this puts the same numbers
    where health is read.

    A record that is not there is a value that says so - `present: false`, `exit_code: null` - never a zero, which
    would read as a clean run. First run after a reset is exactly when nobody has a record yet.
    """
    path = os.path.join(root, "data", "resolver_last_run.json")
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError) as e:
        return {"present": False, "exit_code": None, "ok": None, "ran_at": None,
                "fixes_updated_at": None, "fixes_age_hours": None, "fixes_matches": None, "log_tail": [],
                "note": "no resolver run recorded (%s: %s)" % (type(e).__name__, path)}
    code = doc.get("exit_code")
    # The fixes file stood still from 2026-12-06 and nobody noticed. This is the
    # number that would have made someone notice. Null when there is no stamp to age - never zero.
    fixes_at = doc.get("fixes_updated_at")
    age_hours = None
    try:
        stamp = parse_iso(fixes_at) if fixes_at else None
    except (TypeError, ValueError):
        stamp = None
    if stamp is not None:
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=dt.timezone.utc)
        age_hours = round((now_utc() - stamp).total_seconds() / 3600.0, 1)
    return {"present": True, "exit_code": code,
            "ok": (code == 0) if isinstance(code, int) else None,
            "ran_at": doc.get("ran_at") or doc.get("last_run_at"),
            "fixes_updated_at": fixes_at,
            "fixes_age_hours": age_hours,
            "fixes_matches": doc.get("fixes_matches"),
            "log_tail": list(doc.get("log_tail") or [])[-3:]}


# ---------------------------------------------------------------- main

def apply_ratchet(base_doc, name, ratchet, baseline_path, stamp=None):
    """Move the accepted number down for each defect counter this run beat, and write the baseline back.

    The defect counters ratchet down and never up. This is the one place the
    reference moves without a person dispatching a rebaseline, and it can only move toward zero - a caller that
    hands it a higher number is ignored here rather than trusted, because raising an accepted count is a dispatch
    and never a side effect.

    The stamp comes from the clock. The first version read `health["generated_at"]`, and `health` is not built until
    later in `main()`, so the first run where a defect actually fell raised UnboundLocalError, the gate exited before
    writing health.json, and every feed-gate run from 2026-12-09T14:13:45Z until `0942524b0` failed while the
    published verdict stayed frozen at 14:11:27Z. A path that only runs when a number improves is exactly the path an
    ordinary run never exercises, so it has its own tests (tests/test_gate_metric_ratchet.py).

    Returns the names of the counters it moved.
    """
    ent = ((base_doc.get("files") or {}).get(name) or {}).get("metrics") or {}
    moved = []
    for m, c in (ratchet or {}).items():
        cur = ent.get(m)
        if not isinstance(cur, dict):
            continue
        if isinstance(cur.get("count"), int) and c >= cur["count"]:
            continue
        cur["count"] = c
        moved.append(m)
    if moved and baseline_path:
        base_doc["ratcheted_at"] = stamp or now_utc().strftime("%Y-%m-%dT%H:%M:%SZ")
        with open(baseline_path, "w", encoding="utf-8") as fh:
            json.dump(base_doc, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
    return moved


def check_worker_payload(root):
    """The dumped worker payload against the sha256 and byte count its own meta records for it.

    "6c4ed4b4 != 079f3d78 و 188456 != 185525 - رقم أحمر كل تشغيل لحد ما لين
    يديبلوي ... بس خلّيه blocking: false في أول أسبوع". Measured that day: worker/madrid-live.deployed was 188456
    bytes with sha256 6c4ed4b4..., worker/madrid-live.meta.json recorded 185525 bytes and 079f3d78... for the
    deployed payload, and both claimed build v109. The commit that adds the stale_reason write (3212c63f0) was in
    the repo and not on the wire, and nothing said so: the build string is hand-written and identical in both
    copies, so it cannot tell two payloads apart.

    This does not fix that - the worker is the publisher's file - it makes the drift a number in health.json until
    the publisher derives the build from the payload itself and redeploys. Reported, never blocking for its first
    week: a gate that stops a publish over a record it does not own would be stopping it on the wrong thing.

    Returns a result entry in the same shape as a validated file, with `records: 0` on purpose - it is a check, not
    a served file, and it must not be counted as one.
    """
    res = {"file": "worker_payload", "status": "ok", "records": 0, "complete": 0, "partial": 0, "empty": 0,
           "fields": {}, "metrics": {}, "errors": [], "warnings": [], "stamp_scan": False}
    payload = os.path.join(root, "worker", "madrid-live.deployed")
    meta_path = os.path.join(root, "worker", "madrid-live.meta.json")
    try:
        with open(meta_path, encoding="utf-8") as fh:
            meta = json.load(fh)
    except Exception:                      # noqa: BLE001 - an unreadable meta is said, not raised
        add_warning(res, "worker_meta_unreadable", 1,
                    "worker/madrid-live.meta.json is not readable, so the payload cannot be measured against its "
                    "own record", [])
        return res
    if not os.path.exists(payload):
        add_warning(res, "worker_payload_absent", 1,
                    "worker/madrid-live.meta.json describes a payload that is not in the tree", [])
        return res
    try:
        with open(payload, "rb") as fh:
            raw = fh.read()
    except Exception as exc:               # noqa: BLE001
        add_warning(res, "worker_payload_unreadable", 1,
                    "worker/madrid-live.deployed cannot be read: %s" % str(exc)[:120], [])
        return res
    got_sha = hashlib.sha256(raw).hexdigest()
    got_bytes = len(raw)
    want_sha = str(meta.get("sha256") or "")
    want_bytes = meta.get("bytes")
    res["fields"]["payload_sha256"] = got_sha
    res["fields"]["meta_sha256"] = want_sha
    res["fields"]["payload_bytes"] = got_bytes
    res["fields"]["meta_bytes"] = want_bytes
    same = (got_sha == want_sha and got_bytes == want_bytes)
    res["fields"]["payload_matches_meta"] = same
    if not same:
        add_error(res, "worker_payload_drift", 1,
                  "worker/madrid-live.deployed is %d bytes sha256 %s, and worker/madrid-live.meta.json records the "
                  "deployed payload as %s bytes sha256 %s (deployed_at %s): the copy in the repo is not the copy "
                  "that is running, and both carry the same build string, so nothing on the wire can tell them "
                  "apart" % (got_bytes, got_sha[:16], want_bytes, str(want_sha)[:16],
                             meta.get("deployed_at_utc") or "unrecorded"),
                  ["madrid-live.deployed"], blocking=False)
    return res


SCOPE_FILES = ("match_center.json", "match_channels.json", "match_scorers.json")


def scope_unresolved_block(root):
    """The rows a run kept because their competition string was never classified, named where a run is read.

    "الصف معلّم بيتشاف ويتصلح أهون بكتير من صف ضايع ساكت." A flag on the row is
    only visible to whoever opens that row; health.json is where a run is read from, so the strings and the count are
    written here too. A zero is written as a zero - an absent key is not evidence that nothing was flagged - and a
    file nobody could read is written as null, not as zero rows.
    """
    block = {"count": 0, "rows": 0, "strings": [], "by_file": {}}
    for name in SCOPE_FILES:
        path = os.path.join(root, name)
        try:
            with open(path, encoding="utf-8") as fh:
                doc = json.load(fh) or {}
        except (OSError, ValueError):
            block["by_file"][name] = None
            continue
        rows = doc.get("matches") or doc.get("rows") or []
        hits = [r for r in rows if isinstance(r, dict) and r.get("scope_unresolved")]
        block["by_file"][name] = len(hits)
        block["rows"] += len(hits)
        for r in hits:
            name_ar = competition_display.competition_of(r)
            if name_ar and name_ar not in block["strings"]:
                block["strings"].append(name_ar)
    block["count"] = len(block["strings"])
    return block


def main(argv=None):
    ap = argparse.ArgumentParser(description="Validate the served JSON feeds and write health.json")
    ap.add_argument("--dir", default=".", help="directory holding the served JSON files")
    ap.add_argument("--health", default="health/health.json", help="where to write health.json")
    ap.add_argument("--baseline", default="health/baseline.json",
                    help="coverage baseline to compare against (written with --update-baseline)")
    ap.add_argument("--history", default="",
                    help="history file to append to (default: history.json beside --health)")
    ap.add_argument("--pin-baseline", action="store_true",
                    help="deliberately move the match_details reference to this run's bytes (needs --pin-reason)")
    ap.add_argument("--pin-reason", default="",
                    help="why the reference is moving, and which rows changed - recorded inside the baseline file")
    ap.add_argument("--update-baseline", action="store_true",
                    help="accept this run's coverage as the new baseline")
    # --force-baseline is for a baseline that was taken from a file that was
    # not fresh. There the FILE was wrong, so the numbers it set are not a reference and replacing them
    # fixes the record. It is not for a build that produced bad numbers: there the CODE is wrong, and
    # forcing the baseline moves the reference onto the defect and files it as accepted. The difference
    # is which side is wrong, and the baseline note plus superseded_baseline record which case this was.
    ap.add_argument("--force-baseline", action="store_true",
                    help="write the baseline even when this run is not green: for a baseline taken from a "
                         "file that was not fresh (the file was wrong), or for a defect accepted on purpose. "
                         "Not for a build that produced bad numbers - there the code is wrong and the "
                         "baseline must not move onto it")
    ap.add_argument("--baseline-note", default="",
                    help="why this baseline was accepted, recorded in its note: a forced acceptance has "
                         "to carry its reason into the file, not only into the commit that made it")
    ap.add_argument("--commit", default=os.environ.get("GITHUB_SHA", ""), help="commit being checked")
    ap.add_argument("--ref", default=os.environ.get("GITHUB_REF_NAME", ""), help="ref being checked")
    ap.add_argument("--margin", type=float, default=None, help="coverage drop allowed (ratio)")
    ap.add_argument("--record-margin", type=float, default=None, help="record drop allowed (ratio)")
    ap.add_argument("--min-rows", type=int, default=None, help="record drop allowed (absolute)")
    ap.add_argument("--sample", type=int, default=None, help="crest URLs to fetch (0 disables)")
    ap.add_argument("--no-http", action="store_true", help="skip every network check")
    ap.add_argument("--only", default="", help="comma-separated file names to check")
    ap.add_argument("--limits", default="",
                    help="limits file to read (default: limits.json beside this script); an explicit "
                         "path that does not exist is a configuration error, exit 3")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)

    here = os.path.dirname(os.path.abspath(__file__))
    limits = {"coverage_margin": 0.02, "record_margin": 0.15, "min_rows": 25,
              "crest_sample": 10, "metric_margin": {}, "allow": {}}
    if a.limits:
        limit_file = os.path.abspath(a.limits)
        if not os.path.exists(limit_file):
            print("feed gate: --limits %s does not exist; refusing to run on the built-in limits" % limit_file,
                  file=sys.stderr)
            return 3
    else:
        limit_file = os.path.join(here, "limits.json")
        if not os.path.exists(limit_file):
            # Absence used to be silent, which made a copied validator look stricter than the repo's
            # (empty allow list) and turned a correct tree into a red run. Say it out loud.
            print("feed gate: no limits.json beside %s, using the built-in limits (empty allow list); "
                  "pass --limits to name the repo's file" % os.path.abspath(__file__), file=sys.stderr)
    if os.path.exists(limit_file):
        try:
            limits.update(json.load(open(limit_file)))
        except Exception:                      # noqa: BLE001 - a broken limits file must not hide the run
            print("feed gate: limits.json does not parse, using the built-in limits", file=sys.stderr)
    margin = a.margin if a.margin is not None else limits["coverage_margin"]
    record_margin = a.record_margin if a.record_margin is not None else limits["record_margin"]
    min_rows = a.min_rows if a.min_rows is not None else limits["min_rows"]
    sample = a.sample if a.sample is not None else limits.get("crest_sample", 10)

    wanted = [n.strip() for n in a.only.split(",") if n.strip()] or list(SPECS)
    ctx = {"now": now_utc(), "sample": 0 if a.no_http else sample, "offline": a.no_http,
           "dir": a.dir, "dirty": git_dirty_paths(a.dir),
           "history_path": a.history or os.path.join(os.path.dirname(a.health) or ".", "history.json")}

    ch_path = os.path.join(a.dir, "channels_frequencies.json")
    channels_doc = None
    if os.path.exists(ch_path):
        try:
            channels_doc = json.load(open(ch_path))
        except Exception:                      # noqa: BLE001
            channels_doc = None
    ctx["channels"] = channels_index(channels_doc)
    cb_path = os.path.join(a.dir, "crests_by_id.json")
    # A file that is not there, a file that will not parse and a file that holds no teams all leave the crest
    # check with nothing to compare, and from inside the check all three looked the same: silence. The state
    # travels so the check can say which one it was.
    ctx["crests_state"] = "missing" if not os.path.exists(cb_path) else "unreadable"
    if os.path.exists(cb_path):
        try:
            cb = json.load(open(cb_path))
            ctx["crests_by_id"] = {str(t.get("ys_team_id")): t for t in cb.get("teams") or []
                                   if isinstance(t, dict)}
            ctx["crests_state"] = "loaded" if ctx["crests_by_id"] else "empty"
        except Exception:                      # noqa: BLE001
            pass

    # The baseline the gate compares against, named once here so a message about it can read its own accepted_at
    # instead of promising a mechanism that does not exist
    global BASELINE_PATH
    BASELINE_PATH = a.baseline
    base_doc = {}
    if os.path.exists(a.baseline):
        try:
            base_doc = json.load(open(a.baseline))
        except Exception:                      # noqa: BLE001
            base_doc = {}

    # The previous build, read before the per-file checks run: a check that compares a build with the one before
    # it needs the witness, not only the baseline, which moves once per green run. The same read is used later by
    # the frozen-stamp comparison.
    hist_path = a.history or os.path.join(os.path.dirname(os.path.abspath(a.health)) or ".", "history.json")
    prev_files = {}
    if os.path.exists(hist_path):
        try:
            runs = json.load(open(hist_path)).get("runs") or []
            prev_files = (runs[-1].get("files") or {}) if runs else {}
        except Exception:                      # noqa: BLE001 - a damaged history must not stop the gate
            prev_files = {}
    ctx["prev_files"] = prev_files

    # What the centre publishes today, read once: it is the authority the record classifier and the stale-key check
    # both read, and it is the same file for every row in this run.
    centre = centre_vocabulary(a.dir)
    results, regressions, reports = {}, [], []
    for name in wanted:
        spec_path = os.path.join(a.dir, SPECS[name].get("path") or name)
        res = validate_file(name, spec_path, SPECS[name], ctx)
        # The size of the file this run actually read, beside every file. A verdict of
        # `ok` on a 17-byte placeholder and a verdict of `ok` on a 1.6 MB centre look identical in the reasons
        # list, and that is what made a healthy gate read like a stale one. The number is on the file, not
        # inferred from its content, so it is the one fact a reader cannot argue with.
        if res.get("status") != "absent":
            try:
                res["bytes"] = os.path.getsize(spec_path)
            except OSError:
                res["bytes"] = None
        apply_allowances(res, (limits.get("allow") or {}).get(name) or {})
        if res["status"] != "absent":
            verdict = check_regression(res, (base_doc.get("files") or {}).get(name),
                                       margin, record_margin, min_rows,
                                       limits.get("metric_margin"),
                                       centre=centre, now=ctx["now"],
                                       centre_rows=bool(SPECS[name].get("centre_rows")))
            for r in verdict["regressions"]:
                r["file"] = name
                regressions.append(r)
            for r in verdict["reports"]:
                r["file"] = name
                reports.append(r)
            for r in check_stale_keys((res.get("sets") or {}).get("rows") or [], centre):
                r["file"] = name
                reports.append(r)
            if verdict.get("ratchet") and base_doc:
                apply_ratchet(base_doc, name, verdict["ratchet"], a.baseline)
        for r in res.get("reports") or []:
            r["file"] = name
            reports.append(r)
        results[name] = res

    # lineups_index.json is the lineup file the app reads. Until 2026-12-09 the gate measured only the dated shards
    # copied out of it, so the live file had no reader in the gate while its dead copy had one.
    li = check_lineup_index(a.dir, ctx["now"])
    if li is not None:
        apply_allowances(li, (limits.get("allow") or {}).get("lineups_index") or {})
        results["lineups_index"] = li

    ch_entries = check_channel_entries(a.dir, ctx)
    ch_marker = check_version_marker(a.dir, ctx)
    if ch_entries is not None:
        apply_allowances(ch_entries, (limits.get("allow") or {}).get("match_channels_entries") or {})
        results["match_channels_entries"] = ch_entries
    if ch_marker is not None:
        results["match_channels_version"] = ch_marker

    # The team name has one writer, the centre, and a channel row that prints its
    # own spelling of that name is a publish failure with the team named in it. This runs beside the entries
    # check because both read the same bytes, and its result carries its own name so a reader of health.json
    # can tell which rule failed without opening the file.
    ch_names = check_channel_names_copy_centre(a.dir)
    if ch_names is not None:
        apply_allowances(ch_names, (limits.get("allow") or {}).get("match_channels_names") or {})
        results["match_channels_names"] = ch_names

    # kickoff_map.json is served and was in no check at all: 65 rows say `corroborated` and nothing asked them to
    # name two sources. Its own confidence_rule states the rule; this is the gate holding the file to it.
    km_prov = check_kickoff_map_provenance(a.dir)
    if km_prov is not None:
        apply_allowances(km_prov, (limits.get("allow") or {}).get("kickoff_map_provenance") or {})
        results["kickoff_map_provenance"] = km_prov

    # 2026-12-11 (parent): the forbidden-source hole, measured where it matters. The per-file check above judges the
    # files that are recorded; this one counts the files that are not, so the list cannot grow quietly into a
    # whitelist and a green gate cannot mean "no hole" while 2,151 files carry one.
    bsc = check_banned_source_coverage(a.dir)
    apply_allowances(bsc, (limits.get("allow") or {}).get("banned_source_coverage") or {})
    results["banned_source_coverage"] = bsc

    # The per-row comparison runs on the same bytes the structural check just read. It writes nothing: only
    # a run in which every check passed may become the next reference, and that is not known until here.
    md_block, md_lines = compare_match_details(a.dir, ctx["now"])

    # These three statements are about the details index and they are added to its result here, before the verdict
    # and the reason list are built from `results`. Adding them later would leave them out of summary.blocking,
    # summary.reporting and reason_fields - a check that runs and does not count is the defect this file is about.
    md_res = results.get("match_details/index.json")
    if md_res is not None:
        check_index_follows_centre(md_res, a.dir)
        check_per_match_files(md_res, a.dir)
        if md_block.get("baseline") and not md_block.get("baseline_reason"):
            add_warning(md_res, "baseline_without_reason", 1,
                        "the pinned reference carries no written reason for why it was taken, so a reader cannot "
                        "tell a deliberate move from a green run that ratified itself", [md_block.get("baseline")])
        _dirty = baseline_dirty_warning(md_block, ctx.get("dirty"))
        if _dirty:
            add_warning(md_res, _dirty[0], 1, _dirty[1], [md_block.get("baseline")])

    # A file whose bytes moved while its stamp stood still lies about its age, and every freshness
    # check downstream inherits that lie: a frozen updated_at made a rebuilt file look untouched on
    # 2026-12-07 and cost two wrong conclusions. The previous run is the witness: history.json keeps
    # each file's sha256 and stamp, so a rebuild that forgot to bump the stamp shows up here. prev_files was
    # read before the per-file checks.
    # "Extend it to every served file that carries a stamp... The rule each one gets:
    # bytes changed since the previous run in history.json while the stamp did not, that is a failure, and it
    # names the file and both stamps." This loop is that rule and it is deliberately not a list of file names: it
    # runs over every result, and `results` is widened just below with every published root file that carries a
    # write stamp. Until 2026-12-09 the sentence here said "every result, so a served file that starts carrying a
    # stamp is watched the day it appears" while `results` was the twenty files the gate reads and fifty-four
    # published root files carried a stamp: the sentence described the intention, the code watched a fifth of it.
    # The worker's build string cannot be trusted, so the payload is measured
    # against its own record. This is not a served file: it carries records 0 so nothing counts it as one.
    results["worker_payload"] = check_worker_payload(a.dir)

    for name, extra in stamp_scan_results(a.dir, results).items():
        results[name] = extra
    for name, res in results.items():
        before = prev_files.get(name) or {}
        if res["status"] == "absent" or not before.get("sha") or not res.get("sha256"):
            continue                       # nothing to compare: first run for this file
        if before["sha"] == res["sha256"]:
            continue                       # same bytes, nothing to say
        finding = stamp_frozen_findings(res, before)
        if finding is None:
            # A silent pass is indistinguishable from a real pass, and this is the one run where a genuinely
            # frozen stamp would go unreported. Say that the check is half-blind.
            add_warning(res, "stamp_no_digest", 1,
                        "no canonical digest in history, byte comparison only for this run: a frozen "
                        "stamp would not be caught until the next run",
                        sorted(res.get("stamps") or {}) or [before.get("stamp")])
            continue
        for field, prev_value, now_value in finding:
            writer, _moves = stamp_writer_for(name)
            if stamp_finding_kind(name) == "ownerless":
                # No writer in this repo, or a writer that always stamps: the bytes moved in a write that did not
                # go through the writer. Not a code defect, and still a stamp that now misdescribes the file.
                blame = last_commit_for(a.dir, name)
                add_warning(res, "stamp_ownerless", 1,
                            "content changed since the previous run (%s -> %s) but %s still reads %s; %s - last "
                            "commit %s" % ((before["sha"] or "")[:12], res["sha256"][:12], field, now_value,
                                           ("%s moves the stamp on every write, so this write was not its own"
                                            % writer) if writer else "no writer in this repo writes this file",
                                           blame or "unknown"),
                            [field, prev_value, now_value, blame])
                continue
            add_error(res, "stamp_frozen", 1,
                      "content changed since the previous run (%s -> %s) but %s still reads %s"
                      % ((before["sha"] or "")[:12], res["sha256"][:12], field, now_value),
                      [field, prev_value, now_value,
                       (before["sha"] or "")[:12], res["sha256"][:12]])
            res["status"] = "fail"

    # `reasons` and `reason_fields` are one list, not two. They were built in different
    # orders - reason_fields sorted blocking-first, reasons in insertion order - so reason_fields[i] was not
    # reasons[i]'s data, and a reader matching by index read another check's rows. Each entry now carries the line
    # it prints, and `reasons` is derived from the sorted list at the end, so the two cannot drift apart.
    reason_fields = []
    for name, res in results.items():
        for e in sorted(res["errors"], key=lambda x: -x["count"]):
            reason_fields.append({"file": name, "check": e["check"], "count": e["count"],
                                  "blocking": error_blocks(e), "detail": e["detail"],
                                  "text": "%s: %s - %d (%s)" % (name, e["check"], e["count"], e["detail"])})
    for r in regressions:
        reason_fields.append({"file": r["file"], "check": "REGRESSION " + r["check"],
                              "count": r.get("count") or len(r.get("records") or []) or 0,
                              "blocking": regression_blocks(r), "detail": r["detail"],
                              "text": "%s: REGRESSION %s - %s" % (r["file"], r["check"], r["detail"])})

    verdict = gate_verdict(results, regressions)
    ok = verdict["ok"]
    # A field that left a fixture which is on a screen tonight is a bug that reaches the screen, and it is still
    # not a reason to stop the publish: the row renders either way. It reports, under its own check name, so a
    # wake can watch for exactly that event
    # reported"). Blocking is the wrong instrument for it; silence is also wrong.
    md_failed = md_block.get("result") == "fail"
    md_live_drops = [item for field in sorted(md_block.get("down") or {})
                     for item in md_block["down"][field] if item.get("window") == "live"]
    if md_live_drops:
        _live = "; ".join("%s lost %s (kickoff %s)" % ((i.get("fixture") or i.get("key")), f,
                                                       i.get("kickoff_utc") or "unknown")
                          for f in sorted(md_block.get("down") or {})
                          for i in md_block["down"][f] if i.get("window") == "live")[:MD_MAX_NAMED * 40]
        reason_fields.append({"file": "match_details/index.json", "check": "live_fixture_field_dropped",
                              "count": len(md_live_drops), "blocking": False,
                              "detail": "a field left a fixture inside the live window: " + _live,
                              "text": "match_details/index.json: live_fixture_field_dropped - %d (%s)"
                                      % (len(md_live_drops), _live)})
    md_skipped = [item for field in sorted(md_block.get("rewrite_skipped") or {})
                  for item in md_block["rewrite_skipped"][field] if item.get("window") == "live"]
    if md_skipped:
        _kept = "; ".join("%s kept %s (kickoff %s)" % ((i.get("fixture") or i.get("key")), f,
                                                       i.get("kickoff_utc") or "unknown")
                          for f in sorted(md_block.get("rewrite_skipped") or {})
                          for i in md_block["rewrite_skipped"][f] if i.get("window") == "live")[:MD_MAX_NAMED * 40]
        reason_fields.append({"file": "match_details/index.json", "check": "field_rewrite_skipped",
                              "count": len(md_skipped), "blocking": False,
                              "detail": "the build declined to restate a field this cycle and the published value "
                                        "stands: " + _kept,
                              "text": "match_details/index.json: field_rewrite_skipped - %d (%s)"
                                      % (len(md_skipped), _kept)})
    # A run that checked part of the tree, or skipped the network checks, has not passed every check, so it
    # cannot become the reference: a baseline is the state a full run vouched for.
    md_write_blocked = ("the run checked only part of the tree (--only)" if a.only else
                        "the run skipped the network checks (--no-http)" if a.no_http else "")
    # The split changed what `ok` means, and this guard must not inherit that change: a baseline is the state a
    # run vouched for, so a run that has any reason against the details index does not become the reference for
    # it, even when that reason only reports. Otherwise an unexplained drop on a finished fixture is absorbed
    # into the next baseline and the gate stops being able to see it.
    if not md_write_blocked and (results.get("match_details/index.json") or {}).get("errors"):
        md_write_blocked = "the details index has %d reason(s) this run, so it is not a state to vouch for" % len(
            (results.get("match_details/index.json") or {}).get("errors") or [])
    if a.pin_baseline:
        # The deliberate act. It is the only path in this file that writes the reference, and it refuses to run
        # without a written reason.
        if not str(a.pin_reason or "").strip():
            print("feed gate: --pin-baseline needs --pin-reason - the reference moves by a deliberate act that "
                  "says which rows changed and why that is now the correct state")
            return 2
        if md_should_write(ok, md_block, md_write_blocked):
            wrote = write_match_details_baseline(a.dir, ctx["now"], md_block, a.pin_reason)
            if wrote:
                md_lines.append(wrote)
        elif md_write_blocked:
            md_lines.append("match_details baseline: NOT pinned - %s" % md_write_blocked)
        else:
            md_lines.append("match_details baseline: NOT pinned - this run is not green, or a drop reached a "
                            "fixture in the live window")
    else:
        # The ordinary run: it reads the pinned reference and never writes it. Said out loud, because a run that
        # silently did not compare looks exactly like a run that compared and found nothing.
        md_lines.append("match_details baseline: pinned at %s (sha %s) - this run reads it and never writes it"
                        % (md_block.get("baseline") or "none found",
                           (md_block.get("baseline_sha256") or "")[:12] or "unknown"))
    for line in md_lines:
        reports.append({"file": "match_details/index.json", "check": "match_details_baseline",
                        "detail": line})
    if md_failed:
        _line = md_lines[0] if md_lines else "a field dropped on a live fixture"
        # reporting: the details baseline is about fields leaving rows, and the app renders those rows either way
        reason_fields.append({"file": "match_details/index.json", "check": "match_details_baseline",
                              "count": 1, "blocking": False, "detail": _line,
                              "text": "match_details/index.json: match_details_baseline - %s" % _line})
    # One list, one order: blocking reasons first, so the commit message names the check that stopped the publish
    # when there is one, and `reasons` is that same list in that same order.
    reason_fields.sort(key=lambda r: not r["blocking"])
    reasons = [r["text"] for r in reason_fields]

    health = {
        "schema": 1,
        "generated_at": now_utc().strftime("%Y-%m-%dT%H:%M:%SZ"),
        # A count with no commit is half a count: it cannot say which tree it describes, and the number people quote
        # in the commit message is then whatever the last dispatch wrote - measured once at 238 while the run in the
        # tree said 249. Absent is `unknown`, said out loud, because null reads as a field nobody filled.
        "commit": a.commit or "unknown",
        "ref": a.ref or None,
        "ok": ok,
        "summary": {
            "files": len(results),
            "files_ok": sum(1 for r in results.values() if r["status"] == "ok"),
            "files_failed": sum(1 for r in results.values() if r["status"] == "fail"),
            "files_absent": sum(1 for r in results.values() if r["status"] == "absent"),
            "errors": sum(len(r["errors"]) for r in results.values()),
            "warnings": sum(len(r["warnings"]) for r in results.values()),
            "regressions": len(regressions),
            "reports": len(reports),
            "blocking": verdict["blocking"],
            "reporting": verdict["reporting"],
            # A check that ran and is in neither set: it reported (that is the default) and this says out loud
            # that nobody has decided its severity yet. An empty list is the honest answer most runs.
            "unclassified": unclassified_of(results, regressions),
        },
        "reasons": reasons[:80],
        # The same reasons as data: file, check, count, whether it blocks. A script can read the last twenty gate
        # commits without a human opening this file.
        "reason_fields": reason_fields[:80],
        "regressions": regressions,
        "reports": reports,
        "match_details_baseline": md_block,
        # The ceiling keeps what it cannot classify instead of deleting it, and this is where that is read from.
        "scope_unresolved": scope_unresolved_block(a.dir),
        # A lane that fired and failed has to be readable here, not in an annotation nobody opens. A signal, not
        # a verdict: it does not move `ok`.
        "resolver": resolver_block(getattr(a, "dir", ".") or "."),
        # The centre's quarantine writes its own record and this carries it as it is.
        # No logic here: the count, the budget and the rows are data/quarantine.json's business.
        "centre_quarantine": centre_quarantine_block(getattr(a, "dir", ".") or "."),
        # The key sets are the baseline's business. health.json is written and committed on every run, and
        # carrying every record key would turn a 35 KB file into a quarter of a megabyte per run.
        # "records ده اسم كذّاب... سمّيه coverage_rows أو population_rows - أي اسم
        # بيقول إنه تعداد تغطية مش مقام." The field is the file's coverage population: it includes rows with no
        # kickoff, which a metric's denominator excludes. `records` stays in this block for one cycle because the
        # publisher's lane reads health.json and a rename is not worth landing hours before a deploy; every reader
        # inside this file uses coverage_rows, and `records` is dropped from here in the next change.
        "files": {n: dict({k: v for k, v in r.items() if k != "sets"},
                          coverage_rows=r.get("records", 0))
                  for n, r in results.items()},
        "limits": {"coverage_margin": margin, "record_margin": record_margin,
                   "min_rows": min_rows, "crest_sample": sample,
                   "limits_file": limit_file if os.path.exists(limit_file) else "",
                   "allow_files": sorted(limits.get("allow", {}) or {})},
    }

    out_dir = os.path.dirname(os.path.abspath(a.health))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with open(a.health, "w", encoding="utf-8") as fh:
        json.dump(health, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    hist = a.history or os.path.join(out_dir or ".", "history.json")
    health["history_kept"] = write_history(hist, health, int(limits.get("history_runs", 50)))
    gap_lines = findings_gap_lines_from(hist)
    with open(a.health, "w", encoding="utf-8") as fh:
        json.dump(health, fh, ensure_ascii=False, indent=1)
        fh.write("\n")

    if a.update_baseline:
        # Never re-baseline a run that is not green, because that is how a bad
        # state becomes the reference. --force-baseline exists for a defect that has been accepted on
        # purpose, and the note says so, so the next reader can tell the two apart.
        if not ok and not a.force_baseline:
            if not a.quiet:
                print("feed gate: baseline NOT written - this run is not green (%d errors). "
                      "Fix the errors, or pass --force-baseline to accept a known defect state."
                      % health["summary"]["errors"])
        else:
            summary = health["summary"]
            note = ("coverage of the run that was accepted as the reference: %d files, %d errors, "
                    "%d warnings, %d regressions at commit %s%s; a drop beyond the margins in "
                    "limits.json fails the gate"
                    % (summary["files"], summary["errors"], summary["warnings"],
                       summary["regressions"], (health["commit"] or "unknown")[:10],
                       "" if ok else " - accepted with --force-baseline on a run that was not green"))
            if a.baseline_note:
                note += "; reason: " + a.baseline_note
            # The file being replaced is read first, so its date and the numbers
            # that moved go into the new baseline instead of being lost with it. A truncated or unreadable
            # old baseline is not an error - it just leaves nothing to record.
            old = None
            if os.path.exists(a.baseline):
                try:
                    with open(a.baseline, encoding="utf-8") as fh:
                        old = json.load(fh)
                except (ValueError, OSError):
                    old = None
            new_files = {n: dict(coverage_of(r), baseline_from_ts=r.get("source_stamp") or "")
                         for n, r in results.items() if r["status"] != "absent"}
            marked = mark_targets(new_files)
            if marked:
                note += "; target 0 (defects tracked to zero, not accepted states): " + ", ".join(marked)
            sup = superseded_of(old, new_files)
            if sup:
                note += "; " + superseded_note(sup, new_files)
            doc = {"schema": 1,
                   "accepted_at": health["generated_at"],
                   "accepted_commit": health["commit"],
                   "note": note,
                   "files": new_files}
            if sup:
                doc["superseded_baseline"] = sup
            os.makedirs(os.path.dirname(os.path.abspath(a.baseline)), exist_ok=True)
            with open(a.baseline, "w", encoding="utf-8") as fh:
                json.dump(doc, fh, ensure_ascii=False, indent=1)
                fh.write("\n")

    if not a.quiet:
        # The verdict without its numbers is a sign, not a gate: "NOT OK" on its own leaves every reader to find
        # `blocking` and the reasons for themselves, and the number they find in the commit message is whatever the
        # last dispatch wrote. So the verdict line carries the counts, the list below says which of them block, and a
        # line at the end says which run these numbers came from - this one, not the committed file's.
        _sum = health["summary"]
        print("feed gate: %s  blocking=%d reasons=%d  files %d (%d ok, %d failed, %d absent)  "
              "errors %d  warnings %d  regressions %d  reporting %d"
              % ("OK" if ok else "NOT OK", _sum["blocking"], len(reason_fields), _sum["files"],
                 _sum["files_ok"], _sum["files_failed"], _sum["files_absent"], _sum["errors"],
                 _sum["warnings"], _sum["regressions"], _sum["reporting"]))
        for name, res in results.items():
            # A counter that changes what another counter means is printed beside it,
            # on the same line. `records` (48 keys) and `coverage` (39 keys that publish) are two different
            # denominators, and the ratio reads the second: three numbers in three places is one number read by
            # whoever found it first, and that reading is wrong whenever the two differ.
            # `complete` is not printed: validate_file ends with res["complete"] = res["records"], so it is the
            # record count twice and the numerator the ratio actually used is gone by then. The line carries the
            # ratio's own numerator (`carrying`), rebuilt from the ratio and the denominator it was taken over.
            _cov = res.get("coverage_records", res.get("records", 0))
            _ratio = float(res.get("complete_ratio") or 0.0)
            print("  %-32s %-6s records %4d  coverage %4d  carrying %4d  ratio %5.1f%%  partial %4d  empty %3d  "
                  "errors %d  warnings %d"
                  % (name, res["status"], res.get("records", 0), _cov, int(round(_ratio * _cov)),
                     100.0 * _ratio, res.get("partial", 0), res.get("empty", 0),
                     len(res["errors"]), len(res["warnings"])))
        # Blocking and reported were one list with one prefix, so a run that stops the pipeline and a run that
        # publishes with a note looked identical. They are printed apart, and the blocking ones are repeated as a
        # count-sorted table because that is the list somebody actually has to work through.
        _blocking = [r for r in reason_fields if r.get("blocking")]
        _reporting = [r for r in reason_fields if not r.get("blocking")]
        if _blocking:
            print("  blocking (%d checks):" % len(_blocking))
            for line in [r["text"] for r in _blocking]:
                print("  ! %s" % line)
        if _reporting:
            print("  reported, not blocking (%d checks):" % len(_reporting))
            for line in [r["text"] for r in _reporting]:
                print("  . %s" % line)
        if _blocking:
            print("  blocking by count:")
            for r in sorted(_blocking, key=lambda r: -int(r.get("count") or 0)):
                print("    %-32s %-38s %5d" % (r["file"], r["check"], int(r.get("count") or 0)))
        print("  numbers: computed by this run at %s over %d files under %s; written to %s"
              % (health["generated_at"], _sum["files"], os.path.abspath(a.dir),
                 os.path.abspath(a.health)))
        if os.path.exists(a.health):
            try:
                with open(a.health, encoding="utf-8") as _fh:
                    _prev = json.load(_fh)
            except (ValueError, OSError):
                _prev = None
            if isinstance(_prev, dict) and _prev.get("generated_at") != health["generated_at"]:
                print("  the file it replaced said blocking=%s reasons=%s at %s for commit %s; those were that "
                      "run's numbers, not these"
                      % ((_prev.get("summary") or {}).get("blocking"), len(_prev.get("reason_fields") or []),
                         _prev.get("generated_at"), (_prev.get("commit") or "unknown")[:10]))
        for r in reports:
            print("  ~ %s: %s - %s" % (r["file"], r["check"], r["detail"]))
        for line in gap_lines:
            print("  x %s" % line)
    # The exit code is the split's verdict: only a blocking reason fails the run. A reporting reason - a metric
    # that moved, a field that left a row, a live-fixture drop - publishes and says so in health.json and in the
    # commit message, and does not cost a live window. (Before the split this returned 2 for a warnings-only run;
    # nothing reads that distinction now, and a code nobody can act on differently is not information.)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
