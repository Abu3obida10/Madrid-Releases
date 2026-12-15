#!/usr/bin/env python3
"""Make cycle_stamp.json's lane stamps come from the files those lanes published.

A lane stamp is a claim about when that lane last produced data. The only thing that cannot lie about
it is the file itself, so this sets each lane's last_run_at from its own file's freshness stamp and
never from a report or a trigger.

Rules:
  - a lane stamp only moves forward: the file's stamp replaces it when the file is newer,
  - lanes with no known file, or with cadence_min null, are left exactly as they are,
  - cycle_at is raised to the newest lane stamp if it is behind it, never lowered,
  - nothing else in the file is touched.

Reset rule (2026-12-06, approved): a lane stamp may never be later than the freshness stamp of the file it
names. When it is, it is reset to the file's own time and the old and new values are written to the
commit message file, so the history says why a number went backwards. cycle_at may never be later than
the newest lane stamp it covers.

--check changes nothing and exits 2 if cycle_stamp.json carries a time later than the files it names.

A stamp more than AHEAD_DEFECT_MIN minutes ahead of its file is marked a DEFECT: it is still reset, but
the commit message carries a DEFECT section and the run annotates it, because a quiet correction would
hide a producer that keeps writing a time it did not earn.

Exit 0 when nothing changed, 1 when the file was rewritten, so a caller can commit only when there is
something to commit. When it rewrites, the commit message is written to /tmp/stamp_commit_msg.txt.
Exit 3 when the only thing found was a producer flag (a lane file whose content moved without its own
time moving): nothing to rewrite, and the flag is written to /tmp/stamp_flags.txt for the caller.

Why (2026-12-05): ys_lineups.json was published at 06:20:31Z while lanes.lineups.last_run_at stayed
at 04:16:52Z, so the published stamp claimed a two-hour lane outage that did not happen.
"""
import hashlib
import json
import re
import os
import subprocess
import sys
import traceback
from datetime import datetime, timezone

# Lanes this script may move FORWARD to their file's own time. All four now: main's one-lane-at-a-time
# instruction is spent (01:02 Dec 6), and stats was the last hold-out. It was left out while its file had
# not moved since 2026-12-04, which made the stamp read as a dead lane; refresh-stats rebuilt the file at
# 2026-12-05T22:56:29Z, so the stamp must follow it like any other lane. The reset rule applies to every
# lane regardless of this set.
ENABLED = {"lineups", "scores", "channels", "stats", "kickoff"}
MSG_PATH = "/tmp/stamp_commit_msg.txt"
DEFECT_PATH = "/tmp/stamp_defects.txt"
FLAG_PATH = "/tmp/stamp_flags.txt"

# Mirror of the DEFECT rule (main, 00:59 Dec 6): a lane file whose content changed but whose
# own time did not move is a producer writing content without stamping it. It makes a lane
# look quiet when it was not, which is how match_channels.json came to claim 22:14 while its
# rows had changed at 22:47. Flag only: the number is the file's to give, so this never
# rewrites it.

# A stamp more than this far ahead of the file it names is not a small drift to correct quietly: it is a
# defect in whatever wrote the stamp, and main asked to be told about it (2026-12-06). The correction
# still lands (a wrong stamp is worse than a corrected one), but the commit message and the run say
# DEFECT, and this agent reports it instead of letting the history show a silent rewrite.
AHEAD_DEFECT_MIN = 5

def newest_lineups():
    """The file the lineups lane actually publishes today.

    The lane moved to dated snapshots (lineups_YYYYMMDD.json, stamped with updated_at and generated_at);
    ys_lineups.json stayed behind as a rolling window whose only stamp is generated_utc. LANE_FILES pointed
    at it, own_time() found no generated_at/updated_at in it, and the rule "a lane with no known file is left
    exactly as it is" froze lanes.lineups at 2026-12-05T22:14:01Z for two days while the lane was publishing
    a fresh file every day (owner, 2026-12-08 01:47Z).

    2026-12-11 (parent): ys_lineups.json was deleted on 2026-12-09 and this function kept naming it as the
    fallback, so every cycle-stamp run exited 2 - "a lane it tracks has no file" - while the lane was in fact
    publishing expected_lineups.json. The fallback is that file now. A file named here must be one a lane
    writes today: naming a deleted file does not keep a lane visible, it makes the whole workflow red.
    """
    best = None
    try:
        names = os.listdir(".")
    except OSError:
        names = []
    for name in names:
        m = re.match(r"lineups_(\d{8})\.json$", name)
        if m and (best is None or m.group(1) > best[0]):
            best = (m.group(1), name)
    return best[1] if best else "expected_lineups.json"


LANE_FILES = {
    # 2026-12-15 (parent 18:49 Cairo): the generation clock is read first. `updated_at` is a write stamp, and on
    # match_live.json it has been frozen at 12:18:57Z since that minute while every row inside the file was read
    # seconds ago - a lane stamped from it records a dead instant as its own. Where a file carries generated_utc or
    # generated_at, that is when its content was made; updated_at is only the fallback for a file that has neither.
    "lineups": (newest_lineups(), ("generated_utc", "generated_at", "updated_at")),
    "scores": ("match_live.json", ("generated_utc", "generated_at", "updated_at")),
    "channels": ("match_channels.json", ("generated_utc", "generated_at", "updated_at")),
    "stats": ("match_stats.json", ("generated_utc", "generated_at", "updated_at")),
    # kickoff_map.json carries generated_at today; the schedule owner is adding updated_at so it uses the
    # same key as every other lane (main, 01:02 Dec 6). Until that lands the second field is the fallback,
    # and every change line names the field it read so the history shows when the fallback stops being used.
    "kickoff": ("kickoff_map.json", ("generated_utc", "generated_at", "updated_at")),
}
LANE_ALIASES = {"kickoff_map": "kickoff"}

# 2026-12-12 (parent): a lane's own clock is the field the lane itself writes, not the newest time in its file.
# match_stats.json carries updated_at, but the kickoff-reread lane writes that field too: commit b6a2b8006 at
# 12:38:10Z set updated_at to 12:37:07Z while refresh-stats had last published at 10:42:48Z, and this script
# stamped the stats lane at 12:37:07Z - the time another lane wrote. build_match_stats.py sets last_read_at on
# every run, so that field is the stats lane's own clock. LANE_FILES keeps the old fields as fallbacks: a file
# that carries no last_read_at is stamped exactly as before.
LANE_OWN_FIELD = {
    "stats": "last_read_at",
}

# The lanes whose stamp is being moved onto their own clock, with the reason written into the entry beside the
# number. A correction moves the published stamp BACKWARDS once, so it must not read as a regression: the entry
# carries corrected_from, and the run says CORRECTED instead of DEFECT.
SOURCE_CORRECTIONS = {
    "stats": "match_stats.json.updated_at is written by the kickoff-reread lane as well, so it is not the stats "
             "lane's clock; last_read_at is",
}

# A lane's declared cadence is a property of the job that produces it, never a default. Main, 01:29 Dec 6:
# kickoff_map.json is moving to an hourly GitHub Action at :17, so its cadence is 60 - 15 or 30 would declare
# a cadence the job does not keep, which is the same lie as a stamp that moves without its content.
CADENCE_MIN = {"lineups": 30, "scores": 30, "channels": 30, "stats": 30, "kickoff": 60}

# Lanes that must not carry a stamp at all. A freshness number derived from something this script cannot
# see (a local overlay mtime) is the same class of lie as a stamp that runs ahead of its file, so the lane
# is removed rather than kept on trust. Do not re-add one without a published file that carries its time.
DROP_LANES = {
    "commentators": "its output lands in match_channels.json's pairs, so that file's own stamp covers it",
}


def ts(v):
    if not isinstance(v, str) or not v.strip():
        return None
    try:
        d = datetime.fromisoformat(v.strip().replace("Z", "+00:00"))
    except Exception:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.timestamp()


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def own_time(path, fields, prefer=None):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return None
    if prefer:
        t = ts(data.get(prefer))
        if t is not None:
            return t, prefer
    best = None
    best_field = None
    for fld in fields:
        t = ts(data.get(fld))
        if t is not None and (best is None or t > best):
            best = t
            best_field = fld
    return best, best_field


def span(seconds):
    m = int(round(seconds / 60.0))
    if m < 90:
        return "%dm" % m
    return "%dh%02dm" % (m // 60, m % 60)


TS_KEYS = ("updated_at", "generated_at", "built_at", "read_at", "read_at_utc", "generated_utc",
           "cycle_at", "cycle_epoch")


def payload_digest(data):
    """Hash of everything in a lane file except the times it uses to describe itself."""
    if not isinstance(data, dict):
        return None
    keep = {k: v for k, v in data.items()
            if k not in TS_KEYS and not str(k).endswith("_at") and not str(k).endswith("_utc")}
    blob = json.dumps(keep, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def previous_version(path):
    """The file as it was in the commit before this one. None when there is no history to read."""
    try:
        r = subprocess.run(["git", "show", "HEAD^:%s" % path], capture_output=True, text=True, timeout=20)
        if r.returncode != 0:
            return None
        return json.loads(r.stdout)
    except Exception:
        return None


def producer_flags(lanes):
    """Lanes whose content moved in this commit while their own time did not."""
    out = []
    for lane, (path, fields) in LANE_FILES.items():
        if not isinstance(lanes.get(lane), dict):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                cur = json.load(f)
        except Exception:
            continue
        prev = previous_version(path)
        if prev is None:
            continue
        if payload_digest(cur) == payload_digest(prev):
            continue
        now_t = max([t for t in (ts(cur.get(f)) for f in fields) if t is not None], default=None)
        prev_t = max([t for t in (ts(prev.get(f)) for f in fields) if t is not None], default=None)
        if now_t is None:
            out.append("%s | %s | content changed and the file carries no own time at all" % (lane, path))
        elif prev_t is not None and now_t < prev_t - 1:
            out.append("%s | %s | content changed in this commit and its own time moved BACKWARDS (%s -> %s), so the lane looks older than its content"
                       % (lane, path, iso(prev_t), iso(now_t)))
        elif prev_t is not None and now_t <= prev_t + 1:
            out.append("%s | %s | content changed in this commit but its own time did not move (still %s)"
                       % (lane, path, iso(now_t)))
    return out


def load():
    try:
        with open("cycle_stamp.json", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        print("stamp_cycle: cannot read cycle_stamp.json: %s" % e)
        return None


def violations(cyc):
    """Stamps later than the file they describe, and cycle_at later than every lane stamp."""
    out = []
    lanes = cyc.get("lanes") or {}
    stamps = []
    for lane, (path, fields) in LANE_FILES.items():
        entry = lanes.get(lane)
        if not isinstance(entry, dict) or entry.get("cadence_min") in (None, 0):
            continue
        cur = ts(entry.get("last_run_at"))
        if cur is not None:
            stamps.append(cur)
        got = own_time(path, fields, LANE_OWN_FIELD.get(lane))
        if got is None:
            # The file this lane names is not there: `lineups` named ys_lineups.json after it was deleted on
            # 2026-12-09 and the lane stayed in this list. A missing file is not a comparison that can be made,
            # and unpacking None here took the whole
            # cycle-stamp workflow down from 07:35Z, which froze cycle_stamp.json and with it the marker the worker
            # publishes. The lane is named instead of crashing, so the stale entry is visible rather than fatal.
            print('NO-OWN-FILE | %s | LANE_FILES names %s, which is not in the tree: the lane publishes '
                  'a different file now, so its stamp cannot be compared' % (lane, path))
            continue
        own, _field = got
        if own is not None and cur is not None and cur > own + 1:
            out.append((lane, iso(cur), iso(own), path))
    ca = ts(cyc.get("cycle_at"))
    if stamps and ca is not None and ca > max(stamps) + 1:
        out.append(("cycle_at", iso(ca), iso(max(stamps)), "newest lane stamp"))
    return out


def main():
    cyc = load()
    if cyc is None:
        return 0
    if "--check" in sys.argv:
        bad = violations(cyc)
        for lane, cur, own, path in bad:
            print("STAMP-LATER-THAN-FILE | %s | stamp %s is later than %s (%s)" % (lane, cur, own, path))
        return 2 if bad else 0
    # Cleared here, not at the top: the workflow runs --check in a later step of the same job, and that
    # invocation must not delete the flag file the stamp step wrote.
    for _p in (DEFECT_PATH, FLAG_PATH):
        try:
            os.unlink(_p)
        except OSError:
            pass
    lanes = cyc.get("lanes") or {}
    changed = []
    resets = []
    corrected = []
    defects = []
    for lane in list(lanes):
        canonical = LANE_ALIASES.get(lane, lane)
        if canonical in DROP_LANES:
            del lanes[lane]
            changed.append("DROP %s - not tracked: %s" % (lane, DROP_LANES[canonical]))
        elif lane != canonical:
            lanes[canonical] = lanes.pop(lane)
    # A lane this script tracks but the file does not carry yet is created here, not left to a hand edit.
    # A lane that only ever exists because someone added it by hand never comes back once it is dropped, and
    # main's instruction is that nothing about a lane may live only on this side (01:02 Dec 6).
    for lane in sorted(LANE_FILES):
        if lane in lanes or lane in DROP_LANES or lane not in CADENCE_MIN:
            continue
        lanes[lane] = {"last_run_at": None, "cadence_min": CADENCE_MIN[lane], "ran_this_cycle": False}
        changed.append("ADD %s (cadence_min %d, no stamp yet)" % (lane, CADENCE_MIN[lane]))
    flags = producer_flags(lanes)
    missing = []
    for lane, (path, fields) in LANE_FILES.items():
        entry = lanes.get(lane)
        if not isinstance(entry, dict) or entry.get("cadence_min") in (None, 0):
            continue
        got = own_time(path, fields, LANE_OWN_FIELD.get(lane))
        if got is None:
            # The file this lane names is not in the tree. `lineups` pointed at ys_lineups.json after that file was
            # deleted on 2026-12-09, so unpacking None here killed the writer before it wrote and cycle_stamp.json
            # stopped moving at 07:35:14Z for eleven hours. violations() was fixed for the same crash and this loop
            # was not, so the --check step went green while the writer stayed dead - the check cannot see the write it
            # is supposed to guard. A missing file is not a comparison that can be made: the lane is named and
            # skipped here exactly as the check names it, so the stale entry stays visible and the write still runs.
            print('NO-OWN-FILE | %s | LANE_FILES names %s, which is not in the tree: the lane publishes '
                  'a different file now, so its stamp cannot be compared' % (lane, path))
            missing.append(lane)
            continue
        own, own_field = got
        if own is None:
            continue
        via = "" if own_field == fields[0] else " via %s" % own_field
        source = "%s.%s" % (os.path.basename(path).rsplit(".", 1)[0], own_field)
        if entry.get("last_run_at_source") != source:
            was_source = entry.get("last_run_at_source")
            entry["last_run_at_source"] = source
            changed.append("last_run_at_source %s %s -> %s" % (lane, was_source or "none", source))
        cur = ts(entry.get("last_run_at"))
        if cur is not None and cur > own + 1:
            why = SOURCE_CORRECTIONS.get(lane)
            if why and cur - own > AHEAD_DEFECT_MIN * 60:
                # A stamp read from a field another lane writes is corrected here, once, and the entry says so.
                entry["corrected_from"] = {"last_run_at_was": iso(cur), "last_run_at_now": iso(own),
                                           "read_from": source, "why": why}
                corrected.append("%s: %s -> %s (read from %s now; %s)" % (lane, iso(cur), iso(own), source, why))
                resets.append(corrected[-1])
                entry["last_run_at"] = iso(own)
                changed.append("CORRECTED " + corrected[-1])
                continue
            resets.append("%s: %s -> %s (stamp was later than %s's own time%s)" % (lane, iso(cur), iso(own), path, via))
            if cur - own > AHEAD_DEFECT_MIN * 60:
                defects.append("DEFECT | %s | stamped %s, %s says %s, ahead by %s | the writer set this lane to a time its file never had"
                               % (lane, iso(cur), path, iso(own), span(cur - own)))
            entry["last_run_at"] = iso(own)
            changed.append("RESET " + resets[-1])
            continue
        if lane not in ENABLED:
            if cur is not None and own > cur + 1:
                print("stamp_cycle: observed %s file is newer than its stamp (%s vs %s) - not touched" % (lane, iso(own), iso(cur)))
            continue
        if cur is None or own > cur + 1:
            entry["last_run_at"] = iso(own)
            changed.append("%s %s -> %s (%s%s)" % (lane, "none" if cur is None else iso(cur), iso(own), path, via))
    stamps = [ts(v.get("last_run_at")) for v in lanes.values() if isinstance(v, dict) and v.get("cadence_min") not in (None, 0) and ts(v.get("last_run_at"))]
    ca = ts(cyc.get("cycle_at")) if cyc.get("cycle_at") else None
    if stamps and ca is not None:
        top = max(stamps)
        if ca < top - 1 or ca > top + 1:
            old = cyc["cycle_at"]
            cyc["cycle_at"] = iso(top)
            cyc["cycle_epoch"] = int(top)
            changed.append("cycle_at %s -> %s" % (old, cyc["cycle_at"]))
            if ca > top + 1:
                resets.append("cycle_at: %s -> %s (was later than every lane stamp)" % (old, cyc["cycle_at"]))
    # ran_this_cycle is a snapshot taken at write time, never a live answer: a boolean inside a generated file
    # cannot know what happened after it was written. It is computed here from
    # cycle_at against the lane's own stamp - the same two numbers a reader has - and the reference it was
    # computed against is written beside it as ran_this_cycle_as_of. Nothing else feeds it.
    ca_final = ts(cyc.get("cycle_at")) if cyc.get("cycle_at") else None
    for lane, entry in lanes.items():
        if not isinstance(entry, dict):
            continue
        cad = entry.get("cadence_min")
        own_t = ts(entry.get("last_run_at"))
        ran = bool(ca_final is not None and own_t is not None and cad not in (None, 0)
                   and (ca_final - own_t) <= int(cad) * 60)
        was = entry.get("ran_this_cycle")
        if was != ran:
            entry["ran_this_cycle"] = ran
            changed.append("ran_this_cycle %s %s -> %s (cycle_at %s vs its own stamp %s, cadence %s min)"
                           % (lane, "none" if was is None else str(was).lower(), str(ran).lower(),
                              cyc.get("cycle_at"), entry.get("last_run_at"), cad))
        if entry.get("ran_this_cycle_as_of") != cyc.get("cycle_at"):
            entry["ran_this_cycle_as_of"] = cyc.get("cycle_at")
            changed.append("ran_this_cycle_as_of %s -> %s" % (lane, cyc.get("cycle_at")))
    if changed:
        with open("cycle_stamp.json", "w", encoding="utf-8") as f:
            json.dump(cyc, f, ensure_ascii=False, indent=1)
            f.write("\n")
        lane_resets = [r for r in resets if not r.startswith("cycle_at:")]
        dropped = [c for c in changed if c.startswith("DROP ")]
        added = [c for c in changed if c.startswith("ADD ")]
        if lane_resets:
            subj = "cycle-stamp: corrected %d lane stamp%s to their files' own times" % (len(lane_resets), "" if len(lane_resets) == 1 else "s")
        elif dropped:
            subj = "cycle-stamp: %s lane%s dropped from the stamp" % (", ".join(d.split()[1] for d in dropped), "" if len(dropped) == 1 else "s")
        elif added:
            subj = "cycle-stamp: %s lane%s added to the stamp" % (", ".join(c.split()[1] for c in added), "" if len(added) == 1 else "s")
        else:
            subj = "cycle-stamp: lanes stamped from the files they published"
        lines = [subj, ""]
        if corrected:
            lines.append("CORRECTED - the stamp was read from a field another lane writes, so the number moves")
            lines.append("backwards once. This is a correction, not a regression, and the lane entry keeps it in")
            lines.append("corrected_from with the field it now reads:")
            lines += ["  " + c for c in corrected]
            lines.append("")
        if resets:
            lines.append("Stamps moved BACKWARDS because they were later than the file they describe (old -> new):")
            lines += ["  " + r for r in resets if r not in corrected]
            lines.append("")
        if defects:
            lines.append("DEFECTS - stamped more than %d minutes ahead of the file it names, reported to main:" % AHEAD_DEFECT_MIN)
            lines += ["  " + d for d in defects]
            lines.append("")
        if flags:
            lines.append("PRODUCER FLAGS - content moved but the file's own time did not (flagged, never rewritten):")
            lines += ["  " + f for f in flags]
            lines.append("")
        lines.append("ran_this_cycle is a SNAPSHOT taken when this file was written, computed from cycle_at against")
        lines.append("each lane's own last_run_at; ran_this_cycle_as_of names the cycle_at it was computed against.")
        lines.append("It is not a live answer. A reader that wants the state now must compare cycle_at with")
        lines.append("last_run_at itself - both fields are in this file.")
        lines.append("")
        lines.append("All changes:")
        lines += ["  " + c for c in changed]
        with open(MSG_PATH, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        if defects:
            with open(DEFECT_PATH, "w", encoding="utf-8") as f:
                f.write("\n".join(defects) + "\n")
        for c in changed:
            print("stamp_cycle: %s" % c)
        for d in defects:
            print("stamp_cycle: %s" % d)
        for f in flags:
            print("stamp_cycle: STAMP-NOT-MOVED | %s" % f)
        if flags:
            with open(FLAG_PATH, "w", encoding="utf-8") as fh:
                fh.write("\n".join(flags) + "\n")
        return 2 if missing else 1
    if flags:
        for f in flags:
            print("stamp_cycle: STAMP-NOT-MOVED | %s" % f)
        with open(FLAG_PATH, "w", encoding="utf-8") as fh:
            fh.write("\n".join(flags) + "\n")
        return 3
    return 2 if missing else 0


def run_main():
    """main() with a crash reported as 2.

    A crash used to leave Python's own exit code 1, and 1 already means "the file changed" - so a run whose writer
    died looked exactly like a run that wrote, and the workflow's `set +e` turned it green. Measured on
    2026-12-09: cycle-stamp run 48374990924 on cb42576ad reported success with every step green while main() was
    dying before it wrote, and cycle_stamp.json stayed at 07:35:14Z for eleven hours. The code has to tell the two
    apart: 0 nothing changed, 1 changed, 2 the writer crashed or a lane has no file, 3 a lane file moved without
    its own time.
    """
    try:
        return main()
    except Exception:
        traceback.print_exc()
        return 2


if __name__ == "__main__":
    sys.exit(run_main())
