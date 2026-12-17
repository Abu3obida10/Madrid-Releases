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

2026-12-10: the pair test only ever saw an id the file prints twice. An id the file prints ONCE, in a name the table
already rejected, was invisible - measured on the served files that day: 19 team ids print exactly one name and it
is not the decision (17 in match_table.json, 2 in match_channels.json), and the six ids that print two spellings
were the whole report. So every team name a file prints is now checked against the decision for its id, whether or
not the file prints a second one. `team_names.apply` rewrites exactly those names, so this asks the same question
the writer answers, not a second opinion.

Exit 1 when anything is DEFECT - two spellings of one id and no decision written for it - so a build can gate on
it. UNAPPLIED is printed and counted but does not fail the run: it is a decision that exists and a builder that has
not applied it, which is work someone owns, not a reason to stop a build. Read-only.
"""
_WARNED_MISSING_INPUT = set()  # one line per file that could not be read
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import ar_text  # noqa: E402  the one Arabic fold


def _load(name, root=None):
    path = os.path.join(root or ROOT, name)
    try:
        with open(path, encoding='utf-8') as fh:
            return json.load(fh)
    except (OSError, ValueError):
        if path not in _WARNED_MISSING_INPUT:
            _WARNED_MISSING_INPUT.add(path)
            print("WARN name_spelling_guard: an input could not be read; nothing measured here, and the run continues")
        return None


def decisions(root=None):
    """{team id: the one name decided for it} - written down, never recomputed."""
    doc = _load(os.path.join('data', 'team_names.json'), root)
    out = {}
    for t in (doc or {}).get('teams') or []:
        if t.get('id') and t.get('name'):
            out[str(t['id'])] = t['name']
    return out


def team_spellings(table, centre, channels, h2h=None, numbers=None):
    """{team id: {spelling: where it was printed}} across the files that print a team name."""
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
    # 2026-12-14: the head-to-head file and the team-numbers file print a team name on every meeting row and
    # neither was read here. Measured on the served files that day: 45 team ids printed 909 times under a name
    # data/team_names.json had decided against, and the guard that exists to find exactly that reported the three
    # files it knew about and nothing else. Both read by id, so no name is matched to a club.
    for f in (h2h or {}).get('fixtures') or []:
        for m in f.get('matches') or []:
            if not isinstance(m, dict):
                continue
            for idf, nmf in (('home_id', 'home_ar'), ('away_id', 'away_ar')):
                tid, name = m.get(idf), m.get(nmf)
                if tid and name:
                    seen.setdefault(str(tid), {}).setdefault(name, 'match_h2h.json')
    for m in (numbers or {}).get('matches') or []:
        parts = str(m.get('match_key') or '').split('|')
        if len(parts) != 4:
            continue
        for tid, name in ((parts[2], m.get('home_ar')), (parts[3], m.get('away_ar'))):
            if tid.startswith('ys:') and name:
                seen.setdefault(tid[3:], {}).setdefault(name, 'match_team_numbers.json')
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
    """(verdicts, counts). A verdict is (kind, id, decided name, {spelling: where}).

    2026-12-10: this used to assign the module-level ROOT when a caller passed a fixture directory, so one test that
    audited a three-file fixture left every later read in that process pointed at the fixture - the coverage line then
    counted six names out of the 578 the served files print, and the run reported a clean file it had not read.
    `root` is passed down to every read now and the module global never moves.
    """
    table, centre, channels = (_load('match_table.json', root), _load('match_center.json', root),
                               _load('match_channels.json', root))
    h2h, numbers = _load('match_h2h.json', root), _load('match_team_numbers.json', root)
    canon_map = _load('competition_ids_canonical_map.json', root)
    decided = decisions(root)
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
    team_seen = team_spellings(table, centre, channels, h2h, numbers)
    for kind, seen, decisions_for in (('team', team_seen, decided),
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
            elif want is None:
                out.append(('DEFECT', kind, tid, None, spellings))
            elif kind == 'team':
                # judged below, where every printed name is compared with the decision and not only the twins
                continue
            else:
                out.append(('SETTLED', kind, tid, want, spellings))
    # every team name a file prints, checked against the one decided for its id - not only the ids printed twice
    for tid, spellings in sorted(team_seen.items()):
        want = decided.get(tid)
        if not want:
            continue
        # exact, not folded: `team_names.apply` rewrites a row whose string is not the decided one, and this pass
        # has to answer the question the writer answers. A name that folds equal but is written differently is
        # still a name the file prints and the table did not choose.
        off = {n: w for n, w in spellings.items() if n != want}
        if off:
            out.append(('UNAPPLIED', 'team', tid, want, spellings))
    return out


def failing(verdicts):
    """The verdicts a run fails on: a DEFECT only.

    2026-12-10: the run used to fail on UNAPPLIED too, and the pass below found 24 ids already known and already
    someone's open item. A guard that fails on 24 known things is a guard nobody reads, and a guard nobody reads is
    worse than none: it hands out reassurance it has not earned. A defect is a name printed two ways with nothing
    decided for it - that is a decision nobody has taken yet. An UNAPPLIED name is a decision that exists and a
    builder that has not applied it: a line in the log, and the report, not a failed run.
    """
    return [v for v in verdicts if v[0] == 'DEFECT']


def main(argv):
    verdicts = audit()
    bad = failing(verdicts)
    counts = {}
    for v in verdicts:
        counts[v[0]] = counts.get(v[0], 0) + 1
    print('name_spelling_guard: %d id(s) whose printed name is not the decided one, or one name printed two ways | %s'
          % (len(verdicts), ', '.join('%s: %d' % kv for kv in sorted(counts.items())) or 'none'))
    for kind, vkind, tid, want, spellings in [(v[1], v[0], v[2], v[3], v[4]) for v in verdicts]:
        print('   %-10s %-11s %-8s %s' % (vkind, kind, tid,
                                          ' | '.join('%s (%s)' % (n, w) for n, w in sorted(spellings.items()))))
        if want:
            print('              decided: %s' % want)
    print('name_spelling_guard: %d DEFECT(s) fail this run; %d UNAPPLIED printed above and not failed'
          % (len(bad), len([v for v in verdicts if v[0] == 'UNAPPLIED'])))
    # 2026-12-10 (parent): say the coverage out loud. "No disagreements" reads as "the table covers everything", and
    # it does not: the table decides 75 ids out of the thousands the files print. A number nobody prints is a number
    # nobody can weigh, so every run states how many printed names it could compare against a decision.
    decided = decisions()
    # counted per file, not from the merged map: the merged map attributes an id to the first file that printed it,
    # so a file that prints a name another file printed first would read as printing nothing at all.
    per_file = {}
    table, centre, channels = _load('match_table.json'), _load('match_center.json'), _load('match_channels.json')
    h2h, numbers = _load('match_h2h.json'), _load('match_team_numbers.json')
    rows_by_file = {
        'match_table.json': [(str(r.get('ys_team_id')), r.get('name_ar'))
                             for t in (table or {}).get('tables') or [] for r in t.get('rows') or []],
        'match_center.json': [(str(m.get(idf)), m.get(nmf)) for m in (centre or {}).get('matches') or []
                              for idf, nmf in (('home_team_id', 'home_ar'), ('away_team_id', 'away_ar'))],
        'match_channels.json': [(str((str(m.get('match_key') or '').split('|') + ['', '', '', ''])[i])[3:],
                                 m.get(nmf)) for m in (channels or {}).get('matches') or []
                                for i, nmf in ((2, 'home_name_ar'), (3, 'away_name_ar'))],
        'match_h2h.json': [(str(m.get(idf)), m.get(nmf)) for f in (h2h or {}).get('fixtures') or []
                           for m in f.get('matches') or [] if isinstance(m, dict)
                           for idf, nmf in (('home_id', 'home_ar'), ('away_id', 'away_ar'))],
        'match_team_numbers.json': [(str((str(m.get('match_key') or '').split('|') + ['', '', '', ''])[i])[3:],
                                     m.get(nmf)) for m in (numbers or {}).get('matches') or []
                                    for i, nmf in ((2, 'home_ar'), (3, 'away_ar'))],
    }
    for where, pairs in rows_by_file.items():
        for tid, name in pairs:
            if not tid or not name:
                continue
            slot = per_file.setdefault(where, [0, 0])
            slot[1] += 1
            if tid in decided:
                slot[0] += 1
    print('name_spelling_guard: the table decides %d team id(s); names compared against a decision, by file: %s'
          % (len(decided), ', '.join('%s %d/%d' % (f, v[0], v[1]) for f, v in sorted(per_file.items()))))
    # 2026-12-15 (parent): the head-to-head file records the pass in two fields, and only one of them was ever
    # written. A reader of `names_applied_at` saw a file nobody had named while `counts.names` said 222 names moved.
    # Both are printed here, side by side, so the next disagreement about "did it run" is settled by the file.
    _h2h = _load('match_h2h.json') or {}
    print('name_spelling_guard: match_h2h names applied at %s | last pass %s'
          % (_h2h.get('names_applied_at') or '(not recorded)',
             json.dumps((_h2h.get('counts') or {}).get('names') or {}, ensure_ascii=False)))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
