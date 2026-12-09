import sys, os, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
import prep_commentator_urls as p


class Pacing(unittest.TestCase):
    """Owner 2026-12-09 (parent): one GET every 30 s from this lane, measured between requests.

    The match-page lane reads the same site at 62 s, so resolving candidates at 6 s was ten times the rate that
    lane judged safe, and a rate limit would take the screen's lane down with this one. The floor is spacing
    between REQUESTS: a fixture the home page does not list costs a second request on the away page.
    """

    def test_the_floor_is_thirty_seconds(self):
        self.assertGreaterEqual(p.PACING, 30.0)

    def test_the_first_request_waits_for_nothing(self):
        slept = []
        clock = [100.0]
        p._last_request[0] = 0.0
        p._pace(30.0, clock=lambda: clock[0], sleep=slept.append)
        self.assertEqual(slept, [])

    def test_a_second_request_waits_out_the_remainder(self):
        slept = []
        clock = [100.0]
        p._last_request[0] = 0.0
        p._pace(30.0, clock=lambda: clock[0], sleep=slept.append)
        clock[0] += 10.0
        p._pace(30.0, clock=lambda: clock[0], sleep=slept.append)
        self.assertEqual(slept, [20.0])

    def test_a_request_after_the_floor_does_not_wait(self):
        slept = []
        clock = [100.0]
        p._last_request[0] = 0.0
        p._pace(30.0, clock=lambda: clock[0], sleep=slept.append)
        clock[0] += 45.0
        p._pace(30.0, clock=lambda: clock[0], sleep=slept.append)
        self.assertEqual(slept, [])
