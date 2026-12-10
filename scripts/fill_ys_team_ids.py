#!/usr/bin/env python3
"""Read the 365scores competitor record for every standings row that still has no centre team id.

A row that carries a source_competitor_id and no ys_team_id joins a match by name, and a name is not an identity.
This reads the source record for each of those ids and writes a tie only when the record and the centre agree on a
Latin identity that no other centre team claims. Anything less certain stays empty and says why.

Output: data/ys_team_ties_read.json. Every tie carries the url read, when it was read, both names, and the rule
that matched them, so a number in the file can be traced to a source response.

    python3 scripts/fill_ys_team_ids.py --table match_table.json
"""
import argparse
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'data', 'ys_team_ties_read.json')
CENTRE = os.path.join(ROOT, 'club_profile', 'index.json')
URL = ('https://webws.365scores.com/web/competitors/?competitors=%s'
       '&appTypeId=5&langId=27&timezoneName=Egypt&userCountryId=63')
ATTEMPTS = 2          # the parent's limit: never re-read one id more than twice
CLUB_WORDS = {'fc', 'cf', 'sc', 'ac', 'afc', 'cd', 'ca', 'club', 'the', 'if', 'bk', 'fk', 'sk', 'as', 'us',
              'ss', 'ssc', 'cs', 'sv', 'vfl', 'vfb', 'tsg', 'fsv', 'kfc', 'krc', 'rcd', 'rc', 'ud', 'sd',
              'real', 'atletico', 'deportivo', 'sporting', 'racing', 'cd', 'calcio', 'ssd', 'acf', 'usd'}


def key(s):
    """The Latin identity of a name: no case, no spacing, no punctuation, no diacritics, no club words."""
    s = unicodedata.normalize('NFKD', str(s or ''))
    s = ''.join(c for c in s if not unicodedata.combining(c)).lower()
    s = re.sub(r'[^a-z0-9 ]+', ' ', s)
    words = [w for w in s.split() if w and w not in CLUB_WORDS]
    return ''.join(words)


def centre_teams():
    """{centre team id: name_latin} for every club the centre carries a Latin name for."""
    d = json.load(open(CENTRE, encoding='utf-8'))
    teams = d.get('teams') or {}
    return {str(tid): t.get('name_latin') for tid, t in teams.items() if t.get('name_latin')}


def match(competitor_key, teams):
    """(centre id, centre name, rule) when exactly one centre team answers to this Latin identity, else None.

    Exact identity first. Then a prefix: 365 prints "tottenham" for a club the centre calls "Tottenham Hotspur".
    A prefix that two centre teams share ("manchester") is not evidence, so it is not a tie.
    """
    if not competitor_key:
        return None
    exact = [(tid, n) for tid, n in teams.items() if key(n) == competitor_key]
    if len(exact) == 1:
        return exact[0][0], exact[0][1], 'same_latin_identity'
    if len(exact) > 1:
        return None
    near = [(tid, n) for tid, n in teams.items() if key(n).startswith(competitor_key) or competitor_key.startswith(key(n))]
    if len(near) == 1:
        return near[0][0], near[0][1], 'latin_identity_prefix'
    return None


def read_one(cid):
    """(record, error). Never more than ATTEMPTS requests for the same id."""
    last = None
    for attempt in range(ATTEMPTS):
        try:
            req = urllib.request.Request(URL % cid, headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req, timeout=25) as r:
                body = json.loads(r.read().decode('utf-8'))
            comps = (body.get('competitors') or [])
            if not comps:
                last = 'no competitor in the response'
                continue
            c = comps[0]
            return {'name_ar': c.get('name'), 'name_for_url': c.get('nameForURL'),
                    'country_id': c.get('countryId'),
                    'competitions': c.get('competitions') if isinstance(c.get('competitions'), list) else [],
                    'read_at_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}, None
        except Exception as e:                                    # noqa: BLE001 - the reason is the evidence
            last = '%s: %s' % (type(e).__name__, e)
            time.sleep(1.5 * (attempt + 1))
    return None, last


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--table', default=os.path.join(ROOT, 'match_table.json'))
    ap.add_argument('--sleep', type=float, default=0.0)
    ap.add_argument('--workers', type=int, default=6)
    a = ap.parse_args()

    table = json.load(open(a.table, encoding='utf-8'))
    need = {}
    for t in table.get('tables') or []:
        for r in (t.get('rows') or []):
            cid = r.get('source_competitor_id')
            if r.get('ys_team_id') or not cid:
                continue
            need.setdefault(str(cid), []).append({'name_ar': r.get('name_ar'),
                                                  'competition': t.get('league_name_latin')})

    teams = centre_teams()
    ties, ambiguous, unmatched, failed = [], [], [], []
    ids = sorted(need, key=lambda x: (len(x), x))
    with ThreadPoolExecutor(max_workers=max(1, a.workers)) as pool:
        reads = dict(zip(ids, pool.map(read_one, ids)))
    for cid in ids:
        rec, err = reads[cid]
        if err:
            failed.append({'c365_competitor_id': cid, 'source_url': URL % cid, 'error': err,
                           'rows': need[cid]})
            continue
        ck = key(rec['name_for_url'])
        got = match(ck, teams)
        row = {'c365_competitor_id': cid, 'c365_name_ar': rec['name_ar'],
               'c365_name_for_url': rec['name_for_url'], 'source_url': URL % cid,
               'read_at_utc': rec['read_at_utc'], 'standings_names_ar': [x['name_ar'] for x in need[cid]],
               'standings_competition': sorted({x['competition'] for x in need[cid] if x['competition']}),
               'latin_key': ck}
        if got:
            tid, tname, rule = got
            row.update({'centre_team_id': tid, 'centre_name_latin': tname, 'evidence_type': 'source_identity',
                        'rule': rule,
                        'evidence': '365scores prints competitor %s as "%s" (nameForURL "%s", read %s); the centre '
                                    'team %s carries name_latin "%s"; %s.'
                                    % (cid, rec['name_ar'], rec['name_for_url'], rec['read_at_utc'], tid, tname,
                                       'the two Latin identities are the same' if rule == 'same_latin_identity'
                                       else 'one is the whole of the other and no other centre team answers to it')})
            ties.append(row)
        else:
            rivals = [n for n in teams.values() if key(n).startswith(ck) or ck.startswith(key(n))] if ck else []
            row.update({'reason': 'more than one centre team answers to this Latin identity' if len(rivals) > 1
                                  else 'no centre club carries this Latin identity',
                        'rivals': sorted(rivals)[:6]})
            (ambiguous if len(rivals) > 1 else unmatched).append(row)
        if a.sleep:
            time.sleep(a.sleep)

    doc = {
        'schema': 'ys-team-ties-read/1',
        'read_me_first': 'Every number here counts what a source returned at the time it was read. A row says two '
                         'systems name the same club; it does not say anything either system says about the club is '
                         'right. A row left empty says why, and no id was guessed.',
        'what_this_is': 'One row per 365scores competitor id that a match_table standings row carried without a '
                        'centre team id. The tie is written only when the competitor record and the centre print a '
                        'Latin identity exactly one centre team answers to.',
        'rules': ['a tie needs one centre team answering to the competitor\'s Latin identity, exact or as the whole '
                  'of a longer name',
                  'two centre teams sharing that identity is not evidence: the row stays empty and names the rivals',
                  'no id is read more than twice in a run'],
        'measured_at_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'counts': {'competitor_ids_read': len(need), 'filled': len(ties),
                   'ambiguous_left_empty': len(ambiguous), 'unmatched_left_empty': len(unmatched),
                   'failed_read': len(failed)},
        'ties': ties, 'ambiguous': ambiguous, 'unmatched': unmatched, 'failed': failed,
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1, sort_keys=False)
        f.write('\n')
    print('ys_team_id reads: filled %d, ambiguous_left_empty %d, unmatched_left_empty %d, failed_read %d (of %d ids)'
          % (len(ties), len(ambiguous), len(unmatched), len(failed), len(need)))
    return 0 if not failed else 1


if __name__ == '__main__':
    sys.exit(main())
