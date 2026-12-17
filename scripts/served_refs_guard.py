#!/usr/bin/env python3
"""Every file an index points at must be servable, not just every file the repo happens to carry.

Why this exists (parent 2026-12-07 09:00 window): file_manifest_guard asks "is every root .json in the repo
served", which a person can satisfy by editing a list. The invariant that actually matters is the other
direction: if a published file names another file, the app can ask for that name, so the worker has to serve it.
This walks the references inside the published files and compares them with what the worker serves, so the
expectation comes from the files themselves rather than from a hand-kept list.

  served_refs_guard.py [--base URL] [--root DIR] [--strict]

Exit 0 when nothing referenced is missing, or when something is missing and --strict was not passed (it still
prints every gap). Exit 1 on a missing reference under --strict, and 2 when the served list cannot be read.
"""
import argparse
import json
import os
import re
import sys

import guard_verdict as V
import urllib.request
from net_url import quote_url  # noqa: E402

DEFAULT_BASE = 'https://madrid-live.mostafahassan1582000.workers.dev'
NAME = re.compile(r'^[A-Za-z0-9_./-]+\.json$')

# Owner 2026-12-09 (parent): a reference is a path the app asks for at run time. A field that says where a value
# CAME FROM is not a reference, whatever it looks like, and counting it punishes a field that is doing its job.
# Two were still being counted: `matches[].score.corrected_by` (data/score_corrections.json, 3 rows) and
# `matches[].candidate_from` (pipeline/commentator_urls.json, 119 rows). Both name a build input read from disk.
# The list is explicit names, each checked to be a source and not a fetch, never a shape rule: an
# `endswith('_from')` test would hide a real gap the day a fetch field is named `loaded_from`.
PROVENANCE_FIELDS = frozenset({'corrected_by', 'candidate_from'})


def served_names(base):
    req = urllib.request.Request(quote_url(base + '/v1/files'), headers={'User-Agent': 'MadridTV-personal-app'})
    with urllib.request.urlopen(req, timeout=30) as r:
        doc = json.loads(r.read())
    names = {f['file'] for f in doc.get('files') or []}
    # Owner 2026-12-08 (parent): /v1/files carries `nested_files` beside `files` - one row per file under a
    # directory route, with the worker's own `served` verdict. Reading only `files` counted every lineups/ file as
    # a gap while the wire answered 200 for it (measured 08:40Z:
    # lineups/2026_11_29_01_30_ys_867280_ys_1427963.json -> 200, 17,697 B), so 266 lines sat in the baseline as
    # known gaps that were never gaps. A gap list built from half the listing is not a measurement.
    for row in doc.get('nested_files') or []:
        if isinstance(row, dict) and row.get('served') and row.get('file'):
            names.add(row['file'])
    return names


def references(path):
    """Every string in this file that looks like the name of another data file."""
    try:
        with open(path, encoding='utf-8') as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        print("WARN served_refs_guard: an input could not be read; nothing measured here, and the run continues")
        return set()
    found = set()

    def walk(x):
        if isinstance(x, str):
            if NAME.match(x):
                found.add(x)
        elif isinstance(x, dict):
            for k, v in x.items():
                # Owner 2026-12-08 (parent): a provenance record says where a value came from, not what a reader
                # should fetch. Two shapes carry one: a `sources` map (match_team_numbers.json names
                # data/club_name_aliases.json there) and a per-row `*_provenance` object (match_center.json names
                # data/match_venue_ref.json on 267 rows at matches[].referee_ar_provenance.source_label). Both files
                # are build inputs read from disk, and data/ is not a route, so the two names were reported as gaps
                # that no reader can reach and no route should serve. The rule excludes provenance subtrees; it is
                # not a list of file names.
                if k == 'sources' or k == 'provenance' or k.endswith('_provenance'):
                    continue
                if k in PROVENANCE_FIELDS:
                    continue
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    walk(doc)
    found.discard(os.path.basename(path))
    return found


def families(missing):
    out = {}
    for name in missing:
        fam = name.split('/')[0] + '/' if '/' in name else '(root)'
        out.setdefault(fam, []).append(name)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', default=DEFAULT_BASE)
    ap.add_argument('--root', default='.')
    ap.add_argument('--strict', action='store_true')
    ap.add_argument('--baseline', default=os.path.join('scripts', 'served_refs_guard.baseline'),
                    help='known unservable references, one per line; a comment line carries the reason')
    a = ap.parse_args()
    try:
        served = served_names(a.base)
    except Exception as e:
        return V.could_not_read('served_refs_guard', '%s/v1/files' % a.base, e)

    indexes, missing = {}, []
    for name in sorted(os.listdir(a.root)):
        if not name.endswith('.json'):
            continue
        refs = references(os.path.join(a.root, name))
        if not refs:
            continue
        indexes[name] = refs
        for ref in refs:
            if ref not in served and os.path.basename(ref) not in served:
                missing.append((name, ref))

    total_refs = len(set(r for refs in indexes.values() for r in refs))
    print('served_refs_guard: %d index file(s), %d distinct reference(s), %d unservable'
          % (len(indexes), total_refs, len(missing)))
    for fam, names in sorted(families([m for _, m in missing]).items()):
        who = sorted({i for i, m in missing if m in names})
        print('  %-14s %4d unservable, referenced by %s%s'
              % (fam, len(names), ', '.join(who[:3]), ' ...' if len(who) > 3 else ''))
    found = {m for _, m in missing}
    known = set()
    have_baseline = os.path.exists(a.baseline)
    if have_baseline:
        for line in open(a.baseline, encoding='utf-8'):
            line = line.strip()
            if line and not line.startswith('#'):
                known.add(line)
    new = sorted(found - known)
    stale = sorted(known - found)
    if have_baseline:
        print('served_refs_guard: baseline %s holds %d known gap(s), %d new, %d no longer apply'
              % (a.baseline, len(known), len(new), len(stale)))
    for ref in new[:20]:
        who = sorted({i for i, m in missing if m == ref})
        print('  NEW GAP  %-46s named by %s' % (ref, ', '.join(who)))
    for ref in stale[:20]:
        print('  FIXED    %-46s is in the baseline but is no longer a gap; delete the line' % ref)
    if have_baseline and (new or stale):
        return 1
    if missing and a.strict:
        for index, ref in missing[:20]:
            print('  MISSING  %-40s named by %s' % (ref, index))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
