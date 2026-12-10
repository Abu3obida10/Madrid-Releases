import json, datetime as dt, re, difflib
from collections import Counter, defaultdict

import window
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import ar_text as ar  # noqa: E402  the one Arabic fold
WIN = window.win()  # today..today+3 in Cairo; moved forward with the day, never silently
rows = json.load(open('fg_all2.json'))
mc = json.load(open('mc_live3.json'))
fill = json.load(open('channel_fill.json'))


def norm(s):
    return re.sub(r'[\s\-\u2013|]+', '', ar.fold(s, form=None, marks='', lower=False,
                                                strip=r'تحت\s*17', keep='all'))


def sim(a, b):
    return difflib.SequenceMatcher(None, a, b).ratio()


def same_team(a, b):
    na, nb = norm(a), norm(b)
    if not na or not nb:
        return False
    if na == nb or na in nb or nb in na:
        return True
    for pref in ('بوروسيا', 'ديبورتيفو', 'اتلتيكو'):
        na = na.replace(pref, '')
        nb = nb.replace(pref, '')
    if na and nb and (na in nb or nb in na):
        return True
    return sim(na, nb) >= 0.72


def same_fixture(h1, a1, h2, a2):
    return (same_team(h1, h2) and same_team(a1, a2)) or (same_team(h1, a2) and same_team(a1, h2))


# ---------- kickoff evidence
links = {d['url']: d for d in json.load(open('ys_list_links2.json'))}
ev = defaultdict(list)
for f in ['ys_check1.jsonl', 'ys_check2.jsonl']:
    try:
        for line in open(f):
            r = json.loads(line)
            if not r.get('startDate') or '/ar/match/' not in (r.get('url') or ''):
                continue
            base = r['url'].split('/ar/match/')[1].split('/')[0]
            hit = [d for u, d in links.items() if '/ar/match/' + base + '/' in u]
            if hit:
                ev[r['startDate'][:16]].append(dict(home=hit[0]['home'], away=hit[0]['away'], source='ysscores JSON-LD', url=r['url'], read=r['read_at']))
    except FileNotFoundError:
        pass
for u, h, a, s, url, rd in [
    ('2026-12-05T12:30', 'تشيلسي', 'ليفربول', 'BBC', 'https://www.bbc.co.uk/sport/football/teams/chelsea/scores-fixtures', '2026-12-04T01:16:22Z'),
    ('2026-12-05T15:00', 'مانشستر يونايتد', 'كوفنتري سيتي', 'BBC', 'https://www.bbc.co.uk/sport/football/teams/manchester-united/scores-fixtures', '2026-12-04T01:16:22Z'),
    ('2026-12-05T20:00', 'برينتفورد', 'مانشستر سيتي', 'BBC', 'https://www.bbc.co.uk/sport/football/teams/manchester-city/scores-fixtures', '2026-12-04T01:16:23Z'),
    ('2026-12-06T15:15', 'أتليتك بلباو', 'ريال مدريد', 'FotMob LaLiga 87', 'https://www.fotmob.com/leagues/87/overview/x', '2026-12-04T01:16:36Z'),
    ('2026-12-06T16:00', 'أسكو دو كارا', 'الأهلي', 'FotMob CAF Confed 9468', 'https://www.fotmob.com/leagues/9468/overview/x', '2026-12-04T01:17:40Z'),
]:
    ev[u].append(dict(home=h, away=a, source=s, url=url, read=rd))


def two(r):
    return [e for e in ev.get((r['utc'] or '')[:16], []) if same_team(r['home'], e['home']) or same_team(r['away'], e['away'])]


# ---------- published channel file
pub = defaultdict(list)
for m in mc['matches']:
    if m.get('kickoff_utc'):
        pub[m['kickoff_utc']].append(m)


def pubmatch(r):
    best = None
    bestscore = 0
    for c in pub.get(r['utc'] or '', []):
        aliases = (c.get('home_aliases') or []) + [c.get('home')]
        aaliases = (c.get('away_aliases') or []) + [c.get('away')]
        for hh in aliases:
            for aa in aaliases:
                if same_fixture(r['home'], r['away'], hh, aa):
                    sc = sim(norm(r['home']), norm(hh)) + sim(norm(r['away']), norm(aa))
                    if sc > bestscore:
                        best, bestscore = c, sc
    return best


def chans(m):
    out = []
    for p in (m.get('pairs', []) or []):
        if p.get('channel'):
            out.append(dict(channel=p['channel'], commentator=p.get('commentator'), sources=p.get('sources'), origin=p.get('origin')))
    return out


# ---------- commentator lane fills
fills = fill['rows']
idx_full = {}
idx_cu = defaultdict(list)
idx_du = defaultdict(list)
fill_skipped = []
for f in fills:
    # another lane writes this file; a reformatted date or a dropped field must not stop the build
    cairo = (f.get('cairo') or '').split(' ')
    if len(cairo) != 2 or not f.get('comp') or not f.get('teams'):
        fill_skipped.append(dict(cairo=f.get('cairo'), comp=f.get('comp'), teams=f.get('teams')))
        continue
    d, t = cairo
    idx_full[(d, t, norm(f.get('comp')), norm(f.get('teams')))] = f
    idx_cu[(d, f.get('kickoff_utc'), norm(f.get('comp')))].append(f)
    idx_du[(d, norm(f.get('teams')))].append(f)
applied = 0
unmatched = 0

out = []
used = set()
conflicts = []
postponed = []
for r in rows:
    if not r.get('utc') or not r.get('kickoff_cairo'):
        postponed.append(dict(date_cairo=r['date'], comp=r['comp'], home=r['home'], away=r['away'],
                              status=r['status'], filgoal_url=r['url']))
        continue
    m = pubmatch(r)
    chs = chans(m) if m else []
    if m:
        used.add(id(m))
    if r['home'] == 'ديبورتيفو ألافيس' and r['away'] == 'إسبانيول' and r['date'] == '2026-12-06':
        conflicts.append(dict(fixture='ديبورتيفو ألافيس - إسبانيول', filgoal_date_cairo='2026-12-06 21:00', filgoal_utc=r['utc'],
                              displayed_cairo='2026-12-04 22:00', displayed_utc='2026-12-04T20:00:00Z',
                              reason='ysscores JSON-LD + FotMob say 2026-12-04T20:00:00Z; published channel file agrees; FilGoal row kept as conflict'))
        continue
    hits = two(r)
    names = [c['channel'] for c in chs]
    if r.get('channel') and r['channel'] not in names:
        names.append(r['channel'])
    src = ('published match_channels.json' if chs else None) or ('filgoal list page' if r.get('channel') else None)
    rec = dict(date_cairo=r['date'], kickoff_cairo=r['kickoff_cairo'].split(' - ')[-1], kickoff_utc=r['utc'], comp=r['comp'],
               home=r['home'], away=r['away'], status=r['status'],
               channel=' / '.join(names) if names else 'غير معروف', channels=names, channel_source=src,
               commentator=next((c['commentator'] for c in chs if c.get('commentator')), None),
               kickoff_source_names=[h['source'] for h in hits], two_sources=bool(hits), filgoal_url=r['url'], conflict=None,
               fill_verification=None, fill_sources=None)
    if not names:
        d = r['date']
        t = r['kickoff_cairo'].split(' - ')[-1]
        teams = norm(r['home'] + ' - ' + r['away'])
        f = idx_full.get((d, t, norm(r['comp']), teams))
        if not f:
            cand = idx_cu.get((d, r['utc'], norm(r['comp'])), [])
            if len(cand) == 1:
                f = cand[0]
        if not f:
            cand = idx_du.get((d, teams), [])
            if len(cand) == 1:
                f = cand[0]
        if f:
            rec['fill_verification'] = f.get('verification')
            rec['fill_sources'] = f.get('sources')
            if f.get('channel_ar') and f.get('channel_ar') != 'غير معروف':
                rec['channel'] = f['channel_ar']
                rec['channels'] = [f['channel_ar']]
                rec['channel_source'] = 'channel_fill_dec4_7.json (commentator lane)'
                applied += 1
        else:
            unmatched += 1
    out.append(rec)

# explicit added rows
# added_rows.json holds fixtures this lane added by hand. Only the ones inside the current window belong
# in the map: the file says window=[WIN[0], WIN[1]], so a row dated before it would contradict the header.
for a in [x for x in json.load(open('out/added_rows.json')) if WIN[0] <= x['date_cairo'] <= WIN[1]]:
    out.append(dict(date_cairo=a['date_cairo'], kickoff_cairo=a['kickoff_cairo'], kickoff_utc=a['kickoff_utc'], comp=a['comp'],
                    home=a['home'], away=a['away'], status=a['status'], channel=a['channel'], channels=[a['channel']],
                    channel_source=a['channel_source'], commentator=None, kickoff_source_names=a['kickoff_source_names'],
                    two_sources=a['two_sources'], filgoal_url=None, conflict=a['conflict'],
                    fill_verification=None, fill_sources=None))

# published rows in window with no FilGoal counterpart
published_no_kickoff = []
published_unusable = []
for m in mc['matches']:
    if id(m) in used:
        continue
    mdate = (m.get('date') or '')[:10]
    if not mdate:
        # no date at all: cannot be placed on any day. name it rather than drop it silently.
        # (a date outside the window is out of scope and is not listed here)
        if chans(m):
            # a row with a channel but no usable date cannot be placed on any day; name it rather than drop it silently
            published_unusable.append(dict(match_key=m.get('match_key'), date=m.get('date'), home=m.get('home'),
                                           away=m.get('away'), channels=[c['channel'] for c in chans(m)],
                                           reason='no usable date'))
        continue
    if not (WIN[0] <= mdate <= WIN[1]):
        continue
    chs = chans(m)
    if not chs:
        continue
    mko = m.get('kickoff_utc')
    if not mko:
        # no kickoff_utc means the row has no instant to place in matches[] (the postponed rows).
        # carry it by match_key instead of indexing a field it does not have; kickmap attaches it to the ledger.
        published_no_kickoff.append(dict(match_key=m.get('match_key'), date_cairo=mdate,
                                         comp=m.get('competition'),
                                         home=m.get('home_name_ar') or m.get('home'),
                                         away=m.get('away_name_ar') or m.get('away'),
                                         status=m.get('status'), channels=[c['channel'] for c in chs],
                                         commentator=next((c['commentator'] for c in chs if c.get('commentator')), None)))
        continue
    if any(o['kickoff_utc'] == mko and same_fixture(o['home'], o['away'], m.get('home'), m.get('away')) for o in out):
        continue
    # the value in this row is the publisher's own file, not FilGoal's print, so say so: without this
    # kickmap defaults the origin to filgoal and credits FilGoal with agreeing to a minute it never printed
    _hits = two(dict(utc=mko, home=m.get('home'), away=m.get('away')))
    out.append(dict(date_cairo=mdate, kickoff_cairo='', kickoff_utc=mko, comp=m.get('competition'),
                    home=m.get('home'), away=m.get('away'), status=m.get('status'),
                    channel=' / '.join(c['channel'] for c in chs), channels=[c['channel'] for c in chs],
                    channel_source='published match_channels.json',
                    commentator=next((c['commentator'] for c in chs if c.get('commentator')), None),
                    kickoff_source_names=['published match_channels.json'] + [h['source'] for h in _hits],
                    two_sources=bool(_hits), filgoal_url=None, kickoff_value_from='published match_channels.json',
                    conflict='published fixture not in FilGoal', fill_verification=None, fill_sources=None))

# kickoff overrides
try:
    ko = json.load(open('out/kickoff_overrides.json'))
except Exception:
    ko = []
for r in out:
    for o in ko:
        if r['kickoff_utc'] == o['filgoal_utc'] and same_team(r['home'], o['home']):
            r['kickoff_utc'] = o['new_utc']
            r['kickoff_cairo'] = o['new_cairo']
            r['two_sources'] = True
            r['kickoff_source_names'] = [x['name'] for x in o['sources']]
            # which source the value in this row actually comes from; kickmap uses it so FilGoal is not
            # counted as agreeing with a time it did not print
            r['kickoff_value_from'] = ' + '.join(x['name'] for x in o['sources'])
            r['conflict'] = dict(field='kickoff', filgoal=o['filgoal_says'],
                                 other=o['new_utc'] + ' (' + o['new_cairo'] + ' Cairo)',
                                 other_source=' + '.join(x['name'] for x in o['sources']),
                                 other_url=o['sources'][0]['url'], other_read_utc=o['sources'][0]['read_utc'],
                                 state='two independent sources win; FilGoal value kept as conflict')

# open conflicts
try:
    kc = json.load(open('out/kickoff_conflicts.json'))
except Exception:
    kc = []
for r in out:
    for c in kc:
        if r['kickoff_utc'] == c['utc'] and same_team(r['home'], c['home']):
            r['conflict'] = dict(field=c['field'], filgoal=c['filgoal'], other=c['other'], other_source=c['other_source'],
                                 other_url=c['other_url'], other_read_utc=c['other_read_utc'], state=c['state'])
            if c['field'] == 'kickoff':
                r['two_sources'] = False
                # policy: earliest of the two single-source values, marked غير مؤكد, other value kept as conflict
                import re as _re, datetime as _dt
                mm = _re.match(r'(\d{2}):(\d{2}) GMT', c['other'])
                if mm:
                    od = _dt.datetime.strptime(c['utc'][:10] + ' %s:%s' % mm.groups(), '%Y-%m-%d %H:%M')
                    fu = _dt.datetime.strptime(c['utc'][:16], '%Y-%m-%dT%H:%M')
                    if od < fu:
                        r['kickoff_utc'] = od.strftime('%Y-%m-%dT%H:%M:00Z')
                        r['kickoff_cairo'] = (od + _dt.timedelta(hours=2)).strftime('%d-%m-%Y - %H:%M')
                        r['kickoff_source_names'] = [c['other_source']]
                        r['kickoff_value_from'] = c['other_source']
                    else:
                        r['kickoff_value_from'] = 'filgoal'
                    r['kickoff_confidence'] = 'غير مؤكد'
                    r['kickoff_pick_rule'] = 'earliest of two single-source values (FilGoal not trusted for Iraq/La Liga)'

# fixture identity fix: opponent name from two agreeing sources (override file)
try:
    no = json.load(open('out/name_overrides.json'))
except Exception:
    no = []
for r in out:
    for o in no:
        if r['kickoff_utc'] == o['utc'] and same_team(r['home'], o['home']) and r['date_cairo'] == o['date']:
            r['conflict'] = dict(field='opponent_name', filgoal=o['filgoal_says'], other=o['away'], other_source=' + '.join(x['name'] for x in o['sources']),
                                 other_url=o['sources'][0]['url'], other_read_utc=o['sources'][0]['read_utc'], state=o['state'])
            r['away'] = o['away']
            r['two_sources'] = True
            r['kickoff_source_names'] = [x['name'] for x in o['sources']]

# merge published-only rows that share utc+comp with exactly one existing row
byu = defaultdict(list)
for r in out:
    byu[r['kickoff_utc']].append(r)
merged_ids = set()
for r in list(out):
    if r.get('conflict') != 'published fixture not in FilGoal':
        continue
    cands = [x for x in byu[r['kickoff_utc']] if x is not r]
    if len(cands) == 1 and norm(cands[0]['comp']) == norm(r['comp']):
        t = cands[0]
        for ch in r['channels']:
            if ch not in t['channels']:
                t['channels'].append(ch)
        if t['channel'] == 'غير معروف' and t['channels']:
            t['channel'] = ' / '.join(t['channels'])
            t['channel_source'] = r['channel_source']
        if not t.get('commentator') and r.get('commentator'):
            t['commentator'] = r['commentator']
        merged_ids.add(id(r))
out = [r for r in out if id(r) not in merged_ids]

# dedupe: same utc + same fixture -> merge channels
final = []
for r in sorted(out, key=lambda x: (x['kickoff_utc'] or '', 0 if x.get('filgoal_url') else 1, x['comp'] or '')):
    merged = False
    for f in final:
        if f['kickoff_utc'] == r['kickoff_utc'] and same_fixture(f['home'], f['away'], r['home'], r['away']):
            for ch in r['channels']:
                if ch not in f['channels']:
                    f['channels'].append(ch)
            if f['channel'] == 'غير معروف' and f['channels']:
                f['channel'] = ' / '.join(f['channels'])
                f['channel_source'] = r['channel_source']
            if not f.get('commentator') and r.get('commentator'):
                f['commentator'] = r['commentator']
            if not f['two_sources'] and r['two_sources']:
                f['two_sources'] = True
                f['kickoff_source_names'] = r['kickoff_source_names']
            if not f.get('conflict') and r.get('conflict'):
                f['conflict'] = r['conflict']
            merged = True
            break
    if not merged:
        final.append(r)

out = final
unk = [r for r in out if r['channel'] == 'غير معروف']
withch = [r for r in out if r['channel'] != 'غير معروف']
doc = dict(
    generated_at=dt.datetime.utcnow().isoformat() + 'Z', window=list(WIN),
    policy='channel: published match_channels.json > commentator lane channel_fill_dec4_7.json > FilGoal; غير معروف when none, never blank. kickoff: two-source value, the other kept as conflict.',
    published_channel_file=dict(url='https://raw.githubusercontent.com/Abu3obida10/Madrid-Releases/main/match_channels.json', stamp=mc.get('updated'), rows=len(mc['matches'])),
    commentator_fill_file=dict(rows=len(fills), generated=fill.get('generated'), known=sum(1 for f in fills if f.get('channel_ar') and f['channel_ar'] != 'غير معروف'), applied=applied, unmatched=unmatched),
    rows=len(out), with_channel=len(withch), unknown_channel=len(unk),
    two_source_rows=sum(1 for r in out if r['two_sources']),
    by_date={d: dict(total=sum(1 for r in out if r['date_cairo'] == d),
                     with_channel=sum(1 for r in out if r['date_cairo'] == d and r['channel'] != 'غير معروف'),
                     unknown=sum(1 for r in out if r['date_cairo'] == d and r['channel'] == 'غير معروف')) for d in WIN},
    by_comp_unknown=dict(Counter(r['comp'] for r in unk).most_common()),
    fill_skipped=fill_skipped, published_without_kickoff=published_no_kickoff,
    published_rows_unusable=published_unusable,
    conflicts=conflicts, postponed=postponed, matches=out)
json.dump(doc, open('out/schedule_merge_dec4_7.json', 'w'), ensure_ascii=False, indent=1)
print('rows', doc['rows'], 'with_channel', doc['with_channel'], 'unknown', doc['unknown_channel'], 'two_source', doc['two_source_rows'])
print('fills: known', doc['commentator_fill_file']['known'], 'applied', applied, 'unmatched', unmatched)
print(json.dumps(doc['by_date'], ensure_ascii=False))
