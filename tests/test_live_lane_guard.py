import os
import shutil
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

    def test_a_quiet_lane_standing_still_is_a_failure_too(self):
        # owner 2026-12-08 13:27Z: "no live match" is not evidence that the lane is fine. It writes every few seconds
        # on its own schedule, so a file that stopped moving is a dead lane whether or not anything is being played.
        ok, msg = G.verdict(5 * 3600, in_play=False)
        self.assertFalse(ok, msg)
        self.assertIn('has not been written', msg)

    def test_an_unreadable_write_time_is_a_failure_not_a_pass(self):
        ok, msg = G.verdict(None, in_play=False)
        self.assertFalse(ok, msg)

class InPlayComesFromStatusNotFromTheFilesOwnFlag(unittest.TestCase):
    """Owner 2026-12-08: the first guard asked the file's `paused` flag, so a five-hour-old snapshot that still said
    `paused: false` made a quiet Tuesday morning read as a match in play. The flag is reported, never used."""

    def test_a_quiet_tree_with_a_stale_paused_false_is_not_in_play(self):
        import json, tempfile
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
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
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        with open(os.path.join(d, 'match_center.json'), 'w', encoding='utf8') as f:
            json.dump({'matches': [{'match_key': 'x', 'status': 'live'},
                                   {'match_key': 'y', 'status': 'HT'}]}, f)
        self.assertEqual(G.in_play(d), ['x', 'y'])

class TheMirrorCommitsWhatThePausedPathWrites(unittest.TestCase):
    """Owner 2026-12-08: the paused path writes a snapshot and exits 2, and the commit step ran only on rc == 0, so
    the snapshot stayed in the runner's working tree and never reached the served file."""

    def test_the_commit_step_is_not_gated_on_a_zero_exit(self):
        p = os.path.join(os.path.dirname(__file__), '..', '.github', 'workflows', 'live-lane-mirror.yml')
        text = open(p, encoding='utf8').read()
        step = text.split('- name: State, check, commit, push', 1)[1].split('- name:', 1)[0]
        self.assertNotIn("steps.m.outputs.rc == '0'", step)
        self.assertIn('if: always()', step)

class TheAgeIsTheCommitNotTheCheckout(unittest.TestCase):
    """Owner 2026-12-08 (parent 13:27Z): a fresh checkout stamps every file with the current time, and the old
    min(mtime, commit) therefore read a file that had not been written since 11:07Z as seconds old - the guard went
    green on a dead lane. The commit is the write time unless this run changed the file."""

    def _repo(self, commit_iso):
        import datetime as dt
        import subprocess
        import tempfile
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        subprocess.run(['git', 'init', '-q'], cwd=d, check=True)
        subprocess.run(['git', 'config', 'user.email', 't@example.com'], cwd=d, check=True)
        subprocess.run(['git', 'config', 'user.name', 't'], cwd=d, check=True)
        p = os.path.join(d, 'live_ticks.json')
        with open(p, 'w', encoding='utf8') as f:
            f.write('{"matches": []}')
        env = dict(os.environ, GIT_AUTHOR_DATE=commit_iso, GIT_COMMITTER_DATE=commit_iso)
        subprocess.run(['git', 'add', 'live_ticks.json'], cwd=d, check=True)
        subprocess.run(['git', 'commit', '-qm', 'x'], cwd=d, check=True, env=env)
        os.utime(p, None)  # the checkout mtime: now, whatever the file's real last write was
        return p

    def test_an_untouched_file_takes_its_age_from_the_commit(self):
        import datetime as dt
        old = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=5)).isoformat()
        age = G.age_seconds(self._repo(old))
        self.assertGreater(age, 4 * 3600, 'a checkout mtime must not make a five-hour-old file look fresh')

    def test_a_file_this_run_wrote_takes_its_age_from_the_mtime(self):
        import datetime as dt
        old = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=5)).isoformat()
        p = self._repo(old)
        with open(p, 'w', encoding='utf8') as f:
            f.write('{"matches": [{"match_key": "x"}]}')  # written by this run: it differs from HEAD
        self.assertLess(G.age_seconds(p), 120, 'a file this run wrote is fresh whatever its commit says')


if __name__ == '__main__':
    unittest.main()


class TheArraysHaveNoReaderSoTheEventsCarryThem(unittest.TestCase):
    """Pipeline parent 2026-12-11: `cards` and `subs` are arrays nothing reads - the app takes cards and
    substitutions out of `events` (LiveMatch.kt:708 and :717). Measured on the served live_ticks.json: 9 rows with
    a `cards` array, 103 with `subs`, and every one of them also carried the same facts as events. The screen was
    whole by a coincidence of the writer. These tests make it a contract."""

    def test_a_cards_array_with_no_card_event_fails(self):
        checked, bad = G.a_list_with_no_reader_is_still_the_same_fact(
            {'matches': {'k': {'cards': [{'type': 'yellow_card'}], 'events': [{'type': 'goal'}]}}})
        self.assertEqual(checked, 1)
        self.assertEqual(len(bad), 1)
        self.assertEqual(bad[0][:2], ('k', 'cards'))

    def test_a_subs_array_with_no_substitution_event_fails(self):
        checked, bad = G.a_list_with_no_reader_is_still_the_same_fact(
            {'matches': {'k': {'subs': [{'player': 'A'}], 'events': [{'type': 'yellow_card'}]}}})
        self.assertEqual(checked, 1)
        self.assertEqual(bad[0][:2], ('k', 'subs'))

    def test_the_arrays_and_the_events_together_pass(self):
        checked, bad = G.a_list_with_no_reader_is_still_the_same_fact(
            {'matches': {'k': {'cards': [{'type': 'red_card'}], 'subs': [{'player': 'A'}],
                               'events': [{'type': 'red_card'}, {'type': 'substitution'}]}}})
        self.assertEqual(checked, 2)
        self.assertEqual(bad, [])

    def test_a_row_with_neither_is_not_counted_and_not_refused(self):
        checked, bad = G.a_list_with_no_reader_is_still_the_same_fact(
            {'matches': {'k': {'events': [{'type': 'goal'}]}}})
        self.assertEqual((checked, bad), (0, []))
