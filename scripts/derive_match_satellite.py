#!/usr/bin/env python3
"""Derive match_satellite_verified.json from channels_frequencies.json.

Every tuning number in the output comes from channels_frequencies.json at build
time. Nothing is copied from an earlier build of this file, so the satellite
layer cannot drift from the frequency file: if a transponder moves, the next
build shows the new one, and if the frequency file has no line for a channel the
channel publishes no tuning numbers at all.

Usage:
  python3 derive_match_satellite.py \
      --matches   <previous match_satellite_verified.json or match source> \
      --frequencies <channels_frequencies.json> \
      --out       <match_satellite_verified.json> \
      [--stamp 2026-12-07T03:10:00+02:00]

Taken from the matches file: which channels carry each match, and each
channel's commentator. Taken from the frequency file: satellite, position,
frequency, polarity, symbol rate, FEC and system, one row per satellite line the
frequency file lists for that channel.

Every broadcast row carries one access field, "access", with exactly three
possible values, decided from the frequency file and never from the channel name:

  access: "satellite"  the channel has at least one publishable satellite line;
                       every tuning field on the row was read from
                       channels_frequencies.json in this build
  access: "app"        the channel is marked app-only in the frequency file:
                       a real channel with no transponder, so the row carries
                       the channel name and no satellite, position or frequency
  access: "unknown"    the channel appears in the match but the frequency file
                       proves nothing about how it is delivered (absent from the
                       file, or no publishable satellite line and not marked
                       app-only). Not the same as app: nothing is claimed.

Every row also carries "access_evidence", a short string naming what decided the
value, so the screen is never built on a guess.

A satellite row is never published from a line with no recorded source.
"""
import argparse
import json
import sys
from datetime import datetime, timezone


DEFAULT_RULE = ("only a channel that appears in channels_frequencies.json or is named by the match "
                "appears; a channel with a satellite line carries that line's tuning numbers, an "
                "app-only channel carries none, and a match left with no channel at all is absent "
                "rather than shown empty")


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def position_norm(p):
    return str(p or "").replace(" ", "").replace("\u00b0", "").upper()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--matches", required=True)
    ap.add_argument("--frequencies", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--stamp", default=None)
    ap.add_argument("--channel-map", default=None,
                    help="JSON file mapping a match channel name to a channel_id, used only when the "
                         "match row carries no channel_id; unresolved names stay access:unknown")
    ap.add_argument("--drop-empty-matches", action="store_true", default=True,
                    help="leave out matches that end up with no broadcast row (default)")
    ap.add_argument("--keep-empty-matches", dest="drop_empty_matches", action="store_false",
                    help="keep matches with an empty broadcasts list")
    args = ap.parse_args()

    matches_in = load(args.matches)
    freq = load(args.frequencies)
    name_map = {}
    map_unresolved = {}
    if args.channel_map:
        cm = load(args.channel_map)
        name_map = {k.strip(): v.get("channel_id") for k, v in (cm.get("map") or {}).items()}
        map_unresolved = {k.strip(): (v.get("reason") if isinstance(v, dict) else str(v))
                          for k, v in (cm.get("unresolved") or {}).items()}
    stamp = args.stamp or datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")

    sat_lines = {}
    channel_meta = {}
    unsourced = []
    for ch in freq.get("channels", []):
        cid = ch.get("channel_id")
        channel_meta[cid] = ch
        lines = []
        for s in ch.get("satellites") or []:
            if s.get("frequency") in (None, "", 0):
                continue
            if not (s.get("sources") or []):
                unsourced.append({"channel_id": cid, "satellite": s.get("satellite"),
                                  "position": s.get("position"), "frequency": s.get("frequency"),
                                  "status": s.get("status")})
                continue
            lines.append({
                "satellite": s.get("satellite"),
                "position": s.get("position"),
                "frequency_mhz": s.get("frequency"),
                "polarity": s.get("polarity"),
                "symbol_rate": s.get("symbol_rate"),
                "fec": s.get("fec"),
                "system": s.get("system"),
                "status": s.get("status", "recorded"),
                "sources": s.get("sources", []),
            })
        sat_lines[cid] = lines

    out_matches = []
    satellite_rows = 0
    app_rows = 0
    unknown_rows = 0
    matches_with_satellite = 0
    matches_with_app_only = 0
    published_channels = set()
    app_only_published = set()
    unknown_published = set()
    dropped = {}
    stale_compared = []

    for m in matches_in.get("matches", []):
        order, seen, meta = [], set(), {}
        for b in m.get("broadcasts", []):
            cid = b.get("channel_id")
            resolved_by_map = False
            if not cid:
                nm = str(b.get("channel") or "").strip()
                if nm in name_map and name_map[nm]:
                    cid = name_map[nm]
                    resolved_by_map = True
                else:
                    # A channel the sources name but no id resolves for is not an id: publishing "no-id:<name>"
                    # would put a string in the field the app reads as an id. The name stays, the id is null, and
                    # the reason is written beside it.
                    cid = None
            key = cid or ("name:" + str(b.get("channel") or "").strip())
            if key in seen:
                continue
            seen.add(key)
            order.append(key)
            meta[key] = {
                "channel": b.get("channel"),
                "channel_id": cid,
                "resolved_by_name_map": resolved_by_map,
                "encryption": b.get("encryption"),
                "commentator_ar": b.get("commentator_ar"),
            }

        rows = []
        sat_here = 0
        for key in order:
            cid = meta[key]["channel_id"]
            lines = (sat_lines.get(cid) if cid else None) or []
            ch = (channel_meta.get(cid) if cid else None) or {}
            if not lines:
                # a channel that exists but has no transponder is still a channel
                platform = ch.get("platform") or ""
                is_app = bool(ch.get("app_only")) or (ch.get("kind") == "app")
                if is_app:
                    access = "app"
                    evidence = "channels_frequencies.json: app_only channel, no satellite line"
                    note = f"شاهد على {platform}" if platform else "شاهد على التطبيق"
                else:
                    access = "unknown"
                    if not ch:
                        nm = str(meta[key]["channel"] or "").strip()
                        if nm in map_unresolved:
                            evidence = "no channel_id in the match row; name not resolvable: " + map_unresolved[nm]
                        else:
                            evidence = "no channel_id in the match row and the name is not in channels_frequencies.json"
                    elif ch.get("kind") == "terrestrial":
                        evidence = "channels_frequencies.json: terrestrial channel, no satellite line"
                    else:
                        evidence = ("in channels_frequencies.json but no publishable satellite line "
                                    "and not marked app-only")
                    note = None
                rows.append({
                    "channel": meta[key]["channel"],
                    "channel_id": cid,
                    "access": access,
                    "access_evidence": evidence,
                    "satellite": None,
                    "position": None,
                    "frequency_mhz": None,
                    "polarity": None,
                    "symbol_rate": None,
                    "fec": None,
                    "system": None,
                    "encryption": meta[key]["encryption"],
                    "commentator_ar": meta[key]["commentator_ar"],
                    "note_ar": note,
                    "channel_id_source": ("channel_id_map.json" if meta[key].get("resolved_by_name_map") else
                                         ("match row" if cid else None)),
                    "frequency_source": None,
                })
                if access == "app":
                    app_rows += 1
                    app_only_published.add(cid or meta[key]["channel"])
                else:
                    unknown_rows += 1
                    unknown_published.add(cid or meta[key]["channel"])
                if (cid or meta[key]["channel"]) not in dropped:
                    dropped[cid or meta[key]["channel"]] = (f"no publishable satellite line; published as access:{access} "
                                    "with no tuning numbers")
                continue
            published_channels.add(cid or meta[key]["channel"])
            for ln in lines:
                rows.append({
                    "channel": meta[key]["channel"],
                    "channel_id": cid,
                    "access": "satellite",
                    "access_evidence": "channels_frequencies.json: satellite line with recorded sources",
                    "satellite": ln["satellite"],
                    "position": ln["position"],
                    "frequency_mhz": ln["frequency_mhz"],
                    "polarity": ln["polarity"],
                    "symbol_rate": ln["symbol_rate"],
                    "fec": ln["fec"],
                    "system": ln["system"],
                    "encryption": meta[key]["encryption"],
                    "commentator_ar": meta[key]["commentator_ar"],
                    "frequency_source": "channels_frequencies.json",
                })
                satellite_rows += 1
                sat_here += 1
        if not rows and args.drop_empty_matches:
            continue
        if sat_here:
            matches_with_satellite += 1
        elif rows:
            matches_with_app_only += 1
        out_matches.append({
            "match_key": m.get("match_key"),
            "date": m.get("date"),
            "competition": m.get("competition"),
            "home": m.get("home"),
            "away": m.get("away"),
            "has_satellite_row": bool(sat_here),
            "broadcasts": rows,
        })

    prev = {}
    for m in matches_in.get("matches", []):
        for b in m.get("broadcasts", []):
            if b.get("frequency_mhz") in (None, "", 0):
                continue
            prev.setdefault(b.get("channel_id"), set()).add(
                (b.get("satellite"), position_norm(b.get("position")), b.get("frequency_mhz")))

    for cid, old_set in sorted(prev.items()):
        new_set = {(l["satellite"], position_norm(l["position"]), l["frequency_mhz"])
                   for l in sat_lines.get(cid, [])}
        gone = old_set - new_set
        came = new_set - old_set
        if gone or came:
            stale_compared.append({
                "channel_id": cid,
                "removed": sorted([list(x) for x in gone]),
                "added": sorted([list(x) for x in came]),
            })

    src_cov = (matches_in.get("coverage") or {})
    src_total = src_cov.get("matches_total") or len(matches_in.get("matches") or []) or len(out_matches)
    coverage = {
        "matches_in_source_total": src_total,
        "matches_total": len(out_matches),
        "matches_with_no_channel_at_all": max(0, int(src_total) - len(out_matches)),
        "matches_with_satellite_row": matches_with_satellite,
        "matches_with_app_row_only": matches_with_app_only,
        "broadcast_rows": satellite_rows + app_rows + unknown_rows,
        "satellite_rows": satellite_rows,
        "app_rows": app_rows,
        "unknown_rows": unknown_rows,
    }

    doc = {
        "schema": "match-satellite-verified/2",
        "generated_at": stamp,
        "rule": matches_in.get("rule") or DEFAULT_RULE,
        "frequencies_derived_from": "channels_frequencies.json",
        "frequencies_updated_at": freq.get("updated_at") or freq.get("generated_at"),
        "build_rule": ("every satellite, position, frequency, polarity, symbol rate, FEC and system in this "
                       "file is read from channels_frequencies.json during this build; no tuning value is "
                       "carried over from an earlier build of this file; a channel with no satellite line "
                       "publishes a delivery:app row with the channel name and no tuning numbers"),
        "access_field": {
            "name": "access",
            "values": ["satellite", "app", "unknown"],
            "satellite": "the channel has at least one publishable satellite line; satellite, position, frequency, polarity, symbol_rate, fec and system all came from channels_frequencies.json in this build",
            "app": "the channel is marked app-only in channels_frequencies.json; satellite/position/frequency are null and note_ar says where to watch",
            "unknown": "the match names the channel but the frequency file proves nothing about delivery; no tuning numbers and no claim is made, and this is not the same as app",
            "decided_by": "channels_frequencies.json only, never by the channel name",
            "evidence_field": "access_evidence carries the short reason for the value",
        },
        "coverage": coverage,
        "channels_published": len(published_channels),
        "channels_published_as_app": sorted(app_only_published),
        "channels_published_as_unknown": sorted(unknown_published),
        "channels_without_satellite_line": dropped,
        "unsourced_lines_not_published": unsourced,
        "change_against_previous_build": stale_compared,
        "matches": out_matches,
    }

    # A fresh stamp on every run makes the file's sha256 move even when nothing derived changed, and state.json
    # then can never match this tree. Reuse the published stamp whenever the derived content is otherwise identical.
    if not args.stamp:
        try:
            with open(args.out, encoding="utf-8") as f:
                prev = json.load(f)
        except (OSError, ValueError):
            prev = None
        if isinstance(prev, dict):
            prev_body = {k: v for k, v in prev.items() if k != "generated_at"}
            body = {k: v for k, v in doc.items() if k != "generated_at"}
            if prev_body == body and prev.get("generated_at"):
                doc["generated_at"] = prev["generated_at"]

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)

    print(json.dumps({
        "out": args.out,
        "coverage": coverage,
        "channels_published": len(published_channels),
        "channels_published_as_app": sorted(app_only_published),
        "channels_published_as_unknown": sorted(unknown_published),
        "unsourced_lines_not_published": unsourced,
        "channels_whose_lines_changed": len(stale_compared),
    }, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
