#!/usr/bin/env python3
"""Build data/referee_names_ar.json: the one place an Arabic spelling for a referee is kept.

Why a table and not a rule: a person's Arabic name is a claim about a real human. The parent's rule
(2026-12-07) is that it is written only when a source states it, or when a human has reviewed the
transliteration. A rule-built spelling ("ميتشايل أوليفير" for Michael Oliver) is an invented value and
is never shown as the name.

Two kinds of entry, and the entry says which it is:

  name_ar_source: "source"                  a page printed this Arabic next to this referee
  name_ar_source: "reviewed_transliteration" a human reviewed the spelling (carries reviewer + date)

When two source spellings disagree for one Latin name, nothing is picked: the entry goes to `state:
"conflict"` with every spelling and its page, and carries no name_ar. The builder then writes the
field as absent with reason `not_published`, exactly as it would with no entry at all.

Seeded from the built output: every fixture where a source stated an Arabic referee name next to a
Latin one is a verified pair. Existing entries in the file are preserved, so reviewed transliterations
added by hand survive a re-run.

Usage: build_referee_names.py [--write]
"""
import glob
import json
import os
import re
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = 'data/referee_names_ar.json'


def key(name):
    """A stable key for a Latin name: case, accents and punctuation do not make a new person."""
    s = (name or '').strip().lower()
    s = re.sub(r'[^a-z0-9\u0600-\u06FF ]+', ' ', s)
    return re.sub(r'\s+', ' ', s).strip()


def norm_ar(s):
    return ar.fold(s, form=None, marks=ar.MARKS_WIDE, lower=False, keep='all')


def main(write=False):
    out_path = os.path.join(ROOT, OUT)
    existing = {}
    try:
        with open(out_path, encoding='utf-8') as f:
            existing = (json.load(f) or {}).get('entries') or {}
    except Exception:
        existing = {}

    pairs = {}
    for path in sorted(glob.glob(os.path.join(ROOT, 'match_details', '*.json'))):
        try:
            with open(path, encoding='utf-8') as f:
                doc = json.load(f)
        except Exception:
            continue
        ref = doc.get('referee') or {}
        latin, ar = ref.get('name_latin'), ref.get('name_ar')
        if not latin or not ar or ref.get('name_ar_source') != 'source':
            continue
        prov = (ref.get('provenance') or {}).get('name_ar') or {}
        slug = (doc.get('fixture') or {}).get('slug') or os.path.basename(path)[:-5]
        pairs.setdefault(key(latin), {'name_latin': latin.strip(), 'spellings': {}})['spellings'].setdefault(
            norm_ar(ar), {'name_ar': ar, 'source': prov.get('source'), 'source_url': prov.get('source_url'),
                          'read_at_utc': prov.get('read_at_utc'), 'seen_on': []})['seen_on'].append(slug)

    entries, conflicts = {}, []
    for k, v in sorted(pairs.items()):
        old = existing.get(k) or {}
        if len(v['spellings']) == 1:
            only = list(v['spellings'].values())[0]
            entry = {'name_latin': v['name_latin'], 'name_ar': only['name_ar'], 'name_ar_source': 'source',
                     'source': only['source'], 'source_url': only['source_url'],
                     'read_at_utc': only['read_at_utc'], 'seen_on': sorted(set(only['seen_on'])),
                     'state': 'ok'}
            # a reviewed transliteration already in the file outranks a page read
            if old.get('name_ar_source') == 'reviewed_transliteration' and old.get('name_ar'):
                entry = dict(old, name_latin=v['name_latin'], seen_on=sorted(set(only['seen_on'])))
            entries[k] = entry
        else:
            entries[k] = {'name_latin': v['name_latin'], 'state': 'conflict',
                          'candidates': [dict(s, seen_on=sorted(set(s['seen_on'])))
                                         for s in v['spellings'].values()],
                          'name_ar_absent': 'not_published'}
            conflicts.append({'key': k, 'name_latin': v['name_latin'],
                              'values': [s['name_ar'] for s in v['spellings'].values()]})

    # hand-added entries for referees with no page pair yet: a spelling a person reviewed, or the record of a
    # spelling that was refused. Owner rule 2026-12-12 (parent): a transliteration is never published, so the
    # relabelled entries are kept here as that record instead of being dropped by the next build.
    for k, old in existing.items():
        if k not in entries and old.get('name_ar') and old.get('name_ar_source') in ('reviewed_transliteration',
                                                                                  'transliteration'):
            entries[k] = old

    doc = {
        'schema': 'referee-names-ar/1',
        'note': ('One Arabic spelling per referee, and only when a source stated it or a human reviewed '
                 'it. A rule-built transliteration is never stored here. Two source spellings that '
                 'disagree are kept together under state "conflict" and no name is filled from them. '
                 'DO NOT EDIT THIS FILE BY HAND: it is written whole by scripts/build_referee_names.py on every '
                 'run, so a hand edit is lost on the next one. Change the script, or the file it reads.'),
        # 2026-12-13 (parent 04:36): one man, three Arabic spellings. Measured on the served centre at
        # 2026-12-13T02:35:29Z: Willy Delajod is on the tree as «ويلي ديلاجو» (match_channels, a transliteration the
        # table itself marks not_published), «ويلي ديلجود» (the ysscores page) and «ويلي ديلاجود» (365scores_game) -
        # three sources, three spellings, each carrying its own witness, so no lane was wrong and the row still
        # published whichever lane wrote first. The order is recorded here as the owner set it: the match page a
        # fixture is played on states the official name, and a game feed writes its own transliteration of it. It is
        # written into the file rather than only into a rule, so the next person reads the order where the names are.
        'precedence': {
            'order': ['source_stated_page', 'source_stated_other', 'reviewed_transliteration'],
            'note': ('When more than one spelling for the same referee reaches a row, the page the fixture was played '
                     'on wins over a game feed, and a source-stated spelling wins over a reviewed transliteration. '
                     'Recorded 2026-12-13 (parent 04:36). NOT yet enforced: the centre ranks ysscores and '
                     '365scores_game equal, so today the first lane to write keeps the row.'),
            'example': 'willy delajod: ديلاجو (match_channels, transliteration) | ديلجود (ysscores page) | '
                       'ديلاجود (365scores_game)',
        },
        'read_at_utc': None,
        'counts': {'entries': len(entries),
                   'source_stated': sum(1 for e in entries.values() if e.get('name_ar_source') == 'source'),
                   'reviewed_transliteration': sum(1 for e in entries.values()
                                                   if e.get('name_ar_source') == 'reviewed_transliteration'),
                   'transliteration': sum(1 for e in entries.values()
                                          if e.get('name_ar_source') == 'transliteration'),
                   'conflict': sum(1 for e in entries.values() if e.get('state') == 'conflict')},
        'conflicts': conflicts,
        'entries': entries,
    }
    if write:
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1, sort_keys=True)
            f.write('\n')
    print(json.dumps({'written': bool(write), 'path': OUT, 'counts': doc['counts']}, ensure_ascii=False))
    return doc


if __name__ == '__main__':
    main(write='--write' in sys.argv)
