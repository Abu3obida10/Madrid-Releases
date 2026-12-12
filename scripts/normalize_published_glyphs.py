#!/usr/bin/env python3
"""Sweep the published files with the glyph normalisation, and say what it changed.

`glyph_text.py` owns the rules and runs on every write (`feed_stamp.save_feed`), so a file rebuilt
tomorrow is normalised without anyone remembering to run this. This script is the other half: the
files already on disk were written before the rule existed, and the sweep is what brings them in
line - one run, counted, so a reviewer sees the size of the change before it is published.

    python3 scripts/normalize_published_glyphs.py            # measure only, write nothing
    python3 scripts/normalize_published_glyphs.py --write    # rewrite the files that change
    python3 scripts/normalize_published_glyphs.py --write --report out/glyph_normalize_report.json

It reads and writes only the published set: the files named in `manifest.json` and the collections
the app reads by path (`match_details/`, `lineups/`, `player_stats/`, `team_blocks/`, `club_profile/`,
`competitions/`). Caches and intermediate stores under `pipeline/`, `data/`, `health/`, `out/` are
left alone: they are not served, and a count taken over them is not a count of what a screen draws.
"""
import argparse
import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
import glyph_text  # noqa: E402

PUBLISHED_DIRS = ('match_details', 'lineups', 'player_stats', 'team_blocks', 'club_profile', 'competitions')
SKIP_DIRS = {'.git', '.github', 'pipeline', 'data', 'health', 'sat_raw', 'out', 'logos', 'docs', 'tests',
             'tools', 'scripts'}


def published_files(root):
    out = []
    manifest = os.path.join(root, 'manifest.json')
    if os.path.exists(manifest):
        try:
            for name in json.load(open(manifest, encoding='utf-8')):
                p = os.path.join(root, name)
                if os.path.exists(p):
                    out.append(p)
        except (OSError, ValueError):
            pass
    # Every JSON at the root is a served file: the app asks for it by name (`FeedUrls.book`/`live`), and the
    # manifest does not name all of them - `player_names_ar.json` is served and is not in it.
    for f in os.listdir(root):
        if f.endswith('.json') and os.path.isfile(os.path.join(root, f)):
            out.append(os.path.join(root, f))
    for d in PUBLISHED_DIRS:
        base = os.path.join(root, d)
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [x for x in dirnames if x not in SKIP_DIRS]
            for f in filenames:
                if f.endswith('.json'):
                    out.append(os.path.join(dirpath, f))
    return sorted(set(out))


_FORMATS = (
    lambda d: json.dumps(d, ensure_ascii=False, indent=1) + "\n",
    lambda d: json.dumps(d, ensure_ascii=False, indent=1),
    lambda d: json.dumps(d, ensure_ascii=False, indent=2) + "\n",
    lambda d: json.dumps(d, ensure_ascii=False, indent=2),
    lambda d: json.dumps(d, ensure_ascii=False, separators=(",", ":")),
    lambda d: json.dumps(d, ensure_ascii=False),
    lambda d: json.dumps(d, ensure_ascii=False, sort_keys=True, indent=1) + "\n",
)


def detect_format(raw, doc):
    """The writer's own serialisation, recognised from the bytes rather than assumed.

    A sweep that re-serialises a file in a format of its choosing turns a three-character change into a
    whole-file diff: `ys_lineups_history.json` is one line and came out of an indent=1 dump as 94,383. The
    file keeps the shape it was written with, and a file whose shape this cannot reproduce is left alone and
    named in the report - a normalisation nobody can read in the diff is not one a reviewer can approve.
    """
    for fmt in _FORMATS:
        try:
            if fmt(doc) == raw:
                return fmt
        except (TypeError, ValueError):
            return None
    return None


def merge(report, into):
    for rule, slot in report['rules'].items():
        tgt = into['rules'][rule]
        tgt['values'] += slot['values']
        tgt['hits'] += slot['hits']
        for ex in slot['examples']:
            if len(tgt['examples']) < 5:
                tgt['examples'].append(ex)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', default=os.path.dirname(_HERE))
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--report')
    a = ap.parse_args(argv)
    root = a.dir
    files = published_files(root)
    total = {'files_scanned': len(files), 'files_changed': 0, 'values': 0,
             'rules': {k: {'rule': v['rule'], 'values': 0, 'hits': 0, 'examples': []}
                       for k, v in glyph_text.normalize_doc({})['rules'].items()},
             'changed_files': [], 'residue': {}, 'missing_after': {}, 'latin_fallback': {}}
    covered = set()
    cov_path = os.path.join(_HERE, 'glyph_coverage.json')
    if os.path.exists(cov_path):
        covered = set(json.load(open(cov_path, encoding='utf-8'))['covered_all_three'])
    for path in files:
        rel = os.path.relpath(path, root)
        try:
            doc = json.load(open(path, encoding='utf-8'))
        except (OSError, ValueError) as e:
            print('  skip %s: %s' % (rel, e))
            continue
        original = json.loads(json.dumps(doc))   # the bytes' own shape, before any rule touches the text
        report = glyph_text.normalize_doc(doc, os.path.basename(path))
        if report['values']:
            total['files_changed'] += 1
            total['values'] += report['values']
            total['changed_files'].append(rel)
            merge(report, total)
            if a.write:
                raw = open(path, encoding='utf-8').read()
                fmt = detect_format(raw, original)
                if fmt is None:
                    total.setdefault('format_unrecognised', []).append(rel)
                else:
                    tmp = path + '.tmp'
                    with open(tmp, 'w', encoding='utf-8') as f:
                        f.write(fmt(doc))
                    os.replace(tmp, path)
        for cp, n in glyph_text.residue_in_doc(doc).items():
            total['residue'][cp] = total['residue'].get(cp, 0) + n
        for cp, paths in glyph_text.missing_in_doc(doc, covered, os.path.basename(path)).items():
            total['missing_after'].setdefault(cp, []).extend(paths)
        for cp, paths in glyph_text.latin_fallback_in_doc(doc, covered).items():
            total['latin_fallback'].setdefault(cp, []).extend(paths)

    print('files scanned %d, changed %d, values %d%s'
          % (total['files_scanned'], total['files_changed'], total['values'],
             '' if a.write else ' (measure only: pass --write to apply)'))
    for rule, slot in total['rules'].items():
        print('  %-22s values %5d  occurrences %5d  %s' % (rule, slot['values'], slot['hits'], slot['rule']))
        for ex in slot['examples']:
            print('      %s: %s -> %s' % (ex['path'], ex['before'][:60], ex['after'][:60]))
    if total['residue']:
        print('  kept on purpose (drawn by the fallback face):')
        for cp, n in sorted(total['residue'].items()):
            print('      U+%04X %s x%d - %s' % (cp, chr(cp), n, glyph_text.KEPT[cp]))
    if total['latin_fallback']:
        print('  Latin extended, left as the source spells it (drawn by the fallback face):')
        print('      %d codepoint(s) in %d value(s): %s'
              % (len(total['latin_fallback']), sum(len(v) for v in total['latin_fallback'].values()),
                 ', '.join('U+%04X %s' % (cp, chr(cp)) for cp in sorted(total['latin_fallback']))))
    if total['missing_after']:
        print('  still missing a glyph after the sweep:')
        for cp, paths in sorted(total['missing_after'].items()):
            print('      U+%04X %s in %d value(s), first %s'
                  % (cp, chr(cp), len(paths), paths[0][:70]))
    if a.report:
        os.makedirs(os.path.dirname(os.path.abspath(a.report)) or '.', exist_ok=True)
        json.dump(total, open(a.report, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print('report: %s' % a.report)
    return 0


if __name__ == '__main__':
    sys.exit(main())
