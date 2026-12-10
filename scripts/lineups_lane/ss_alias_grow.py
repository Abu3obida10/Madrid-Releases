#!/usr/bin/env python3
"""Turn the evidence the resolver already recorded into map entries, so the map grows by itself.

Why this exists (measured 2026-12-10): data/ss_aliases.json had 69 entries and nothing in the repo writes it.
`rg ss_aliases` returned three places - ss_prep.py reading it and two tests reading it - so every entry was added
by hand after someone read a row and noticed. A club that enters without an entry keeps no id until a person
looks, and the rows that would have said so were already carrying the evidence.

The resolver records that evidence on every row: `refused_h` / `refused_a` (candidates the guard refused, with the
id, the source's English name, its Arabic and the reason) and `ambig_h` / `ambig_a` (two clubs answering to one
name). This pass reads the last run, finds a witness for each name, and writes the entry when the witness picks
one club.

Three kinds of witness, in this order:

  match_page    the fixture's own 365 page names both clubs in Latin (data/... `channel_provenance.source_url`,
                e.g. Omonia-Nicosia-vs-Celtic-FC). If that name picks exactly one candidate, the entry is written.
                Measured 2026-12-10: this decided 8 of the 20 names that needed an entry.
  club_fixtures the match page does not discriminate but the candidate's own fixtures do: بورنموث has three
                candidates named Bournemouth in England, and id 60 plays Premier League fixtures while 57911
                plays the Hampshire Senior Cup and 506079 the Wessex League, so the league our fixture is in
                picks 60. This pass does not fetch those fixtures - it queues the case with
                `wanted: club_fixtures`, because the answer lives in the source and not in this file.
  none          no page and no candidate: بئر السبع and بافوس have no 365 page anywhere in our own data, so
                nothing says which of the two Nicosia-sized clubs each one is. They stay empty and are recorded.
                A recorded emptiness is cheaper than an invented id, and the count is printed on every run.

A witness picks a club; it does not overrule the guard. `guard.level_verdict` still runs on the pick, because the
page's own name is not enough to make a team the same team: «Ajax Amsterdam» on the page is «Ajax Amsterdam Xi»
(a reserve side) in the search, and «AC Sparta Praha» on the page is a futsal club in the search. Both matched the
page's name exactly and both are refused; the row is queued as
`witness_picks_a_candidate_the_guard_refuses`. An entry says two names are one club - it never says a futsal side
is the football club or a reserve side is the first team.

A name the witness does not settle goes to data/ss_alias_queue.json with everything that was collected, for a
person. The pass never picks by list order and never picks "the closest": one witness, one club, or the queue.

Measured on 2026-12-10 against the 23 names that needed a hand entry that day: the pass writes 11 by itself, all
11 with the same id a person wrote by hand; 10 go to the queue (2 refused by the guard, 2 ambiguous on the page,
6 whose club the search did not return); 2 stay empty (بئر السبع, بافوس).

This pass writes nothing inside the checkout. The lane's rule (tests/test_lineups_lane_writes_nothing_published.py,
owner 2026-12-09: "مفيش سكريبت في اللين بيكتب على ملف بنشره") is that a lane script touches no repo file, and
data/ss_aliases.json is a repo file. So the pass writes its decisions to /tmp/ss_alias_grow.json and
scripts/apply_ss_aliases.py is the one deliberate step that merges them into the map, where the change shows up in
`git diff` before anyone commits it. Two commands, no reading of rows by a person:

    python3 scripts/lineups_lane/ss_alias_grow.py
    python3 scripts/apply_ss_aliases.py

usage: ss_alias_grow.py [--rows PATH] [--centre PATH] [--aliases PATH]
"""
import json
import os
import re
import sys
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
import ss_name_guard as guard  # noqa: E402

ROWS = os.path.join(ROOT, 'data', 'sofascore_lineups.json')
CENTRE = os.path.join(ROOT, 'match_center.json')
ALIASES = os.path.join(ROOT, 'data', 'ss_aliases.json')
PROPOSAL = '/tmp/ss_alias_grow.json'   # what this pass decided; scripts/apply_ss_aliases.py merges it

SIMILAR_FLOOR = 0.85   # only to recognise one club written two ways; uniqueness still decides


# The club words the source writes in Latin. guard._DROP already carries fc/club/sc/cf/the; the page adds afc
# («AFC Bournemouth»), which is the same club as «Bournemouth» and not a second one.
_DROP = set(guard._DROP) | {'afc'}


def fold(text):
    """A name for comparison: accents gone, lower case, club words gone."""
    s = unicodedata.normalize('NFKD', str(text or ''))
    s = ''.join(c for c in s if not unicodedata.combining(c)).lower()
    words = [w for w in re.split(r'[^a-z0-9]+', s) if w and w not in _DROP]
    return ' '.join(words)


def page_clubs(centre, match_key):
    """The two clubs the fixture's own 365 page names, in Latin, or None when the row has no page.

    ysscores writes them in the URL: /ar/match/6112343/Omonia-Nicosia-vs-Celtic-FC.
    """
    row = (centre or {}).get(match_key)
    if not row:
        return None
    for key in ('channel_provenance', 'commentator_provenance'):
        url = ((row.get(key) or {}).get('source_url') or '').strip()
        if '/match/' not in url:
            continue
        parts = [p for p in url.split('/match/')[-1].strip('/').split('/') if p]
        if len(parts) < 2:          # the id is its own segment: /match/6112343/Omonia-Nicosia-vs-Celtic-FC
            continue
        tail = parts[-1]
        if '-vs-' not in tail:
            continue
        home, away = tail.split('-vs-', 1)
        from urllib.parse import unquote
        return {'url': url, 'home': unquote(home).replace('-', ' ').strip(),
                'away': unquote(away).replace('-', ' ').strip()}
    return None


def _similar(a, b):
    import difflib
    return difflib.SequenceMatcher(None, a, b).ratio()


def _sorted_tokens(text):
    """The same words in any order: «Petrol Asyut» and «Asyut Petroleum SC» are one club, and the source writes
    them in the other order."""
    return ' '.join(sorted(fold(text).split()))


def pick_by_witness(page_name, candidates):
    """One candidate the witness names, or why not.

    Exact club key first. Then one club written two ways, but only when exactly one candidate answers: a witness
    that fits two clubs has not picked one.
    """
    want = fold(page_name)
    if not want:
        return None, 'the page names nothing', []
    exact = [c for c in candidates if fold(c.get('name')) == want]
    if len(exact) == 1:
        return exact[0], 'exact', []
    if len(exact) > 1:
        return None, 'the page name fits %d candidates' % len(exact), exact
    want_sorted = _sorted_tokens(page_name)
    near = [c for c in candidates if _sorted_tokens(c.get('name')) == want_sorted]
    if len(near) == 1:
        return near[0], 'same words in another order', near
    if len(near) > 1:
        return None, 'the page name fits %d candidates' % len(near), near
    near = [c for c in candidates if _similar(_sorted_tokens(c.get('name')), want_sorted) >= SIMILAR_FLOOR]
    if len(near) == 1:
        return near[0], 'similar', near
    if len(near) > 1:
        return None, 'the page name fits %d candidates' % len(near), near
    return None, 'no candidate answers to %r' % page_name, []


def _entity(candidate):
    """A row candidate back into the shape the guard reads."""
    e = {'id': candidate.get('id'), 'name': candidate.get('name')}
    if candidate.get('ar'):
        e['fieldTranslations'] = {'nameTranslation': {'ar': candidate['ar']}}
    if candidate.get('sport'):
        e['sport'] = {'name': candidate['sport']}
    if candidate.get('gender'):
        e['gender'] = candidate['gender']
    return e


def side_candidates(row, side):
    """Everyone the resolver kept for this side but could not use: refused first, then the ambiguity."""
    out = []
    for key in ('refused_' + side, 'ambig_' + side):
        for c in row.get(key) or []:
            if isinstance(c, dict) and c.get('id') and c.get('name'):
                out.append({'id': c['id'], 'name': c['name'], 'ar': c.get('ar'), 'why': c.get('why'),
                            'sport': c.get('sport'), 'gender': c.get('gender')})
    seen, uniq = set(), []
    for c in out:
        if c['id'] in seen:
            continue
        seen.add(c['id'])
        uniq.append(c)
    return uniq


def grow(rows, centre, aliases):
    """What the evidence supports: entries to write, and the cases a person has to decide."""
    applied, queued, empty = [], [], []
    for row in rows or []:
        k = row.get('k')
        page = page_clubs(centre, k)
        for side, ours in (('h', row.get('h')), ('a', row.get('a'))):
            if not ours:
                continue
            candidates = side_candidates(row, side)
            if not candidates:
                continue
            if ours in aliases:
                continue                      # already decided; nothing to grow
            entry = {'name_ar': ours, 'match_key': k, 'side': side, 'competition': row.get('comp'),
                     'how': row.get('how'), 'candidates': candidates,
                     'witness': {'type': 'match_page', 'page': (page or {}).get('url'),
                                 'page_club': (page or {}).get(side == 'h' and 'home' or 'away')}}
            if not page:
                entry['witness'] = {'type': 'none'}
                entry['verdict'] = 'no_witness'
                entry['wanted'] = 'a 365 page for this fixture, or a person who knows the club'
                empty.append(entry)
                continue
            # Our home/away is not the page's home/away: a fixture of ours can be listed the other way round,
            # so both names on the page are witnesses for either side and the one that picks a candidate is it.
            picks = []
            for page_name in (page['home'], page['away']):
                picked, why, fitted = pick_by_witness(page_name, candidates)
                if picked:
                    picks.append((picked, why, page_name))
            entry['witness']['page_club'] = picks[0][2] if picks else entry['witness']['page_club']
            entry['witness']['matched'] = picks[0][1] if picks else why
            if len(picks) == 1:
                # A witness picks a club; it does not overrule the guard. «AC Sparta Praha» is a futsal club and
                # «Ajax Amsterdam Xi» is a reserve side, and both answer to the page's name exactly.
                level, why_level = guard.level_verdict(ours, _entity(picks[0][0]))
                if not level:
                    entry['verdict'] = 'applied'
                    entry['id'] = picks[0][0]['id']
                    applied.append(entry)
                else:
                    entry['verdict'] = 'witness_picks_a_candidate_the_guard_refuses'
                    entry['guard'] = {'decision': level, 'why': why_level}
                    entry['wanted'] = 'a person: the page names this club but it is another level or sport'
                    queued.append(entry)
            elif len(picks) > 1:
                entry['verdict'] = 'ambiguous_on_page'
                entry['wanted'] = 'club_fixtures'
                queued.append(entry)
            elif len(fitted) > 1:
                entry['verdict'] = 'ambiguous_on_page'
                entry['wanted'] = 'club_fixtures'   # the candidate's own league decides, as بورنموث did
                queued.append(entry)
            else:
                entry['verdict'] = 'page_names_a_club_the_search_did_not_return'
                entry['wanted'] = 'search_by_latin_name'
                queued.append(entry)
    return applied, queued, empty


def main(argv):
    def opt(flag, default):
        return argv[argv.index(flag) + 1] if flag in argv else default

    rows_doc = json.load(open(opt('--rows', ROWS), encoding='utf-8'))
    rows = rows_doc.get('rows') or []
    centre_rows = json.load(open(opt('--centre', CENTRE), encoding='utf-8')).get('matches') or []
    centre = {r['match_key']: r for r in centre_rows if r.get('match_key')}
    aliases = json.load(open(opt('--aliases', ALIASES), encoding='utf-8'))

    applied, queued, empty = grow(rows, centre, aliases)
    with open(PROPOSAL, 'w', encoding='utf-8') as fh:
        json.dump({'read_at': rows_doc.get('read_at'), 'applied': applied, 'queued': queued,
                   'no_witness': empty}, fh, ensure_ascii=False, indent=1)
        fh.write('\n')

    print('entries a witness settled: %d' % len(applied))
    for e in applied:
        print('  %-16s -> %-8s (%s: %s)' % (e['name_ar'], e['id'], e['witness']['matched'],
                                            e['witness']['page_club']))
    print('queued for a person: %d' % len(queued))
    for e in queued:
        print('  %-16s %s (%s)' % (e['name_ar'], e['verdict'], e['witness'].get('page_club')))
    print('no witness at all, left empty on purpose: %d' % len(empty))
    for e in empty:
        print('  %s' % e['name_ar'])
    print('\nproposal: %s' % PROPOSAL)
    print('to write the settled entries into the map: python3 scripts/apply_ss_aliases.py')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
