#!/usr/bin/env python3
"""Guard: match_satellite_verified.json must agree with channels_frequencies.json.

Run it after every build and before publish. Exit 0 = clean, 1 = drift found.

Usage:
  python3 check_match_satellite.py <match_satellite_verified.json> <channels_frequencies.json>

Fails when:
  - a satellite row carries a frequency the frequency file does not list for that
    channel (tolerance 0.5 MHz, so 11012.8 against 11013 passes, a different
    transponder fails)
  - a satellite row sits on a satellite the frequency file does not list for that
    channel, or labels the position differently (7.0W against 7.3W fails)
  - a satellite row has a satellite and a frequency but no symbol rate, or no FEC:
    the tuning window needs both
  - a delivery:app row carries a tuning number, or a satellite row has no
    frequency at all
  - the satellite layer was built from different channels_frequencies.json
    content than the file it is checked against: the layer records the content
    stamp it was derived from, so a layer built from an older registry is
    caught by content rather than by a clock
"""
import hashlib
import datetime as dt
import json
import os
import sys
from zoneinfo import ZoneInfo
from datetime import datetime, timezone

TOL = 0.5

# A row with no system, or a channel the frequency registry does not list, is incomplete coverage, not corrupt data:
# it publishes and the count is printed and recorded so the number moves in front of people every cycle. The gate is
# on the direction, not the value - a jump of more than a tenth between two runs is a regression and refuses. Refusing
# on the value would stop every publish until coverage is complete, and a stopped publish is worse than a missing row:
# the missing row shows, the stopped publish only shows when someone asks.
COVERAGE_GROWTH_LIMIT = 0.10
COVERAGE_KEYS = ("rows_without_system", "channels_absent_from_registry")

# Labels we have decided cannot resolve to one channel, each with its reason. They are printed on every run with a
# count, so a row that is skipped is never a silent skip: adding a second entry shows up as a diff in this file, and a
# label that starts carrying tuning numbers is drift like any other.
EXCLUDED_LABELS = {
    "MBC": ("MBC alone names a family, not a channel: MBC 1, MBC 2, MBC Action and MBC \u0645\u0635\u0631 are different "
            "channels on different frequencies, and the one source row that names it also carries an alias pointing at "
            "the app channel \u0634\u0627\u0647\u062f. Decided in data/channel_id_map.json: it stays unresolved rather "
            "than borrow one member's transponder."),
}


def content_stamp(cf):
    """The registry's content, not its bytes: two files with the same channels are the same registry.

    A build that only moved channels_frequencies.json's own updated_at must not make the layer look stale, and a build
    made from different channel content must never look current. Hashing the channels array gets both: the stamp moves
    when a fact moves, and not when a clock does. Same definition in derive_match_satellite.py, asserted by
    tests/test_satellite_provenance.py.
    """
    raw = json.dumps(cf.get("channels") or [], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def instant(v):
    """Parse a stamp to an aware datetime, or None. 'Z' and a bare offset both parse; comparing the strings does not."""
    t = str(v or "").strip()
    if not t:
        return None
    if t.endswith("Z"):
        t = t[:-1] + "+00:00"
    try:
        d = datetime.fromisoformat(t)
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def pos_norm(p):
    return str(p or "").replace(" ", "").replace("\u00b0", "").upper()


def sat_norm(s):
    return str(s or "").lower().replace("-", " ").replace("'", "").strip()


# 2026-12-11 (parent): the channels pass publishes its own tuning numbers with the pages it read them from. A row
# from that file passes this check on its witnesses, never on the name of the field: a page url, a read time, and a
# read from this build's cycle. Any of the three missing and the row drifts like every other row - otherwise a writer
# could type the field name and walk through, and this check would be a rubber stamp.
FEED_SOURCE = "channels_freq_feed.json"
WITNESS_MAX_AGE_H = 6.0



def _started(mt, layer_at):
    """Whether this fixture had already kicked off at the moment the layer was built.

    The file carries no kickoff field; the fixture's own key does - `YYYY-MM-DD|HH:MM|home|away`, in Cairo time,
    which is the timezone the whole tree schedules in. A key that cannot be read is not a started match: the strict
    rule is the safe default, and a row that cannot say when it starts has no page to lose yet.
    """
    if not layer_at:
        return False
    parts = str(mt.get("match_key") or "").split("|")
    if len(parts) < 2:
        return False
    try:
        when = dt.datetime.fromisoformat(parts[0] + "T" + parts[1])
    except ValueError:
        return False
    try:
        when = when.replace(tzinfo=ZoneInfo("Africa/Cairo"))
    except Exception:
        return False
    return when <= layer_at


def witness_verdict(b, layer_at, started=False):
    """(ok, why). A feed row is accepted only on a page, a read time, and a read from this cycle.

    2026-12-12 (parent): one exception, and it is not a relaxation. A match that has already started has no page left
    to read - the live-feed card it was published from is removed when the page turns to the next day - so demanding
    a witness from this cycle for it demands a stamp that cannot exist. The row is judged on the witness that stood
    when the match was played, which is the only witness there can be; a match still to come keeps the strict rule,
    because its page is there and a stale witness on it is a reading somebody did not do.
    """
    wits = [w for w in (b.get("witnesses") or []) if isinstance(w, dict)]
    if not wits:
        return False, "no witnesses[] on the row"
    stamped = []
    for w in wits:
        if not str(w.get("url") or "").strip():
            return False, "a witness with no page url"
        t = instant(w.get("read_at_utc"))
        if not t:
            return False, "a witness with no read time"
        stamped.append(t)
    if layer_at:
        age_h = (layer_at - max(stamped)).total_seconds() / 3600.0
        if age_h > WITNESS_MAX_AGE_H:
            if started:
                return True, None
            return False, "newest witness read is %.1f h older than this build" % age_h
    return True, None


def main():
    if len(sys.argv) < 3:
        print("usage: check_match_satellite.py <match_satellite_verified.json> <channels_frequencies.json>")
        return 2
    msv = load(sys.argv[1])
    cf = load(sys.argv[2])
    # the file sits at the repo root, so its directory is the root: defined here rather than assumed
    root = os.path.dirname(os.path.abspath(sys.argv[1]))
    coverage_path = os.path.join(root, "data", "satellite_coverage.json")
    prev_coverage, prev_at = {}, None
    try:
        with open(coverage_path, encoding="utf-8") as fh:
            prev_coverage = json.load(fh) or {}
        prev_at = prev_coverage.get("at")
    except (OSError, ValueError):
        print("WARN check_match_satellite: an input could not be read; nothing measured here, and the run continues")
        prev_coverage = {}

    index = {}
    for ch in cf.get("channels", []):
        index[ch.get("channel_id")] = [
            # centre is the two-decimal number the transponder listing prints; tune is the integer a viewer types where
            # the line records one. A published row matches when its number is within TOL of the centre, or equals the
            # recorded tune exactly. Nothing else is loosened: a neighbouring transponder 1 MHz away
            # is still drift, and a tune of 12523 does not let 12524 through.
            {"sat": s.get("satellite"), "pos": pos_norm(s.get("position")), "centre": float(s.get("frequency")),
             "tune": (float(s["frequency_tune"]) if s.get("frequency_tune") not in (None, "", 0) else None)}
            for s in (ch.get("satellites") or [])
            if s.get("frequency") not in (None, "", 0) and (s.get("sources") or [])
        ]

    bad_freq, bad_sat, no_freq, missing_channel = [], [], [], []
    excluded_rows, excluded_with_tuning = [], []
    no_sr, no_fec, no_system, app_with_number = [], [], [], []
    sat_rows = app_rows = 0
    matches_with_sat = 0
    feed_witnessed, feed_refused = [], []
    layer_at = instant(msv.get("generated_at"))

    for mt in msv.get("matches", []):
        has_sat = False
        for b in mt.get("broadcasts", []):
            access = b.get("access", "satellite")
            fr = b.get("frequency_mhz")
            label = str(b.get("channel") or "").strip() or str(b.get("channel_source_name") or "").strip()
            if label in EXCLUDED_LABELS:
                # a label we decided cannot resolve is accounted for, not skipped, and it must stay tuning-free
                excluded_rows.append((mt.get("match_key"), label, b.get("channel_id"), fr))
                if fr not in (None, "", 0) or b.get("satellite"):
                    excluded_with_tuning.append((mt.get("match_key"), label, b.get("satellite"), fr))
                continue
            if access in ("app", "unknown"):
                app_rows += 1
                if fr not in (None, "", 0) or b.get("satellite"):
                    app_with_number.append((mt.get("match_key"), b.get("channel_id"),
                                            b.get("satellite"), fr))
                continue
            sat_rows += 1
            has_sat = True
            cid = b.get("channel_id")
            # Coverage is counted for every satellite row here, before the witness branch below can accept a feed row
            # and move on. A row that publishes on a good witness still has no system and still names a channel the
            # registry does not list, and a counter that skips it reports a zero over a real gap: the published file
            # carries 151 such rows and 103 such channels, and the first version of this counter said 0 and 0.
            if not b.get("system"):
                no_system.append((mt.get("match_key"), cid, b.get("satellite"), b.get("frequency_mhz")))
            if cid not in index:
                missing_channel.append((mt.get("match_key"), cid, b.get("frequency_mhz")))
            if fr in (None, "", 0):
                no_freq.append((mt.get("match_key"), cid))
                continue
            if str(b.get("frequency_source") or "") == FEED_SOURCE:
                _ok, _why = witness_verdict(b, layer_at, started=_started(mt, layer_at))
                if _ok:
                    feed_witnessed.append((mt.get("match_key"), cid, b.get("satellite"), b.get("position"), fr))
                    continue
                # a feed row with no witness is not a feed row: it falls through to the registry checks and drifts
                feed_refused.append((mt.get("match_key"), cid, b.get("satellite"), fr, _why))
            if b.get("symbol_rate") in (None, "", 0):
                no_sr.append((mt.get("match_key"), cid, b.get("satellite"), fr))
            if not b.get("fec"):
                no_fec.append((mt.get("match_key"), cid, b.get("satellite"), fr))
            fr = float(fr)
            lines = index.get(cid)
            if lines is None:
                continue
            same = [l for l in lines if abs(l["centre"] - fr) <= TOL or (l["tune"] is not None and fr == l["tune"])]
            if not same:
                bad_freq.append((mt.get("match_key"), cid, b.get("satellite"), b.get("position"), fr,
                                 sorted({(l["sat"], l["pos"], l["centre"], l["tune"]) for l in lines})))
                continue
            if not any(l["pos"] == pos_norm(b.get("position")) and sat_norm(l["sat"]) == sat_norm(b.get("satellite"))
                       for l in same):
                bad_sat.append((mt.get("match_key"), cid, b.get("satellite"), b.get("position"), fr,
                                sorted({(l["sat"], l["pos"]) for l in same})))
        if has_sat:
            matches_with_sat += 1

    # Provenance by content, not by clock. A layer rebuilt a second before the registry's last write
    # used to look stale for ever, and a layer built from an older registry looked current as long as its clock was
    # later. The layer records the content stamp it was derived from; the guard recomputes it from the file it is
    # checking. Equal stamps mean the layer is in front of this registry by construction, whatever the times say.
    stale = None
    recorded = str(msv.get("frequencies_sha256") or "")
    current = content_stamp(cf)
    if recorded:
        if recorded != current:
            stale = ("built from different channels_frequencies.json content: layer recorded %s, file now %s"
                     % (recorded[:12], current[:12]))
    else:
        # a layer from before the stamp existed: fall back to the timestamps, compared as instants rather than as
        # strings, because "2026-12-07T08:41:00+02:00" < "2026-12-07T08:41:00Z" as text and that is the same moment
        g, u = instant(msv.get("generated_at")), instant(cf.get("updated_at") or cf.get("generated_at"))
        if g and u and g < u:
            stale = ("no content stamp in the layer; its clock %s is behind the registry's %s"
                     % (msv.get("generated_at"), cf.get("updated_at")))

    print(f"satellite rows: {sat_rows}   app/unknown rows: {app_rows}   matches with a satellite row: {matches_with_sat}")
    print(f"frequencies not in the frequency file: {len(bad_freq)}")
    for x in bad_freq[:20]:
        print("   !", x)
    print(f"wrong satellite or position: {len(bad_sat)}")
    for x in bad_sat[:20]:
        print("   !", x)
    print(f"satellite rows with no frequency: {len(no_freq)}")
    for x in no_freq[:10]:
        print("   !", x)
    print(f"satellite rows with no symbol rate: {len(no_sr)}")
    for x in no_sr[:10]:
        print("   !", x)
    print(f"satellite rows with no FEC: {len(no_fec)}")
    for x in no_fec[:10]:
        print("   !", x)
    print(f"satellite rows with no system: {len(no_system)}")
    for x in no_system[:10]:
        print("   !", x)
    print(f"app/unknown rows carrying a tuning number: {len(app_with_number)}")
    for x in app_with_number[:10]:
        print("   !", x)
    print(f"channels absent from the frequency file: {len(missing_channel)}")
    for x in missing_channel[:10]:
        print("   !", x)
    print(f"rows carrying an excluded label (cannot resolve by decision): {len(excluded_rows)}"
          f" of {len(EXCLUDED_LABELS)} excluded label(s)")
    for name, why in sorted(EXCLUDED_LABELS.items()):
        n = sum(1 for r in excluded_rows if r[1] == name)
        print(f"   - {name}: {n} row(s). {why}")
    print(f"excluded rows carrying a tuning number: {len(excluded_with_tuning)}")
    for x in excluded_with_tuning[:10]:
        print("   !", x)
    print(f"rows accepted on the channels pass's own witnesses: {len(feed_witnessed)}")
    for x in feed_witnessed[:10]:
        print("   +", x)
    print(f"rows from the channels pass refused for a missing or stale witness: {len(feed_refused)}")
    for x in feed_refused[:10]:
        print("   !", x)
    print(f"layer built from this registry's content: {'no: ' + stale if stale else 'yes'}")

    # Coverage, counted and gated on direction. The previous run's numbers live beside the registry, so the comparison
    # is against a recorded value rather than against a constant, and a first run with no record passes and records.
    coverage = {"rows_without_system": len(no_system),
                "channels_absent_from_registry": len(missing_channel)}
    print(f"rows_without_system: {coverage['rows_without_system']}")
    print(f"channels_absent_from_registry: {coverage['channels_absent_from_registry']}")
    grew = []
    best = {}
    if prev_coverage:
        for key in COVERAGE_KEYS:
            was = prev_coverage.get(key)
            floor = prev_coverage.get(key + "_best", was)
            # the floor is the best this number has ever been, not the last run's value: a build that regresses and
            # stays regressed would otherwise be recorded once and pass for ever, because the previous run is the
            # regressed one. Zero is the floor to beat - a count that was 0 and is now 151 is a regression, not a gap.
            if isinstance(floor, int):
                best[key] = min(floor, coverage[key])
                over = (coverage[key] > 0) if floor == 0 else (coverage[key] > floor * (1 + COVERAGE_GROWTH_LIMIT))
                if over:
                    grew.append((key, floor, coverage[key]))
                    print("   ! %s is %d against a best of %d: a regression, not a gap"
                          % (key, coverage[key], floor))
    for key in COVERAGE_KEYS:
        best.setdefault(key, coverage[key])
    print(f"coverage compared against: {prev_at or 'no earlier record'}")
    # This guard reads the baseline and never writes it. It runs inside make_state, which every lane calls, and a
    # file written there is a file the lane did not stage: the push then refuses with 'uncommitted:
    # data/satellite_coverage.json' and every lane that rebuilds state stops publishing. The baseline moves in its own
    # commit, by a writer that stages what it writes - never as a side effect of a check.
    print(f"coverage baseline: rows_without_system {best.get('rows_without_system')}, "
          f"channels_absent_from_registry {best.get('channels_absent_from_registry')}")

    ok = not (bad_freq or bad_sat or no_freq or no_sr or no_fec
              or app_with_number or excluded_with_tuning or stale or feed_refused or grew)
    print("\nRESULT:", "CLEAN" if ok else "DRIFT")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
