"""A commit built on an older base must not delete what origin/main already carries.

Owner 2026-12-15 (parent): `d8a9346b6` was committed from a base older than the branch it landed on and reverted a
published registry patch - three channels left channels_frequencies.json and the run reported success. These cases
pin the guard to the two facts it has to tell apart: a removal nobody asked for, and a removal the commit names.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(os.path.dirname(HERE), 'scripts', 'guard_content_not_lost.py')


def git(cwd, *args):
    return subprocess.run(['git'] + list(args), cwd=cwd, capture_output=True, text=True)


class GuardContentNotLost(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        git(self.tmp, 'init', '-q')
        git(self.tmp, 'config', 'user.email', 't@example.invalid')
        git(self.tmp, 'config', 'user.name', 't')
        os.makedirs(os.path.join(self.tmp, 'scripts'), exist_ok=True)
        shutil.copy(SCRIPT, os.path.join(self.tmp, 'scripts', 'guard_content_not_lost.py'))
        # The guard imports live_window for the window it reads from the worker. Without this copy three of the four
        # cases in this module died on ModuleNotFoundError and the guard shipped with no working test at all.
        shutil.copy(os.path.join(os.path.dirname(SCRIPT), 'live_window.py'),
                    os.path.join(self.tmp, 'scripts', 'live_window.py'))

    def commit(self, doc, message):
        with open(os.path.join(self.tmp, 'reg.json'), 'w', encoding='utf-8') as fh:
            json.dump(doc, fh)
        git(self.tmp, 'add', '-A')
        git(self.tmp, 'commit', '-q', '-m', message)
        return git(self.tmp, 'rev-parse', 'HEAD').stdout.strip()

    def run_guard(self, base):
        return subprocess.run([sys.executable, os.path.join(self.tmp, 'scripts', 'guard_content_not_lost.py'),
                               '--base', base], cwd=self.tmp, capture_output=True, text=True)

    def test_one_dropped_row_publishes_and_is_named(self):
        """Parent 2026-12-16 00:35 Cairo: a guard that stops the file for one row freezes every row in it.

        One row - 2027-01-07|20:00|ys:10260|ys:10261 - held three lanes tonight. The protection belongs in the test
        and in the record, not in the gate that stops the publish: the row is named in the output and written into
        health/content_guard_unallowed.json, and the file publishes.
        """
        base = self.commit({'channels': [{'channel_id': 'a'}, {'channel_id': 'sporttv3'}]}, 'base')
        self.commit({'channels': [{'channel_id': 'a'}]}, 'hourly refresh')
        out = self.run_guard(base)
        self.assertEqual(0, out.returncode, out.stdout + out.stderr)
        self.assertIn('channel_id=sporttv3', out.stdout)
        self.assertIn('reg.json', out.stdout)
        # 2026-12-17 (parent): the ceiling is gone; what makes this row publish is that it has a NAME. The record
        # moved from content_guard_unallowed.json (a tolerance with a number) to content_guard_allowed.json (a fact a
        # reader can act on) - the same record with the question the guard should have been asking.
        self.assertIn('named', out.stdout)
        recorded = json.load(open(os.path.join(self.tmp, 'health', 'content_guard_allowed.json'), encoding='utf-8'))
        self.assertEqual(1, len(recorded['allowed']))
        self.assertEqual('channel_id=sporttv3', recorded['allowed'][0]['rows'][0])

    def test_a_dropped_block_is_named_rather_than_counted(self):
        """Owner 2026-12-17 (parent): the guard asks who left, not how many.

        This test used to assert a refusal at four rows, because a ceiling of two was what separated one dropped row
        from a build that lost a block. A ceiling is a number that goes wrong every time the data grows; what holds is
        that every row that left has a name. Three channel rows leave here, each is printed and recorded, and the file
        publishes - a reader can act on three names, and cannot act on a number.
        """
        base = self.commit({'channels': [{'channel_id': c} for c in ('a', 'b', 'c', 'd')]}, 'base')
        self.commit({'channels': [{'channel_id': 'a'}]}, 'hourly refresh')
        out = self.run_guard(base)
        self.assertEqual(0, out.returncode, out.stdout + out.stderr)
        for name in ('channel_id=b', 'channel_id=c', 'channel_id=d'):
            self.assertIn(name, out.stdout)
        recorded = json.load(open(os.path.join(self.tmp, 'health', 'content_guard_allowed.json'), encoding='utf-8'))
        self.assertEqual(3, len(recorded['allowed'][0]['rows']))

    def test_a_removal_the_commit_names_is_allowed(self):
        base = self.commit({'channels': [{'channel_id': 'a'}, {'channel_id': 'sporttv3'}]}, 'base')
        self.commit({'channels': [{'channel_id': 'a'}]}, 'remove: sporttv3, the channel merged into sporttv1')
        out = self.run_guard(base)
        self.assertEqual(0, out.returncode, out.stdout + out.stderr)
        # the row is named and recorded; a declared removal and a named one are the same publish, and the guard
        # prints the name it recorded
        self.assertIn('channel_id=sporttv3', out.stdout)

    def test_an_added_row_is_not_a_removal(self):
        base = self.commit({'channels': [{'channel_id': 'a'}]}, 'base')
        self.commit({'channels': [{'channel_id': 'a'}, {'channel_id': 'b'}]}, 'add b')
        out = self.run_guard(base)
        self.assertEqual(0, out.returncode, out.stdout + out.stderr)

    def test_a_base_that_cannot_be_read_is_not_a_pass(self):
        self.commit({'channels': [{'channel_id': 'a'}]}, 'base')
        out = self.run_guard('no-such-ref')
        self.assertEqual(1, out.returncode, out.stdout + out.stderr)
        self.assertIn('cannot prove nothing was lost', out.stdout)


if __name__ == '__main__':
    unittest.main()


class AWindowScopedFileIsNotAnAccumulatingFile(unittest.TestCase):
    """A key that names a fixture which has kicked off has left the window, and leaving is not a loss.

    Parent 2026-12-16 00:21 Cairo. `channel_merge` was refused 30 keys in three window-scoped files and every one of
    them was a match that had finished; the build was BIGGER in all three. The exception is conditional and the
    condition is the whole point, so both directions are pinned in one run: a started fixture may leave, and a
    fixture that has not kicked off yet may not - the future row is the exact loss this guard was written for.
    """

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        git(self.tmp, 'init', '-q')
        git(self.tmp, 'config', 'user.email', 't@example.invalid')
        git(self.tmp, 'config', 'user.name', 't')
        os.makedirs(os.path.join(self.tmp, 'scripts'), exist_ok=True)
        for name in ('guard_content_not_lost.py', 'live_window.py'):
            shutil.copy(os.path.join(os.path.dirname(SCRIPT), name),
                        os.path.join(self.tmp, 'scripts', name))

    def commit(self, rows, message):
        with open(os.path.join(self.tmp, 'channel_ys_layer.json'), 'w', encoding='utf-8') as fh:
            json.dump({'matches': rows}, fh)
        git(self.tmp, 'add', '-A')
        git(self.tmp, 'commit', '-q', '-m', message)
        return git(self.tmp, 'rev-parse', 'HEAD').stdout.strip()

    def run_guard(self, base):
        return subprocess.run([sys.executable, os.path.join(self.tmp, 'scripts', 'guard_content_not_lost.py'),
                               '--base', base], cwd=self.tmp, capture_output=True, text=True)

    def test_a_started_fixture_may_leave_and_a_future_one_may_not(self):
        kept = {'match_key': '2026-12-15|18:00|ys:189639|ys:9864', 'kickoff_utc': '2026-12-15T18:00:00Z'}
        started = {'match_key': '2026-12-15|14:50|ys:101911|ys:101919', 'kickoff_utc': '2026-12-15T14:50:00Z'}
        future = {'match_key': '2027-01-07|20:00|ys:10260|ys:10261', 'kickoff_utc': '2027-01-07T20:00:00Z'}

        # case 1: the key that leaves names a fixture that has already kicked off. It left the window; it was not lost.
        base = self.commit([kept, started], 'base')
        self.commit([kept], 'hourly refresh')
        out = self.run_guard(base)
        self.assertEqual(0, out.returncode, out.stdout + out.stderr)
        self.assertIn('left a file because the row proves the fixture is over', out.stdout)
        self.assertIn('2026-12-15|14:50|ys:101911|ys:101919', out.stdout)

        # case 2: the key that leaves names a fixture that has not kicked off. That is the loss this guard exists for,
        # and a rule that let any key leave a windowed file would wave it through.
        base = self.commit([kept, future], 'base again')
        self.commit([kept], 'hourly refresh again')
        out = self.run_guard(base)
        # 2026-12-17 (parent): there is no ceiling left to be inside of. A fixture that has not kicked off cannot
        # prove it left, so the push is refused and the row is named in the refusal - which is what this test's own
        # name says, and what the guard is for. A named row in a file of channels publishes and is recorded; a named
        # row in a file of matches that cannot prove it is over is refused.
        self.assertEqual(1, out.returncode, out.stdout + out.stderr)
        self.assertIn('REFUSED', out.stdout)
        self.assertIn('2027-01-07|20:00|ys:10260|ys:10261', out.stdout)

    def test_the_listing_layer_is_a_window_too(self):
        """The guide is re-read every cycle, so today's rows leave it and tomorrow's arrive.

        Measured on run 49671780718 at 23:37:28Z: pipeline/channel_listing_layer.json had base_rows 11, local_rows 20,
        missing_rows 11, and every one of the 11 named a fixture that had kicked off between 12:20Z and 20:00Z on
        2026-12-15. The guard refused the push on all 12 attempts and the served file stayed at 12:39:33Z.
        """
        os.makedirs(os.path.join(self.tmp, 'pipeline'), exist_ok=True)
        path = os.path.join(self.tmp, 'pipeline', 'channel_listing_layer.json')

        def write(rows, message):
            with open(path, 'w', encoding='utf-8') as fh:
                json.dump({'matches': rows}, fh)
            git(self.tmp, 'add', '-A')
            git(self.tmp, 'commit', '-q', '-m', message)
            return git(self.tmp, 'rev-parse', 'HEAD').stdout.strip()

        today = [{'match_key': '2026-12-15|12:20|ys:1|ys:2', 'kickoff_utc': '2026-12-15T12:20:00Z'},
                 {'match_key': '2026-12-15|20:00|ys:3|ys:4', 'kickoff_utc': '2026-12-15T20:00:00Z'}]
        base = write(today, 'the guide read at noon')
        write([{'match_key': '2026-12-16|18:00|ys:5|ys:6', 'kickoff_utc': '2026-12-16T18:00:00Z'}],
              'the guide read at night')
        out = self.run_guard(base)
        self.assertEqual(0, out.returncode, out.stdout + out.stderr)
        self.assertIn('window-scoped: the fixture has started', out.stdout)
        self.assertIn('2026-12-15|20:00|ys:3|ys:4', out.stdout)

    def test_a_log_line_that_goes_is_allowed_and_named(self):
        """A log is a record of what a run did, not content a reader is shown - so a line may leave it.

        It may not leave silently: `file_moved` going is itself information, and a guard that lets a log lose a line
        without saying which line has stopped keeping a record and started losing one.
        """
        with open(os.path.join(self.tmp, 'channel_merge_log.json'), 'w', encoding='utf-8') as fh:
            json.dump({'file_moved': {'why': 'a'}, 'kept': {'why': 'b'}}, fh)
        git(self.tmp, 'add', '-A')
        git(self.tmp, 'commit', '-q', '-m', 'base')
        base = git(self.tmp, 'rev-parse', 'HEAD').stdout.strip()
        with open(os.path.join(self.tmp, 'channel_merge_log.json'), 'w', encoding='utf-8') as fh:
            json.dump({'kept': {'why': 'b'}}, fh)
        git(self.tmp, 'add', '-A')
        git(self.tmp, 'commit', '-q', '-m', 'hourly refresh')
        out = self.run_guard(base)
        self.assertEqual(0, out.returncode, out.stdout + out.stderr)
        self.assertIn('channel_merge_log.json', out.stdout)
        self.assertIn('file_moved', out.stdout, 'the log line that left was not named')
