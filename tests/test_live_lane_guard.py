import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
import live_lane_guard as G


class GuardReadsTheClockNotTheFile(unittest.TestCase):
    """Owner 2026-12-08: the guard used to read `last_poll_utc` and `age_s` out of the served file, so a file that
    had not been rewritten for five hours went green because it still said `age_s: 1` inside itself."""

    def test_a_fresh_file_passes_even_when_its_own_last_poll_utc_is_ancient(self):
        # the file was written a minute ago and claims its last poll was five hours ago: the write is what counts
        ok, msg = G.verdict(60, in_play=True)
        self.assertTrue(ok, msg)

    def test_a_stale_file_fails_even_when_its_own_last_poll_utc_is_current(self):
        # the file has not been written for five hours and claims a poll one second ago: still a failure
        ok, msg = G.verdict(5 * 3600, in_play=True)
        self.assertFalse(ok, msg)
        self.assertIn('has not been written', msg)

    def test_a_quiet_lane_standing_still_is_not_a_failure(self):
        ok, msg = G.verdict(5 * 3600, in_play=False)
        self.assertTrue(ok, msg)

    def test_an_unreadable_write_time_is_a_failure_not_a_pass(self):
        ok, msg = G.verdict(None, in_play=False)
        self.assertFalse(ok, msg)

    def test_the_age_never_comes_from_a_field_inside_the_file(self):
        # the structural half: no field the document writes about itself may be used as the age
        src = open(os.path.join(os.path.dirname(__file__), '..', 'scripts', 'live_lane_guard.py'),
                   encoding='utf8').read()
        body = src.split('def age_seconds', 1)[1].split('def verdict', 1)[0]
        for field in ('age_s', 'last_poll_utc', 'generated_utc', 'stale_ms'):
            self.assertNotIn(field, body, '%s must not be read to decide the age' % field)


if __name__ == '__main__':
    unittest.main()


class InPlayComesFromStatusNotFromTheFilesOwnFlag(unittest.TestCase):
    """Owner 2026-12-08: the first guard asked the file's `paused` flag, so a five-hour-old snapshot that still said
    `paused: false` made a quiet Tuesday morning read as a match in play. The flag is reported, never used."""

    def test_a_quiet_tree_with_a_stale_paused_false_is_not_in_play(self):
        import json, tempfile
        d = tempfile.mkdtemp()
        with open(os.path.join(d, 'live_ticks.json'), 'w', encoding='utf8') as f:
            json.dump({'paused': False, 'age_s': 1,
                       'matches': {'a': {'status': 'FT'}, 'b': {'status': 'POSTPONED'}}}, f)
        with open(os.path.join(d, 'match_center.json'), 'w', encoding='utf8') as f:
            json.dump({'matches': [{'match_key': 'a', 'status': 'not_started'},
                                   {'match_key': 'c', 'status': 'finished'}]}, f)
        self.assertEqual(G.in_play(d), [])

    def test_a_row_whose_status_says_live_is_in_play(self):
        import json, tempfile
        d = tempfile.mkdtemp()
        with open(os.path.join(d, 'match_center.json'), 'w', encoding='utf8') as f:
            json.dump({'matches': [{'match_key': 'x', 'status': 'live'},
                                   {'match_key': 'y', 'status': 'HT'}]}, f)
        self.assertEqual(G.in_play(d), ['x', 'y'])

    def test_the_in_play_test_never_reads_the_paused_flag(self):
        src = open(os.path.join(os.path.dirname(__file__), '..', 'scripts', 'live_lane_guard.py'),
                   encoding='utf8').read()
        body = src.split('def in_play', 1)[1].split('def main', 1)[0]
        self.assertNotIn("'paused'", body)
        self.assertNotIn('"paused"', body)


class TheMirrorCommitsWhatThePausedPathWrites(unittest.TestCase):
    """Owner 2026-12-08: the paused path writes a snapshot and exits 2, and the commit step ran only on rc == 0, so
    the snapshot stayed in the runner's working tree and never reached the served file."""

    def test_the_commit_step_is_not_gated_on_a_zero_exit(self):
        p = os.path.join(os.path.dirname(__file__), '..', '.github', 'workflows', 'live-lane-mirror.yml')
        text = open(p, encoding='utf8').read()
        step = text.split('- name: State, check, commit, push', 1)[1].split('- name:', 1)[0]
        self.assertNotIn("steps.m.outputs.rc == '0'", step)
        self.assertIn('if: always()', step)
