#!/usr/bin/env python3
"""Generate crests_by_id.json from team_crests.json, in the daily crest lane.

Owner 2026-12-14 (parent 13:58 Cairo). `crests_by_id.json` was a hand-made snapshot: its own `checked_at` read
2026-12-07 while `team_crests.json` is refreshed every day by `.github/workflows/refresh-team-crests.yml` (runs 6 and
5 succeeded on 2026-12-14 and 2026-12-13, and the file was committed both times). No script wrote `checked_at`, so a
file four app tests were about to be built on was frozen. The decision: generate it from `team_crests.json` in that
same lane, same shape, nothing removed.

What it does, and what it refuses to do:
  * every team `team_crests.json` names with a crest is in the output, and a team already published keeps its own
    entry (its page, its read time, its source) when the crest URL has not changed - a daily run is not a reason to
    throw away the provenance of a value that did not move;
  * a team the old file carried and `team_crests.json` no longer names is KEPT, with `crest_state` saying its value
    was inherited from the published file. A team does not disappear because a catalogue stopped listing it, and an
    inherited value is never presented as one read today;
  * `checked_at` is when this ran, and `generated_from` names the file and the version it was generated from. A stamp
    that does not say what it stamped is the thing this script exists to stop;
  * the output carries the same top-level keys as the file it replaces plus the two the owner asked for
    (`crest_state` on an inherited entry, `generated_from` at the top). No key is renamed and none is dropped.

Usage:
  build_crests_by_id.py                  report what it would write
  build_crests_by_id.py --write          write crests_by_id.json
  build_crests_by_id.py --check          exit 1 when the published file is not what this would write
"""
import argparse
import datetime as dt
import json
import os
import tempfile
import sys

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = os.path.join(ROOT, 'team_crests.json')
OUT = os.path.join(ROOT, 'crests_by_id.json')

SOURCE_NOTE = ('A crest here is bound to the SOURCE TEAM ID, never to a name. Generated every cycle by '
               'scripts/build_crests_by_id.py from team_crests.json, merged over the published file: an entry is '
               'never dropped. A team the catalogue no longer names keeps its published value and says so in '
               '`crest_state`.')
INHERITED = 'inherited_from_published_file'
FROM_CATALOGUE = 'team_crests.json'


def now_utc():
    return dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def by_id(rows):
    out = {}
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        tid = row.get('ys_team_id')
        if tid is None:
            continue
        out[int(tid)] = row
    return out


def build(source, published, stamp=None, probe=None):
    """The new crests_by_id document: (document, report). Never drops an id, never invents a crest."""
    stamp = stamp or now_utc()
    old = by_id((published or {}).get('teams'))
    rows, kept, updated, added, inherited, differed, replaced = [], 0, 0, 0, 0, 0, 0
    seen = set()
    for tid, row in sorted(by_id((source or {}).get('teams')).items()):
        crest = str(row.get('crest') or '').strip()
        if not crest:
            continue
        seen.add(tid)
        was = old.get(tid)
        if isinstance(was, dict) and str(was.get('crest') or '').strip():
            # 2026-12-14 (parent 13:58 Cairo) and the measurement behind this branch: 245 of the 495 published ids
            # carry a DIFFERENT crest url in team_crests.json (a fotmob or wikimedia logo against the catalogue's
            # ysscores one). Re-pointing 245 logos the app draws, in one commit, on the strength of a catalogue
            # version, is a change of value nobody asked for. A published crest is kept; when the catalogue
            # disagrees the disagreement is written on the entry, so the next person decides with the numbers
            # instead of discovering the swap on a card.
            entry = dict(was)
            if str(was.get('crest') or '').strip() != crest:
                differed += 1
                entry['crest_catalogue'] = crest
                if probe is not None and not entry.get('crest_probe'):
                    # 2026-12-14 (parent 13:59 Cairo): what matters is that the logo LOADS, not which host it came
                    # from. A published url that answers 200 with image bytes stays; one that 404s, is blocked or
                    # returns nothing is replaced by the catalogue's, and the dead url stays on the entry so the
                    # swap is auditable. The probe is recorded, so a later run does not re-probe what it already
                    # answered unless the url itself changes.
                    verdict = probe(entry['crest'])
                    entry['crest_probe'] = verdict
                    if not verdict.get('ok'):
                        entry['crest_dead'] = entry['crest']
                        entry['crest'] = crest
                        entry['crest_source'] = (was.get('crest_source') or '') + ' replaced: published url did not load'
                        entry['crest_state'] = 'replaced_dead_published_url'
                        replaced += 1
                    else:
                        entry['crest_state'] = 'published_kept_catalogue_differs'
                else:
                    entry['crest_state'] = 'published_kept_catalogue_differs'
            rows.append(entry)
            kept += 1
            continue
        entry = {
            'ys_team_id': tid,
            'name_ar': row.get('name_ar') if row.get('name_ar') is not None else (was or {}).get('name_ar'),
            'crest': crest,
            'crest_source': row.get('crest_source') or FROM_CATALOGUE,
            'source': '%s %s' % (FROM_CATALOGUE, (source or {}).get('generated_utc') or 'version not stated'),
        }
        if isinstance(was, dict):
            for k in ('name_latin', 'crest_source_host', 'page', 'read_at_utc'):
                if was.get(k) and k not in entry:
                    entry[k] = was[k]
            updated += 1
        else:
            added += 1
        rows.append(entry)
    for tid, was in sorted(old.items()):
        if tid in seen:
            continue
        entry = dict(was)
        entry['crest_state'] = INHERITED
        rows.append(entry)
        inherited += 1
    doc = {
        'source': ('ysscores team page (og:image) reads kept from the published file + %s catalogue' % FROM_CATALOGUE),
        'note': SOURCE_NOTE,
        'checked_at': stamp,
        'generated_from': {'file': FROM_CATALOGUE,
                           'generated_utc': (source or {}).get('generated_utc'),
                           'teams_in_source': len((source or {}).get('teams') or []),
                           'generated_by': 'scripts/build_crests_by_id.py'},
        'count': len(rows),
        'teams': rows,
    }
    report = {'count': len(rows), 'kept': kept, 'updated': updated, 'added': added, 'inherited': inherited,
              'catalogue_differs': differed, 'replaced_dead': replaced, 'checked_at': stamp}
    return doc, report



def probe_crest(url, timeout=20):
    """{'ok': bool, 'status': int|None, 'at': stamp} for one crest url: a 200 with bytes that are an image."""
    import urllib.error
    import urllib.request
    at = now_utc()
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (compatible; madrid-feed/1.0)'})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            head = r.read(2048)
            ctype = (r.headers.get('content-type') or '').lower()
            path = url.lower().split('?')[0]
            ok = (r.status == 200 and len(head) > 0
                  and ('image' in ctype or path.endswith(('.png', '.jpg', '.jpeg', '.svg', '.webp', '.gif'))))
            return {'ok': bool(ok), 'status': r.status, 'content_type': ctype[:40], 'bytes_read': len(head), 'at': at}
    except Exception as exc:  # noqa: BLE001 - a dead url is a verdict, not a crash
        return {'ok': False, 'status': None, 'error': '%s: %s' % (type(exc).__name__, str(exc)[:60]), 'at': at}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--probe', action='store_true',
                    help='load every published crest url the catalogue disagrees with, and replace the dead ones')
    ap.add_argument('--source', default=SOURCE)
    # 2026-12-18 (parent 08:54 Cairo): an output flag defaulted to a path inside the repository, so a caller who
    # named nothing dirtied the tree. The scratch default is the rule; refresh-team-crests.yml names the file it
    # publishes.
    ap.add_argument('--out', default=os.path.join(tempfile.gettempdir(), 'crests_by_id.json'))
    a = ap.parse_args(argv)
    if not os.path.exists(a.source):
        print('crests_by_id: %s is not here - nothing to generate from, the published file stands' % a.source)
        return 2
    source = json.load(open(a.source, encoding='utf-8'))
    published = json.load(open(a.out, encoding='utf-8')) if os.path.exists(a.out) else {}
    doc, rep = build(source, published, probe=probe_crest if a.probe else None)
    print('crests_by_id: %(count)d team(s) - kept %(kept)d (of which %(catalogue_differs)d where the catalogue '
          'disagrees, %(replaced_dead)d replaced because the published url did not load), added %(added)d, '
          'inherited %(inherited)d' % rep)
    body = json.dumps(doc, ensure_ascii=False, indent=1) + '\n'
    if a.check:
        current = open(a.out, encoding='utf-8').read() if os.path.exists(a.out) else ''
        same = json.loads(current or '{}') == doc if current else False
        print('crests_by_id: %s' % ('matches' if same else 'DIFFERS from what this would write'))
        return 0 if same else 1
    if a.write:
        with open(a.out, 'w', encoding='utf-8') as fh:
            fh.write(body)
        print('wrote %s' % a.out)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
