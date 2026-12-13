#!/usr/bin/env python3
"""Put the Arabic a source stated where the published files carry a rule-built one.

Why this exists. Until 2026-12-10 `build_match_details.py` built Arabic out of the Latin letter by
letter. It was closed that day (defd06b) because, measured against the spellings a source states, it
reproduced 25.9% of player names and 1.8% of grounds - "Abdel Rahman Osama" came out
«أبديل راهمان أوساما» and "Galal" came out «غالال». The files it had already written were never
rebuilt, so on 2026-12-11 the published lineups still carry 11,338 rows stamped `generated`, and
6,249 of them are players `player_names_ar.json` holds a source-stated spelling for: «أحمد غامال»
where 365scores prints «أحمد جمال», «نيكولو تسانيولو» where it prints «نيكولو زانيولو».

What this does, per row, and nothing else:

  * `name_ar_source: generated` and the map holds the name -> the map's Arabic, source `curated`,
    with the record's own source_url, and `name_ar_replaced: generated` so the row still says a
    spelling was replaced rather than stated;
  * no Arabic at all and the map holds the name -> the map's Arabic, the same way;
  * anything else -> untouched. A name a source stated is never rewritten, and a generated name the
    map does not hold is left alone: that is a worklist for the map, never a name to invent here.

Usage:
  arabic_names_from_map.py                    report on lineups/, team_blocks/, match_details/
  arabic_names_from_map.py --write            write what the report counted
  arabic_names_from_map.py --dirs lineups     one surface only
"""
import argparse
import json
import feed_stamp
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import player_names_rule as names_guard  # noqa: E402
from stamp_fields import generated_now  # one format for the app clock

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ARABIC = re.compile('[\u0600-\u06ff]')
DIRS = ('lineups', 'team_blocks', 'match_details')


def has_arabic(value):
    return bool(value and ARABIC.search(value))


def rows_of(doc, where):
    """Every name-bearing row in one published file, as the dict that holds it."""
    if where == 'lineups':
        for side in ('home', 'away'):
            s = doc.get(side) or {}
            for group in ('starters', 'bench'):
                for p in s.get(group) or []:
                    if isinstance(p, dict):
                        yield p
    elif where == 'team_blocks':
        for key in ('players', 'stars'):
            for p in doc.get(key) or []:
                if isinstance(p, dict):
                    yield p
        coach = doc.get('coach')
        if isinstance(coach, dict):
            yield coach
    else:  # match_details
        lu = doc.get('lineups') or {}
        for side in ('home', 'away'):
            s = lu.get(side) or {}
            for group in ('rows', 'starters', 'bench'):
                for p in s.get(group) or []:
                    if isinstance(p, dict):
                        yield p
        for side in ('home', 'away'):
            coach = (doc.get('coaches') or {}).get(side)
            if isinstance(coach, dict):
                yield coach


def fix_row(row, counts, samples):
    latin = (row.get('name_latin') or '').strip()
    arabic = (row.get('name_ar') or '').strip()
    source = row.get('name_ar_source')
    if has_arabic(arabic) and source != 'generated':
        counts['kept_source_stated'] = counts.get('kept_source_stated', 0) + 1
        return False
    rec, how = names_guard.load().resolve(latin) if latin else (None, None)
    if not (rec and has_arabic(rec.get('ar'))):
        key = 'left_generated' if source == 'generated' else 'left_without_arabic'
        counts[key] = counts.get(key, 0) + 1
        return False
    replaced = has_arabic(arabic)
    if replaced and arabic == rec['ar'].strip():
        # the rule happened to land on the source's own spelling: the value stays, the stamp changes
        counts['same_spelling_restamped'] = counts.get('same_spelling_restamped', 0) + 1
    elif replaced:
        counts['generated_replaced'] = counts.get('generated_replaced', 0) + 1
        if how == 'folded':
            counts['generated_replaced_folded'] = counts.get('generated_replaced_folded', 0) + 1
            samples.setdefault('folded', [])
            if len(samples['folded']) < 12:
                samples['folded'].append((latin, arabic, rec['ar']))
    else:
        counts['filled_from_map'] = counts.get('filled_from_map', 0) + 1
        if how == 'folded':
            counts['filled_from_map_folded'] = counts.get('filled_from_map_folded', 0) + 1
    row['name_ar'] = rec['ar']
    row['name_ar_source'] = rec.get('source') or 'curated'
    if rec.get('url'):
        row['name_ar_source_url'] = rec['url']
    if replaced:
        row['name_ar_replaced'] = 'generated'
    return True


ARABIC_ANY = re.compile(r'[\u0600-\u06FF]')


def fix_live_document(doc, counts):
    """A served live document: every Latin player name in it that the map holds becomes the map's Arabic.

    `match_events.json` and `match_live.json` are written by their own lane every cycle, so a repair that runs once
    is gone by the next one - the builder asks the map itself (build_match_events). This exists for the documents
    already published and for a run that wants the number, and it holds the same two rules: the map decides, and a
    pair in data/player_names_rejected.json is never applied (the rule module refuses it).

    Returns how many names were bound.
    """
    bound = [0]

    def fix(row, field):
        value = row.get(field)
        if not isinstance(value, str) or not value.strip() or ARABIC_ANY.search(value):
            return
        rec, how = names_guard.load().resolve(value.strip())
        if not (rec and has_arabic(rec.get('ar'))):
            counts['left_latin'] = counts.get('left_latin', 0) + 1
            return
        row[field] = rec['ar']
        row[field + '_source'] = 'player_names_ar.json (%s)' % how
        if field == 'player_ar':
            row['name_state'] = 'matched'
        counts['bound_from_map'] = counts.get('bound_from_map', 0) + 1
        bound[0] += 1

    def walk(node):
        if isinstance(node, dict):
            for field in ('player_ar', 'assist_ar'):
                if field in node:
                    fix(node, field)
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(doc)
    return bound[0]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--dirs', default=','.join(DIRS))
    ap.add_argument('--files', default='match_events.json,match_live.json',
                    help='served live documents to bind to the map, comma-separated')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    report = {}
    for where in [d.strip() for d in a.dirs.split(',') if d.strip()]:
        base = os.path.join(ROOT, where)
        if not os.path.isdir(base):
            continue
        counts = {}
        samples = {}
        files_changed = 0
        for name in sorted(os.listdir(base)):
            if not name.endswith('.json'):
                continue
            path = os.path.join(base, name)
            try:
                with open(path, encoding='utf-8') as fh:
                    doc = json.load(fh)
            except (OSError, ValueError):
                counts['unreadable'] = counts.get('unreadable', 0) + 1
                continue
            touched = False
            for row in rows_of(doc, where):
                if fix_row(row, counts, samples):
                    touched = True
            if touched:
                files_changed += 1
                if a.write:
                    tmp = path + '.tmp'
                    # a published document carries the clock the app measures its age by; this writer edits files
                    # in place and does not go through save_feed, so it calls the one function that writes the
                    # field instead of spelling the line itself (2026-12-13)
                    feed_stamp.stamp_generated(doc)
                    with open(tmp, 'w', encoding='utf-8') as fh:
                        json.dump(doc, fh, ensure_ascii=False, indent=1)
                        fh.write('\n')
                    os.replace(tmp, path)
        report[where] = {'files_changed': files_changed,
                         'counts': dict(sorted(counts.items())),
                         'folded_examples': samples.get('folded') or []}
    for name in [f.strip() for f in a.files.split(',') if f.strip()]:
        path = os.path.join(ROOT, name)
        if not os.path.exists(path):
            continue
        counts = {}
        try:
            with open(path, encoding='utf-8') as fh:
                doc = json.load(fh)
        except (OSError, ValueError):
            report[name] = {'unreadable': True}
            continue
        bound = fix_live_document(doc, counts)
        if bound and a.write:
            tmp = path + '.tmp'
            with open(tmp, 'w', encoding='utf-8') as fh:
                json.dump(doc, fh, ensure_ascii=False, indent=1)
                fh.write('\n')
            os.replace(tmp, path)
        report[name] = {'files_changed': 1 if bound else 0, 'counts': dict(sorted(counts.items()))}

    if a.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        for where, r in report.items():
            print('== %s: %d file(s) %s' % (where, r['files_changed'],
                                            'written' if a.write else 'would change'))
            for k, v in r['counts'].items():
                print('   %-26s %d' % (k, v))
            for latin, old, new in (r.get('folded_examples') or [])[:6]:
                print('   folded: %-28s %-22s -> %s' % (latin, old, new))
    return 0


if __name__ == '__main__':
    sys.exit(main())
