#!/usr/bin/env python3
"""sat_feeds.json refresh from https://live-feed.net/tv-guide (the page the owner gave). One GET, honest UA.
Values exactly as the page states them. Page times are Saudi time (UTC+3), stored as UTC.
Every channel of a match is kept (all countries, the page's country label stored as `country`), per satellite group.
Merges into the existing file: a match is replaced by key (kickoff, home_en, away_en); matches older than 3 days are dropped.
Usage: sat_feeds.py [--html FILE] [--now ISO]"""
import html, json, re, sys, datetime as dt, urllib.request, os
from net_url import quote_url  # a url that carries text is quoted before it reaches the network

URL = "https://live-feed.net/tv-guide"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Owner 2026-12-11 (parent): this page is retired as a source. Nothing fetches it any more - not this script, not
# the satellite workflow - and sat_feeds.json is no longer rebuilt from it. The file stays where it is with the
# dates it already carries; a value with a date on it can be judged, a deleted one cannot.
RETIRED = True
RETIRED_NOTE = ("sat_feeds.py is retired: the listing page it read is no longer a source we use "
                "(owner decision 2026-12-11). Nothing was fetched.")


def fetch():
    if RETIRED:
        raise SystemExit(RETIRED_NOTE)
    req = urllib.request.Request(quote_url(URL), headers={"User-Agent": "MadridTV-data/1.0 (+https://github.com/Abu3obida10/Madrid-Releases)"})
    return urllib.request.urlopen(req, timeout=30).read().decode("utf8")

def empty_state(t):
    """True when the page says, in its own markup, that there are no matches. False means it was not understood.

    2026-12-10: "صفر ماتشات بعد قراية ناجحة → exit 0 ... الماركرز نفسها مش موجودة → exit 1 و«الصفحة
    اتغيرت» تبقى كلام حقيقي." Before this, both states took the same exit: a day the source published nothing left
    the lane red with the message "page layout changed", which was false and sent every reader after the wrong cause.
    """
    return bool(re.search(r'class="sch-empty-state"', t or "") or re.search(r"No matches scheduled", t or "", re.I))


def source_date(t):
    """The date the page itself is serving, so a quiet day can be named instead of described."""
    m = re.search(r'data-server-date-value="([^"]*)"', t or "")
    return m.group(1) if m else None


def tp(s):
    m = re.match(r"\s*(\d+)\s*([HVLRhvlr])?\s*(\d+)?", s or "")
    if not m: return None, "", None
    return int(m.group(1)), (m.group(2) or "").upper(), int(m.group(3)) if m.group(3) else None

def sat_split(name):
    m = re.match(r"^(.*?)\s+(\d+(?:\.\d+)?\s*[EW])$", name.strip())
    if not m:
        m = re.match(r"^(.*?)\s+(\d+(?:\.\d+)?[EW])$", name.strip())
    return (m.group(1).strip(), m.group(2).replace(" ", "")) if m else (name.strip(), "")

def rows(h, group=None):
    out = []
    for m in re.finditer(r'<div class="sch-ch-row">(.*?)</div></div></div>(?=<div class="sch-ch-row">|</div></section>|<section|$)', h, re.S):
        out.append(m.group(1))
    return out

def parse_channels(h):
    """h: the full-channels html. Returns [channel dict]; the same channel in several groups is merged."""
    chans = {}
    order = []
    # top-level rows (before the first satellite group) carry their own satellite names; group rows use the group label
    parts = re.split(r'(<section class="sch-sat-block[^>]*>)', h)
    segs = [(None, parts[0])]
    for i in range(1, len(parts), 2):
        body = parts[i + 1]
        lab = re.search(r'sch-sat-group-label">([^<]*)<', body)
        segs.append((html.unescape(lab.group(1)) if lab else "", body))
    for grp, seg in segs:
        for rm in re.finditer(r'<div class="sch-ch-row"><div class="sch-ch-left">(.*?)<div class="sch-ch-right">(.*?)</div></div></div>(?=<div class="sch-ch-row">|</div></section>|<section|$)', seg, re.S):
            left, right = rm.group(1), rm.group(2)
            nm = re.search(r'sch-ch-name"><strong>([^<]*)</strong>', left)
            if not nm: continue
            name = html.unescape(nm.group(1)).strip()
            cm = re.search(r'sch-ch-commentator">(?:[^\w\u0600-\u06FF]*)([^<]*)<', left)
            com = html.unescape(cm.group(1)).strip() if cm else None
            ct = re.search(r'sch-row-icon-country"><img[^>]*title="([^"]*)"', left)
            country = html.unescape(ct.group(1)) if ct else None
            key = (name, country)
            if key not in chans:
                chans[key] = {"channel": name, "commentator": com or None, "satellites": []}
                if country: chans[key]["country"] = country
                order.append(key)
            c = chans[key]
            if com and not c["commentator"]: c["commentator"] = com
            if 'sch-online-badge' in right or grp == "Online":
                c["online_or_no_satellite_stated"] = True
                continue
            covs = re.split(r'<div class="sch-ch-coverage">', right)[1:]
            for cv in covs:
                sn = re.search(r'sch-ch-sat-name">([^<]*)<', cv)
                satname, pos = sat_split(html.unescape(sn.group(1)) if sn else (grp or ""))
                t = re.search(r'sch-ch-tp">([^<]*)<', cv)
                f, pol, sr = tp(html.unescape(t.group(1)) if t else "")
                if not f: continue
                s = {"satellite": satname, "position": pos, "frequency_mhz": f, "polarity": pol, "symbol_rate": sr}
                if "sch-beam-flag" in cv: s["narrow_beam"] = True
                if s not in c["satellites"]: c["satellites"].append(s)
    return [chans[k] for k in order]

def parse_page(t):
    arts = [m.start() for m in re.finditer(r'<article class="sch-match"', t)]
    res = []
    for n, a in enumerate(arts):
        end = arts[n + 1] if n + 1 < len(arts) else len(t)
        blk = t[a:end]
        tag = blk[:blk.find('>') + 1]
        fc = re.search(r'data-full-channels="([^"]*)"', tag)
        if not fc: continue
        h = json.loads(html.unescape(fc.group(1)))
        d = re.search(r'data-server-date="([^"]*)"', tag).group(1); tm = re.search(r'data-server-time="([^"]*)"', tag).group(1)
        ko = (dt.datetime.strptime(d + " " + tm, "%Y-%m-%d %H:%M") - dt.timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
        names = re.findall(r'data-i18n-en="([^"]*)" data-i18n-ar="([^"]*)"', blk)
        if len(names) < 2: continue
        lg = re.search(r'data-league-title="([^"]*)"', tag)
        res.append({"kickoff_utc": ko, "competition": html.unescape(lg.group(1)) if lg else "",
                    "home_en": html.unescape(names[0][0]), "away_en": html.unescape(names[1][0]),
                    "home_ar": html.unescape(names[0][1]), "away_ar": html.unescape(names[1][1]),
                    "match_key": None, "home_slug": None, "away_slug": None, "channels": parse_channels(h)})
    return res

def fold(s): return re.sub(r"[^a-z0-9\u0600-\u06FF]", "", (s or "").lower())

def join_keys(matches):
    p = os.path.join(ROOT, "match_channels.json")
    if not os.path.exists(p): return
    rows = json.load(open(p, encoding="utf8"))["matches"]
    for m in matches:
        c = []
        for r in rows:
            if r.get("kickoff_utc") != m["kickoff_utc"]: continue
            hn = {fold(x) for x in (r.get("home_aliases") or []) + [r.get("home"), r.get("home_en")] if x}
            an = {fold(x) for x in (r.get("away_aliases") or []) + [r.get("away"), r.get("away_en")] if x}
            def hit(names, en, ar): return fold(en) in names or fold(ar) in names
            if hit(hn, m["home_en"], m["home_ar"]) and hit(an, m["away_en"], m["away_ar"]): c.append(r)
        if len(c) == 1 and c[0].get("match_key"):
            m["match_key"] = c[0]["match_key"]; m["home_slug"] = c[0].get("home_slug"); m["away_slug"] = c[0].get("away_slug")


# Only the orbital neighbourhoods where two operators share the same slot cluster: Nilesat 7W / Eutelsat 8W,
# and Badr-Es'hail 26E / Es'hail 25.5E. A frequency that also exists on an unrelated satellite is never used to move a row.
NEIGHBORS = {"7.0W": ["8.0W"], "8.0W": ["7.0W"], "26.0E": ["25.5E"], "25.5E": ["26.0E"]}


def npos(p):
    """'7.0W' and '7.0°W' are the same position. The layer writes one spelling everywhere: 7.0W."""
    m = re.match(r"\s*([\d.]+)\s*[°]?\s*([EW])\s*$", p or "")
    return "%.1f%s" % (float(m.group(1)), m.group(2)) if m else (p or "")


def fold2(s):
    """fold() with the sport/sports spelling flattened, so 'Bein Sport 5' finds 'beIN Sports 5'."""
    return fold(s).replace("beinsports", "beinsport")


def verified_positions():
    """(frequency, polarity) -> [(position, satellite)] from the verified transponder layer (sat_frequencies.json)."""
    p = os.path.join(ROOT, "sat_frequencies.json")
    if not os.path.exists(p):
        return {}
    d = json.load(open(p, encoding="utf8"))
    idx = {}
    for t in d.get("transponders", []):
        idx.setdefault((round(t["frequency_mhz"]), t["polarity"]), []).append((npos(t["position"]), t["satellite"]))
    return idx


def verified_channels():
    """folded channel name -> [(frequency, polarity, position, satellite, beam)] from channel_sat_map.json."""
    p = os.path.join(ROOT, "channel_sat_map.json")
    if not os.path.exists(p):
        return {}
    d = json.load(open(p, encoding="utf8"))
    idx = {}
    for c in d.get("channels", []):
        rows = [(round(s["frequency_mhz"]), s["polarity"], npos(s["position"]), s["satellite"], s.get("beam"))
                for s in c.get("satellites", [])]
        if rows:
            idx[fold2(c["name"])] = rows
    return idx


def row_for_channel(name, s, vch):
    """A transponder the page states that the verified layer does not carry anywhere. Returns "replace" with the
    verified row when the channel itself is verified at the stated position (a MENA beam breaking a tie), "drop" when
    the channel is verified but not at that position, and None when the channel is not verified at all (left as
    stated, counted, never guessed)."""
    rows = vch.get(fold2(name))
    if not rows:
        return None
    here = [x for x in rows if x[2] == npos(s["position"])]
    if len(here) == 1:
        return ("replace", here[0])
    mena = [x for x in here if "mena" in (x[4] or "").lower()]
    if len(mena) == 1:
        return ("replace", mena[0])
    # not at the stated position: accept the verified row at a neighbouring position, when there is exactly one
    nb = [x for x in rows if x[2] in NEIGHBORS.get(npos(s["position"]), [])]
    if len(nb) == 1:
        return ("replace", nb[0])
    return ("drop", None)


def transponder_sources():
    """(frequency, polarity, position) -> source name, for the rows the layer carries from a non-KingOfSat source."""
    p = os.path.join(ROOT, "sat_frequencies.json")
    if not os.path.exists(p):
        return {}
    out = {}
    for t in json.load(open(p, encoding="utf8")).get("transponders", []):
        src = (t.get("source") or {})
        name = src.get("name") or ("kingofsat" if "kingofsat" in (src.get("url") or "") else "")
        if name and name != "kingofsat":
            out[(round(t["frequency_mhz"]), t["polarity"], npos(t["position"]))] = name
    return out


def fix_positions(matches, idx, vch):
    """The page labels some 8W transponders as Nilesat 7.0W. A transponder is only kept at the stated position when
    the verified layer has it there; when exactly one verified transponder carries the same frequency and polarity
    somewhere else, the row takes that position and keeps the stated one in position_stated. Anything else is left
    untouched and counted, never guessed."""
    stats = {"kept": 0, "corrected": 0, "replaced": 0, "ambiguous": 0, "dropped": 0, "unknown": 0}
    for m in matches:
        for c in m.get("channels", []):
            kept = []
            for s in c.get("satellites", []):
                cands = idx.get((round(s["frequency_mhz"]), s["polarity"]), [])
                here = [x for x in cands if x[0] == npos(s["position"])]
                if here:
                    if s.get("satellite") != here[0][1]:
                        s["satellite_stated"] = s.get("satellite")
                        s["satellite"] = here[0][1]
                        s["satellite_source"] = "sat_frequencies.json"
                    stats["kept"] += 1
                    kept.append(s)
                    continue
                near = [x for x in cands if x[0] in NEIGHBORS.get(npos(s["position"]), [])]
                if len(near) == 1:
                    s["position_stated"] = s["position"]
                    s["satellite_stated"] = s.get("satellite")
                    s["position"] = near[0][0]
                    s["satellite"] = near[0][1]
                    s["position_source"] = "sat_frequencies.json"
                    stats["corrected"] += 1
                    kept.append(s)
                else:
                    pick = row_for_channel(c.get("channel"), s, vch)
                    if pick is None:
                        stats["ambiguous" if cands else "unknown"] += 1
                        kept.append(s)
                        continue
                    if pick[0] == "drop":
                        stats["dropped"] += 1
                        continue
                    pick = pick[1]
                    s["frequency_stated"] = s["frequency_mhz"]
                    s["polarity_stated"] = s["polarity"]
                    s["position_stated"] = s["position"]
                    s["satellite_stated"] = s.get("satellite")
                    s["frequency_mhz"], s["polarity"], s["position"], s["satellite"] = pick[:4]
                    s["transponder_source"] = "channel_sat_map.json"
                    stats["replaced"] += 1
                    kept.append(s)
            c["satellites"] = kept
    srcs = transponder_sources()
    for m in matches:
        for c in m.get("channels", []):
            for s in c.get("satellites", []):
                s["position"] = npos(s["position"])
                k = (round(s["frequency_mhz"]), s["polarity"], s["position"])
                if k in srcs:
                    s["position_source"] = srcs[k]
    return stats


VERIFICATION = {
    "status": "unverified",
    "source": "live-feed.net/tv-guide",
    "source_retired": "2026-12-11",
    "why": ("the page this file was read from is retired and cannot be re-read, so nothing here is verified. Every row "
            "is kept exactly as it was read, with its read_at_utc, and a row stays unverified until a source we still "
            "read confirms it. Keeping the rows and their date is the point: a deleted row cannot be checked."),
}


def stamp_unverified(path=None):
    """Write the verification block onto the file that is already here, without reading the retired page.

    The file cannot be rebuilt (fetch() raises), so the marker is stamped by this function rather than typed into
    the JSON: one writer, one shape, and the dates are left exactly as they were read.
    """
    p = path or os.path.join(ROOT, "sat_feeds.json")
    d = json.load(open(p, encoding="utf8"))
    before = d.get("read_at_utc")
    d["verification"] = dict(VERIFICATION)
    json.dump(d, open(p, "w", encoding="utf8"), ensure_ascii=False, indent=1)
    assert json.load(open(p, encoding="utf8")).get("read_at_utc") == before, "the read date moved"
    return {"read_at_utc": before, "matches": len(d.get("matches") or []), "verification": d["verification"]["status"]}


def main():
    args = sys.argv[1:]
    if "--stamp-unverified" in args:
        print("stamped:", stamp_unverified())
        return
    if "--fix-positions-only" in args:
        p = os.path.join(ROOT, "sat_feeds.json")
        d = json.load(open(p, encoding="utf8"))
        stats = fix_positions(d["matches"], verified_positions(), verified_channels())
        d["position_fix"] = {"rule": "a transponder keeps the page's position only when the verified layer has it there; otherwise the single verified match wins and the stated position is kept in position_stated", "stats": stats}
        json.dump(d, open(p, "w", encoding="utf8"), ensure_ascii=False, indent=1)
        print("position fix:", stats)
        return
    try:
        t = open(args[args.index("--html") + 1], encoding="utf8").read() if "--html" in args else fetch()
    except Exception as e:  # noqa: BLE001 - a page that did not arrive is its own state, not a layout change
        sys.exit("the page could not be read (%s): file left unchanged" % e)
    now = dt.datetime.strptime(args[args.index("--now") + 1], "%Y-%m-%dT%H:%M:%SZ") if "--now" in args else dt.datetime.utcnow()
    new = parse_page(t)
    if not new:
        # three states used to land here as one message. Only the last of them is a defect on our side.
        if empty_state(t):
            print("no matches scheduled today (source date %s): the source says so itself, file left unchanged"
                  % (source_date(t) or "not stated"))
            return 0
        sys.exit("no matches parsed and the page carries no empty-state marker: page layout changed, "
                 "file left unchanged")
    if "--fix-positions-only" not in args:
        print("positions:", fix_positions(new, verified_positions(), verified_channels()))
    join_keys(new)
    p = os.path.join(ROOT, "sat_feeds.json")
    d = json.load(open(p, encoding="utf8"))
    k = lambda m: (m["kickoff_utc"], m["home_en"], m["away_en"])
    keep = {k(m): m for m in d["matches"] if dt.datetime.strptime(m["kickoff_utc"], "%Y-%m-%dT%H:%M:%SZ") > now - dt.timedelta(days=3)}
    for m in new: keep[k(m)] = m
    d["matches"] = sorted(keep.values(), key=lambda m: m["kickoff_utc"])
    d["read_at_utc"] = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    d["verification"] = dict(VERIFICATION)
    d["fields"]["channels[]"] = "channel, commentator|null, country (as labelled by the page), satellites[], online_or_no_satellite_stated?"
    d["fields"]["satellites[]"] = "satellite, position (e.g. 26.0E, 7.0W), frequency_mhz, polarity (H/V), symbol_rate, narrow_beam?"
    json.dump(d, open(p, "w", encoding="utf8"), ensure_ascii=False, indent=1)
    print("matches parsed:", len(new), "total:", len(d["matches"]), "channels:", sum(len(m["channels"]) for m in new))

if __name__ == "__main__": main()
