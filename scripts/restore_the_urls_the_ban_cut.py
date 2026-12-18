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

# The ban also left sentences behind. A reason that says "a page this project refuses to publish" is false now, so it
# is retired with the urls - matched by prefix because the writers spell the tail differently (`so the block is not
# published` in build_match_details_feed, `publishes no rating rather than a zero or a guess` in build_match_stats).
RETIRED = (
    ('not_permitted_source: the club rating is read only from a FotMob team page',
     'not_read: no source this build reads states a club rating for this fixture, so the block is not published'),
    ('not_permitted_source: the numbers beside this name were read from a page this project refuses to publish',
     'not_read: the numbers beside this name were not read by this build, and the source it does read states no '
     'rating for any player'),
    ('not_permitted_source: the permitted source publishes no rating, and the page that carried one is excluded',
     'not_read: the source this build reads publishes no rating for these players'),
    ('fotmob_source_banned: this fixture was carried by FotMob, which is not a permitted source',
     'no_365_id: this fixture was carried by FotMob, no 365 game was proved for it, and no source this build reads '
     'states its per-player numbers'),
)
# Owner 2026-12-18 (parent 03:26 Cairo): this list was seven names plus match_details/, and the mark sits in more
# files than that - measured on the tree at 03:26Z: match_stats.json 10,951, match_h2h.json 226,
# schedule_merge_dec4_7.json 5, match_channels.json 1, pipeline/mc_live3.json 1, and 4,500+ across
# match_details_orphan/. A repair that covers the files someone thought of leaves the rest for the next person to
# find one at a time. `health/` is deliberately not in the sweep: history.json and health.json are records of past
# builds, and rewriting a record to say a url it reported as cut was never cut is rewriting history, not repairing it.
FILES = ('match_center.json', 'match_live.json', 'match_scorers.json',
         'expected_lineups.json', 'lineups_index.json', 'match_details/index.json')
# `match_channels.json` is NOT in this sweep and must not be: it belongs to the channels lane, and this script runs in
# two other lanes before their commit. Measured on refresh-match-details run 50197796067 (d204728f, 01:03): the sweep
# rewrote it here, the lane did not stage it (it is another lane's file), and the run failed with
# "match_channels.json was written by this run and is not in the commit". A repair that edits a file its lane may not
# commit is a broken build, not a repair - the owner lane runs this script for its own file.
NOT_OURS = ('match_channels.json',)
SWEEP = ('*.json', 'match_details/*.json', 'match_details_orphan/*.json', 'pipeline/*.json')
FOTMOB_MATCH = 'https://www.fotmob.com/match/%s'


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
            was = restore(v, counts)
            if isinstance(was, str) and was != v:
                node[k] = was
                counts['changed_files'] = counts['changed_files']
            done += was if isinstance(was, int) else 0
        if node.get('state') == MARK and 'team_rating' in node:
            # the file-level statement about the rating carried the ban as its state word
            node['state'] = 'not_read'
            counts['retired_sentences'] += 1
        return done
    if isinstance(node, list):
        for i, v in enumerate(node):
            was = restore(v, counts)
            if isinstance(was, str) and was != v:
                node[i] = was
            done += was if isinstance(was, int) else 0
        return done
    if isinstance(node, str):
        for prefix, replacement in RETIRED:
            if node.startswith(prefix):
                counts['retired_sentences'] += 1
                return replacement
        if MARK in node:
            counts['left_alone'] += 1
    return done


def restore_the_h2h_pages(doc, counts):
    """match_h2h.json keeps no `was`: its 226 marked rows are rebuilt from the id map that proves the page.

    Owner 2026-12-18 (parent 03:26 Cairo): measured on the published file at 00:43:38Z - 226 of 462 fixtures carry
    `source_url: "not_permitted_source"`, `source: "FotMob match page (head-to-head block)"`, and no
    `value_source_banned_was` and no host, so `restore()` has nothing to rebuild from. The page is not lost: the
    row's `match_key` is in data/fotmob_match_ids.json, which is the record that proved the id. A url rebuilt from
    the map is marked with where it came from, and a row the map cannot answer is counted, not guessed.
    """
    try:
        with open(os.path.join(ROOT, 'data', 'fotmob_match_ids.json'), encoding='utf-8') as f:
            ids = (json.load(f) or {}).get('ids') or {}
    except (OSError, ValueError):
        return 0
    done = 0
    for fx in doc.get('fixtures') or []:
        if not isinstance(fx, dict) or fx.get('source_url') != MARK:
            continue
        mid = str((ids.get(fx.get('match_key')) or {}).get('fotmob_id') or '')
        if not mid.isdigit():
            counts['left_alone'] += 1
            continue
        fx['source_url'] = FOTMOB_MATCH % mid
        fx['url_rebuilt_from'] = 'data/fotmob_match_ids.json'
        counts['restored'] += 1
        done += 1
    return done


def paths(only=None, everything=False):
    """The files this run may touch: what the lane stages, or the whole sweep on an explicit request.

    Owner 2026-12-18 (parent 04:02): the sweep ran in two lanes and rewrote files those lanes do not stage -
    refresh-centre 50202102582 refused the push with `uncommitted: match_details_orphan/... match_stats.json
    pipeline/mc_live3.json schedule_merge_dec4_7.json`, and the run before it the same way with match_channels.json.
    A repair that edits a file its lane may not commit does not repair anything; it stops the lane. So the default is
    the files this script has always covered (plus match_details/), a lane names what it stages with `--only`, and
    the full sweep is `--all`, for a run whose caller commits everything.
    """
    out = []
    if only:
        for name in only:
            for p in sorted(glob.glob(os.path.join(ROOT, name))) or [os.path.join(ROOT, name)]:
                if os.path.exists(p) and os.path.basename(p) not in NOT_OURS:
                    out.append(p)
        return sorted(set(out))
    for name in FILES:
        p = os.path.join(ROOT, name)
        if os.path.exists(p) and os.path.basename(p) not in NOT_OURS:
            out.append(p)
    seen = set(out)
    patterns = SWEEP if everything else ('match_details/*.json',)
    for pattern in patterns:
        for p in sorted(glob.glob(os.path.join(ROOT, pattern))):
            if p not in seen and os.path.basename(p) not in NOT_OURS:
                seen.add(p)
                out.append(p)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    ap.add_argument('--only', action='append', default=None,
                    help='a path this run may touch (repeatable); the files the caller commits')
    ap.add_argument('--all', action='store_true', help='the whole sweep, for a caller that commits everything')
    args = ap.parse_args(argv)
    counts = {'restored': 0, 'retired_sentences': 0, 'left_alone': 0, 'files': 0, 'changed_files': 0}
    for path in paths(only=args.only, everything=args.all):
        try:
            with open(path, encoding='utf-8') as fh:
                doc = json.load(fh)
        except (OSError, ValueError):
            continue
        counts['files'] += 1
        before = counts['restored'] + counts['retired_sentences']
        restore(doc, counts)
        if os.path.basename(path) == 'match_h2h.json':
            restore_the_h2h_pages(doc, counts)
        if counts['restored'] + counts['retired_sentences'] != before:
            counts['changed_files'] += 1
            if args.write:
                with open(path, 'w', encoding='utf-8') as fh:
                    json.dump(doc, fh, ensure_ascii=False, indent=1)
                    fh.write('\n')
    print('restore the urls the ban cut: %d url(s) rebuilt, %d ban sentence(s) retired, in %d file(s) of %d · '
          '%d string(s) still name the mark'
          % (counts['restored'], counts['retired_sentences'], counts['changed_files'], counts['files'],
             counts['left_alone']))
    if not args.write:
        print('report only - pass --write to publish them')
    return 0


if __name__ == '__main__':
    sys.exit(main())
