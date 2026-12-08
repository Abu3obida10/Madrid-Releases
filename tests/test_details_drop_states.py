"""The two accounting rules the strict gate asked for, with no network and no published files.

Owner 2026-12-08 (parent): a drop with no recorded state is indistinguishable from a bug, so every path the
details pipeline stops publishing must carry a state that is not an unknown one and a written reason. And a
read that fails must be recorded as a failed read, never as a page that carried nothing - the two are different
events and only one of them is our fault.

The gate's rule, restated here because these tests hold us to it: `probed_empty`, `not_probed` and `no_source`
are unknown states for a field that was published before and is gone now.
"""
import os
import sys
import unittest
import urllib.error

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_details as bmd  # noqa: E402
import build_match_details_feed as feed  # noqa: E402


class DropStates(unittest.TestCase):
    def test_a_top_level_field_that_went_gets_a_written_state(self):
        doc = {'absent': {'stats': 'probed_empty'}}
        stopped, allowed = feed.note_dropped(doc, {'has': {'stats': True}})
        self.assertIn('stats', stopped)
        state = doc['absent']['stats']
        self.assertNotIn(state, feed.UNKNOWN_STATES)
        self.assertGreater(len(state), 40, 'a bare token is not a written reason')

    def test_a_bare_probed_empty_on_a_dropped_path_is_replaced(self):
        doc = {'absent': {'venue.country_code': 'probed_empty'}, 'venue': {'name_latin': 'St James Park'}}
        prev = {'venue': {'name_latin': 'St James Park', 'country_code': 'ENG'}}
        gone = feed.note_nested(doc, prev)
        self.assertIn('venue.country_code', gone)
        state = doc['absent']['venue.country_code']
        self.assertNotIn(state, feed.UNKNOWN_STATES)
        self.assertGreater(len(state), 40)

    def test_a_specific_reason_already_written_stands(self):
        keep = ('the venue came from another match page (5795612), so it is not published for this fixture')
        doc = {'absent': {'venue': keep}}
        prev = {'venue': {'name_latin': 'St James Park'}}
        feed.note_nested(doc, prev)
        self.assertEqual(doc['absent']['venue'], keep)


class FailedReadIsRecorded(unittest.TestCase):
    def test_a_404_is_not_retried(self):
        calls = []

        def boom(req, timeout=None):
            calls.append(1)
            raise urllib.error.HTTPError('https://www.fotmob.com/match/1', 404, 'Not Found', {}, None)

        saved = bmd.urllib.request.urlopen
        bmd.urllib.request.urlopen = boom
        try:
            with self.assertRaises(bmd._PermanentRead) as caught:
                bmd.get_json('https://www.fotmob.com/match/1')
            self.assertEqual(caught.exception.code, 404)
        finally:
            bmd.urllib.request.urlopen = saved
        self.assertEqual(len(calls), 1, 'a dead id answers the same way three times and only adds load')

    def test_a_429_keeps_its_retries_and_is_given_room(self):
        calls = []
        slept = []

        def boom(req, timeout=None):
            calls.append(1)
            raise urllib.error.HTTPError('https://www.fotmob.com/match/2', 429, 'Too Many Requests', {}, None)

        saved, saved_sleep = bmd.urllib.request.urlopen, bmd.time.sleep
        bmd.urllib.request.urlopen = boom
        bmd.time.sleep = lambda s: slept.append(s)
        try:
            with self.assertRaises(urllib.error.HTTPError):
                bmd.get_json('https://www.fotmob.com/match/2')
        finally:
            bmd.urllib.request.urlopen, bmd.time.sleep = saved, saved_sleep
        self.assertEqual(len(calls), 3)
        self.assertTrue(all(s >= 10 for s in slept), 'a throttled source gets room, not one second')


if __name__ == '__main__':
    unittest.main()
