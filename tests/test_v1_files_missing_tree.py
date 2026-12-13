"""The /v1/files listing says when it could not count, instead of answering ok:true with a shorter list.

Owner 2026-12-13 (parent 15:57Z): "/v1/files now takes the tree from KV with api_calls 0 - that is confirmed. What
is not confirmed: if the tree goes missing, does the response come back ok:false with a reason, or does it still
come back ok:true with a shortened list?" The 13:40Z failure this is about: the tree call answered 403 with
remaining=0, nested_count went null, and an auditor read a null as a number and reported 742 lineup files missing
while 41 sampled files all answered 200.

The proof runs the shipped payload itself, out of worker/madrid-live.deployed, against a stubbed KV and a stubbed
GitHub - see tests/v1_files_missing_tree.test.mjs for the three states and the assertions. This wrapper is here so
the repo's test run reaches it; the node test is where the assertions live.

Owner 2026-12-13 (parent 20:48 Cairo): a failed audit answered 200 with ok:false in the body, and a caller that reads
only the status read a failure as success. The route now answers 503 when the audit failed (503, not 500: the tree is
an external dependency that is not there, and the caller should retry) and 200 only when it passed. The node test
asserts the status in all three states.
"""
import os
import shutil
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEST = os.path.join(ROOT, 'tests', 'v1_files_missing_tree.test.mjs')


class TheFileListWhenTheTreeIsMissing(unittest.TestCase):
    def test_it_says_it_could_not_count(self):
        node = shutil.which('node')
        if not node:
            # the one condition this skips on, named: the payload is JavaScript and nothing else here can run it.
            self.skipTest('node is not on PATH, and the shipped payload is JavaScript')
        run = subprocess.run([node, TEST], capture_output=True, text=True, timeout=180)
        self.assertEqual(run.returncode, 0, (run.stdout or '')[-3000:] + (run.stderr or '')[-3000:])


if __name__ == '__main__':
    unittest.main()
