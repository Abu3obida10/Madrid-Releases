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


class APublishedReadIsNotErased(unittest.TestCase):
    """Owner 2026-12-09 (parent 05:27): a rebuild with nothing newer keeps the read the file already carries.

    The live lane published a read and a later rebuild from a frozen input dropped it, so the centre's input could
    no longer reach it and refuses_older_read refused the whole file for thirty minutes. Carrying the published read
    satisfies the guard instead of bypassing it: the build no longer would publish an older read.
    """

    def test_an_older_read_does_not_erase_a_newer_published_one(self):
        # the exact row that refused 1064 rows, eleven runs in a row, on 2026-12-09
        published = [{'match_key': '2026-12-08|20:00|ys:10260|ys:178475',
                      'status': 'finished',
                      'score': {'home': 1, 'away': 1, 'as_of': '2026-12-09T02:52:26.271Z',
                                'source': 'live-lane/unstated'},
                      'read_at_utc': '2026-12-09T02:52:26.271Z'}]
        built = [{'match_key': '2026-12-08|20:00|ys:10260|ys:178475',
                  'status': 'finished', 'score': None,
                  'read_at_utc': '2026-12-08T23:44:28Z'}]
        carried = bmc.carry_published_read(built, published)
        self.assertEqual(len(carried), 1)
        self.assertEqual(built[0]['read_at_utc'], '2026-12-09T02:52:26.271Z')
        self.assertEqual(built[0]['score']['as_of'], '2026-12-09T02:52:26.271Z')
        self.assertEqual(bmc.newest_read(built), '2026-12-09T02:52:26.271Z')
        refused, _ = bmc.refuses_older_read(built, published)
        self.assertFalse(refused, 'the carry makes the guard pass; it does not bypass it')

    def test_a_newer_read_is_written_and_nothing_is_carried(self):
        published = [row('k1', '2026-12-08T10:00:00Z')]
        built = [row('k1', '2026-12-08T11:00:00Z')]
        self.assertEqual(bmc.carry_published_read(built, published), [])
        self.assertEqual(bmc.newest_read(built), '2026-12-08T11:00:00Z')

    def test_a_row_the_published_file_does_not_have_is_left_alone(self):
        built = [row('k2', '2026-12-08T09:00:00Z')]
        self.assertEqual(bmc.carry_published_read(built, [row('k1', '2026-12-08T10:00:00Z')]), [])
        self.assertEqual(built[0]['score']['as_of'], '2026-12-08T09:00:00Z')


class TheOlderReadIsNotAlwaysAFailure(unittest.TestCase):
    """A build with nothing newer to publish is a no-op when nothing is on the pitch.

    Owner 2026-12-09 (parent 05:38): twelve centre runs went red on a build that was right to write nothing.
    """

    def _rows(self, as_of, status='finished'):
        return [{'match_key': 'k1', 'status': status, 'score': {'as_of': as_of}}]

    def test_no_live_row_and_a_short_lag_is_a_no_op(self):
        verdict, line = bmc.classify_older_read(self._rows('2026-12-08T23:44:28Z'),
                                                self._rows('2026-12-09T02:52:26Z'))
        self.assertEqual(verdict, 'no_new_live_read')
        self.assertIn('3.1h behind', line)

    def test_a_live_row_makes_the_same_build_a_refusal(self):
        verdict, line = bmc.classify_older_read(self._rows('2026-12-08T23:44:28Z'),
                                                self._rows('2026-12-09T02:52:26Z', status='live'))
        self.assertEqual(verdict, 'refused')
        self.assertIn('live row(s) in the published file', line)

    def test_a_read_past_the_limit_is_a_refusal(self):
        verdict, line = bmc.classify_older_read(self._rows('2026-12-08T20:00:00Z'),
                                                self._rows('2026-12-09T02:52:26Z'))
        self.assertEqual(verdict, 'refused')
        self.assertIn('over the 6h limit', line)

    def test_a_build_that_would_thin_the_file_is_a_refusal(self):
        built = [{'match_key': 'k1', 'status': 'finished', 'score': {'as_of': '2026-12-08T23:44:28Z'}}]
        published = [{'match_key': 'k1', 'status': 'finished', 'score': {'as_of': '2026-12-09T02:52:26Z'}},
                     {'match_key': 'k2', 'status': 'finished', 'score': {'as_of': '2026-12-09T01:00:00Z'}}]
        verdict, line = bmc.classify_older_read(built, published)
        self.assertEqual(verdict, 'refused')
        self.assertIn('would thin 2 rows to 1', line)

    def test_a_newer_build_is_ok(self):
        verdict, _ = bmc.classify_older_read(self._rows('2026-12-09T03:00:00Z'),
                                             self._rows('2026-12-09T02:52:26Z'))
        self.assertEqual(verdict, 'ok')
