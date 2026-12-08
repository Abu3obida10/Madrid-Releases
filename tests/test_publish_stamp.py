#!/usr/bin/env python3
"""One rule for the version marker, and no second stamper left in the tree.

2026-12-07: publish_stamp.touch() set updated_at to the clock on every write. That is the mirror image of a frozen
stamp: the marker says "new data" when nothing changed, a cache re-fetches for nothing, and a reader cannot tell a real
change from a rebuild. feed_stamp.save_feed() is the only rule now. These tests pin that the old module stamps nothing
by itself, that it exports the one rule, and that the two callers it used to serve write through it.
"""
import json
import os
import re
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from scripts import publish_stamp  # noqa: E402
from scripts import apply_team_id_correction  # noqa: E402
import feed_stamp  # noqa: E402
import restamp  # noqa: E402

ISO_Z = re.compile(r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$')


class OneRule(unittest.TestCase):
    def test_the_old_module_has_no_clock_stamper(self):
        self.assertFalse(hasattr(publish_stamp, "touch"))

    def test_the_old_module_exports_the_one_rule(self):
        self.assertIs(publish_stamp.save, feed_stamp.save_feed)

    def test_the_clock_has_one_definition(self):
        self.assertTrue(ISO_Z.match(feed_stamp.now_z()), feed_stamp.now_z())
        self.assertIs(publish_stamp.now_z, feed_stamp.now_z)


class TheApplier(unittest.TestCase):
    def test_a_changed_body_moves_the_marker(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "match_channels.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump({"updated_at": "2026-12-07T05:34:37Z", "matches": [{"a": 1}]}, fh)
            doc = json.load(open(path, encoding="utf-8"))
            doc["matches"].append({"a": 2})
            apply_team_id_correction.dump(path, doc)
            written = json.load(open(path, encoding="utf-8"))
            self.assertNotEqual(written["updated_at"], "2026-12-07T05:34:37Z")
            self.assertTrue(ISO_Z.match(written["updated_at"]), written["updated_at"])
            self.assertEqual(len(written["matches"]), 2)

    def test_an_unchanged_body_keeps_the_marker_it_had(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "match_channels.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump({"updated_at": "2026-12-07T05:34:37Z", "matches": [{"a": 1}]}, fh)
            doc = json.load(open(path, encoding="utf-8"))
            apply_team_id_correction.dump(path, doc)
            written = json.load(open(path, encoding="utf-8"))
            self.assertEqual(written["updated_at"], "2026-12-07T05:34:37Z")


class TheRepair(unittest.TestCase):
    def test_restamp_sets_the_stamp_it_is_given_and_changes_nothing_else(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "x.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump({"updated_at": "2026-12-07T05:34:37Z", "rows": [{"k": 1}]}, fh, indent=1)
            restamp.restamp(path, "updated_at", "2026-12-07T07:25:43Z")
            written = json.load(open(path, encoding="utf-8"))
            self.assertEqual(written["updated_at"], "2026-12-07T07:25:43Z")
            self.assertEqual(written["rows"], [{"k": 1}])

    def test_a_repair_can_move_the_stamp_backwards_which_a_clock_cannot(self):
        # the repair names the commit time of the last content change, so it may move a stamp into the past. A clock
        # reading never can. That is the behaviour the old test asked for by scanning restamp.py for 'now_z'.
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "x.json")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump({"updated_at": feed_stamp.now_z(), "rows": [{"k": 1}]}, fh)
            restamp.restamp(path, "updated_at", "2026-01-02T03:04:05Z")
            written = json.load(open(path, encoding="utf-8"))
            self.assertEqual(written["updated_at"], "2026-01-02T03:04:05Z")
            self.assertLess(written["updated_at"], feed_stamp.now_z(),
                            "the stamp went backwards, which a clock reading could not have done")


if __name__ == "__main__":
    unittest.main()
