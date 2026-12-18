#!/usr/bin/env python3
"""Regenerates state.json from the real bytes of every published *.json (except state.json).
Usage: make_state.py            rewrite state.json
       make_state.py --check    exit 1 if state.json does not match the files on disk
       make_state.py --check --owned news.json
                                the same check, scoped to the files this caller writes: a disagreement in a
                                file another lane owns is printed and does not fail this caller's publish
Row count = length of the file's main collection (see MAIN). A file with no known collection is an error,
so a new data file cannot be published without being counted."""
import hashlib, json, os, sys, glob, subprocess

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import feed_stamp  # noqa: E402

import re
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAIN = {
    "sources.json": "sources",
    # 2026-12-12: prayer_times.json published today arrived with no row collection, so make_state put it in the
    # fallback group and counted none of its rows. Its rows are `days`.
    "prayer_times.json": "days",
    "competition_ids_canonical_map.json": "competitions", "competition_standings_dedup.json": "competitions",
    # tables lane 2026-12-08: the cup panels (scorers, assists and the path for the competitions where a league table
    # was never the panel) and the config that says which panel each of them gets. The rendered file is built on main
    # by the tables workflow and never carried in from a branch, so its updated_at is the minute it read its source.
    "cup_panels_rendered.json": "panels", "cup_panels.json": "competitions",
    "ys_match_page.json": "pages",  # file -> (path of the collection, kind)
    "ds_cards.json": "matches", "ds_history.json": "days", "ds_tables.json": "matches", "frequencies.json": "rows",
    "leagues.json": "leagues", "match_channels.json": "matches", "match_live.json": "rows", "match_scorers.json": "rows", "sat_feeds.json": "matches",
    "combined_table_supplement.json": "fixtures",  # builder input: fixtures the served table does not carry (retired list is the record)
    "match_team_numbers.json": "matches",  # per-fixture season row + last five meetings (team-numbers lane, 2026-12-07)
    "favorites_fixtures.json": "matches", "waaz.json": "scholars", "match_center.json": "matches", "match_stats.json": "matches", "match_table.json": "tables", "match_h2h.json": "fixtures", "ys_lineups.json": "rows", "ys_lineups_history.json": "rows", "ys_names.json": "teams", "team_crests.json": "teams", "pair_overlay_v4_delta.json": "rows", "pair_overlay_v6_state.json": "rows", "pair_overlay_v10_sources.json": "rows", "pair_overlay.json": "rows", "match_events.json": "matches", "match_satellite.json": "matches", "schedule_merge_dec4_7.json": "matches", "league_scorers.json": "competitions", "league_scorers_ar.json": "competitions", "league_scorers_eg.json": "competitions", "team_stats.json": "matches", "cycle_stamp.json": "cycle_at", "live_ticks.json": "matches", "kickoff_map.json": "matches", "match_alerts.json": "alerts", "cycle_decisions.json": "cycles",
    "team_country.json": "teams", "competition_country.json": "competitions",
    "crests_by_id.json": "teams",  # 2026-12-06: make_state --check failed on it and blocked every lane that runs make_state
    "team_canon.json": "teams",  # the team identity table behind the canon key (2026-12-06)
    "crests_extra.json": "teams",  # crests build_crests_extra.py proved by exact FotMob identity (2026-12-06)
    "channel_ys_layer.json": "matches",
    "fixture_layer.json": "rows",  # the matcher lane's forward-walk layer, merged into match_channels by fixture_layer_merge.py (2026-12-07)  # ysscores channel/commentator layer, applied into match_channels.json (2026-12-06)
    "satellites.json": "satellites",
    "sat_frequencies.json": "transponders",
    "channel_sat_map.json": "channels",
    "mobile_channels.json": "platforms",
    "channel_alias_ar.json": "aliases",
    "match_satellite_verified.json": "matches",
    "channels_frequencies.json": "channels",
    "news.json": "items",  # home-screen news ticker from the owner's Telegram channels (2026-12-07)
    "channel_merge_log.json": "changes",  # per-run source health + change list for the channel merge (2026-12-06); collection is the change list, so the count is real
    "league_scorers_eg.json": "competitions",  # Egyptian scorers lane (colleague, 2026-12-06): without this the state build fails for everyone
    "league_table_map.json": "competitions",
    "player_names_ar.json": "names",  # Latin -> Arabic player names, 365scores ids (2026-12-06)
    # match_details/index.json lives under match_details/ (served by path, not at the root), so it is not a root
    # file for this table; kept here so a later move back to the root cannot land unregistered
    "expected_lineups.json": "fixtures",  # predicted-XI source for the lineup shards (365scores lane, 2026-12-07)
    "lineups_index.json": "matches",  # per-match lineup files under lineups/ (match-details lane, 2026-12-06)
    # 2026-12-13: a predicted XI per fixture, computed from our own confirmed XIs (predicted-XI lane).
    # The collection is the fixture list, so its count is the feed's match count and a fixture cannot go uncounted.
    "predicted_lineups_history.json": "matches",
    "team_blocks_index.json": "teams",  # per-team block files under team_blocks/ (match-details lane, 2026-12-06)

    "competition_standings.json": "competitions",  # per-competition standings incl. group tables (2026-12-06)
    "competition_scorers.json": "competitions",  # per-competition scorers + assists, Arabic first (2026-12-06)
  # table link layer (colleague lane, 2026-12-06): without this the state build fails
    "team_name_map.json": "resolved",  # team name -> id layer (colleague lane, 2026-12-06)
    "ys_365_crosswalk.json": "pairs",  # 365scores<->ys crosswalk (colleague lane, 2026-12-06): it blocked the
    # channels cycle at 04:35Z before it was registered, the third root file to stall the publish that way
    # the combined table and its family-only rows (one run, one pair) were root files MAIN did not know, so
    # make_state put them in the fallback group and wrote no rows for them while a stale shas entry survived
    "family_only_rows.json": "rows",
    # 2026-12-17 (parent 10:12 Cairo): the root files this table never knew about, registered by what they carry.
    # A file with rows names its own biggest list; a file that is a state or a key map names a real key and why,
    # because registered-with-a-collection and never-registered are a decision and a forgetting.
    "manifest.json": "state",  # a root list: the list is its own collection, handled in entry()
    "match_center.slim.json": "matches",  # 880 matches, the slim projection
    "match_goals.json": "goals",  # 629 goals, keyed by fixture
    # 2026-12-17 (parent 10:10 Cairo): match_cards.json was published with no row collection registered, so every
    # branch run of this check exited "no row collection known for match_cards.json" and PR #16 could not go green for
    # a reason that had nothing to do with its diff. Its cards are the rows.
    "match_cards.json": "cards",  # the family-only rows the same run writes; registered with it so they cannot drift
}
# Files the app does not read and no lane writes: kept in the repo, out of the state manifest
# (parent 2026-12-06 00:56Z: "امسحها من state.json بس متحذفش الملفات"). They are the old generation's
# leftovers; a manifest that still lists them reports a freshness that means nothing.
SKIP = {
    # 2026-12-10: combined_match_table.json left the root for data/. No launcher reads it and no workflow builds
    # it; its record is scripts/served_readers_evidence.json, where the decision to keep it in the tree and stop
    # serving it is written down.
    "combined_match_table.json",
    "ds_cards.json", "ds_tables.json", "ds_history.json", "pair_overlay.json",
    "pair_overlay_v4_delta.json", "pair_overlay_v6_state.json", "pair_overlay_v10_sources.json",
    "ys_lineups_history.json",
    # 2026-12-11 (parent): the publisher writes manifest.json from `ls -1 *.json` in the tree it is about to commit
    # and it excludes itself (scripts/file_manifest_guard.py); the worker never serves it
    # (scripts/check_served_matches_committed.py REPO_ONLY says so by name). A root json MAIN does not know falls
    # into the fallback group, so it was listed under a lane that does not write it and its rows were not counted -
    # a report about the wrong writer, which is worse than no row. An index of the commit is not served data, and a
    # freshness row for it would only repeat the publish minute.
    "manifest.json",
}
# Every instant a file may report for itself, in read order: a stamp first, then a field that describes the write,
# then a source read time. The list is not kept here - a file that reports one of these under a name this module
# did not know was read as having no stamp at all.
from stamp_fields import REPORTED_TIME_FIELDS as STAMPS

# The branch names this check treats as the published line. A branch is someone's work in progress, so an
# unregistered root file is a hard stop there and a warning here - and the difference is decided by this tuple, not
# by a string literal in the middle of `fallback_entry`. Owner 2026-12-15 (parent 17:57): reproducing this check
# locally on a detached HEAD or a branch called `repro_main` exited 1 with "no row collection known", while a clean
# checkout of `main` exited 0 on the same tree. Two diagnoses were sent on that difference before it was found, so
# the names live here, once, where the next reader can see what the check is comparing against.
MAIN_BRANCHES = ('main', 'master')


def branch():
    """The branch the check runs on. A branch is someone's work in progress; main is the published line."""
    b = os.environ.get("GITHUB_REF_NAME") or os.environ.get("GITHUB_HEAD_REF") or ""
    if not b:
        try:
            b = subprocess.run(["git", "-C", ROOT, "rev-parse", "--abbrev-ref", "HEAD"],
                               capture_output=True, text=True).stdout.strip()
        except Exception:
            b = ""
    return b or "unknown"


def lane_of(name):
    """Which lane added the file: the tail of the commit that first added it, plus that commit."""
    try:
        out = subprocess.run(["git", "-C", ROOT, "log", "--diff-filter=A", "--format=%h\x09%s", "--", name],
                             capture_output=True, text=True).stdout.strip().splitlines()
    except Exception:
        out = []
    if not out:
        return "unknown lane (no commit adds this file yet)"
    sha, _, msg = out[-1].partition("\t")
    lane = msg.split(" - ")[-1] if " - " in msg else msg
    return "%s (added in %s)" % (lane.strip(), sha.strip())


def content_sha(raw, doc=None):
    """The sha256 of what the file says, not of the clock it says it at.

    2026-12-11: this table recorded the raw bytes' sha256, and `match_satellite_verified.json` carries its own
    `generated_at` and `write_attempt.at`. Three derivations on one tree, 2.2s apart, gave three different raw shas
    (f966768b / 689207c9 / 995c39af) and one identical body sha (d159b9a2) - so `--check` could never pass for that
    file, and every lane that runs it went red. The definition used here is the repo's own: `feed_stamp.body()`,
    "the document without its version markers: what the marker is supposed to describe". A file that carries no
    stamp fields keeps the raw sha, so nothing else in this table changes meaning.
    """
    if doc is None:
        try:
            doc = json.loads(raw)
        except (ValueError, TypeError):
            doc = None
    if isinstance(doc, dict):
        body = feed_stamp.body(doc)
        if body != doc:
            return hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    return hashlib.sha256(raw).hexdigest()


def fallback_entry(name, raw, prev):
    """An unregistered root file: warn loudly and count it in the FALLBACK group instead of blocking every lane.

    Owner 2026-12-06 07:14Z: three runs were lost tonight because one lane added a root JSON that MAIN did not know,
    and this check exits for every lane that runs it. The guard is right; its blast radius was not. On main the file
    lands in the fallback group with a warning that names the file and the lane, so it gets registered properly
    instead of quietly living there. On a branch it still fails hard, because that is where it should be caught.
    """
    br = branch()
    if br not in MAIN_BRANCHES:
        sys.exit("no row collection known for %s (branch %s): add it to MAIN" % (name, br))
    lane = lane_of(name)
    print("WARNING unregistered root file %s (lane: %s) LANDED IN THE FALLBACK GROUP - no row collection is known "
          "for it, so its rows are not counted. Register it in MAIN." % (name, lane))
    sha = content_sha(raw)
    old = prev.get(name, {})
    stamp = old.get("updated_at") if old.get("sha256") == sha else None
    if stamp is None:
        import datetime
        stamp = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"sha256": sha, "updated_at": stamp, "rows": None, "group": "fallback", "lane": lane}


def entry(name, prev):
    p = os.path.join(ROOT, name)
    raw = open(p, "rb").read()
    d = json.loads(raw)
    key = MAIN.get(name)
    if isinstance(d, list):
        # 2026-12-17 (parent 10:14 Cairo): a root file that IS a list carries its rows at the top level, so the list
        # is its own collection and its length is the row count. This is a case declared in the code, not an exception
        # in the table: a file handled here is understood, and a file nobody registered is forgotten.
        old = prev.get(name, {})
        sha = content_sha(raw, d)
        stamp = old.get("updated_at") if old.get("sha256") == sha else None
        if stamp is None:
            import datetime
            stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        return {"sha256": sha, "updated_at": stamp, "rows": len(d), "group": "main", "lane": lane_of(name)}
    if key == "cycle_at":
        # a stamp file carries no rows: it is one cycle, and its own stamp is what it reports
        return {"sha256": content_sha(raw, d), "updated_at": d.get("cycle_at"), "rows": 1,
                "group": "main"}
    if key is None or key not in d:
        # strict on a branch, a loud fallback on main: the strict exit is right, but it
        # stopped every lane tonight when one lane added a file MAIN did not know yet. The warning names the file
        # and the lane and says it landed in the fallback group, so it gets registered instead of quietly living there.
        return fallback_entry(name, raw, prev)
    rows = len(d[key])
    stamp = next((d[k] for k in STAMPS if isinstance(d.get(k), str)), None)
    if isinstance(stamp, str) and not stamp.endswith("Z"):
        # one stamp format across the state file: UTC with a Z, never a local offset
        try:
            import datetime
            dt = datetime.datetime.fromisoformat(stamp)
            if dt.tzinfo is not None:
                stamp = dt.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            pass
    old = prev.get(name, {})
    if stamp is None:
        # no stamp inside the file: keep the old time while the bytes are unchanged, else now
        stamp = old.get("updated_at") if old.get("sha256") == content_sha(raw, d) else None
    if stamp is None:
        import datetime
        stamp = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"sha256": content_sha(raw, d), "updated_at": stamp, "rows": rows, "group": "main"}

def carry_lane(out, old):
    """Keep the mirror lane's kickoff counts across a rebuild (owner 2026-12-09, 15:50).

    Every lane rebuilds state.json, and the four counts are measured by live_from_lane.py alone. A rebuild that
    dropped them would erase the measurement minutes after it was written. The object carries its own `run_at`, so a
    copy carried by another lane's rebuild says when it was measured instead of passing for fresh.
    """
    lane = old.get('lane')
    if isinstance(lane, dict):
        carried = dict(lane)
        # run_at is when the counts were measured; carried_at is when a rebuild first copied that measurement into this
        # file. Two times, not a boolean: make_state runs seconds after live_from_lane
        # in the same run, so a `carried: true` flag would be set on a fresh read too and would lie the other way. Only
        # the distance between the two times is honest.
        if not carried.get('carried_at'):
            import datetime
            carried['carried_at'] = datetime.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')
        out['lane'] = carried
    return out


def build():
    sp = os.path.join(ROOT, "state.json")
    old = json.load(open(sp)) if os.path.exists(sp) else {}
    prev = old.get("files", {})
    names = sorted(os.path.basename(f) for f in glob.glob(os.path.join(ROOT, "*.json"))
                   if os.path.basename(f) != "state.json" and os.path.basename(f) not in SKIP)
    files = {n: entry(n, prev) for n in names}
    out = {"schema": 1, "version": 1, "generated_at": old.get("generated_at"),
           "conflicts": old.get("conflicts", []), "files": files}
    return carry_lane(out, old)

def owned_paths(argv):
    """The paths a `--check` is scoped to, or None when the caller named none.

    2026-12-11: the news lane's publish step ran `--check` over every file in the manifest, so a file another lane
    owns and had not republished stopped it before `git push`: six runs in a row failed at that step and the strip
    sat frozen at 23:28:47Z while news.json itself was ready to publish. A lane answers for the files it writes.
    `--owned` names those files; a drift anywhere else is printed and does not stop this lane.
    """
    for i, a in enumerate(argv):
        if a == "--owned" and i + 1 < len(argv):
            return {p.strip() for p in argv[i + 1].split(",") if p.strip()}
    return None


if __name__ == "__main__":
    # The satellite layer is derived from channels_frequencies.json and then checked against it on every build
    #. This runs before state.json is built, not after, because state.json records the sha256 of
    # match_satellite_verified.json: a derive that ran after the hash would leave state.json one build stale and turn
    # every --check red. A derive or a check that fails stops the build here rather than publishing a disagreement.
    import subprocess
    # the derive below is a cross-lane republish - it rebuilds the satellite lane's file
    # from channels_frequencies.json because state.json records that file's sha256 and a stale copy would turn every
    # other lane's --check red. That backstop stays. What it must not be is silent: when it changes another lane's
    # file, the log says so, because a lane quietly republishing somebody else's output is a fact worth reading.
    def _sha256(path):
        import hashlib
        try:
            with open(path, "rb") as fh:
                return hashlib.sha256(fh.read()).hexdigest()
        except OSError:
            return None
    sat_path = os.path.join(ROOT, "match_satellite_verified.json")
    sat_before = _sha256(sat_path)
    # 2026-12-18 (parent 07:37 EET, run 50232344867): `--check` is a question, and a question that writes is a
    # question that changes its own answer. That run ran `make_state.py` (derive, then state.json), then
    # `make_state.py --check`, which ran the derive AGAIN - the derive stamps `generated_at` on every pass, so
    # `match_satellite_verified.json`'s sha256 moved between the two calls and the check failed with
    # `state.json does not match the files: match_satellite_verified.json`, `line 202 exited 1`, and the centre did
    # not publish. The derive and the canon guard belong to the writing pass only.
    if "--check" not in sys.argv:
        # 2026-12-12 (parent): the satellite guard is separated from the guards that stop the build. It judges channel
        # rows, and every lane calls make_state - so its failure was stopping match_live and match_center as well, and the
        # live feed published nothing for five hours while matches were being played. It runs here, it prints, and it is
        # recorded; it does not decide whether the matches publish. Its own rows are refused and stamped by the derive
        # step that writes match_satellite_verified.json, which is where a stale witness belongs.
        _sat_guard = [sys.executable, os.path.join(ROOT, "scripts", "check_match_satellite.py"),
                      os.path.join(ROOT, "match_satellite_verified.json"),
                      os.path.join(ROOT, "channels_frequencies.json")]
        _sg = subprocess.run(_sat_guard, capture_output=True, text=True)
        satellite_guard = 'CLEAN' if _sg.returncode == 0 else 'DRIFT'
        if _sg.returncode != 0:
            tail = ((_sg.stdout or '') + (_sg.stderr or '')).strip().splitlines()
            print('satellite guard: DRIFT - channel rows only, the build continues')
            for _line in tail[-6:]:
                print('  ' + _line)
        for cmd in ([sys.executable, os.path.join(ROOT, "scripts", "derive_match_satellite.py"),
                     "--matches", os.path.join(ROOT, "match_channels.json"),
                     "--frequencies", os.path.join(ROOT, "channels_frequencies.json"),
                     "--channel-map", os.path.join(ROOT, "data", "channel_id_map.json"),
                     # 2026-12-11 (parent): the channels pass's per-match answer replaces what the derive builds for
                     # the fixtures it covers. This is the call every lane makes - the centre, the lineups and the stats
                     # lane all rebuild this file - so the feed is passed here or a lane that rebuilds without it
                     # silently drops the pass's channels and its witnesses on the next run.
                     "--feed", os.path.join(ROOT, "pipeline", "channels_freq_feed.json"),
                     "--out", os.path.join(ROOT, "match_satellite_verified.json")],

                    # The canon table and the alias table must not contradict each other: one club on
                    # two ids, two clubs on one id, or a merge that dropped the Arabic name of the club it merged. The
                    # merge fix keeps the name, so this refuses only a genuine contradiction, and a contradiction is
                    # worth stopping the build for rather than reporting on a dashboard.
                    [sys.executable, os.path.join(ROOT, "scripts", "canon_writer_guard.py")]):
            r = subprocess.run(cmd, capture_output=True, text=True)
            if r.returncode != 0:
                sys.stderr.write(((r.stdout or "") + (r.stderr or ""))[-2000:])
                print("build refused: %s failed, nothing written" % os.path.basename(cmd[1]))
                sys.exit(1)
    sat_after = _sha256(sat_path)
    if "--check" not in sys.argv and sat_before != sat_after and sat_after is not None:
        print("CROSS-LANE REPUBLISH match_satellite_verified.json - channels_frequencies.json moved and the "
              "satellite lane has not republished")
    new = build()
    sp = os.path.join(ROOT, "state.json")
    old = json.load(open(sp)) if os.path.exists(sp) else {}
    if "--check" in sys.argv:
        bad = [n for n in sorted(set(new["files"]) | set(old.get("files", {})))
               if new["files"].get(n, {}).get("sha256") != old.get("files", {}).get(n, {}).get("sha256")
               or new["files"].get(n, {}).get("rows") != old.get("files", {}).get(n, {}).get("rows")]
        # A caller that names its own files answers for those files only. The disagreement is still printed - a
        # file drifting on main is worth reading - it just cannot stop this lane's publish.
        owned = owned_paths(sys.argv)
        if owned is not None:
            outside = [n for n in bad if n not in owned]
            bad = [n for n in bad if n in owned]
            if outside:
                print("state drift outside this lane, not a publish blocker: " + ", ".join(outside))
        if bad:
            print("state.json does not match the files: " + ", ".join(bad)); sys.exit(1)
        print("state.json matches %d files" % len(new["files"])); sys.exit(0)
    import datetime
    changed = new["files"] != old.get("files") or old.get("version") != 1
    if changed:
        new["generated_at"] = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    open(sp, "w").write(json.dumps(new, ensure_ascii=False, indent=1) + "\n")
    print("state.json written for %d files" % len(new["files"]))

