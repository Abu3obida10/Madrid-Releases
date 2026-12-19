#!/usr/bin/env python3
# archived 2026-12-19: nothing calls this. Kept, not deleted. See scripts/README.md.
"""Fix the two defects the head-to-head rows were serving, without a network rebuild.

On غزل المحلة x الأهلي المصري, 9 of the 10 meetings printed «الدوري الإنجليزي
الممتاز», every one of them `competition_ar_carried: true`. The label was born wrong in build_match_h2h_ar's
name map (a Latin string that England and Egypt share) and the carry pass kept it because the previous
published file had it. The map now names no row it cannot prove (build_match_h2h_ar.py) and the feed refuses
to carry a label the clubs contradict (build_match_details_feed.py). This script is the third piece: the
files already on disk.

What it does, and only this:

* a row whose `competition_ar` names a national competition the two clubs do not sit in loses the label.
  The row stays - its date, its two clubs and its score are read facts - and it says what was removed, what
  it was and why: `competition_ar_unverified`, `competition_ar_rejected`, and `carried_unverified` when the
  label came from the previous file. No replacement name is invented.
* a row the source does not name in Arabic is printed with the source's own Latin spelling instead of being
  dropped: `home_ar` stays null, `home_name`/`away_name` carry the spelling, `name_source: "source_latin"`
  and `name_script: "latin"` say what it is and how to lay it out. Nothing is transliterated. A row the
  source names in neither script is the only one left out, and the block says how many.
* a row with no label at all says so in words (`competition_ar_absent`) instead of leaving the screen to
  guess what an empty field means.
* the block says how many rows it prints (`shown`), and when a row is withheld the number the screen reads
  (`finished_matches`) is the printed count, with the source's own count kept in `finished_matches_source`.
  A number on a screen may never sit above a shorter list without saying so.

Usage: repair_h2h_rows.py [--write] [--quiet]
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import build_match_details_feed as B  # noqa: E402  the one guard, not a second copy of the rule

ROOT = os.path.dirname(HERE)
DETAILS = os.path.join(ROOT, 'match_details')
H2H_SOURCE = os.path.join(ROOT, 'match_h2h.json')


def source_names():
    """match_key -> utc -> the names the source itself has for that meeting, Latin included."""
    with open(H2H_SOURCE, encoding='utf-8') as f:
        doc = json.load(f)
    out = {}
    for entry in doc.get('fixtures') or []:
        key = entry.get('match_key')
        if not key:
            continue
        rows = {}
        for m in entry.get('matches') or []:
            rows[m.get('utc')] = {'home_name': m.get('home_name'), 'away_name': m.get('away_name'),
                                  'home_ar': m.get('home_ar'), 'away_ar': m.get('away_ar')}
        out[key] = rows
    return out


def repair_doc(doc, names_by_key):
    """Mutate one document in place. Returns what changed, or None when it was already clean."""
    h = doc.get('h2h')
    if not isinstance(h, dict) or not isinstance(h.get('matches'), list):
        return None
    home_id, away_id = B._fixture_team_ids(doc)
    source_rows = names_by_key.get(doc.get('match_key')) or {}
    kept, unreadable, unverified, carried_unverified, marked, latin = [], 0, 0, 0, 0, 0
    for r in h['matches']:
        home_ar, away_ar = r.get('home_ar'), r.get('away_ar')
        if not (home_ar and away_ar):
            src = source_rows.get(r.get('utc')) or {}
            home_name = home_ar or src.get('home_name')
            away_name = away_ar or src.get('away_name')
            if not (home_name and away_name):
                unreadable += 1
                continue
            if (r.get('home_name'), r.get('away_name')) != (home_name, away_name):
                latin += 1
            r['home_name'] = home_name
            r['away_name'] = away_name
            r['name_source'] = 'source_latin'
            r['name_script'] = 'latin'
        label = r.get('competition_ar')
        was_carried = bool(r.get('competition_ar_carried'))
        verdict, why = B.h2h_label_verdict(label, home_id, away_id)
        if verdict == 'contradicted':
            r.pop('competition_ar', None)
            r.pop('competition_ar_carried', None)
            r['competition_ar_unverified'] = True
            if was_carried:
                r['carried_unverified'] = True
                carried_unverified += 1
            rejected = {'value': label, 'why': why, 'carried': was_carried}
            if was_carried:
                rejected['carried_from'] = 'the previous published file'
            r['competition_ar_rejected'] = rejected
            r['competition_ar_absent'] = 'label_rejected'
            unverified += 1
        elif not label:
            # a row that already says why it has no label keeps its own reason: 'label_rejected' is not the
            # same fact as 'the source had no label', and rewriting one into the other is how a record lies.
            if not r.get('competition_ar_absent'):
                r['competition_ar_absent'] = 'no_label_in_source'
                marked += 1
        kept.append(r)
    if not (unreadable or unverified or marked or latin):
        return None
    h['matches'] = kept
    h['shown'] = len(kept)
    if unreadable:
        h['finished_matches_source'] = h.get('finished_matches')
        h['finished_matches'] = len(kept)
        h['unreadable_rows'] = unreadable
        h['unreadable_reason'] = ('%d meeting(s) name only one side in the source, so they are not printed: a '
                                  'head-to-head row with a blank side is not a fact a screen can show'
                                  % unreadable)
    return {'unreadable': unreadable, 'unverified': unverified,
            'carried_unverified': carried_unverified, 'marked_no_label': marked, 'latin_names': latin}


def main():
    write = '--write' in sys.argv
    quiet = '--quiet' in sys.argv
    names_by_key = source_names()
    files = sorted(f for f in os.listdir(DETAILS) if f.endswith('.json'))
    totals = {'files': 0, 'unreadable': 0, 'unverified': 0, 'carried_unverified': 0,
              'marked_no_label': 0, 'latin_names': 0}
    touched = []
    for name in files:
        path = os.path.join(DETAILS, name)
        with open(path, encoding='utf-8') as f:
            doc = json.load(f)
        changed = repair_doc(doc, names_by_key)
        if not changed:
            continue
        totals['files'] += 1
        for k, v in changed.items():
            totals[k] += v
        touched.append((name, changed))
        if write:
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(doc, f, ensure_ascii=False, indent=1)
    if not quiet:
        for name, c in touched:
            print('  %-58s latin %2d  unverified %2d (carried %2d)  no-label marked %2d  unreadable %2d'
                  % (name, c['latin_names'], c['unverified'], c['carried_unverified'],
                     c['marked_no_label'], c['unreadable']))
    print('%s: %d file(s) changed of %d | meetings printed with the source Latin name %d | labels removed %d '
          '(of them carried %d) | rows marked as having no label %d | meetings still not printable %d'
          % ('WRITTEN' if write else 'DRY RUN', totals['files'], len(files), totals['latin_names'],
             totals['unverified'], totals['carried_unverified'], totals['marked_no_label'],
             totals['unreadable']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
