"""A page this build is not allowed to read is not a page that failed to load.

FotMob is excluded as a source by the owner's rule. The builder used to fetch its match page anyway, fail, and write
`read_failed (FotMob page not found)` on the row - so a forbidden source and a genuine outage were the same state, and
205 attempts on one measurement run were counted as pages the build could not get. Measured on the local run at
2026-12-11T02:14Z: 205 fotmob match-page fetches beside 381 real 365 failures.

The refusal is now its own state, `source_not_permitted`, and it is one that excuses a lost path: the value is not
missing from the world, it is missing from the sources this lane may use.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_match_details_feed as B  # noqa: E402


class AForbiddenSourceIsRefusedNotFetched(unittest.TestCase):
    def test_the_page_is_refused_without_touching_the_network(self):
        page = B.match_page('5795558')
        self.assertEqual(page.get('refused'), 'source_not_permitted')
        self.assertTrue(str(page.get('error')).startswith('source_not_permitted'))
        self.assertIn('fotmob.com/match/5795558', str(page.get('source_url')))

    def test_the_state_excuses_a_lost_path(self):
        self.assertIn('source_not_permitted', B.LOSS_EXCUSING_STATES)
        doc = {'absent': {'venue': 'source_not_permitted: the page is a FotMob page and FotMob is excluded'}}
        self.assertTrue(B.absent_says_why(doc, 'venue'))

    def test_a_real_failure_still_stops(self):
        doc = {'absent': {'venue': 'read_failed (500): the page could not be read this cycle'}}
        self.assertFalse(B.absent_says_why(doc, 'venue'))


if __name__ == '__main__':
    unittest.main()
