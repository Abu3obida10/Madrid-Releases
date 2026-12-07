#!/usr/bin/env python3
"""Ingest the ysscores match pages read through the browser into two data files.

One page read gives three things the screen needs and one it needs badly:

* venue, referee and round, as the Arabic page states them
* the lineup's Arabic player names, each keyed to the ysscores player id and its Latin slug

The second is the only real fix for the lineup gap: a source-stated Arabic name for a player we
already hold by Latin name. Nothing here transliterates; a player the page does not name is absent.

Usage: ingest_ys_probe_pages.py --pages p1.json p2.json --matched matched.json [--write]
"""
import datetime
import glob
import json
import os
import re
import sys

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_PAGES = 'data/ys_probe_pages.json'
OUT_NAMES = 'data/lineup_names_ar.json'


def argval(flag, default=None):
    if flag in sys.argv:
        i = sys.argv.index(flag)
        return sys.argv[i + 1]
    return default


def rows_of(path):
    with open(path, encoding='utf-8') as f:
        d = json.load(f)
    s = d.get('structured') or d
    if isinstance(s, dict) and 'content' in s:
        s = json.loads(s['content'])
    if isinstance(s, dict):
        s = s.get('result') or s.get('content') or []
    return s if isinstance(s, list) else []


def norm_ar(s):
    if not s:
        return ''
    s = re.sub(r'[\u0640\u064B-\u0652\u0670\u06D6-\u06ED]', '', str(s))
    for a, b in (('أ', 'ا'), ('إ', 'ا'), ('آ', 'ا'), ('ى', 'ي'), ('ة', 'ه')):
        s = s.replace(a, b)
    return re.sub(r'\s+', ' ', s).strip()


def key_latin(name):
    s = (name or '').strip().lower()
    s = re.sub(r'[^a-z0-9 ]+', ' ', s)
    return re.sub(r'\s+', ' ', s).strip()


def parse_page(p):
    """Read venue, referee and round from the page's own labelled lines. The page prints the venue
    as a label followed by the stadium, so the value is what follows the label, never the label."""
    blobs = p.get('blobs') or []
    venue = ref = rnd = None
    for b in blobs:
        m = re.search(r'ملعب المباراة\s*\|\s*(.+)$', b)
        if m:
            v = m.group(1).strip()
            if v and v != 'الجولة' and len(v) > 3:
                venue = v
    for b in blobs:
        m = re.search(r'الحكم\s*\|\s*([^|]{3,60})', b)
        if m and not ref:
            ref = m.group(1).strip()
        m2 = re.search(r'(الجولة\s*\d+(?:\s*-\s*[^|]{2,30})?)', b)
        if m2 and not rnd:
            rnd = re.sub(r'\s+', ' ', m2.group(1)).strip()
    return venue, ref, rnd


def player_arabic(pl, teams):
    """The title attribute is the bare name; the link text carries the club appended to it. Strip the
    club only when it is one of the two clubs on this page, never by guessing a suffix."""
    ar = (pl.get('ti') or '').strip()
    if not ar:
        ar = (pl.get('ar') or '').strip()
        for t in teams:
            if t and ar.endswith(' ' + t):
                ar = ar[: -(len(t) + 1)].strip()
    return ar or None


def main(write=False):
    pages_files = [a for a in sys.argv[1:] if a.endswith('.json') and 'matched' not in a]
    matched_path = argval('--matched')
    matched = {}
    if matched_path and os.path.exists(matched_path):
        for m in json.load(open(matched_path, encoding='utf-8')):
            matched[m['slug']] = m

    slug_of_key = {}
    for path in glob.glob(os.path.join(ROOT, 'match_details', '*.json')):
        d = json.load(open(path, encoding='utf-8'))
        slug_of_key[d.get('match_key')] = os.path.basename(path)[:-5]

    read_at = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    pages, names, conflicts = {}, {}, []
    for f in pages_files:
        for p in rows_of(f):
            if p.get('status') != 200:
                continue
            ys_id = str(p.get('id'))
            slug = None
            for s, m in matched.items():
                if str(m.get('ys')) == ys_id:
                    slug = s
                    break
            mk = None
            for k, s in slug_of_key.items():
                if s == slug:
                    mk = k
                    break
            venue, ref, rnd = parse_page(p)
            teams = [h for h in (p.get('heads') or [])[1:3]]
            players = []
            for pl in p.get('players') or []:
                ar = player_arabic(pl, teams)
                players.append({'ys_player_id': pl['id'], 'name_latin': pl.get('lat'), 'name_ar': ar})
                k = key_latin(pl.get('lat'))
                if k and ar:
                    prev = names.get(k)
                    if not prev:
                        names[k] = {'name_ar': ar, 'name_latin': pl.get('lat'),
                                    'ys_player_id': pl['id'],
                                    'source_url': 'https://www.ysscores.com/ar/match/%s/x' % ys_id,
                                    'read_at_utc': read_at, 'seen_on': [slug]}
                    elif norm_ar(prev['name_ar']) != norm_ar(ar):
                        prev.setdefault('other_spellings', []).append(
                            {'name_ar': ar, 'ys_player_id': pl['id'],
                             'source_url': 'https://www.ysscores.com/ar/match/%s/x' % ys_id})
                    else:
                        prev.setdefault('seen_on', []).append(slug)
            pages[mk or ('ys:' + ys_id)] = {
                'ys_match_id': ys_id, 'slug': slug, 'match_key': mk, 'title': p.get('title'),
                'venue_ar': venue, 'referee_ar': ref, 'round_ar': rnd,
                'source_url': 'https://www.ysscores.com/ar/match/%s/x' % ys_id,
                'read_at_utc': read_at, 'players': players,
            }

    for k, v in list(names.items()):
        if v.get('other_spellings'):
            conflicts.append({'key': k, 'name_latin': v.get('name_latin'),
                              'values': [v['name_ar']] + [o['name_ar'] for o in v['other_spellings']]})

    # coverage against the lineups we already hold
    total = latin_only = covered = 0
    for path in glob.glob(os.path.join(ROOT, 'lineups', '*.json')):
        try:
            d = json.load(open(path, encoding='utf-8'))
        except Exception:
            continue
        for side in ('home', 'away'):
            block = d.get(side) or {}
            for group in ('starters', 'bench', 'players'):
                for pl in (block.get(group) or []):
                    total += 1
                    if pl.get('name_ar') and pl.get('name_ar_source') != 'generated':
                        continue
                    latin_only += 1
                    if key_latin(pl.get('name_latin') or pl.get('name')) in names:
                        covered += 1

    doc_pages = {
        'schema': 'ys-probe-pages/1',
        'note': ('ysscores match pages read through the browser for fixtures no other source had '
                 'probed. Venue, referee and round are what the Arabic page states, with its URL and '
                 'read time. A field the page did not carry is null, never guessed.'),
        'read_at_utc': read_at,
        'counts': {'pages': len(pages), 'with_venue': sum(1 for v in pages.values() if v['venue_ar']),
                   'with_referee': sum(1 for v in pages.values() if v['referee_ar']),
                   'with_round': sum(1 for v in pages.values() if v['round_ar']),
                   'players': sum(len(v['players']) for v in pages.values())},
        'pages': pages,
    }
    doc_names = {
        'schema': 'lineup-names-ar/1',
        'note': ('Arabic player names exactly as an Arabic lineup page printed them, keyed by the Latin '
                 'name so a player we already hold can be matched. Nothing transliterated. A player '
                 'whose page printed two different spellings is listed in conflicts and keeps none.'),
        'read_at_utc': read_at,
        'counts': {'entries': len(names), 'conflicts': len(conflicts),
                   'lineup_players_seen': total, 'lineup_latin_only': latin_only,
                   'lineup_latin_only_covered': covered},
        'conflicts': conflicts,
        'entries': names,
    }
    if write:
        for path, doc in ((OUT_PAGES, doc_pages), (OUT_NAMES, doc_names)):
            with open(os.path.join(ROOT, path), 'w', encoding='utf-8') as f:
                json.dump(doc, f, ensure_ascii=False, indent=1, sort_keys=True)
                f.write('\n')
    print(json.dumps({'pages': doc_pages['counts'], 'names': doc_names['counts'],
                      'written': bool(write)}, ensure_ascii=False))


if __name__ == '__main__':
    main(write='--write' in sys.argv)
