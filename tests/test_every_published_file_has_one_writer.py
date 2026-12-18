#!/usr/bin/env python3
"""Every published file has one writer, and the map in `data/one_writer_map.json` is the ledger.

Owner 2026-12-18 (parent 08:40 EET). Tonight produced the same defect three times in one file: `match_center.json`
was staged by the centre lane, the commentator lane and the kickoff-reread lane, so every rebase that met another
writer conflicted (`CONFLICT (content): Merge conflict in match_center.json`, run 50236145431 at 06:04 and 06:20,
five attempts, nothing published). Fixing two lanes and hoping is how a third appears next week.

So the rule is a map, not a habit: the file names its owner, the owner's builder writes it, every other lane puts it
back from HEAD. This test measures the map against the workflows:

  * a file staged by more than one lane must be named in `files` with exactly one owner - any other lane staging it
    is a failure that names the lane;
  * a file staged by more than one lane and not named in `files` must be listed under `unowned_debt`, which is
    printed on every run;
  * the debt only shrinks: a path that stops being multi-writer must be removed from this file, or the entry is a
    lie about the tree.
"""
import json
import os
import re
import unittest
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOWS = os.path.join(ROOT, '.github', 'workflows')
MAP = os.path.join(ROOT, 'data', 'one_writer_map.json')


def _logical_lines(text):
    """The shell lines as bash sees them: a trailing backslash joins the next line, comments are dropped."""
    out, buf = [], ''
    for raw in text.splitlines():
        if raw.strip().startswith('#'):
            continue
        line = raw.rstrip()
        if line.endswith('\\'):
            buf += line[:-1] + ' '
            continue
        out.append(buf + line)
        buf = ''
    if buf:
        out.append(buf)
    return out


def _looks_like_a_path(token):
    token = token.strip('\'"')
    if not token or token.startswith('-') or token.startswith(':') or '$' in token:
        return False
    return bool(re.search(r'\.(json|py|log|txt|csv)$', token))


def staging_lanes():
    """published path -> the set of workflows whose `git add` names it."""
    out = defaultdict(set)
    for name in sorted(os.listdir(WORKFLOWS)):
        if not name.endswith('.yml'):
            continue
        with open(os.path.join(WORKFLOWS, name), encoding='utf-8') as fh:
            lines = _logical_lines(fh.read())
        for line in lines:
            if not re.search(r'\bgit add\b', line):
                continue
            rest = line.split('git add', 1)[1].replace('--', ' ', 1)
            for tok in rest.split():
                if _looks_like_a_path(tok):
                    out[tok.strip('\'"')].add(name)
    return {p: s for p, s in out.items() if len(s) > 1}


def _map():
    with open(MAP, encoding='utf-8') as fh:
        return json.load(fh)


class EveryPublishedFileHasOneWriter(unittest.TestCase):
    def test_a_named_owner_is_the_only_lane_that_stages_its_file(self):
        ledger, multi = _map(), staging_lanes()
        bad = {}
        for path, owner in (ledger.get('files') or {}).items():
            others = sorted(multi.get(path, set()) - {owner})
            if others:
                bad[path] = {'owner': owner, 'also_staged_by': others}
        self.assertEqual(bad, {}, 'a file with one named owner is staged by another lane: %r' % (bad,))

    def test_a_file_with_two_writers_is_named_in_the_map_or_in_the_debt(self):
        ledger, multi = _map(), staging_lanes()
        named = set(ledger.get('files') or {}) | set(ledger.get('unowned_debt') or {})
        unknown = {p: sorted(s) for p, s in multi.items() if p not in named}
        self.assertEqual(unknown, {}, 'a file has more than one writer and the map does not say so: %r' % (unknown,))

    def test_the_debt_only_shrinks(self):
        ledger, multi = _map(), staging_lanes()
        stale = sorted(p for p in (ledger.get('unowned_debt') or {}) if p not in multi)
        self.assertEqual(stale, [],
                         'these paths have one writer now, so the map must stop calling them debt: %r' % (stale,))

    def test_the_debt_is_printed(self):
        multi = staging_lanes()
        owner = _map().get('files') or {}
        left = {p: sorted(s) for p, s in multi.items() if p not in owner}
        print('files still staged by more than one lane (debt): %s' % (left or 'none'))
        print('files with one named owner: %s' % (sorted(owner),))


if __name__ == '__main__':
    unittest.main()
