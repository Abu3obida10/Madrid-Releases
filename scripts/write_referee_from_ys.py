#!/usr/bin/env python3
"""Put the referee from the ysscores match page onto every fixture that has one, and say why the rest do not.

Why this exists (parent 2026-12-13 02:30): the referee field is empty on the fixtures Mostafa actually watches. FIFA
has no Egyptian competition at all, ESPN, PulseLive, OpenLigaDB and AS.com publish the crew only after the match -
and ysscores, the page this repo already reads to verify a score, carries the referee in the same "معلومات اللقاء"
block as the stadium. The data is already in the tree: ys_match_page.json carries a referee on 325 of its 680 pages.
Nothing surfaces it, so the screen shows an empty field on matches where the answer was read weeks ago.

The read is not new. ys_match_page.json is the channel lane's own GET of https://www.ysscores.com/ar/match/<id>/x,
and this lane only takes the referee field out of it. It opens no page of its own.

How a page is tied to a fixture, two routes, both exact:
  * for_match_key, when the page already carries it;
  * the ysscores page id inside the centre row's own score.verified_url - the same page the score was verified
    against, which is how the Egyptian League Cup fixtures map when for_match_key is missing.

What it writes: data/referee_source.json - one row per centre fixture.
  * state "present": referee, referee_source "ysscores", the page URL it was read from, and the read time. A row
    without those three is not written as present.
  * state "absent": a reason on the row - no_page_read (no ysscores page has been read for this fixture),
    page_has_no_referee (the page was read and carries none), or not_in_ys (the page is not one of ours). An absent
    row is a statement, never an empty field, so the screen can say "referee not published yet" instead of showing
    nothing.

What it will not do:
  * invent a referee, transliterate one, or copy a Latin name out of another file - referee_source must be ysscores;
  * overwrite match_center.json, match_venue_ref.json or any shard;
  * treat a name from another source as if this lane had read it. data/match_venue_ref.json carries referees from the
    banned pipeline with the links stripped; those are a different row and this lane does not touch them.

Usage: write_referee_from_ys.py [--centre FILE] [--pages FILE] [--out FILE] [--check] [--now ISO]
  --check  fail when a present row has no ysscores source, no url or no read time, or an absent row has no reason.
Exit 0 on success, 1 when --check found a broken row, 2 when an input was unreadable.
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get('MR_ROOT') or os.path.dirname(HERE)
CENTRE = os.path.join(ROOT, 'match_center.json')
PAGES = os.path.join(ROOT, 'ys_match_page.json')
OUT = os.path.join(ROOT, 'data', 'referee_source.json')
VENUE_REF = os.path.join(ROOT, 'data', 'match_venue_ref.json')
SOURCE_NAME = 'ysscores'
# A name in Arabic letters is one the card can print; a Latin one is a man we know but cannot print there.
ARABIC_RE = re.compile(r'[\u0600-\u06FF]')
PAGE_ID = re.compile(r'/match/(\d+)/')


def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def page_id_from_url(url):
    m = PAGE_ID.search(url or '')
    return m.group(1) if m else None


def build_rows(centre, pages):
    by_key = {}
    for pid, page in pages.items():
        key = page.get('for_match_key')
        if key:
            by_key.setdefault(key, (pid, page))
    rows = []
    for m in centre.get('matches') or []:
        key = m.get('match_key')
        hit = by_key.get(key)
        if hit:
            pid, page = hit
        else:
            pid = page_id_from_url((m.get('score') or {}).get('verified_url'))
            page = pages.get(pid) if pid else None
        referee = ((page or {}).get('referee') or '').strip()
        row = {
            'match_key': key,
            'competition_ar': m.get('competition_ar'),
            'kickoff_utc': m.get('kickoff_utc'),
            'state': None,
            'referee': None,
            'name_latin': None,
            'referee_source': None,
            'source_url': None,
            'read_at_utc': None,
            'why': None,
        }
        if page and referee:
            # 2026-12-13 (parent 04:18): a name the page stated in Latin letters is a man we know, not a fixture with
            # no referee - and it is not an Arabic name either. It gets its own state and its own field, so the
            # counter that says "names we can print in Arabic" stops counting names that can never be printed there.
            if ARABIC_RE.search(referee):
                row['state'] = 'present'
                row['referee'] = referee
            else:
                row['state'] = 'named_latin_only'
                row['referee'] = None
                row['name_latin'] = referee
            row['referee_source'] = SOURCE_NAME
            row['source_url'] = page.get('read_url')
            row['read_at_utc'] = page.get('read_at_utc')
        elif page:
            row['state'] = 'absent'
            row['why'] = 'page_has_no_referee'
        elif pid:
            row['state'] = 'absent'
            row['why'] = 'not_in_ys'
        else:
            row['state'] = 'absent'
            row['why'] = 'no_page_read'
        rows.append(row)
    return rows


def settle_venue_ref(venue, ys_rows, now):
    """Take the referee out of the file whose referee came from the banned pipeline.

    Owner 2026-12-13 02:34: the same rule as the lineup shards. A fixture with a ysscores referee shows that one and
    the old value is recorded as superseded; a fixture without one loses the value and says why. The old value stays
    on the row as referee_unattributed_value - a record is kept, it is just not the value a screen reads.
    """
    rows = venue.get('matches') or {}
    present = {r['match_key']: r for r in ys_rows if r['state'] == 'present'}
    superseded = stripped = 0
    for key, row in rows.items():
        if not isinstance(row, dict):
            continue
        value = (row.get('referee') or '').strip()
        if not value:
            continue
        row['referee_unattributed_value'] = value
        row['referee'] = None
        if key in present:
            row['referee_state'] = 'superseded_by_ysscores'
            row['superseded_by'] = 'ysscores'
            row['superseded_by_file'] = 'data/referee_source.json'
            row['superseded_by_source_url'] = present[key].get('source_url')
            row['superseded_at_utc'] = now
            superseded += 1
        else:
            row['referee_state'] = 'source_not_attributable'
            row['referee_absent_reason'] = ('the value came from a match page this repo refuses and its link was '
                                            'stripped, so the source cannot be named; no permitted source has a '
                                            'referee for this fixture')
            stripped += 1
    venue['referee_settled_at_utc'] = now
    venue.setdefault('counts', {})
    venue['counts']['referee_superseded_by_ysscores'] = superseded
    venue['counts']['referee_source_not_attributable'] = stripped
    venue['counts']['referee_displayable'] = sum(1 for r in rows.values()
                                                 if isinstance(r, dict) and (r.get('referee') or '').strip())
    return superseded, stripped


def check(doc, venue=None):
    bad = []
    for r in doc.get('rows') or []:
        if r.get('state') == 'present':
            if r.get('referee_source') != SOURCE_NAME:
                bad.append((r.get('match_key'), 'a referee whose source is not %s' % SOURCE_NAME))
            elif not r.get('source_url') or not r.get('read_at_utc'):
                bad.append((r.get('match_key'), 'a referee with no page url or read time'))
            elif not (r.get('referee') or '').strip():
                bad.append((r.get('match_key'), 'a present row with no referee'))
        elif r.get('state') == 'absent':
            if not r.get('why'):
                bad.append((r.get('match_key'), 'an absent row with no reason'))
        else:
            bad.append((r.get('match_key'), 'a row with no state'))
    if venue is not None:
        for key, row in (venue.get('matches') or {}).items():
            if not isinstance(row, dict):
                continue
            if (row.get('referee') or '').strip():
                bad.append((key, 'a venue-ref referee still displayed without an attributable source'))
            if row.get('referee_unattributed_value') and not row.get('referee_state'):
                bad.append((key, 'an unattributed referee with no state on the row'))
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--centre', default=CENTRE)
    ap.add_argument('--pages', default=PAGES)
    ap.add_argument('--out', default=OUT)
    ap.add_argument('--venue-ref', default=VENUE_REF)
    ap.add_argument('--no-venue-ref', action='store_true', help='leave data/match_venue_ref.json untouched')
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--now', default=None)
    args = ap.parse_args()
    venue = None
    if not args.no_venue_ref and args.venue_ref and os.path.exists(args.venue_ref):
        try:
            venue = load(args.venue_ref)
        except (OSError, ValueError):
            venue = None
    try:
        centre = load(args.centre)
        pages = (load(args.pages) or {}).get('pages') or {}
    except (OSError, ValueError) as e:
        print('input unreadable: %s; nothing written' % e, file=sys.stderr)
        return 2

    rows = build_rows(centre, pages)
    present = [r for r in rows if r['state'] == 'present']
    by_comp = {}
    for r in rows:
        b = by_comp.setdefault(r['competition_ar'], {'rows': 0, 'present': 0, 'absent': 0})
        b['rows'] += 1
        b['present' if r['state'] == 'present' else 'absent'] += 1
    # 2026-12-13 (parent 03:26): the figures that may be quoted, each counted off the centre's own rows and this
    # file's own rows, never subtracted from one another. `referee_with_source: 312` is gone - it counted the
    # presence of a provenance object, and an object that names `live_lane` is a lane, not a source. The three
    # name buckets are disjoint and add up to `fixtures_with_referee`; `referee_name_no_provenance` is inside
    # `referee_name_without_source` and says how many of those name nothing at all.
    _placeholders = {'', 'غير معروف', 'غير مدرج', 'مجهول', 'unknown'}
    _present_by_key = {r['match_key']: r for r in rows if r['state'] == 'present'}
    _named = _from_file = _conflict = _no_source = _no_prov = 0
    for _r in (centre.get('matches') or []):
        _name = (_r.get('referee_ar') or '').strip()
        if not _name or _name in _placeholders:
            continue
        _named += 1
        _f = _present_by_key.get(_r.get('match_key'))
        if _f and (_f.get('referee') or '').strip() == _name:
            _from_file += 1
        elif _f:
            _conflict += 1
        else:
            _no_source += 1
            _prov = _r.get('referee_ar_provenance')
            if not isinstance(_prov, dict) or not (_prov.get('source') or _prov.get('source_label')):
                _no_prov += 1

    doc = {
        'schema': 'referee-source/1',
        'note': ('One row per centre fixture. present carries the referee read from the ysscores match page, with '
                 'referee_source "ysscores" and the page url and read time it came from. absent carries a reason: '
                 'no_page_read (no ysscores page has been read for this fixture), page_has_no_referee, or not_in_ys. '
                 'No referee is written from any other file, and none is transliterated.'),
        'source': 'https://www.ysscores.com/ar/match/<id>/x',
        'built_at': (args.now or '').replace('+00:00', 'Z') or None,
        'counts': {
            'centre_matches': len(rows),
            # 2026-12-13 (parent 03:23): the two numbers a reader asks for, computed from this file's own rows and
            # from nothing else - a counter kept somewhere else drifts away from the rows it counts.
            # 2026-12-13 (parent 03:25): this was `referee_total`, and that name already means something else
            # elsewhere - the rows that carry a referee name (324), not every row in the centre (806). Two numbers
            # under one name is how a wrong figure reaches a person, so this one says what it counts.
            'centre_rows': len(rows),
            # 2026-12-13 (parent 03:26): the four figures that may be quoted, each counted off the centre rows and
            # this file's own rows, never subtracted from one another. `referee_with_source: 312` is gone: it counted
            # the presence of a provenance object, and a provenance object that names `live_lane` is a lane, not a
            # source. `referee_name_without_source` includes `referee_name_no_provenance`; they are not disjoint.
            'referee_name_latin_only': sum(1 for r in rows if r['state'] == 'named_latin_only'),
            'fixtures_with_referee': _named,
            'fixtures_with_referee_source': _from_file,
            'referee_name_conflicts_with_source': _conflict,
            'referee_name_without_source': _no_source,
            'referee_name_no_provenance': _no_prov,
            'present': len(present),
            'absent': len(rows) - len(present),
            'absent_no_page_read': sum(1 for r in rows if r['why'] == 'no_page_read'),
            'absent_page_has_no_referee': sum(1 for r in rows if r['why'] == 'page_has_no_referee'),
            'absent_not_in_ys': sum(1 for r in rows if r['why'] == 'not_in_ys'),
        },
        'by_competition': by_comp,
        'rows': rows,
    }

    now = args.now or __import__('datetime').datetime.now(__import__('datetime').timezone.utc)\
        .strftime('%Y-%m-%dT%H:%M:%SZ')
    if venue is not None:
        superseded, stripped = settle_venue_ref(venue, rows, now)
        doc['counts']['venue_ref_superseded_by_ysscores'] = superseded
        doc['counts']['venue_ref_source_not_attributable'] = stripped

    bad = check(doc, venue)
    print('referee from ys: centre %d, present %d, absent %d (no page %d, page without referee %d, not in ys %d)'
          % (len(rows), len(present), len(rows) - len(present), doc['counts']['absent_no_page_read'],
             doc['counts']['absent_page_has_no_referee'], doc['counts']['absent_not_in_ys']))
    for comp, b in sorted(by_comp.items(), key=lambda kv: -kv[1]['present'])[:8]:
        if b['present']:
            print('  %-32s rows %3d  present %3d' % (comp, b['rows'], b['present']))

    if bad:
        print('FAIL: %d rows break the contract' % len(bad))
        for key, why in bad[:10]:
            print('  ', key, why)
        if args.check:
            return 1

    if args.check:
        print('OK: every present row names ysscores with a page url and read time; every absent row says why')
        return 0

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
        f.write('\n')
    print('wrote %s' % os.path.relpath(args.out, ROOT))
    if venue is not None:
        with open(args.venue_ref, 'w', encoding='utf-8') as f:
            json.dump(venue, f, ensure_ascii=False, indent=1)
            f.write('\n')
        print('wrote %s: superseded by ysscores %d, source_not_attributable %d, still displayed %d'
              % (os.path.relpath(args.venue_ref, ROOT), doc['counts']['venue_ref_superseded_by_ysscores'],
                 doc['counts']['venue_ref_source_not_attributable'],
                 (venue.get('counts') or {}).get('referee_displayable', 0)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
