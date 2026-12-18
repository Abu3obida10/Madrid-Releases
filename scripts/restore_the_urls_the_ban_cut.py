#!/usr/bin/env python3
"""Put back the source url the ban cut, from the record the scrubber left behind.

Owner 2026-12-18 (parent 02:42 Cairo): the FotMob ban was wrong - the owner's own rule (11 Dec 13:57, repeated 12 and
13 Dec) is «متشلش اي مصادر، مفيش اي شروط نهائي» - and `publish_guard.BANNED_HOSTS` has been empty since 2026-12-13.
What did not change is the published files: the scrub rewrote every URL on a banned host to
`not_permitted_source` and kept the path in `value_source_banned_was.was` beside the host in
`value_source_banned_host`. Measured on the tree at 2026-12-18T02:43Z: 3,647 field instances across seven fields
(teams 850, coaches 809, players 667, stats 377, venue 371, referee 331, h2h 242) still carry that mark.

A record that says where the value came from and refuses to say which page is not a record. This rebuilds the url
from the two halves the scrubber kept - `https://<host><was>` - and removes the ban record, because a value with its
page needs no note about a ban that no longer exists.

    python3 scripts/restore_the_urls_the_ban_cut.py            # report only
    python3 scripts/restore_the_urls_the_ban_cut.py --write
"""
import argparse
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MARK = 'not_permitted_source'
FILES = ('match_center.json', 'match_channels.json', 'match_live.json', 'match_scorers.json',
         'expected_lineups.json', 'lineups_index.json', 'match_details/index.json')


def restore(node, counts):
    """Rebuild every cut url under `node` in place. Returns how many were rebuilt."""
    done = 0
    if isinstance(node, dict):
        was = node.get('value_source_banned_was')
        host = str(node.get('value_source_banned_host') or '').strip()
        path = ''
        if isinstance(was, dict):
            path = str(was.get('was') or '').strip()
        if host and path.startswith('/'):
            # every key that can hold a reference, not only `source_url`: measured after the first pass, 5,750
            # `stats.rows[].sources[].url`, 1,654 `.source`, 857 `coaches.*.name_ar_source_url` and 165
            # `stats.verified_by_map.page_url` were the same cut in the same shape under another name.
            for key in [k for k, v in node.items() if v == MARK]:
                node[key] = 'https://%s%s' % (host, path)
                counts['restored'] += 1
                done += 1
            if done:
                node.pop('value_source_banned_was', None)
                node.pop('value_source_banned_host', None)
        for k, v in list(node.items()):
            done += restore(v, counts)
        return done
    if isinstance(node, list):
        for v in node:
            done += restore(v, counts)
        return done
    if isinstance(node, str) and MARK in node:
        counts['left_alone'] += 1
    return done


def paths():
    out = []
    for name in FILES:
        p = os.path.join(ROOT, name)
        if os.path.exists(p):
            out.append(p)
    out.extend(sorted(glob.glob(os.path.join(ROOT, 'match_details', '*.json'))))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    args = ap.parse_args(argv)
    counts = {'restored': 0, 'left_alone': 0, 'files': 0, 'changed_files': 0}
    for path in paths():
        try:
            with open(path, encoding='utf-8') as fh:
                doc = json.load(fh)
        except (OSError, ValueError):
            continue
        counts['files'] += 1
        before = counts['restored']
        restore(doc, counts)
        if counts['restored'] != before:
            counts['changed_files'] += 1
            if args.write:
                with open(path, 'w', encoding='utf-8') as fh:
                    json.dump(doc, fh, ensure_ascii=False, indent=1)
                    fh.write('\n')
    print('restore the urls the ban cut: %d url(s) rebuilt in %d file(s) of %d · %d string(s) still name the mark'
          % (counts['restored'], counts['changed_files'], counts['files'], counts['left_alone']))
    if not args.write:
        print('report only - pass --write to publish them')
    return 0


if __name__ == '__main__':
    sys.exit(main())
