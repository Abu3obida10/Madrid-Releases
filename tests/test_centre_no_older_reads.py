"""A centre rebuild may not publish reads older than the file it replaces.

Owner 2026-12-09 (parent): "أي إعادة بناء لازم ترفض تنشر لو أقصى as_of فيها أقدم من أقصى as_of في الملف المنشور ...
مش updated_at". updated_at moves on every build, including the builds that wrote an older read over a newer one: on
2026-12-08 the centre carried twelve finished rows as live at 22:22Z and again later, because a lane rebuilt from a
read it had taken minutes earlier and wrote it over the published file. The comparison is the newest read, and every
build prints how many rows went backwards against the file it would replace.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_center as bmc  # noqa: E402


def row(key, as_of):
    return {'match_key': key, 'score': {'as_of': as_of}}


class OlderReads(unittest.TestCase):
    def test_a_build_whose_newest_read_is_older_is_refused(self):
        published = [row('k1', '2026-12-08T22:59:24Z')]
        built = [row('k1', '2026-12-08T21:37:25Z')]
        refused, line = bmc.refuses_older_read(built, published)
        self.assertTrue(refused)
        self.assertIn('REFUSED', line)

    def test_a_newer_build_publishes_and_counts_the_rows_that_went_back(self):
        published = [row('k1', '2026-12-08T21:37:25Z'), row('k2', '2026-12-08T20:00:00Z')]
        built = [row('k1', '2026-12-08T22:59:24Z'), row('k2', '2026-12-08T19:00:00Z')]
        refused, line = bmc.refuses_older_read(built, published)
        self.assertFalse(refused)
        self.assertIn('rows whose read went backwards: 1', line)

    def test_an_empty_published_file_never_refuses(self):
        refused, _ = bmc.refuses_older_read([row('k1', '2026-12-08T10:00:00Z')], [])
        self.assertFalse(refused)

    def test_a_row_with_no_read_is_not_counted_as_going_backwards(self):
        refused, line = bmc.refuses_older_read([{'match_key': 'k1'}], [row('k1', '2026-12-08T10:00:00Z')])
        self.assertFalse(refused)
        self.assertIn('rows whose read went backwards: 0', line)

    def test_the_read_can_come_from_the_row_when_the_score_is_silent(self):
        published = [{'match_key': 'k1', 'read_at_utc': '2026-12-08T22:00:00Z'}]
        built = [{'match_key': 'k1', 'read_at_utc': '2026-12-08T21:00:00Z'}]
        refused, _ = bmc.refuses_older_read(built, published)
        self.assertTrue(refused)
