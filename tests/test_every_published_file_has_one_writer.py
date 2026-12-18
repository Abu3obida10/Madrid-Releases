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
import shlex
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


def staged_literals(text):
    """Literal git-add paths in shell segments, excluding redirections and pathspec exclusions."""
    out = set()
    for line in _logical_lines(text):
        if not re.search(r"\bgit\s+add\b", line):
            continue
        lexer = shlex.shlex(line, posix=True, punctuation_chars=";&|<>()")
        lexer.whitespace_split = True
        try:
            tokens = list(lexer)
        except ValueError as exc:
            raise AssertionError(f"cannot parse git-add line: {line}") from exc
        active = False
        for i, token in enumerate(tokens):
            if token and all(c in ";&|<>()" for c in token):
                active = False
            elif token == 'add' and i and tokens[i - 1] == 'git':
                active = True
            elif active and _looks_like_a_path(token):
                out.add(token)
    return out


def staging_lanes():
    """Published path -> workflows that name it in git add, including delegated lane shell scripts."""
    out = defaultdict(set)
    for name in sorted(os.listdir(WORKFLOWS)):
        if not name.endswith(('.yml', '.yaml')):
            continue
        with open(os.path.join(WORKFLOWS, name), encoding='utf-8') as fh:
            text = fh.read()
        scripts = set(re.findall(r'\bscripts/lanes/[\w/-]+\.sh\b', '\n'.join(_logical_lines(text))))
        for script in sorted(scripts):
            with open(os.path.join(ROOT, script), encoding='utf-8') as fh:
                text += '\n' + fh.read()
        for path in staged_literals(text):
            out[path].add(name)
    return out


def _map():
    with open(MAP, encoding='utf-8') as fh:
        return json.load(fh)


class EveryPublishedFileHasOneWriter(unittest.TestCase):
    def test_shell_command_boundaries_and_quoted_paths(self):
        cases = {
            'git add a.json;': {'a.json'},
            'git add "b.json"': {'b.json'},
            'git add a.json && git add b.json > not-staged.json': {'a.json', 'b.json'},
            'if true; then git add a.json; fi': {'a.json'},
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(expected, staged_literals(text))

    def test_satellite_verification_is_explicit_in_the_owner(self):
        self.assertEqual({'match-channels-file.yml'}, staging_lanes()['match_satellite_verified.json'])
        owners = []
        for name in os.listdir(WORKFLOWS):
            with open(os.path.join(WORKFLOWS, name), encoding='utf-8') as fh:
                if any('PUBLISH_MATCH_SATELLITE=1' in line for line in _logical_lines(fh.read())):
                    owners.append(name)
        self.assertEqual(['match-channels-file.yml'], owners)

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
        unknown = {p: sorted(s) for p, s in multi.items() if len(s) > 1 and p not in named}
        self.assertEqual(unknown, {}, 'a file has more than one writer and the map does not say so: %r' % (unknown,))

    def test_the_debt_only_shrinks(self):
        ledger, multi = _map(), staging_lanes()
        stale = sorted(p for p in (ledger.get('unowned_debt') or {}) if len(multi.get(p, ())) < 2)
        self.assertEqual(stale, [],
                         'these paths have one writer now, so the map must stop calling them debt: %r' % (stale,))

    def test_the_debt_is_printed(self):
        multi = staging_lanes()
        owner = _map().get('files') or {}
        left = {p: sorted(s) for p, s in multi.items() if len(s) > 1 and p not in owner}
        print('files still staged by more than one lane (debt): %s' % (left or 'none'))
        print('files with one named owner: %s' % (sorted(owner),))


if __name__ == '__main__':
    unittest.main()
