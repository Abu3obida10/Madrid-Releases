"""Reconcile the kickoff map against the published match_live rows in the window.

Joins Arabic-name map rows to match_live rows (English slugs, canonical ysscores
Arabic names) and attaches match_key/ys_match_id so any downstream join is exact.
Any live row in the window with no map entry is added, flagged as live-only.
Writes out/live_recon.json (consumed by kickmap.py).
"""
import json, re, difflib, datetime as dt

import window
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import ar_text as ar  # noqa: E402  the one Arabic fold
WIN = window.win()


def norm(s):
    s = ar.fold(s, form=None, keep='all', lower='after',
                   strip_after=r'\b(نادي|فريق|تحت\s*17|تحت\s*20|تحت\s*23)\b')
    return re.sub(r'\s+', ' ', re.sub(r'[^\w\u0600-\u06FF]+', ' ', s)).strip()


def sim(a, b):
    a, b = norm(a), norm(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    ta, tb = set(a.split()), set(b.split())
    j = len(ta & tb) / max(1, len(ta | tb))
    return max(j, difflib.SequenceMatcher(None, a, b).ratio())


def pair_sim(r, c):
    return (sim(r['home'], c['home_ar']) + sim(r['away'], c['away_ar'])) / 2.0


def main():
    live = json.load(open('ml_live.json'))
    rows = live.get('rows') or live.get('matches') or []
    # a published live row missing date/home_ar/away_ar/match_key cannot be joined; count it instead of crashing
    usable = [r for r in rows if (r.get('date') or '')[:10] and r.get('home_ar') and r.get('away_ar') and r.get('match_key')]
    unusable = [dict(match_key=r.get('match_key'), date=r.get('date'), home_ar=r.get('home_ar'), away_ar=r.get('away_ar'))
                for r in rows if r not in usable]
    win = [r for r in usable if WIN[0] <= r['date'][:10] <= WIN[1]]
    m = json.load(open('out/schedule_merge_dec4_7.json'))['matches']

    # candidate pairs, scored; exact kickoff is a strong bonus
    cands = []
    for i, r in enumerate(m):
        for j, c in enumerate(win):
            if r['date_cairo'] != c['date']:
                continue
            s = pair_sim(r, c)
            if c.get('kickoff_utc') == r.get('kickoff_utc'):
                s += 0.35
            if s >= 0.6:
                cands.append((s, i, j))
    cands.sort(reverse=True)
    used_m, used_l, match = set(), set(), {}
    for s, i, j in cands:
        if i in used_m or j in used_l:
            continue
        used_m.add(i)
        used_l.add(j)
        match[i] = (j, round(s, 3))

    missing = [win[j] for j in range(len(win)) if j not in used_l]

    rec = {
        'generated_at': dt.datetime.utcnow().isoformat() + 'Z',
        'live_updated_at': live.get('updated_at'),
        'live_window_rows': len(win),
        'live_rows_unusable': unusable,
        'map_rows': len(m),
        'matched': len(match),
        'unmatched_live': len(missing),
        # 2026-12-10: `i` is a position in out/schedule_merge_dec4_7.json, and the consumer used to join on
        # it - which put one fixture's key on another's names when the schedule file was regenerated after
        # this ran. The join field is the fixture the map row names; `i` stays for the printed diagnostics.
        'matches': [dict(i=i, j=j, score=s,
                         map_row_key='|'.join(((m[i].get('date_cairo') or '').strip(), (m[i].get('home') or '').strip(),
                                                (m[i].get('away') or '').strip())),
                         map_kickoff_utc=m[i].get('kickoff_utc'),
                         match_key=win[j].get('match_key'), ys_match_id=win[j].get('ys_match_id'),
                         live_home_ar=win[j].get('home_ar'), live_away_ar=win[j].get('away_ar'),
                         live_comp=win[j].get('competition_ar'), live_kickoff_utc=win[j].get('kickoff_utc'),
                         live_state=win[j].get('state'),
                         kickoff_agrees=bool(win[j].get('kickoff_utc') == m[i].get('kickoff_utc')))
                    for i, (j, s) in sorted(match.items())],
        'missing': [dict(match_key=c['match_key'], ys_match_id=c.get('ys_match_id'), date=c['date'],
                         kickoff_utc=c.get('kickoff_utc'), home_ar=c['home_ar'], away_ar=c['away_ar'],
                         comp=c.get('competition_ar'), state=c.get('state')) for c in missing],
    }
    json.dump(rec, open('out/live_recon.json', 'w'), ensure_ascii=False, indent=1)
    print('LIVE window rows', len(win), 'map rows', len(m), 'matched', len(match), 'unmatched live', len(missing),
          'unusable rows', len(unusable))
    for c in missing:
        print('  MISSING', c['date'], c.get('kickoff_utc'), c['home_ar'], '-', c['away_ar'], c['match_key'])
    disagree = [x for x in rec['matches'] if not x['kickoff_agrees']]
    print('  kickoff disagreements', len(disagree))
    for x in disagree:
        print('    ', x['match_key'], 'live', x['live_kickoff_utc'], 'vs map', m[x['i']]['kickoff_utc'])


if __name__ == '__main__':
    main()
