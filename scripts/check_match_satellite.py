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
  - a satellite row has a satellite and a frequency but no symbol rate, or no FEC
    or system: the tuning window needs all of them
  - a delivery:app row carries a tuning number, or a satellite row has no
    frequency at all
  - a channel appears in the file but is absent from the frequency file
  - the satellite layer is older than the frequency file it is supposed to come
    from (the tuning numbers on screen must never be older than the file)
"""
import json
import sys

TOL = 0.5


def load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def pos_norm(p):
    return str(p or "").replace(" ", "").replace("\u00b0", "").upper()


def sat_norm(s):
    return str(s or "").lower().replace("-", " ").replace("'", "").strip()


def main():
    if len(sys.argv) < 3:
        print("usage: check_match_satellite.py <match_satellite_verified.json> <channels_frequencies.json>")
        return 2
    msv = load(sys.argv[1])
    cf = load(sys.argv[2])

    index = {}
    for ch in cf.get("channels", []):
        index[ch.get("channel_id")] = [
            (s.get("satellite"), pos_norm(s.get("position")), float(s.get("frequency") or 0))
            for s in (ch.get("satellites") or [])
            if s.get("frequency") not in (None, "", 0) and (s.get("sources") or [])
        ]

    bad_freq, bad_sat, no_freq, missing_channel = [], [], [], []
    no_sr, no_fec, no_system, app_with_number = [], [], [], []
    sat_rows = app_rows = 0
    matches_with_sat = 0

    for mt in msv.get("matches", []):
        has_sat = False
        for b in mt.get("broadcasts", []):
            access = b.get("access", "satellite")
            fr = b.get("frequency_mhz")
            if access in ("app", "unknown"):
                app_rows += 1
                if fr not in (None, "", 0) or b.get("satellite"):
                    app_with_number.append((mt.get("match_key"), b.get("channel_id"),
                                            b.get("satellite"), fr))
                continue
            sat_rows += 1
            has_sat = True
            cid = b.get("channel_id")
            if fr in (None, "", 0):
                no_freq.append((mt.get("match_key"), cid))
                continue
            if b.get("symbol_rate") in (None, "", 0):
                no_sr.append((mt.get("match_key"), cid, b.get("satellite"), fr))
            if not b.get("fec"):
                no_fec.append((mt.get("match_key"), cid, b.get("satellite"), fr))
            if not b.get("system"):
                no_system.append((mt.get("match_key"), cid, b.get("satellite"), fr))
            fr = float(fr)
            lines = index.get(cid)
            if lines is None:
                missing_channel.append((mt.get("match_key"), cid, fr))
                continue
            same = [l for l in lines if abs(l[2] - fr) <= TOL]
            if not same:
                bad_freq.append((mt.get("match_key"), cid, b.get("satellite"), b.get("position"), fr,
                                 sorted({(l[0], l[1], l[2]) for l in lines})))
                continue
            if not any(l[1] == pos_norm(b.get("position")) and sat_norm(l[0]) == sat_norm(b.get("satellite"))
                       for l in same):
                bad_sat.append((mt.get("match_key"), cid, b.get("satellite"), b.get("position"), fr,
                                sorted({(l[0], l[1]) for l in same})))
        if has_sat:
            matches_with_sat += 1

    stale = None
    g = str(msv.get("generated_at") or "")
    u = str(cf.get("updated_at") or cf.get("generated_at") or "")
    if g and u and len(g) <= 10 and g < u:
        stale = (g, u)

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
    print(f"satellite layer older than the frequency file: {stale if stale else 'no'}")

    ok = not (bad_freq or bad_sat or no_freq or no_sr or no_fec or no_system
              or app_with_number or missing_channel or stale)
    print("\nRESULT:", "CLEAN" if ok else "DRIFT")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
