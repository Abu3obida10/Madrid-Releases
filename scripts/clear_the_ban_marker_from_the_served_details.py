#!/usr/bin/env python3
"""Take the old ban's placeholder off the served match documents, and say what the value actually is.

Owner 2026-12-18 (parent 08:55 EET). `publish_guard.BANNED_HOSTS` is empty - the owner's decision - so nothing is
forbidden, and a document that still carries `not_permitted_source` is describing a decision that was cancelled. The
details feed strips it at the write (`build_match_details_feed.py` calls `strip_banned_residue.strip`), but the
served tree holds documents the build no longer touches: measured on origin/main at 06:46Z, **124 of 1,375** documents
carried it, in **1,664** `stats.rows[].sources[]` entries where BOTH `source` and `url` were the placeholder - a
source whose name and page were withheld by a rule that no longer exists.

So the value becomes a state, which is what the h2h file did the same night:

    {"source": "not_permitted_source", "url": "not_permitted_source"}
 -> {"source": "", "url": "", "source_url_state": "absent_no_page_named", "source_state": "not_named"}

`absent_no_page_named` is the same word `match_h2h.json` uses for a row whose source named no page, so a reader
learns one vocabulary from both files. The residue keys `value_source_banned_was`, `value_source_banned_host` and
`banned_domain` are cleared wherever they sit.

Dry run by default; `--write` rewrites the documents it changed. Nothing else in a document is touched, and a
document with no marker is not rewritten at all, so the served bytes of the 1,251 clean documents stay as they are.

usage:
    python3 scripts/clear_the_ban_marker_from_the_served_details.py            # measure
    python3 scripts/clear_the_ban_marker_from_the_served_details.py --write    # rewrite
"""
import argparse
import glob
import json
import os
import sys

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import publish_guard  # noqa: E402  the decision this pass is downstream of

PLACEHOLDER = publish_guard.NOT_PERMITTED_SOURCE
RESIDUE_KEYS = publish_guard.BANNED_RESIDUE
URL_STATE = 'source_url_state'
URL_ABSENT = 'absent_no_page_named'
SOURCE_STATE = 'source_state'
SOURCE_NOT_NAMED = 'not_named'


def clear(doc):
    """Rewrite every entry that carries the placeholder. Returns the counts this document answers with."""
    out = {'entries': 0, 'residue': 0}

    def walk(node):
        if isinstance(node, dict):
            for key in RESIDUE_KEYS:
                if key in node:
                    node.pop(key, None)
                    out['residue'] += 1
            source = node.get('source')
            url = node.get('url')
            placeholder_here = ((isinstance(source, str) and PLACEHOLDER in source)
                                or (isinstance(url, str) and PLACEHOLDER in url))
            if placeholder_here and ('url' in node or 'source' in node):
                if isinstance(source, str) and PLACEHOLDER in source:
                    node['source'] = ''
                    node[SOURCE_STATE] = SOURCE_NOT_NAMED
                if isinstance(url, str) and PLACEHOLDER in url:
                    node['url'] = ''
                    node[URL_STATE] = URL_ABSENT
                out['entries'] += 1
            for value in list(node.values()):
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(doc)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--dir', default=os.path.join(ROOT, 'match_details'))
    a = ap.parse_args(argv)
    if publish_guard.BANNED_HOSTS:
        print('BANNED_HOSTS names %d host(s): the marker describes a live rule, nothing to clear'
              % len(publish_guard.BANNED_HOSTS))
        return 0
    files = sorted(glob.glob(os.path.join(a.dir, '*.json')))
    docs = entries = residue = 0
    for path in files:
        try:
            with open(path, encoding='utf-8') as fh:
                doc = json.load(fh)
        except (OSError, ValueError) as e:
            print('::error::could not read %s (%r)' % (path, e))
            continue
        counts = clear(doc)
        if not (counts['entries'] or counts['residue']):
            continue
        docs += 1
        entries += counts['entries']
        residue += counts['residue']
        if a.write:
            with open(path, 'w', encoding='utf-8') as fh:
                json.dump(doc, fh, ensure_ascii=False, indent=1)
                fh.write('\n')
    print('ban marker: %d document(s) of %d, %d entries carrying the placeholder, %d residue key(s)%s'
          % (docs, len(files), entries, residue, ' - rewritten' if a.write else ' - dry run'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
