"""A source with no reader has not failed, and the health line has to say which one it is.

2026-12-10: elgoal, filgoal and live-feed have no branch in the SOURCES loop, so they fall to
read_not_implemented and printed `fail` on every run since the line was written. A red that no run can clear is a
red nobody reads - which is how a real failure hides next to it. The state is `not_built` now, printed as its own
word; `ok` stays False, so a reader asking "did this source work" still gets the honest no.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import channel_merge as M  # noqa: E402


def line(health):
    """The health line exactly as channel_merge prints it, over the given sources."""
    return ' '.join('%s=%s' % (k, 'ok' if v.get('ok') else ('not_built' if v.get('not_built') else 'fail'))
                    for k, v in health.items())


class TestTheThreeStates(unittest.TestCase):
    def test_a_source_with_no_reader_is_not_built(self):
        sources, health = M.read_not_implemented('filgoal')
        self.assertEqual(sources, {})
        self.assertTrue(health['not_built'])
        self.assertFalse(health['ok'])

    def test_it_still_reads_as_failed_to_a_reader_that_asks_ok(self):
        # the point of keeping ok False: no caller silently starts treating an unbuilt source as a working one
        _, health = M.read_not_implemented('elgoal')
        self.assertIs(health['ok'], False)

    def test_the_line_says_not_built_and_not_fail(self):
        self.assertEqual(line({'filgoal': {'ok': False, 'not_built': True}}), 'filgoal=not_built')

    def test_a_real_failure_still_says_fail(self):
        self.assertEqual(line({'ysscores': {'ok': False, 'error': 'HTTPError: 503'}}), 'ysscores=fail')

    def test_a_working_source_says_ok(self):
        self.assertEqual(line({'ysscores': {'ok': True, 'matches': 3}}), 'ysscores=ok')

    def test_the_sources_without_a_reader_are_the_ones_this_is_about(self):
        # if a reader is written for one of them, it stops falling through to read_not_implemented and this fails,
        # which is the reminder to delete the line rather than leave a state nothing reaches.
        # 'filgoal' left this list on 2026-12-10: it is named 'filgoal:aux.channel' now and read_filgoal reads it.
        # 'elgoal' left it on 2026-12-11: it is named 'elgoal:weekly' now and read_elgoal reads it. What is left is
        # measured from the module rather than typed, so a source that gains a reader leaves this list by itself.
        without = [n for n in M.SOURCES if not hasattr(M, 'read_' + n.split(':')[0].replace('-', '_').replace('.', '_'))]
        self.assertEqual(without, ['live-feed'])


if __name__ == '__main__':
    unittest.main()
