#!/usr/bin/env python3
"""Every competition string in a centre, and what the follow filter resolves it to.

Owner 2026-12-08 (parent): the filter decides scope by comparing the centre's competition string with his list, and
a string it does not recognise hides a competition he follows with nothing on screen to say so. Folding both sides
fixes the spellings; this script is how anyone can see the result without trusting the fold. It prints one line per
distinct string with the row count, what it resolves to and how, and with --write it records the same answer in
data/competition_alias_table.json under `fold_resolutions`, so the next reader reads a decision instead of
re-deriving one.

The resolution order is apply_follow_flags.resolve, the same function the build calls. Nothing here decides scope:
a string with no entry that folds onto nothing is still hidden, and an entry that hides a string on purpose keeps
hiding it whatever the fold says.

Usage:
  resolve_competition_strings.py                                  # the served match_center.json in this tree
  resolve_competition_strings.py --centre match_center.json --write
  resolve_competition_strings.py --centre /tmp/built.json --write  # a centre built somewhere else
"""
import argparse
import json
import os
import sys

import apply_follow_flags as ff

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def structures(alias):
    followed = {ff.norm(c) for c in alias.get('followed') or []}
    comp_map = {ff.norm(e.get('centre_string')): e.get('maps_to')
                for e in alias.get('entries') or []
                if ff.norm(e.get('centre_string')) and e.get('maps_to')}
    hidden = {ff.norm(e.get('centre_string')) for e in alias.get('entries') or []
              if ff.norm(e.get('centre_string')) and not e.get('maps_to')}
    return followed, comp_map, hidden


def table(doc, alias):
    """[(rows, centre string, his entry or None, how)] for every distinct string, most rows first."""
    followed, comp_map, hidden = structures(alias)
    counts = {}
    for row in doc.get('matches') or []:
        s = ff.norm(row.get('competition_ar'))
        counts[s] = counts.get(s, 0) + 1
    out = []
    for s, n in counts.items():
        target, how = ff.resolve(s, followed, comp_map, hidden)
        out.append((n, s, target, how))
    out.sort(key=lambda t: (-t[0], t[1]))
    return out


def record(rows, alias):
    """The same answers as a map in the table: centre string -> what it resolved to and how."""
    return {s: {'maps_to': t, 'by': how} for (_n, s, t, how) in rows}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--centre', default=os.path.join(ROOT, 'match_center.json'))
    ap.add_argument('--alias-table', default=ff.ALIAS_TABLE)
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)

    doc = ff.load(a.centre)
    alias = ff.load(a.alias_table)
    rows = table(doc, alias)
    if a.json:
        print(json.dumps([{'rows': n, 'competition_ar': s, 'maps_to': t, 'matched_by': how}
                          for (n, s, t, how) in rows], ensure_ascii=False, indent=1))
    else:
        total = sum(n for (n, _s, _t, _h) in rows)
        print('%d rows, %d distinct competition strings' % (total, len(rows)))
        print('%-5s %-44s %-26s %s' % ('rows', 'competition string', 'resolves to', 'how'))
        for n, s, t, how in rows:
            print('%-5d %-44s %-26s %s' % (n, s, t or '(hidden)', how))
        shown = sum(n for (n, _s, t, _h) in rows if t)
        print('\n%d rows followed, %d hidden' % (shown, total - shown))

    if a.write:
        _write(alias, rows, a.alias_table)
    return 0


def _write(alias, rows, path):
    """Record the answers in the table: a missing entry is added, an existing one keeps its decision."""
    entries = alias.setdefault('entries', [])
    have = {ff.norm(e.get('centre_string')): e for e in entries if e.get('centre_string')}
    added, resolved_by_fold = [], []
    for n, s, t, how in rows:
        e = have.get(s)
        if e is None:
            entries.append({'centre_string': s, 'maps_to': t,
                            'rule': ('on_his_list' if t == s else 'fold') if t else 'unknown',
                            'render': 'show' if t else 'hide',
                            'rows': n,
                            'note': ('resolved by %s' % how) if t else
                                    ('not on his list and not one of his clubs: hidden on screen, kept here with its '
                                     'row count so it can be classified later (%s)' % how)})
            added.append(s)
            continue
        e['rows'] = n
        if t and not e.get('maps_to'):
            # the entry hides this string on purpose; the fold does not get to overrule a decision
            resolved_by_fold.append(s)
    rules = alias.setdefault('rules', [])
    note = ('A competition string is compared folded - hamza forms to alef, alef maqsura to ya, taa marbuta to ha, '
            'diacritics and tatweel dropped - and with a trailing round or stage suffix dropped, so '
            "'X - دور الـ 32' is X. Folding is still an exact compare of folded strings, never a substring. "
            '`fold_resolutions` records, for every string this table has been shown, what it resolved to and how; '
            'an entry that maps to null keeps hiding its string whatever the fold says.')
    if note not in rules:
        rules.append(note)
    alias['fold_resolutions'] = record(rows, alias)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(alias, f, ensure_ascii=False, indent=1)
        f.write('\n')
    print('\nwrote %s: %d entries added, %d recorded in fold_resolutions'
          % (os.path.relpath(path, ROOT) if path.startswith(ROOT) else path,
             len(added), len(alias['fold_resolutions'])))
    for s in resolved_by_fold:
        print('  kept hidden by its own entry, though the fold would resolve it: %s' % s)


if __name__ == '__main__':
    sys.exit(main())
