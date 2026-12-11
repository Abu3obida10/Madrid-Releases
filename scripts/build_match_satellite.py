#!/usr/bin/env python3
"""Refresh the live-feed part of match_satellite.json from sat_feeds.json (itself read from live-feed.net/tv-guide).

What it does, and nothing more:
- joins each match_satellite match to a sat_feeds match (same match_key, else same kickoff_utc + a team alias from match_channels.json);
- for every live-feed channel of the match, adds the live-feed origin to the broadcaster of the same channel family,
  or adds a single_source broadcaster when no such channel is listed yet;
- stores the live-feed transponders as satellites_unverified / sat_ar_unverified. `satellites` / `sat_ar` (the verified
  ones the app shows) are never changed here: they stay as the other independent sources set them;
- a broadcaster that already has an independent origin (anything other than live-feed) and now also a live-feed row
  becomes `confirmed`, the file's own rule; the match state follows the best broadcaster;
- sets generated_at_utc, livefeed_read_at_utc and source_freshness from the real read time of sat_feeds.json.

The English `display_note` was retired on 2026-12-07 (parent). It was an orphan: no script in this repo
wrote it and none read it, so the one row that carried it was serving an English instruction to the app
from a build nobody could point at. The Arabic `display_note_ar` stays - it is the note the card shows.
A rebuild now drops `display_note` from every row.

No network. No other file is touched. Usage: build_match_satellite.py"""
import json, os, re, sys, datetime as dt

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LF = "live-feed.net/tv-guide (A7Sats)"
SAT_AR = {"nilesat": "نايل سات", "badrsat": "بدر", "hotbird": "هوت بيرد", "eutelsat": "يوتلسات", "astra": "أسترا",
          "arabsat": "عرب سات", "turksat": "تركسات", "hispasat": "هيسباسات", "thor": "ثور", "amos": "أموس",
          "al yah": "الياه", "yahsat": "الياه", "hellas sat": "هيلاس سات", "bulgariasat": "بلغاريا سات",
          "thaicom": "ثايكوم", "ses": "SES"}
# Exact abbreviation pairs, each checked against a fixture that exists in match_satellite.json.
# Add a pair only when both names are known to be the same club.
CLUB_ALIASES = {"qpr": "queensparkrangers"}
AR_DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")

def load(p): return json.load(open(os.path.join(ROOT, p), encoding="utf8"))

def fold(s): return re.sub(r"[^a-z0-9\u0600-\u06FF]", "", (s or "").lower())

def family(name):
    n = (name or "").lower().replace("sports", "sport")
    n = n.replace("بي إن سبورت", "bein sport").replace("بي ان سبورت", "bein sport")
    m = re.search(r"bein\s*sport\s*(?:mena\s*)?(?:english\s*)?(\d+)?\s*(4k|hd)?", n)
    if m and "bein" in n:
        return "bein" + (m.group(1) or "") + (m.group(2) if m.group(2) == "4k" else "")
    return fold(n)

def sat_label(sat, pos):
    ar = SAT_AR.get(sat.lower(), sat)
    m = re.match(r"^(\d+(?:\.\d+)?)([EW])$", pos or "")
    if not m: return ar
    num = m.group(1).rstrip("0").rstrip(".") if "." in m.group(1) else m.group(1)
    return f"{ar} {num.translate(AR_DIGITS)} {'شرق' if m.group(2) == 'E' else 'غرب'}"

def tp_of(s):
    f = s.get("frequency_mhz")
    return " ".join(str(x) for x in (f, s.get("polarity"), s.get("symbol_rate")) if x)

def pick_row(sf, m, aliases):
    for r in sf["matches"]:
        if r.get("match_key") and r["match_key"] == m.get("match_key"): return r
    names = {fold(a) for a in aliases if a}
    def same(*cands):
        for c in cands:
            c = CLUB_ALIASES.get(fold(c), fold(c))
            if not c: continue
            for n in names:
                if c == n or (len(c) >= 4 and len(n) >= 4 and (c in n or n in c)): return True
        return False
    hs = [r for r in sf["matches"] if r["kickoff_utc"] == m["kickoff_utc"]]
    # aliases hold both teams, so require the two teams of a row to match different names
    for r in hs:
        if same(r["home_en"], r["home_ar"]) and same(r["away_en"], r["away_ar"]): return r
    return None

# Minutes after which a source's last read counts as old. A source whose cadence nobody has written down has no
# threshold: it is neither stale nor fresh, and calling it either would be a guess dressed as a measurement.
# live-feed: the page is read on every run of this lane (13,43 * * * * plus the live lane) -> 30 minutes.
# filgoal: read once a day -> 26 hours, so one missed daily read is not stale and two are.
# match_channels: its writer runs every 30 minutes (match-channels-file.yml, 5,35 * * * *), and no stale number is
# set for it yet; None means "not judged", not "fine".
# 2026-12-11 (parent): the thresholds live in build_sources.py now, which computes the ages at render time. This
# module's builder is called by no lane, so the table is imported from the one place that uses it rather than copied.
from build_sources import SOURCE_STALE_AFTER_MINUTES  # noqa: E402


def _age_minutes(fetched, now):
    """Minutes since the stamp, or None when the stamp is missing or unreadable. Never 0 by default."""
    text = str(fetched or "").strip()
    if not text or text == "unknown":
        return None
    if text.endswith("Z"):
        text = text[:-1]
    try:
        then = dt.datetime.strptime(text[:19], "%Y-%m-%dT%H:%M:%S")
        ref = dt.datetime.strptime(str(now)[:19].rstrip("Z"), "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return None
    return int((ref - then).total_seconds() // 60)


def newest_page_read(doc):
    """The newest `last_attempt_at` across the filgoal page records, or None.

    2026-12-11 (parent): `source_freshness.filgoal` in this file was a stamp nothing writes. It read
    2026-12-05T02:05:35Z - 8,504 minutes old against a 1,560 minute threshold - so `stale_sources` named filgoal and
    the sources screen drew "مصادر قديمة: filgoal" every day, while `data/filgoal_match_pages.json` recorded a page
    read for 98 fixtures that same morning. A dead stamp on a live source: the alarm was real in form and false in
    substance. The clock that exists is the page reader's own, one `last_attempt_at` per page, and this reads it
    instead of inventing a writer.
    """
    best = None
    for rec in ((doc or {}).get("matches") or {}).values():
        stamp = str((rec or {}).get("last_attempt_at") or "").strip()
        if stamp and (best is None or stamp > best):
            best = stamp
    return best


def source_ages(freshness, now):
    """Write each source's age and threshold, and return the names whose age is past their threshold.

    2026-12-10: "age_min = (now - fetched_at_utc) بالدقايق، ولو fetched_at_utc بـnull يبقى age_min
    بـnull" and "لو مفيش وقت، اكتب unknown صريح، مش null وسايبه".
    """
    stale = []
    for name, row in (freshness or {}).items():
        if not isinstance(row, dict):
            continue
        if not row.get("fetched_at_utc"):
            row["fetched_at_utc"] = "unknown"
        age = _age_minutes(row.get("fetched_at_utc"), now)
        row["age_min"] = age
        limit = SOURCE_STALE_AFTER_MINUTES.get(name)
        row["stale_after_minutes"] = limit
        if limit is not None and age is not None and age > limit:
            stale.append(name)
    return sorted(stale)


def main():
    ms, sf, mc = load("match_satellite.json"), load("sat_feeds.json"), load("match_channels.json")
    al = {r["match_key"]: (r.get("home_aliases") or []) + (r.get("away_aliases") or []) + [r.get("home_en"), r.get("away_en")]
          for r in mc["matches"] if r.get("match_key")}
    joined = promoted = added = 0
    for m in ms["matches"]:
        # 2026-12-07: the key's tail was handed to the matcher as team-slug aliases, but a
        # postponed key is `postponed|ys:HOME|ys:AWAY`, so its tail is two ids and the first was matched as a
        # slug. A wrong alias is worse than none: only the parts that are not ids are slugs.
        slugs = [x for x in (m.get("match_key") or "").split("|")[2:]
                 if x and not re.match(r"^(?:ys|365):\d+$", x)]
        row = pick_row(sf, m, al.get(m.get("match_key"), []) + slugs)
        if not row: continue
        joined += 1
        m["livefeed_row"] = True
        m["livefeed_match"] = f'{row["home_en"]} v {row["away_en"]}'
        by = {}
        for b in m["broadcasters"]:
            by.setdefault(family(b.get("channel_raw") or b["channel"]), b)
            by.setdefault(family(b["channel"]), b)
        for ch in row["channels"]:
            sats = [{"sat": f'{s["satellite"]} {s.get("position","")}'.strip(), "tp": tp_of(s)} for s in ch.get("satellites", [])]
            ar = [sat_label(s["satellite"], s.get("position")) for s in ch.get("satellites", [])]
            b = by.get(family(ch["channel"]))
            if b is None:
                b = {"channel": ch["channel"], "channel_raw": ch["channel"], "evidence": "single_source", "primary": False,
                     "sat_ar": [], "satellites": [], "online_only": bool(ch.get("online_or_no_satellite_stated")), "sources": []}
                m["broadcasters"].append(b); by[family(ch["channel"])] = b; added += 1
            if LF not in b["sources"]: b["sources"].append(LF)
            if ch.get("commentator") and not b.get("commentator"):
                b["commentator"] = {"name": ch["commentator"], "source": "live-feed"}
            if sats:
                b["satellites_unverified"] = sats
                b["sat_ar_unverified"] = list(dict.fromkeys(ar))
                b["online_only"] = False
            if len([s for s in b["sources"] if s != LF]) >= 1 and b["evidence"] != "confirmed":
                b["evidence"] = "confirmed"; promoted += 1
        if any(b["evidence"] == "confirmed" for b in m["broadcasters"]):
            if m.get("state") in ("single_source", "not_listed", None):
                m["state"], m["state_ar"] = "confirmed", "مؤكد"
        m["satellites_known"] = any(b["satellites"] for b in m["broadcasters"])
    for m in ms["matches"]:
        m.pop("display_note", None)
    rd = sf["read_at_utc"]
    ms["generated_at_utc"] = ms["livefeed_read_at_utc"] = rd
    ms.setdefault("source_freshness", {})["live-feed"] = {"fetched_at_utc": rd, "rows": len(sf["matches"])}
    # 2026-12-10 (parent): "الحقل اللي بيتقرا ومحدش بيكتبه أسوأ من حقل مشيل، لأنه بيطمّن ... فيتكتب من
    # source_freshness بعتبة حقيقية لكل مصدر." `stale_sources` was read by build_sources.py:114 and written
    # nowhere, so the "old sources" line on the sources screen could never appear; `age_min` was carried forward
    # from an old build and read 0 for a five-day-old read. Both are computed here, from the stamps in the file.
    # 2026-12-11 (parent): filgoal's age comes from the page reader, not from a stamp nothing writes. Measured before
    # this change: the block said 2026-12-05T02:05:35Z while data/filgoal_match_pages.json held 574 page records with
    # `last_attempt_at`, the newest 2026-12-11T08:23:02Z and 98 of them that same day. The alarm stays - it just gets
    # a clock behind it that moves.
    _fg_pages = load("filgoal_match_pages.json")
    _fg_newest = newest_page_read(_fg_pages)
    if _fg_newest:
        _fg_row = ms.setdefault("source_freshness", {}).setdefault("filgoal", {})
        _fg_row["fetched_at_utc"] = _fg_newest
        _fg_row["rows"] = len((_fg_pages or {}).get("matches") or {})
        _fg_row["read_source"] = "data/filgoal_match_pages.json (newest last_attempt_at)"
    ms["stale_sources"] = source_ages(ms.get("source_freshness") or {}, rd)
    # 2026-12-11 (parent): the page behind every row of this file is retired and cannot be re-read, so the file says
    # so in its own name instead of looking like a verified layer. The rows and their read time stay exactly where
    # they were: a deleted row cannot be checked, and livefeed_read_at_utc is the only honest date it has.
    ms["verification"] = {
        "status": "unverified",
        "source": "live-feed.net/tv-guide (through sat_feeds.json)",
        "source_retired": "2026-12-11",
        "why": ("every live-feed row here was read once from a page we no longer read, and nothing in this file "
                "verifies it. The rows are kept with livefeed_read_at_utc as their date, and a row stops being "
                "unverified only when a source we still read confirms the same channel on the same transponder."),
    }
    # 2026-12-08: this file's rows carry no id of their own, so they are not rekeyed here. The counter says how
    # much of it the centre's key space cannot reach, and how much of that the centre already maps from an old key.
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import centre_legacy_map as clm
    ms["unkeyed"] = clm.unkeyed_counts(ms.get("matches") or [], clm.load_centre_rows(os.path.join(ROOT, "match_center.json")))
    json.dump(ms, open(os.path.join(ROOT, "match_satellite.json"), "w", encoding="utf8"), ensure_ascii=False, indent=1)
    print(f"match_satellite.json: matches joined to live-feed {joined}, broadcasters added {added}, promoted to confirmed {promoted}")

if __name__ == "__main__": main()
