"""A row the published centre no longer names, and a centre newer than the file, is not a loss.

Owner 2026-12-18 (parent 13:30 EET): five rows keyed `2026-12-18|11:00|...` were refused as losses. They had kicked
off an hour earlier and the centre (`generated_utc 11:02:08Z`) did not carry them at all - they left with the centre.
The freshness condition is what keeps this from being a back door: the centre is built every ~15 minutes and this
file every ~50, so an older centre is not evidence that the fixture is gone.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import guard_content_not_lost as guard  # noqa: E402

KEY = "2026-12-18|11:00|ys:1087313|ys:1034621"


class ARowThatLeftWithTheCentre(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, True))
        self.cwd = os.getcwd()
        os.chdir(self.tmp)
        self.addCleanup(os.chdir, self.cwd)
        guard._CENTRE.clear()

    def centre(self, generated, keys):
        with open("match_center.json", "w", encoding="utf-8") as f:
            json.dump({"generated_utc": generated, "matches": [{"match_key": k} for k in keys]}, f)

    def test_a_newer_centre_that_dropped_the_row_is_not_a_loss(self):
        self.centre("2026-12-18T11:02:08Z", [])
        self.assertTrue(guard.left_with_the_centre(KEY, {"generated_at": "2026-12-18T09:34:11+00:00"}))

    def test_a_centre_that_still_names_the_row_is_not_evidence(self):
        self.centre("2026-12-18T11:02:08Z", [KEY])
        self.assertFalse(guard.left_with_the_centre(KEY, {"generated_at": "2026-12-18T09:34:11+00:00"}))

    def test_an_older_centre_is_not_evidence(self):
        self.centre("2026-12-18T08:00:00Z", [])
        self.assertFalse(guard.left_with_the_centre(KEY, {"generated_at": "2026-12-18T09:34:11+00:00"}))

    def test_no_centre_is_not_evidence(self):
        self.assertFalse(guard.left_with_the_centre(KEY, {"generated_at": "2026-12-18T09:34:11+00:00"}))


if __name__ == "__main__":
    unittest.main()
