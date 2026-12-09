#!/usr/bin/env python3
"""One id, one name: the spellings a served file prints for the same id.

Owner 2026-12-09 (parent). `match_table.json` printed «البنك الأهلي» in one competition and «البنك الاهلي» in
another for ys_team_id 687954, and «بترول أسيوط» / «بترول اسيوط» for 139526. Nothing looked at it: the centre
guard reads match_center and match_channels, and both of those carry ids, so a table row's own spelling was never
compared to anything. Two spellings of one name are the same club written twice, and the moment a reader keys on
the name - a link, a lookup, a comparison - the second spelling is a club that does not exist.

What this reads, and what it says:
  * every ys_team_id in match_table.json, and every team id in match_center.json / match_channels.json;
  * every competition id in competition_ids_canonical_map.json;
  * for each, the spellings it is printed with, and whether any two of them are the same word after the fold.

A pair that folds equal is `DEFECT` unless a decision is already written down for that id - `data/team_names.json`
for a team, `name_ar` + `spellings` in the canonical map for a competition. A decision that exists and is not the
spelling the file prints is `UNAPPLIED`: the rule is right and the builder is not reading it.

Exit 1 when anything is DEFECT or UNAPPLIED, so a build can gate on it. Read-only.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import ar_text  # noqa: E402  the one Arabic fold


def _load(name):
    path = os.path.join(ROOT, name)
    try:
        with open(path, encoding='utf-8') as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def decisions():
    """{team id: the one name decided for it} - written down, never recomputed."""
    doc = _load(os.path.join('data', 'team_names.json'))
    out = {}
    for t in (doc or {}).get('teams') or []:
        if t.get('id') and t.get('name'):
            out[str(t['id'])] = t['name']
    return out


def team_spellings(table, centre, channels):
    """{team id: {spelling: where it was printed}} across the three files that print a team name."""
    seen = {}
    for t in (table or {}).get('tables') or []:
        for r in t.get('rows') or []:
            tid, name = r.get('ys_team_id'), r.get('name_ar')
            if tid and name:
                seen.setdefault(str(tid), {}).setdefault(name, 'match_table.json')
    for m in (centre or {}).get('matches') or []:
        for idf, nmf in (('home_team_id', 'home_ar'), ('away_team_id', 'away_ar')):
            tid, name = m.get(idf), m.get(nmf)
            if tid and name:
                seen.setdefault(str(tid), {}).setdefault(name, 'match_center.json')
    for m in (channels or {}).get('matches') or []:
        parts = str(m.get('match_key') or '').split('|')
        if len(parts) != 4:
            continue
        for tid, name in ((parts[2], m.get('home_name_ar')), (parts[3], m.get('away_name_ar'))):
            if tid.startswith('ys:') and name:
                seen.setdefault(tid[3:], {}).setdefault(name, 'match_channels.json')
    return seen


def competition_spellings(canon_map):
    """{competition id: {spelling: where it was printed}} from the canonical map, which records both."""
    seen = {}
    for row in (canon_map or {}).get('competitions') or []:
        cid = str(row.get('competition_id') or row.get('c365_id') or '')
        if not cid:
            continue
        names = [row.get('name_ar')] + list(row.get('spellings') or [])
        for name in names:
            if name:
                seen.setdefault(cid, {}).setdefault(name, 'competition_ids_canonical_map.json')
    return seen


def audit(root=None):
    """(verdicts, counts). A verdict is (kind, id, decided name, {spelling: where})."""
    global ROOT
    if root:
        ROOT = root
    table, centre, channels = _load('match_table.json'), _load('match_center.json'), _load('match_channels.json')
    canon_map = _load('competition_ids_canonical_map.json')
    decided = decisions()
    out = []
    # the canonical map is itself the written decision for a competition: name_ar is the one published spelling
    # and `spellings` the aliases it is also known by.
    comp_decided = {str(r.get('competition_id') or r.get('c365_id')): r.get('name_ar')
                    for r in (canon_map or {}).get('competitions') or [] if r.get('name_ar')}
    # a competition's own alias list is a record, not a second spelling the file prints: an id whose extra
    # spellings are exactly the aliases the map wrote down for it is settled, and the guard says so.
    aliases = {}
    for r in (canon_map or {}).get('competitions') or []:
        cid = str(r.get('competition_id') or r.get('c365_id') or '')
        if cid:
            aliases[cid] = set(r.get('spellings') or [])
    for kind, seen, decisions_for in (('team', team_spellings(table, centre, channels), decided),
                                      ('competition', competition_spellings(canon_map), comp_decided)):
        for tid, spellings in sorted(seen.items()):
            names = sorted(spellings)
            folded = {}
            for n in names:
                folded.setdefault(ar_text.key(n), []).append(n)
            twins = {k: v for k, v in folded.items() if len(v) > 1}
            if not twins:
                continue
            want = decisions_for.get(tid)
            if kind == 'competition' and want and set(names) - {want} <= aliases.get(tid, set()):
                out.append(('SETTLED', kind, tid, want, spellings))
                continue
            if want is None:
                out.append(('DEFECT', kind, tid, None, spellings))
            elif ar_text.key(want) != ar_text.key(names[0]) or len(names) > 1 and want not in names:
                out.append(('UNAPPLIED', kind, tid, want, spellings))
            elif set(names) - {want}:
                out.append(('UNAPPLIED', kind, tid, want, spellings))
            else:
                out.append(('SETTLED', kind, tid, want, spellings))
    return out


def main(argv):
    verdicts = audit()
    bad = [v for v in verdicts if v[0] in ('DEFECT', 'UNAPPLIED')]
    counts = {}
    for v in verdicts:
        counts[v[0]] = counts.get(v[0], 0) + 1
    print('name_spelling_guard: %d id(s) printed with more than one spelling of one name | %s'
          % (len(verdicts), ', '.join('%s: %d' % kv for kv in sorted(counts.items())) or 'none'))
    for kind, vkind, tid, want, spellings in [(v[1], v[0], v[2], v[3], v[4]) for v in verdicts]:
        print('   %-10s %-11s %-8s %s' % (vkind, kind, tid,
                                          ' | '.join('%s (%s)' % (n, w) for n, w in sorted(spellings.items()))))
        if want:
            print('              decided: %s' % want)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
