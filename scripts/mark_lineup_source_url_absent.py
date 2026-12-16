"""Name why a lineup file carries no source_url, instead of inventing one.

Owner 2026-12-15 (parent 18:36 Cairo): 61 of the 473 indexed lineup files carry `source_url: null`, and the read
that produced them did not record which page it opened. Writing `https://www.fotmob.com/match/<fotmob_match_id>`
would assert a page nobody recorded - the id proves the fixture, not the page the XI was read from - so the file
says the absence instead. The number this leaves is honest: a file that was never told its page, not a file whose
page is unknown to the reader.

`--write` edits the files; without it the script reports what it would do. A file that already names a page is
never touched, and a file that already carries the reason is not written twice.
"""
import argparse
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEX = os.path.join(ROOT, 'lineups_index.json')
LINEUPS = os.path.join(ROOT, 'lineups')
REASON = 'the read that produced this file did not record its page'
# 2026-12-16 (parent 14:12 Cairo): a link built out of `fotmob_match_id` is not a page anybody opened, and it reads
# exactly like one that was. Measured on the tree: 20 files carry `https://www.fotmob.com/match/<id>` with the id
# identical to their own `fotmob_match_id`, while the sheet itself says it came from `optaSdapi` or `enetpulse` - so
# the link names a host that did not produce the file. The original rule already said the id proves the fixture, not
# the page; this is the same rule applied to the links that were already written.
BUILT_REASON = ('the link on this file was built from the fotmob match id, not recorded from a page that was read; '
                'the sheet came from %s')
FIELD = 'source_url_absent'
FOTMOB_TEMPLATE = 'https://www.fotmob.com/match/%s'


def built_from_the_id(doc):
    """Is this file's `source_url` the fotmob template filled in with its own `fotmob_match_id`?

    Exact match only: a recorded page can carry a slug, a query string or a different host, and a file that names
    one is left alone. The template plus the same id is the one shape that cannot be a record.
    """
    url = str((doc or {}).get('source_url') or '').strip()
    fid = str((doc or {}).get('fotmob_match_id') or '').strip()
    if not url or not fid:
        return False
    return url.rstrip('/') in (FOTMOB_TEMPLATE % fid, FOTMOB_TEMPLATE % fid.replace('http://', 'https://'))


def indexed_files(index_path=INDEX):
    """The lineup files the index points at, in index order, with the match key that owns each."""
    with io.open(index_path, encoding='utf-8') as fh:
        doc = json.load(fh)
    out = []
    for key, entry in (doc.get('matches') or {}).items():
        name = str((entry or {}).get('file') or '').strip()
        if not name:
            continue          # `file: null` is a state the index states, not a file to edit
        out.append((key, name if os.path.isabs(name) else os.path.join(ROOT, name)))
    return out


def mark(path, reason=REASON, write=False):
    """Return 'absent' | 'built' | 'marked' | 'already' for one file, and write the reason when asked."""
    with io.open(path, encoding='utf-8') as fh:
        doc = json.load(fh)
    if built_from_the_id(doc):
        doc[FIELD] = BUILT_REASON % (doc.get('lineup_source') or 'an unrecorded source')
        del doc['source_url']
        if write:
            with io.open(path, 'w', encoding='utf-8') as fh:
                json.dump(doc, fh, ensure_ascii=False, indent=1)
                fh.write('\n')
        return 'built'
    if str(doc.get('source_url') or '').strip():
        return 'absent'            # the file names its page: nothing to say
    if str(doc.get(FIELD) or '').strip() == reason:
        return 'already'
    doc[FIELD] = reason
    if write:
        with io.open(path, 'w', encoding='utf-8') as fh:
            json.dump(doc, fh, ensure_ascii=False, indent=1)
            fh.write('\n')
    return 'marked'


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--index', default=INDEX)
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--all-files', action='store_true',
                    help='every file under lineups/, not only the ones the index points at')
    ap.add_argument('--lineups', default=LINEUPS)
    args = ap.parse_args(argv)
    counts = {'absent': 0, 'built': 0, 'marked': 0, 'already': 0, 'missing': 0}
    paths = [path for _key, path in indexed_files(args.index)]
    # 2026-12-16 (parent 14:12 Cairo): the rule is about every file the tree carries, not only the ones the index
    # points at. Measured: 354 files carry no page, and 293 of them are shards the index no longer names - a silence
    # the index-level sweep could not see.
    if args.all_files:
        seen = {os.path.abspath(p) for p in paths}
        for name in sorted(os.listdir(args.lineups)):
            if not name.endswith('.json'):
                continue
            path = os.path.join(args.lineups, name)
            if os.path.abspath(path) not in seen:
                paths.append(path)
    for path in paths:
        if not os.path.exists(path):
            counts['missing'] += 1
            continue
        counts[mark(path, write=args.write)] += 1
    if args.json:
        print(json.dumps(counts, sort_keys=True))
    else:
        print('lineup source_url: absent %(absent)d | built-from-id %(built)d | marked %(marked)d | '
              'already %(already)d | file missing %(missing)d' % counts)
    return 0


if __name__ == '__main__':
    sys.exit(main())
