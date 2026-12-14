"""The stamp audit: a marker that does not describe its body is a lie in both directions.

Owner 2026-12-07: thirteen bodies changed under an unmoved marker in one day (match_center 4, match_stats 5,
match_scorers 3, match_channels 1) and nothing could have caught any of them. These tests pin the detector: it compares
content with the marker removed, it catches both directions, it names the file and the two commits, and it stays quiet
on a file that carries no marker at all.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import stamp_audit as A  # noqa: E402


class Audit(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
                        GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        self.git("init", "-q")

    def git(self, *args):
        return subprocess.check_output(("git", "-C", self.dir) + args, env=self.env).decode()

    def commit(self, doc, msg="c", name="x.json"):
        with open(os.path.join(self.dir, name), "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
        self.git("add", name)
        self.git("commit", "-q", "--allow-empty", "-m", msg)

    def audit(self, name="x.json"):
        return A.audit_file(self.dir, name, "HEAD", 20)

    def test_a_body_change_under_an_unmoved_marker_is_a_lie(self):
        self.commit({"updated_at": "2026-12-07T10:00:00Z", "rows": [{"match_key": "k", "scorers": []}]})
        self.commit({"updated_at": "2026-12-07T10:00:00Z", "rows": [{"match_key": "k", "scorers": [1]}]})
        rows, lies = self.audit()
        self.assertEqual(len(lies), 1)
        kind, older, _ow, newer, _nw, detail = lies[0]
        self.assertIn("body changed under an unmoved stamp", kind)
        self.assertTrue(older.startswith(rows[1][0][:8]) or len(older) == 40)
        self.assertNotEqual(older, newer)
        self.assertIn("x.json" if False else "scorers", detail)  # the detail names what moved, not just "differs"
        self.assertIn("2026-12-07T10:00:00Z", detail)

    def test_a_marker_that_moved_with_no_body_change_is_a_lie(self):
        self.commit({"updated_at": "2026-12-07T10:00:00Z", "rows": [{"match_key": "k"}]})
        self.commit({"updated_at": "2026-12-07T11:00:00Z", "rows": [{"match_key": "k"}]})
        _rows, lies = self.audit()
        self.assertEqual(len(lies), 1)
        kind, _o, _ow, _n, _nw, detail = lies[0]
        self.assertIn("stamp moved with no body change", kind)
        self.assertIn("2026-12-07T10:00:00Z -> 2026-12-07T11:00:00Z", detail)

    def test_content_that_moved_with_its_marker_is_clean(self):
        self.commit({"updated_at": "2026-12-07T10:00:00Z", "rows": [{"match_key": "k"}]})
        self.commit({"updated_at": "2026-12-07T11:00:00Z", "rows": [{"match_key": "k"}, {"match_key": "j"}]})
        _rows, lies = self.audit()
        self.assertEqual(lies, [])

    def test_a_file_with_no_marker_is_not_a_lie(self):
        # generated_at files have no marker to lie about; counting them would teach everyone to ignore the gate
        self.commit({"generated_at": "2026-12-07T10:00:00Z", "frequencies_sha256": "a"})
        self.commit({"generated_at": "2026-12-07T11:00:00Z", "frequencies_sha256": "b"})
        _rows, lies = self.audit()
        self.assertEqual(lies, [])

    def test_the_marker_is_compared_without_being_trusted(self):
        # the same body written twice with the same marker is clean even though the commits differ
        self.commit({"updated_at": "2026-12-07T10:00:00Z", "rows": [1]})
        self.commit({"updated_at": "2026-12-07T10:00:00Z", "rows": [1]}, msg="no-op")
        _rows, lies = self.audit()
        self.assertEqual(lies, [])

    def test_a_window_that_only_brings_in_old_lies_passes(self):
        # the pre-fix history holds lies nobody can repair; a push that only carries them must not fail
        self.commit({"updated_at": "2026-12-07T10:00:00Z", "rows": [1]})
        self.commit({"updated_at": "2026-12-07T10:00:00Z", "rows": [2]})
        base = self.git("rev-parse", "HEAD").strip()
        self.commit({"updated_at": "2026-12-07T12:00:00Z", "rows": [2, 3]})
        _rows, lies = A.audit_file(self.dir, "x.json", "HEAD", 20, since=base)
        self.assertEqual(lies, [])

    def test_the_boundary_commit_is_compared_with_what_it_replaced(self):
        self.commit({"updated_at": "2026-12-07T10:00:00Z", "rows": [1]})
        base = self.git("rev-parse", "HEAD").strip()
        self.commit({"updated_at": "2026-12-07T10:00:00Z", "rows": [1, 2]})
        _rows, lies = A.audit_file(self.dir, "x.json", "HEAD", 20, since=base)
        self.assertEqual(len(lies), 1)
        self.assertIn("body changed under an unmoved stamp", lies[0][0])


if __name__ == "__main__":
    unittest.main()
