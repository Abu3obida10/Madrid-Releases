"""A page this build is not allowed to read is not a page that failed to load - and no host is banned now.

Owner 2026-12-15 11:38 Cairo (parent): the refusal this file was written for was a literal in the builder, added on
2026-12-11 when the build believed FotMob was excluded. The user's own rule (13 Dec 00:13) authorises every source
and `publish_guard.py` has carried `BANNED_HOSTS = ()` since, so the literal is gone and the page is read again.

What the file still pins, because both remain true:

  - a state that says the value was lost to a source the lane may not use still excuses a lost path, so old
    documents that carry `source_not_permitted` keep reading as explained rather than as a silent loss;
  - a genuine read failure is not excused.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_match_details_feed as B  # noqa: E402


class AForbiddenSourceIsRefusedNotFetched(unittest.TestCase):
    def test_the_builder_no_longer_refuses_a_host(self):
        """The refusal was a literal in `match_page`; a policy that lives in one string cannot be changed anywhere."""
        import inspect
        import publish_guard
        self.assertEqual((), publish_guard.BANNED_HOSTS, 'the policy list carries a host again')
        source = inspect.getsource(B.match_page)
        self.assertNotIn('source_not_permitted', source,
                         'match_page still refuses a page by a literal instead of reading it')
        self.assertNotIn("BANNED_HOSTS = ('fotmob.com'", source)

    def test_the_state_excuses_a_lost_path(self):
        self.assertIn('source_not_permitted', B.LOSS_EXCUSING_STATES)
        doc = {'absent': {'venue': 'source_not_permitted: the page is a FotMob page and FotMob is excluded'}}
        self.assertTrue(B.absent_says_why(doc, 'venue'))

    def test_a_real_failure_still_stops(self):
        doc = {'absent': {'venue': 'read_failed (500): the page could not be read this cycle'}}
        self.assertFalse(B.absent_says_why(doc, 'venue'))


if __name__ == '__main__':
    unittest.main()
