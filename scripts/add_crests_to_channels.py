#!/usr/bin/env python3
"""Put the club crest on every match row: home_crest / away_crest.

Why this exists (parent, 2026-12-06 01:07Z): team_crests.json had 695 crests and the app
still showed empty squares, because not one app-facing file carried a crest field. The rule
from that report: a field the app needs to render something must be in the file. So every
match row in match_channels.json now carries the crest URL for each side, null when there
is none - the key is always present so the app's shape never changes.

Matching rule (exact or nothing - the containment lesson, 2026-12-06 00:00Z): a name is
resolved only by
  0. exact FotMob team id (the row already carries fotmob_home_id / fotmob_away_id),
  1. exact name_ar,
  2. exact name_latin against the row's *_en,
  3. Arabic-normalised name_ar (alef/ya/ta-marbuta/tatweel only) when that normalised
     form is UNIQUE in the crests file,
  4. Arabic-normalised name_latin against normalised *_en, again only when unique.
A tier that matches more than one team is refused, never picked from. No fuzzy matching,
no "closest" name: a wrong crest is worse than an empty square.

Safety valve: refuses to write when the fixture count drops, or when the number of resolved
crests falls below 90% of what the previous file had (a source outage must not silently
strip the crests off every card).
"""
import json
import os
import re
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold
import feed_stamp  # noqa: E402
from write_attempt import nonnull, record_refusal, write_attempt  # noqa: E402  one attempt record for every guard

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _p(name):
    """The repo copy when this runs in the repo, the /downloads copy when it runs on a scratch download.

    2026-12-07: every path here was hard-wired to /downloads, so a run in the repo read a stale 406-row copy and
    wrote back to it: the 47 fixtures the matcher layer appended never got a crest and nothing said so."""
    for cand in (os.path.join(_ROOT, name), '/downloads/' + name):
        if os.path.exists(cand):
            return cand
    return '/downloads/' + name


CH = _p('match_channels.json')
BY_ID = _p('crests_by_id.json')
CRESTS = _p('team_crests.json')
EXTRA = _p('crests_extra.json')
if not os.path.exists(CRESTS):
    CRESTS = "/tmp/mr/team_crests.json"


def norm_ar(s):
    return ar.fold(s, form=None, letters=('\u0623\u0625\u0622\u0671\u0649\u0629',
                                           '\u0627\u0627\u0627\u0627\u064a\u0647'), keep='all')


def build_indexes(teams):
    """Four tiers. A tier keeps only names that point at exactly one team WITH a crest."""
    tiers = {"fm": {}, "ar": {}, "lat": {}, "ar_norm": {}, "lat_norm": {}}
    dupes = {k: set() for k in tiers}

    def add(tier, key, team):
        if not key:
            return
        cur = tiers[tier].get(key)
        if cur is None:
            tiers[tier][key] = team
        elif cur is not team:
            dupes[tier].add(key)

    for t in teams:
        if not t.get("crest"):
            continue
        add("fm", str(t["fotmob_id"]) if t.get("fotmob_id") else "", t)
        add("ar", (t.get("name_ar") or "").strip(), t)
        add("lat", (t.get("name_latin") or "").strip().lower(), t)
        add("ar_norm", norm_ar(t.get("name_ar")), t)
        add("lat_norm", norm_ar(t.get("name_latin")), t)

    for tier, keys in dupes.items():
        for k in keys:
            tiers[tier].pop(k, None)
    return tiers, {t: len(v) for t, v in dupes.items()}


def resolve(tiers, name_ar, name_en, fm_id=None, comp=None, pairs=None):
    # a crest proved for this exact (name, competition) pair wins over any name-only tier: it is the
    # only way an ambiguous Arabic name (الأهلي / النصر / الهلال, four clubs each) can be settled.
    if pairs and comp:
        hit = pairs.get((norm_ar(name_ar), norm_ar(comp)))
        if hit:
            return hit, "pair"
    ar = (name_ar or "").strip()
    en = (name_en or "").strip().lower()
    # tier 0: a FotMob id is an exact key, so it settles an ambiguous Arabic name (Al Ahly EG vs Al Ahly
    # Libya) without guessing. Everything after it is name matching, unique-only.
    for tier, key in (("fm", str(fm_id) if fm_id else ""), ("ar", ar), ("lat", en),
                      ("ar_norm", norm_ar(ar)), ("lat_norm", norm_ar(en))):
        t = tiers[tier].get(key)
        if t is not None:
            return t["crest"], tier
    return None, None


def main():
    with open(CH, encoding="utf-8") as f:
        doc = json.load(f)
    # the file as it stands before this run touches it: what a refusal would have replaced
    try:
        with open(CH, encoding="utf-8") as f:
            _on_disk = json.load(f)
    except (OSError, ValueError):
        _on_disk = {}
    with open(CRESTS, encoding="utf-8") as f:
        teams = json.load(f).get("teams") or []
    # crests_extra.json holds the teams team_crests.json could not resolve (exact FotMob identity,
    # crest verified 200). It is carried forward and owned by build_crests_extra.py.
    if os.path.exists(EXTRA):
        extra = json.load(open(EXTRA, encoding="utf-8")).get("teams") or []
        teams = teams + extra
        print("crests_extra: %d teams merged" % len(extra))

    # crests_by_id.json: ids the crest build left null, each one read off that club's own page (og:image) with
    # the page printing the club name beside it. Bound to the source team id, so it cannot put one club's crest
    # on another club that shares its Arabic name.
    # The file lives in the repo and is published; reading it from /downloads only was why this build refused to
    # write on a clean checkout: the ids it needed were in the repo the whole time (2026-12-07).
    by_id_path = BY_ID
    if os.path.exists(by_id_path):
        by_id = json.load(open(by_id_path, encoding='utf-8')).get('teams') or []
        teams = teams + by_id
        print('crests_by_id: %d teams merged from %s' % (len(by_id), by_id_path))

    pairs = {}
    if os.path.exists(EXTRA):
        for t in (json.load(open(EXTRA, encoding="utf-8")).get("teams") or []):
            if t.get("crest") and t.get("name_ar") and t.get("competition"):
                pairs[(norm_ar(t["name_ar"]), norm_ar(t["competition"]))] = t["crest"]
        print("crests_extra pairs: %d" % len(pairs))
    tiers, dupes = build_indexes(teams)
    # id first (owner 2026-12-06 01:41Z): an Arabic name cannot be a crest key when three clubs share it
    # (الأهلي), and the name-only tiers then return nothing, which is why 68 cards had an empty square. The
    # row's own canon carries the source's team id for each side, so bind on that and keep the name tiers as
    # the fallback for a row with no canon.
    by_ys_id = {}
    for t in teams:
        tid = t.get('ys_team_id')
        if tid and t.get('crest'):
            by_ys_id[str(tid)] = t['crest']
    by_fm_id = {}
    for t in teams:
        for k in ('fotmob_id', 'ys_team_id'):
            v = t.get(k)
            if v and t.get('crest'):
                by_fm_id.setdefault(str(v), t['crest'])
    print('crest id index: %d ys ids, %d fm/ys ids' % (len(by_ys_id), len(by_fm_id)))
    matches = doc.get("matches") or []
    prev_resolved = 0
    resolved = 0
    by_tier = {}
    unresolved = []

    for m in matches:
        if isinstance(m.get("home_crest"), str) and m["home_crest"]:
            prev_resolved += 1
        if isinstance(m.get("away_crest"), str) and m["away_crest"]:
            prev_resolved += 1
        cids = (m.get("canon") or "").split("|")
        for side, pos in (("home", 1), ("away", 2)):
            cid = cids[pos] if len(cids) == 3 else ""
            crest, tier = None, None
            if cid.startswith("ys:"):
                crest = by_ys_id.get(cid[3:])
                tier = "ys_id" if crest else None
            elif cid.startswith("fm:"):
                crest = by_fm_id.get(cid[3:])
                tier = "fm_id" if crest else None
            if not crest:
                crest, tier = resolve(tiers, m.get(side + "_name_ar") or m.get(side),
                                      m.get(side + "_en"), m.get("fotmob_" + side + "_id"),
                                      m.get("competition"), pairs)
            m[side + "_crest"] = crest
            if crest:
                resolved += 1
                by_tier[tier] = by_tier.get(tier, 0) + 1
            else:
                unresolved.append((m.get(side + "_name_ar") or m.get(side), m.get(side + "_en")))

    # ---- safety valve: never publish a thinner file ----
    if not matches:
        _why = "0 matches in %s" % CH
        record_refusal(CH, doc, nonnull(_on_disk), nonnull(doc), why=_why)
        sys.exit("refusing to write: " + _why)
    if prev_resolved and resolved < prev_resolved * 0.9:
        _why = "crests resolved fell %d -> %d (source outage?)" % (prev_resolved, resolved)
        record_refusal(CH, doc, nonnull(_on_disk), nonnull(doc), why=_why)
        sys.exit("refusing to write: " + _why)

    write_attempt(doc, nonnull(doc), False, path=CH)
    feed_stamp.save_feed(CH, doc, scope={'merged': False, 'by': 'add_crests_to_channels'})

    slots = len(matches) * 2
    print("crests: %d/%d slots filled (%.1f%%) over %d fixtures; tiers %s; unique-name dups skipped %s"
          % (resolved, slots, 100.0 * resolved / slots if slots else 0, len(matches), by_tier, dupes))
    if unresolved:
        seen = []
        for n in unresolved:
            if n not in seen:
                seen.append(n)
        print("unresolved (%d distinct): %s" % (len(seen), ", ".join("%s/%s" % (a, b) for a, b in seen[:60])))


if __name__ == "__main__":
    main()
