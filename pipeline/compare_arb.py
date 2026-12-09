import json, re, difflib
from collections import defaultdict
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import ar_text as ar  # noqa: E402  the one Arabic fold


def norm(s):
    return re.sub(r'[\s\-\u2013|]+', '', ar.fold(s, form=None, marks='', lower=False,
                                                strip=r'(تحت\s*17|سيدات)', keep='all'))


def sim(a, b):
    return difflib.SequenceMatcher(None, a, b).ratio()


def same_team(a, b):
    na, nb = norm(a), norm(b)
    if not na or not nb:
        return False
    if na == nb or na in nb or nb in na:
        return True
    for pref in ('بوروسيا', 'ديبورتيفو', 'اتلتيكو', 'نادى', 'نادي', 'كلوب', 'اف سي'):
        na = na.replace(pref, '')
        nb = nb.replace(pref, '')
    if na and nb and (na in nb or nb in na):
        return True
    return sim(na, nb) >= 0.72


def same_fixture(h1, a1, h2, a2):
    return (same_team(h1, h2) and same_team(a1, a2)) or (same_team(h1, a2) and same_team(a1, h2))


mine = json.load(open('fg_all2.json'))
ak = json.load(open('ak_days.json'))
ak_by_date = {}
for day in ak:
    ak_by_date[day['date']] = day

mismatch = []
nomatch = []
for r in mine:
    day = ak_by_date.get(r['date'])
    if not day:
        continue
    hit = None
    for m in day['matches']:
        if same_fixture(r['home'], r['away'], m['home'], m['away']):
            hit = m
            break
    if not hit:
        nomatch.append(r)
        continue
    t = hit['utc_time']
    if not t:
        continue
    utc = r['date'] + 'T' + t + ':00Z'
    if utc != r['utc']:
        mismatch.append(dict(filgoal_utc=r['utc'], arbkoora_utc=utc, comp=r['comp'], home=r['home'], away=r['away'],
                             ak_home=hit['home'], ak_away=hit['away'], ak_status=hit['status'], ak_url=hit['url']))

print('mine', len(mine), 'arbkoora rows', sum(d['n'] for d in ak))
print('kickoff mismatches', len(mismatch))
for m in mismatch:
    print('  MISMATCH', m['filgoal_utc'], 'vs', m['arbkoora_utc'], '|', m['comp'], '|', m['home'], '-', m['away'], '| ak:', m['ak_home'], '-', m['ak_away'])
print('no arbkoora match', len(nomatch))
for r in nomatch[:20]:
    print('  NOMATCH', r['date'], r['comp'], r['home'], '-', r['away'], r.get('utc'))
json.dump(dict(generated_at=__import__('datetime').datetime.utcnow().isoformat() + 'Z', mismatch=mismatch,
               nomatch=[dict(date=r['date'], comp=r['comp'], home=r['home'], away=r['away'], utc=r.get('utc')) for r in nomatch]),
          open('out/arb_compare.json', 'w'), ensure_ascii=False, indent=1)
