#!/usr/bin/env python3
"""Attribution rules for league_scorers.json: which table may be published under which competition.

league_scorers.json resumes from the file it published last time, so a wrong body - once in the file - is carried
forward by every later run that cannot refetch it. Owner 2026-12-07: كأس السوبر الإسباني (139) was published with
الدوري المصري الممتاز's rows and كأس السوبر السعودي (10074) with دوري المؤتمر الأوروبي's, both byte-identical to the
league they copied and stamped with that league's updated time. The rules here make that unpublishable:

  * a body is published only when the row names the stats file it came from, and that file's league id is the row's;
  * a league page's stats links are used only for the league the page was asked for (a page can carry other links);
  * two competitions may not carry the same rows stamped at the same time.

Pure functions, no network and no file access: build_league_scorers.py calls them, tests/test_league_scorers.py
tests them.
"""
import json
import re

STATS_URL_RE = re.compile(r'https://data\.fotmob\.com/stats/(\d+)/season/(\d+)/([a-z_]+)\.json')


def league_of(url):
    """The league id a FotMob stats URL belongs to, or None when it is not one."""
    m = STATS_URL_RE.search(url or '')
    return m.group(1) if m else None


def body_is_sourced(row):
    """True when the row's tables can be attributed to its own league. A row with no tables is always fine."""
    if not (row.get('scorers') or row.get('assists')):
        return True
    return bool(row.get('source')) and league_of(row['source']) == str(row.get('fotmob_league_id'))


def pick_stats_urls(page, lid):
    """{stat name: url} from a league page, keeping only the links that belong to that league."""
    out = {}
    for m in STATS_URL_RE.finditer(page or ''):
        if m.group(1) == str(lid):
            out[m.group(3)] = m.group(0)
    return out


def repair_unsourced(rows, nows):
    """Drop every table that cannot be attributed to its own competition and say so on the row.

    Returns (rows, repaired). The row keeps its place in the file - the competition still exists, it just has no
    table this build can stand behind - and the note says why, so the drop is visible rather than silent.
    """
    repaired = []
    for i, r in enumerate(rows):
        if body_is_sourced(r):
            continue
        r = dict(r)
        r['status'] = 'no_source'
        r['scorers'] = []
        r['assists'] = []
        r['source'] = None
        r['season_id'] = None
        r['season_label'] = None
        r['updated'] = nows
        r['refresh_note'] = ('dropped a table it could not attribute to this competition at %s: the row named no '
                             'stats file of its own, or named another league\'s. Nothing is guessed.' % nows)
        rows[i] = r
        repaired.append(r)
    return rows, repaired


def guard_no_copies(rows):
    """Refuse to publish two competitions carrying the same rows stamped at the same time."""
    seen = {}
    for r in rows:
        if not (r.get('scorers') or r.get('assists')):
            continue
        key = (r.get('updated'),
               json.dumps(r.get('scorers') or [], ensure_ascii=False, sort_keys=True),
               json.dumps(r.get('assists') or [], ensure_ascii=False, sort_keys=True))
        if key in seen:
            a = seen[key]
            raise ValueError('refusing to publish %s (%s) with the same rows as %s (%s) at %s'
                             % (r.get('fotmob_league_id'), r.get('competition_ar'),
                                a.get('fotmob_league_id'), a.get('competition_ar'), r.get('updated')))
        seen[key] = r
