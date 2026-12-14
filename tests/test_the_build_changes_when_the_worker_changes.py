"""The worker's BUILD is stamped from the bytes it ships, so two deploys cannot carry the same build.

Owner 2026-12-14 (parent 10:29 Cairo). Measured that morning: the deploy that broke the key bridges and the deploy
that fixed them both served `build: 2026-12-14T00:17Z#the-finished-word-belongs-to-the-document`, because the string
was typed by hand. A monitor watching `build` to notice a deploy saw nothing.

What this holds:
  - the same bytes stamped at two different times give two different builds with the same code sha;
  - a changed byte gives a different code sha, so new code is never mistaken for a redeploy of the old;
  - stamping is idempotent in its own hash: re-stamping does not change the sha (it did, on the first version of
    this script: aa3539df then 8b19167a on identical code);
  - the served /debug carries `build_code`, so a reader can tell "same code, new deploy" from "new code".
"""
import datetime as dt
import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))


def load():
    spec = importlib.util.spec_from_file_location('swb', os.path.join(ROOT, 'scripts', 'stamp_worker_build.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


S = load()
T1 = dt.datetime(2026, 12, 14, 8, 0, tzinfo=dt.timezone.utc)
T2 = dt.datetime(2026, 12, 14, 8, 31, tzinfo=dt.timezone.utc)


class TheBuildChangesWhenTheWorkerChanges(unittest.TestCase):
    def payload(self):
        return open(os.path.join(ROOT, 'worker', 'madrid-live.deployed'), encoding='utf-8').read()

    def test_two_deploys_of_the_same_code_carry_two_different_builds(self):
        p = self.payload()
        a, sha_a, _ = S.build_string(p, now=T1)
        b, sha_b, _ = S.build_string(p, now=T2)
        self.assertNotEqual(a, b, 'two deploys stamped at two times must not share a build string')
        self.assertEqual(sha_a, sha_b, 'the same bytes must give the same code sha')

    def test_a_changed_byte_changes_the_code_sha(self):
        p = self.payload()
        _, sha_before, _ = S.build_string(p, now=T1)
        changed = p.replace('const LIVE_CLAIM_MAX_MIN=60;', 'const LIVE_CLAIM_MAX_MIN=61;', 1)
        self.assertNotEqual(changed, p, 'the fixture line has to exist for this test to mean anything')
        _, sha_after, _ = S.build_string(changed, now=T1)
        self.assertNotEqual(sha_before, sha_after, 'a changed module must change the sha')

    def test_restamping_does_not_change_the_sha(self):
        p = self.payload()
        sha1 = S.code_sha(p)
        stamped = S.BUILD_RE.sub("const BUILD='2026-12-14T08:00Z#deadbeef#0000000#tag';", p, count=1)
        stamped = S.BUILD_CODE_RE.sub("const BUILD_CODE='deadbeef';", stamped, count=1) if S.BUILD_CODE_RE.search(stamped) else stamped
        self.assertEqual(sha1, S.code_sha(stamped), 'the stamp must not be part of what it hashes')

    def test_the_payload_carries_the_code_line_and_debug_serves_it(self):
        p = self.payload()
        self.assertRegex(p, r"(?m)^const BUILD_CODE='[0-9a-f]{8}';$")
        self.assertIn('build:BUILD,build_code:BUILD_CODE,', p)
        self.assertRegex(p, r"(?m)^const BUILD='\d{4}-\d{2}-\d{2}T\d{2}:\d{2}Z#[0-9a-f]{8}#[0-9a-z]+#")


    def test_the_shipped_payload_is_consistent_with_its_own_stamp(self):
        p = self.payload()
        stamped = __import__('re').search(r"(?m)^const BUILD_CODE='([0-9a-f]{8})';$", p).group(1)
        self.assertEqual(stamped, S.code_sha(p)[:8],
                         'the payload was edited after it was stamped: run scripts/stamp_worker_build.py --write')


if __name__ == '__main__':
    unittest.main(verbosity=2)
