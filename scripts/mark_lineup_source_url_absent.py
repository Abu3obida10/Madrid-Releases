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
REASON = 'the read that produced this file did not record its page'
FIELD = 'source_url_absent'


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
    """Return 'absent' | 'marked' | 'already' for one file, and write the reason when asked."""
    with io.open(path, encoding='utf-8') as fh:
        doc = json.load(fh)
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
    args = ap.parse_args(argv)
    counts = {'absent': 0, 'marked': 0, 'already': 0, 'missing': 0}
    for key, path in indexed_files(args.index):
        if not os.path.exists(path):
            counts['missing'] += 1
            continue
        counts[mark(path, write=args.write)] += 1
    if args.json:
        print(json.dumps(counts, sort_keys=True))
    else:
        print('lineup source_url: absent %(absent)d | marked %(marked)d | already %(already)d | '
              'file missing %(missing)d' % counts)
    return 0


if __name__ == '__main__':
    sys.exit(main())
