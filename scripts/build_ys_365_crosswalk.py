#!/usr/bin/env python3
"""Build ys team id -> 365scores competitor id, one proven pair at a time.

Why (parent 2026-12-06 05:39Z): the live mapper compares team NAMES, but after the key migration a
match key carries ids (date|HH:MM|ys:101745|ys:101667). The two id spaces are different - ys:281467
appears nowhere in the 365 payload - so a name match can never fire and map_log reads need 42,
mapped 0. This builds the crosswalk once, from evidence, instead of guessing at request time.

A pair is accepted only when ALL of these hold:
  1. the Arabic name matches exactly one 365 competitor at that kickoff (two candidates = rejected),
  2. kickoff_utc matches that game within 60 seconds (a name alone is not evidence),
  3. no conflict: one ys id never maps to two competitors and one competitor never maps to two ys ids.
Rejected candidates are written too, with the reason, so the misses are auditable and not silent.

usage: build_ys_365_crosswalk.py [--write] [--days N]
"""
import argparse
import datetime
import json
import os
import re
import sys
import time
import unicodedata
import urllib.request
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold
from net_url import quote_url  # a url that carries text is quoted before it reaches the network

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'ys_365_crosswalk.json')
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'
P = 'appTypeId=5&langId=27&timezoneName=Africa/Cairo&userCountryId=21&sports=1'
ALLSCORES = 'https://webws.365scores.com/web/games/allscores/?' + P + '&startDate=%s&endDate=%s'

# Pairs checked by hand on the 365scores competitor pages: the same club under the same Arabic name in both feeds,
# for teams whose fixtures never produced a kickoff vote. (ys id, 365 competitor id, name, competition) and, for a
# pair proven from a fixture or read where the two feeds spell the club differently, a fifth element saying where
# the identity was read. A pair without a source is a number, not a value (parent 2026-12-11).
# The sixth element says how far that source was checked, and there are only two answers:
#   REVERIFIED_NOW          - read from the source in this round of work, so the next reader can re-read it today.
#   RECORDED_NOT_REVERIFIED - the note where the pair was first recorded, carried here as it was written; nobody
#                             went back to the page this round, so the pair is only as good as that record.
# A pair is never REVERIFIED_NOW because it was re-typed. (parent 2026-12-11: record the old ones as
# recorded_not_reverified, and keep the test able to tell the two apart.)
# The seventh element is the read time of a REVERIFIED_NOW pair (2026-12-11T01:05Z): the moment the source was read,
# written as a field so the file's stamp can be derived from its own content instead of typed beside it.
# The evidence object says what was checked in the same breath as the pair: `checked` is written only for a pair
# read from its source in this round, and a pair carried from an older note carries no `checked` at all. A free-text
# field that describes a check cannot be left saying the page was read when nobody went back to it (parent
# 2026-12-11); the status is `reverification`, and the note stays in `because` as it was written, with its date.
REVERIFIED_NOW = 'reverified_now'
# The note a pair was recorded from says a page was read on the day it was written. Carried as-is beside a pair
# nobody went back to, it is a second voice in the same row - the status says not verified and the note says
# checked - and a reader believes whichever he reads first. The carried note keeps every word and gains its
# status in front of it (parent 2026-12-11).
NOT_REVERIFIED = 'not re-verified this round: '
RECORDED_NOT_REVERIFIED = 'recorded_not_reverified'
PINNED = [
    ('ys:8370', '174', 'رايو فاييكانو', 'الدوري الإسباني',
     'the PINNED header of 2026-12-06: checked by hand on the 365scores competitor page, the same club under the same Arabic name in both feeds',
     RECORDED_NOT_REVERIFIED),
    ('ys:9800', '762', 'سانت ميرين', 'الدوري الإسكتلندي الممتاز',
     'the PINNED header of 2026-12-06: checked by hand on the 365scores competitor page, the same club under the same Arabic name in both feeds',
     RECORDED_NOT_REVERIFIED),
    ('ys:10212', '892', 'ماريتيمو', 'الدوري البرتغالي',
     'the PINNED header of 2026-12-06: checked by hand on the 365scores competitor page, the same club under the same Arabic name in both feeds',
     RECORDED_NOT_REVERIFIED),
    ('ys:158085', '927', 'آروكا', 'الدوري البرتغالي',
     'the PINNED header of 2026-12-06: checked by hand on the 365scores competitor page, the same club under the same Arabic name in both feeds',
     RECORDED_NOT_REVERIFIED),
    ('ys:8622', '957', 'قونيا سبور', 'الدوري التركي',
     'the PINNED header of 2026-12-06: checked by hand on the 365scores competitor page, the same club under the same Arabic name in both feeds',
     RECORDED_NOT_REVERIFIED),
    ('ys:4081', '996', 'غازي عنتاب', 'الدوري التركي',
     'the PINNED header of 2026-12-06: checked by hand on the 365scores competitor page, the same club under the same Arabic name in both feeds',
     RECORDED_NOT_REVERIFIED),
    ('ys:4678', '1009', 'ألانيا سبور', 'الدوري التركي',
     'the PINNED header of 2026-12-06: checked by hand on the 365scores competitor page, the same club under the same Arabic name in both feeds',
     RECORDED_NOT_REVERIFIED),
    ('ys:7866', '5450', 'أورلاندو بايرتس', 'دوري أبطال أفريقيا',
     'the PINNED header of 2026-12-06: checked by hand on the 365scores competitor page, the same club under the same Arabic name in both feeds',
     RECORDED_NOT_REVERIFIED),
    # Owner 2026-12-08 (parent 13:04Z): today's four Egyptian Premier League fixtures. Checked against the 365scores
    # payload itself (competitionId 552, games 4804766-4804769): the competitor ids and the Arabic names below are what
    # 365 returns, and the kickoffs are 15:00Z and 18:00Z, the same as the centre's. Pinned because these fixtures never
    # produce a kickoff vote, so the builder cannot pair them on its own and the Egyptian league stays silent.
    ('ys:101747', '8306', 'طلائع الجيش', 'الدوري المصري',
     'the PINNED note of 2026-12-08 (parent 13:04Z): read from the 365scores payload itself, competitionId 552, games 4804766-4804769 - the competitor id and the Arabic name are what 365 returns',
     RECORDED_NOT_REVERIFIED),
    ('ys:205190', '8311', 'وادي دجلة', 'الدوري المصري',
     'the PINNED note of 2026-12-08 (parent 13:04Z): read from the 365scores payload itself, competitionId 552, games 4804766-4804769 - the competitor id and the Arabic name are what 365 returns',
     RECORDED_NOT_REVERIFIED),
    ('ys:687954', '50527', 'البنك الاهلي', 'الدوري المصري',
     'the PINNED note of 2026-12-08 (parent 13:04Z): read from the 365scores payload itself, competitionId 552, games 4804766-4804769 - the competitor id and the Arabic name are what 365 returns',
     RECORDED_NOT_REVERIFIED),
    ('ys:178268', '8308', 'الجونة', 'الدوري المصري',
     'the PINNED note of 2026-12-08 (parent 13:04Z): read from the 365scores payload itself, competitionId 552, games 4804766-4804769 - the competitor id and the Arabic name are what 365 returns',
     RECORDED_NOT_REVERIFIED),
    ('ys:608449', '50882', 'سيراميكا كليوباترا', 'الدوري المصري',
     'the PINNED note of 2026-12-08 (parent 13:04Z): read from the 365scores payload itself, competitionId 552, games 4804766-4804769 - the competitor id and the Arabic name are what 365 returns',
     RECORDED_NOT_REVERIFIED),
    ('ys:101757', '8310', 'المقاولون العرب', 'الدوري المصري',
     'the PINNED note of 2026-12-08 (parent 13:04Z): read from the 365scores payload itself, competitionId 552, games 4804766-4804769 - the competitor id and the Arabic name are what 365 returns',
     RECORDED_NOT_REVERIFIED),
    ('ys:101766', '8312', 'الاتحاد السكندري', 'الدوري المصري',
     'the PINNED note of 2026-12-08 (parent 13:04Z): read from the 365scores payload itself, competitionId 552, games 4804766-4804769 - the competitor id and the Arabic name are what 365 returns',
     RECORDED_NOT_REVERIFIED),
    ('ys:101754', '8300', 'الشرقية إنبي', 'الدوري المصري',
     'the PINNED note of 2026-12-08 (parent 13:04Z): read from the 365scores payload itself, competitionId 552, games 4804766-4804769 - the competitor id and the Arabic name are what 365 returns',
     RECORDED_NOT_REVERIFIED),
    # Parent 2026-12-11: Bolton, proven from the fixture rather than from the spelling. The two feeds name the club
    # differently (365 «بولتون وانديررز», ys «بولتون واندررز»), so neither the exact-name vote nor the name fallback
    # can pair them, and the Championship's cross-check reported the row as "not in the published table".
    ('ys:8559', '118', 'بولتون وانديررز', 'دوري الدرجة الأولى الإنجليزي',
     '365 game 4745987 read 2026-12-10T23:05Z (01:05 EET) from webws.365scores.com/web/game/?gameId=4745987: kickoff '
     '2026-12-08T21:45+02:00 (19:45Z), home competitor 28 سوانزي سيتي 1-2 away competitor 118 بولتون وانديررز. The ys '
     'side of the same fixture is match_key 2026-12-08|19:45|ys:10003|ys:8559 in match_details/, away بولتون '
     'واندررز, same kickoff, same 1-2, and ys:10003 is already paired to competitor 28 from this fixture - so the '
     'away side of a fixture already joined on the home side is 8559 = 118.',
     REVERIFIED_NOW, '2026-12-10T23:05Z'),
]


def norm(s):
    return ar.fold(s, letters=ar.LETTERS_WIDE, lower='after')


def get(url):
    req = urllib.request.Request(quote_url(url), headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def games_for(date_iso, cache):
    if date_iso in cache:
        return cache[date_iso]
    y, m, d = date_iso.split('-')
    ds = '%s/%s/%s' % (d, m, y)
    try:
        j = get(ALLSCORES % (ds, ds))
        cache[date_iso] = j.get('games') or []
    except Exception as e:
        print('  365 fetch failed for %s: %s' % (date_iso, e))
        cache[date_iso] = []
    time.sleep(0.6)
    return cache[date_iso]


def content_as_of(doc):
    """The newest read time the document's own evidence carries, or None when it carries none.

    Read from the `read_at` field of a pair, never from prose: the notes quote fixture kickoffs and header dates,
    and a stamp that took the newest timestamp in the text would be a stamp about a kickoff, not about a read.
    """
    times = [p['evidence']['read_at'] for p in doc.get('pairs') or []
             if isinstance(p.get('evidence'), dict) and p['evidence'].get('read_at')]
    return max(times) if times else None


def merge_pinned(pairs, conflicts, pinned=PINNED):
    """Add the hand-checked pairs that no kickoff vote produced, and return the ones added.

    A vote always wins: a pinned pair whose ys id or competitor id is already mapped to something else is recorded
    in `conflicts` and the vote-derived pair stays. A pinned pair that a vote already produced is left alone.
    """
    have_ys = {p['ys_id']: p['c365'] for p in pairs}
    have_c = {p['c365']: p['ys_id'] for p in pairs}
    added = []
    for entry in pinned:
        ys_id, c365, name, comp = entry[:4]
        because = entry[4] if len(entry) > 4 else None
        reverification = entry[5] if len(entry) > 5 else None
        read_at = entry[6] if len(entry) > 6 else None
        if reverification == REVERIFIED_NOW and not read_at:
            # a pair read this round knows when it was read. Without that moment the file cannot say how old its
            # own content is, and a stamp typed beside the content is the thing this replaces (parent 2026-12-11).
            raise ValueError('%s is marked %s but carries no read time' % (ys_id, REVERIFIED_NOW))
        if have_ys.get(ys_id) == c365:
            continue
        if ys_id in have_ys or c365 in have_c:
            conflicts.append({'ys_id': ys_id, 'c365': c365,
                              'reason': 'pinned pair contradicts the kickoff evidence: ys maps to %s, competitor maps '
                                        'to %s' % (have_ys.get(ys_id), have_c.get(c365))})
            continue
        have_ys[ys_id] = c365
        have_c[c365] = ys_id
        evidence = {'source': 'pinned', 'ys_name': name, 'c365_name': name, 'competition': comp}
        if reverification == REVERIFIED_NOW:
            # written only where it is true: the pair was read from its source in this round of work. A pair
            # carried from an older note gets no `checked` key, so no field here claims a page was read today.
            evidence['checked'] = ('read from the source in this round of work: the pair is what that read '
                                   'returned')
            evidence['read_at'] = read_at
        if reverification:
            evidence['reverification'] = reverification
        if because:
            evidence['because'] = because if reverification == REVERIFIED_NOW else NOT_REVERIFIED + because
        pairs.append({'ys_id': ys_id, 'c365': c365, 'evidence': evidence,
                      'votes': 0, 'names': [name], 'pinned': True})
        added.append((ys_id, c365))
    return added


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--days', type=int, default=0, help='only matches within N days of now')
    a = ap.parse_args()
    ch = json.load(open(os.path.join(ROOT, 'match_channels.json'), encoding='utf-8'))
    canon = {}
    try:
        tc = json.load(open(os.path.join(ROOT, 'team_canon.json'), encoding='utf-8'))
        for t in tc.get('teams') or []:
            if str(t.get('cid', '')).startswith('ys:'):
                canon[t['cid']] = [n for n in (t.get('names_ar') or []) if n]
    except Exception as e:
        print('team_canon not used:', e)
    rows = [m for m in (ch.get('matches') or []) if '|ys:' in str(m.get('match_key')) and m.get('kickoff_utc')]
    print('channel rows with ys ids and a kickoff: %d' % len(rows))

    cache = {}
    votes = {}
    rejected = []
    now = datetime.datetime.now(datetime.timezone.utc)
    for m in rows:
        key = m['match_key']
        parts = key.split('|')
        if len(parts) != 4:
            continue
        hid, aid = parts[2], parts[3]
        if not (hid.startswith('ys:') and aid.startswith('ys:')):
            continue
        try:
            ko = datetime.datetime.fromisoformat(m['kickoff_utc'].replace('Z', '+00:00'))
        except Exception:
            rejected.append({'match_key': key, 'reason': 'unparsable kickoff_utc %r' % m.get('kickoff_utc')})
            continue
        if a.days and abs((ko - now).total_seconds()) > a.days * 86400:
            continue
        day = ko.astimezone(datetime.timezone.utc).strftime('%Y-%m-%d')
        nxt = (ko.astimezone(datetime.timezone.utc) + datetime.timedelta(days=1)).strftime('%Y-%m-%d')
        near = list(games_for(day, cache))
        if nxt != day:
            near.extend(games_for(nxt, cache))
        for side, ys_id, name in (('home', hid, m.get('home_name_ar') or m.get('home')),
                                  ('away', aid, m.get('away_name_ar') or m.get('away'))):
            wants = {norm(n) for n in ([name] + canon.get(ys_id, [])) if norm(n)}
            cands = []
            for g in near:
                try:
                    gk = datetime.datetime.fromisoformat(str(g.get('startTime')).replace('Z', '+00:00'))
                except Exception:
                    continue
                if abs((gk - ko).total_seconds()) > 60:
                    continue
                c = g.get('homeCompetitor' if side == 'home' else 'awayCompetitor') or {}
                if not c.get('id'):
                    continue
                cnames = {norm(c.get('name')), norm(c.get('shortName'))}
                if wants & cnames:
                    cands.append((str(c['id']), c.get('name'), str(g.get('id'))))
            seen = {}
            for cid, cname, gid in cands:
                seen.setdefault(cid, (cid, cname, gid))
            cands = list(seen.values())
            if len(cands) == 1:
                votes.setdefault((ys_id, cands[0][0]), []).append({
                    'match_key': key, 'side': side, 'ys_name': name, 'c365_name': cands[0][1],
                    'game_id': cands[0][2], 'kickoff_utc': m['kickoff_utc']})
            elif not cands:
                rejected.append({'match_key': key, 'side': side, 'ys_id': ys_id, 'ys_name': name,
                                 'reason': 'no 365 competitor with this name at this kickoff'})
            else:
                rejected.append({'match_key': key, 'side': side, 'ys_id': ys_id, 'ys_name': name,
                                 'reason': '%d candidates at this kickoff' % len(cands),
                                 'candidates': [{'c365': c[0], 'name': c[1]} for c in cands]})

    by_ys, by_c = {}, {}
    for (ys_id, c365) in votes:
        by_ys.setdefault(ys_id, set()).add(c365)
        by_c.setdefault(c365, set()).add(ys_id)
    pairs, conflicts = [], []
    for (ys_id, c365), ev in sorted(votes.items()):
        if len(by_ys[ys_id]) > 1 or len(by_c[c365]) > 1:
            conflicts.append({'ys_id': ys_id, 'c365': c365,
                              'reason': 'conflicting pairs: ys maps to %d, competitor maps to %d'
                                        % (len(by_ys[ys_id]), len(by_c[c365]))})
            continue
        pairs.append({'ys_id': ys_id, 'c365': c365, 'evidence': ev[0],
                      'votes': len(ev), 'names': sorted({e['c365_name'] for e in ev})})
    pinned = merge_pinned(pairs, conflicts)
    doc = {
        'schema': 1,
        'note': ('ys team id -> 365scores competitor id, built only from pairs where the Arabic name matched '
                 'exactly one competitor at a kickoff within 60s and nothing conflicted, plus the hand-checked '
                 'PINNED pairs whose teams never produced a kickoff vote. Rejected candidates are kept so the '
                 'misses stay auditable.'),
        'generated_at': datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'content_as_of': None,
        'pairs': pairs, 'conflicts': conflicts, 'rejected': rejected,
        'stats': {'pairs': len(pairs), 'pinned': len(pinned), 'conflicts': len(conflicts),
                  'rejected': len(rejected), 'ys_ids': len(by_ys), 'c365_ids': len(by_c)},
    }
    # derived from the document's own text, never typed: the newest read time any evidence line carries. A patch
    # that adds a read later than the build moves this stamp with the content it added, and one that forgets is
    # caught by the test that compares the two instead of being served as a fresh file (parent 2026-12-11).
    doc['content_as_of'] = content_as_of(doc) or doc['generated_at']
    print('pairs %d | pinned %d | conflicts %d | rejected %d | ys ids seen %d'
          % (len(pairs), len(pinned), len(conflicts), len(rejected), len(by_ys)))
    for r in rejected[:5]:
        print('  REJECT %s: %s' % (r.get('ys_id'), r.get('reason')))
    if a.write:
        tmp = OUT + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
        os.replace(tmp, OUT)
        print('written', OUT)
    return 0


if __name__ == '__main__':
    sys.exit(main())
