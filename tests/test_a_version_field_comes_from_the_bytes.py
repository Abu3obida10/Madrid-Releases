#!/usr/bin/env python3
"""A field that describes bytes is generated from those bytes, and the suite proves it.

Owner 2026-12-16 13:39 Cairo: seven fields in one day described something they did not match - a build tag
naming a payload that was not serving, a commit message saying 114->74 where the bytes said 20->226, a meta
hash that was not its own payload's, `map_log` shaped at the end of a path instead of where it is written,
and `built_from_commit` in the launcher's update.json naming the build branch's commit instead of the APK's.

The rule: a field that describes bytes or a version is generated from the bytes or the version at the moment
it is written, and if it cannot be generated from them it is removed rather than typed.

Two things are checked here, and the second is the one that bites:
  * the rule is written down where the repo keeps its publishing rules;
  * the build tag on the deployed worker payload equals the hash of that payload's own worker.js, recomputed
    from the file - so a tag that stops describing its bytes fails in the suite, not on a screen.
"""
import hashlib
import io
import json
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RULES = os.path.join(ROOT, 'docs', 'publishing-rules.md')
PAYLOAD = os.path.join(ROOT, 'worker', 'madrid-live.deployed')
META = os.path.join(ROOT, 'worker', 'madrid-live.meta.json')


def worker_source():
    """The worker.js part of the deployed payload, as bytes."""
    raw = io.open(PAYLOAD, encoding='utf-8', newline='').read()
    boundary = re.match(r'--([0-9a-f]{16,})', raw).group(1)
    for part in re.split(r'(?m)^--' + boundary + r'(?:--)?$', raw):
        if 'name="worker.js"' in part:
            return part.split('\n\n', 1)[1]
    raise AssertionError('the payload carries no worker.js part')


class AVersionFieldComesFromTheBytes(unittest.TestCase):
    def test_the_rule_is_written_down(self):
        with io.open(RULES, encoding='utf-8') as f:
            text = f.read()
        self.assertIn('generated from the bytes', text,
                      'the rule a field that describes bytes follows is not in docs/publishing-rules.md')

    def test_the_build_tag_is_the_hash_of_the_payload_it_ships(self):
        meta = json.load(io.open(META, encoding='utf-8'))
        tag = meta.get('build') or ''
        parts = tag.split('#')
        # Owner 2026-12-16 17:39: the tag is four segments - <UTC>#<code sha8>#<commit>#<change name> - so the
        # commit that shipped the code is in the tag instead of being inferable only from the repo.
        self.assertEqual(4, len(parts), 'the tag is <UTC>#<sha8>#<commit>#<change name>: %r' % tag)
        self.assertRegex(parts[2], r'^[0-9a-f]{7,9}$', 'the third segment is the commit that shipped it: %r' % tag)
        code = worker_source()
        blank = re.sub(r"const BUILD='[^']*';", "const BUILD='BUILD_SHA';", code, count=1)
        self.assertEqual(blank.count('BUILD_SHA'), 1, 'the payload carries no BUILD line to blank')
        # Owner 2026-12-16 18:21: the tag's sha is the payload's code sha - every module, not the worker module
        # alone - so it is checked against the one function the stampers call, not a recipe kept here.
        sys.path.insert(0, os.path.join(ROOT, 'scripts'))
        import worker_code_sha
        self.assertEqual(worker_code_sha.code_sha8(io.open(PAYLOAD, encoding='utf-8', newline='').read()), parts[1],
                         'the tag names a hash that is not this payload\'s own code')
        self.assertIn("const BUILD='%s';" % tag, code, 'the payload does not carry the tag meta.json records')

    def test_nothing_in_this_repo_hand_writes_the_launcher_version_field(self):
        """`built_from_commit` belongs to the launcher's build lane, not here - and if it appears here it is
        typed by hand, because this repo does not build the APK."""
        offenders = []
        for base, dirs, files in os.walk(ROOT):
            dirs[:] = [d for d in dirs if d not in ('.git', '__pycache__', 'node_modules', 'lineups', 'team_blocks')]
            for name in files:
                if not name.endswith(('.py', '.yml', '.json', '.sh')):
                    continue
                path = os.path.join(base, name)
                if path in (os.path.abspath(__file__),):
                    continue
                try:
                    with io.open(path, encoding='utf-8') as f:
                        if 'built_from_commit' in f.read():
                            offenders.append(os.path.relpath(path, ROOT))
                except (UnicodeDecodeError, OSError):
                    continue
        self.assertEqual([], offenders,
                         'built_from_commit is the launcher build lane\'s field; here it would be a typed value')


if __name__ == '__main__':
    unittest.main()
