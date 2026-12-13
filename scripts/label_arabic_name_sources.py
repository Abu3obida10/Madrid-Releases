#!/usr/bin/env python3
"""Make every player row in expected_lineups.json say where its Arabic name came from - or stop printing it.

Why this exists (owner 2026-12-13 11:24): refresh-lineups refused to push for ten runs. The published-file test
`test_a_latin_sheet_gets_its_arabic_by_id` found 436 player rows whose `name_ar_source` was "missing" while the
screen would print an Arabic name, and it is right to refuse them: the value was there and the evidence was not.
A row that prints «مصطفى شوبير» and says "missing" cannot be checked by anybody.

Two rules, and the row never guesses:
  * the Arabic is the spelling `player_names_ar.json` records for this Latin name -> the row carries that record's
    own source (the map says where each spelling came from), and the value stays;
  * the map does not hold this spelling -> the Arabic is moved to `name_ar_unattributed` (kept, not deleted) and the
    row prints its Latin name with `name_ar_source: latin`. A name nobody can attribute is not a name this file
    prints; it is a name this file remembers.

A row whose source is already one the file allows is left alone, so the pass is idempotent and a second run writes
nothing.

Usage: label_arabic_name_sources.py [--write] [--file PATH]
prints: rows=N allowed=N relabelled=N moved=N unchanged=N
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get('MR_ROOT') or os.path.dirname(HERE)
sys.path.insert(0, HERE)
import player_names_rule as names_guard  # noqa: E402  the one record of a spelling and its source

ALLOWED = {'365scores', 'curated', 'latin'}
ARABIC = range(0x0600, 0x0700)


def has_arabic(value):
    return isinstance(value, str) and any(ord(c) in ARABIC for c in value)


def label(row):
    """(how, changed) for one player row: 'allowed' | 'relabelled' | 'moved' | 'unchanged'."""
    source = row.get('name_ar_source')
    ar = row.get('name_ar')
    if source in ALLOWED:
        return 'allowed', False
    if not has_arabic(ar):
        # 2026-12-13 (parent): a row with no Arabic name that prints a Latin one IS a `latin` row - the name it
        # prints comes from `name_latin`, and that is the source. Both arms here used to return 'unchanged', so
        # `name_ar_source: missing` survived every pass of this file and the published-file test refused it: 59
        # rows on run 49137396153 (2026-12-13T17:10Z), all of them Latin-only players. The map is not consulted -
        # there is no Arabic value to attribute.
        if source != 'latin' and str(row.get('name_latin') or '').strip():
            row['name_ar_source'] = 'latin'
            return 'relabelled', True
        return 'unchanged', False
    latin = str(row.get('name_latin') or '').strip()
    rec, how = (names_guard.load().resolve(latin) if latin else (None, None))
    if rec and has_arabic(rec.get('ar')) and str(rec['ar']).strip() == ar.strip():
        row['name_ar_source'] = rec.get('source') or 'curated'
        return 'relabelled', True
    row['name_ar_unattributed'] = ar
    row['name_ar'] = None
    row['name_ar_source'] = 'latin'
    return 'moved', True


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--file', default=os.path.join(ROOT, 'expected_lineups.json'))
    args = ap.parse_args(argv)
    with open(args.file, encoding='utf-8') as f:
        doc = json.load(f)
    counts = {'allowed': 0, 'relabelled': 0, 'moved': 0, 'unchanged': 0}
    rows = 0
    for fixture in doc.get('fixtures') or []:
        for side in ('home', 'away'):
            for group in ('starters', 'bench'):
                for p in (fixture.get(side) or {}).get(group) or []:
                    if not isinstance(p, dict):
                        continue
                    rows += 1
                    how, changed = label(p)
                    counts[how] += 1
    doc['name_ar_source_labels'] = {'rows': rows, 'allowed': counts['allowed'],
                                    'relabelled_from_the_map': counts['relabelled'],
                                    'moved_to_unattributed': counts['moved'],
                                    'not_a_player_name': counts['unchanged'],
                                    'note': ('Every row that prints an Arabic name says where the spelling came from. '
                                             'A spelling the map does not record is kept on the row as '
                                             'name_ar_unattributed and the row prints its Latin name.')}
    print('%s: rows=%d allowed=%d relabelled=%d moved=%d unchanged=%d'
          % ('wrote' if args.write else 'would write', rows, counts['allowed'], counts['relabelled'],
             counts['moved'], counts['unchanged']))
    if args.write:
        with open(args.file, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
            f.write('\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
