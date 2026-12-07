"""The version marker: one helper every writer calls, and a gate that refuses a frozen one.

Owner 2026-12-07: a six-announcement change went out with match_channels.json's updated_at still ten minutes old,
because only one of the four writers stamped it. These tests pin the two halves of the fix: save_feed() moves the marker
when the content moves and leaves it alone when the write changes nothing, and the gate fails a working copy whose
content differs from the committed copy while the marker stands still.
"""
import json
import datetime as dt
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "scripts", "feed_gate"))

import feed_stamp  # noqa: E402
import validate_feeds  # noqa: E402


def write(path, doc):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)


class SaveFeed(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "match_channels.json")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_a_real_change_moves_the_marker(self):
        write(self.path, {"updated_at": "2026-12-07T00:14:06Z", "updated": "2026-12-07T00:14:06Z", "matches": []})
        doc = json.load(open(self.path))
        doc["matches"] = [{"match_key": "k"}]
        changed, stamp = feed_stamp.save_feed(self.path, doc)
        self.assertTrue(changed)
        self.assertEqual(json.load(open(self.path))["updated_at"], stamp)
        self.assertNotEqual(stamp, "2026-12-07T00:14:06Z")

    def test_a_no_op_write_keeps_the_marker_it_found(self):
        write(self.path, {"updated_at": "2026-12-07T00:14:06Z", "updated": "2026-12-07T00:14:06Z", "matches": []})
        doc = json.load(open(self.path))
        changed, _stamp = feed_stamp.save_feed(self.path, doc)
        self.assertFalse(changed)
        self.assertEqual(json.load(open(self.path))["updated_at"], "2026-12-07T00:14:06Z")

    def test_the_marker_is_not_content(self):
        a = {"updated_at": "x", "updated": "x", "matches": [1]}
        b = {"updated_at": "y", "updated": "y", "matches": [1]}
        self.assertEqual(feed_stamp.body(a), feed_stamp.body(b))


class GateRefusesAFrozenMarker(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "match_channels.json")
        write(self.path, {"updated_at": "2026-12-07T00:14:06Z", "matches": [{"match_key": "a"}]})
        for cmd in (["git", "init", "-q"], ["git", "add", "match_channels.json"],
                    ["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "one"]):
            subprocess.check_call(cmd, cwd=self.dir,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_content_moved_marker_did_not_is_an_error(self):
        write(self.path, {"updated_at": "2026-12-07T00:14:06Z", "matches": [{"match_key": "b"}]})
        res = validate_feeds.check_version_marker(self.dir, {})
        self.assertEqual([e["check"] for e in res["errors"]], ["version_marker_frozen"])

    def test_a_moved_marker_passes(self):
        write(self.path, {"updated_at": "2026-12-07T08:24:00Z", "matches": [{"match_key": "b"}]})
        res = validate_feeds.check_version_marker(self.dir, {})
        self.assertEqual(res["errors"], [])

    def test_an_unchanged_file_passes(self):
        res = validate_feeds.check_version_marker(self.dir, {})
        self.assertEqual(res["errors"], [])


if __name__ == "__main__":
    unittest.main()


class SameSecond(unittest.TestCase):
    """Owner 2026-12-07: a one-second marker cannot describe two bodies, so in that collision it names one."""

    def test_two_bodies_in_one_second_get_different_markers(self):
        import json as _json
        import tempfile
        d = tempfile.mkdtemp()
        f = os.path.join(d, 'x.json')
        now = dt.datetime(2026, 12, 7, 10, 0, 0)
        with open(f, 'w', encoding='utf-8') as fh:
            _json.dump({'updated_at': '2026-12-07T10:00:00Z', 'rows': [1]}, fh)
        changed, marker = feed_stamp.save_feed(f, {'updated_at': '2026-12-07T10:00:00Z', 'rows': [1, 2]}, now=now)
        self.assertTrue(changed)
        self.assertNotEqual(marker, '2026-12-07T10:00:00Z')
        self.assertTrue(marker.startswith('2026-12-07T10:00:00Z'))

    def test_an_unchanged_body_keeps_its_marker(self):
        import json as _json
        import tempfile
        d = tempfile.mkdtemp()
        f = os.path.join(d, 'y.json')
        with open(f, 'w', encoding='utf-8') as fh:
            _json.dump({'updated_at': '2026-12-07T10:00:00Z', 'rows': [1]}, fh)
        changed, marker = feed_stamp.save_feed(f, {'rows': [1]}, now=dt.datetime(2026, 12, 7, 11, 0, 0))
        self.assertFalse(changed)
        self.assertEqual(marker, '2026-12-07T10:00:00Z')
