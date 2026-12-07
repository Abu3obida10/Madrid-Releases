"""A rebuild of match_live.json cannot take the served live rows down with it.

Owner 2026-12-07 (parent): running live_job offline on the tree produced a 2-row match_live.json against the
284-row file being served, so every live score in the app would have disappeared at once. The job now refuses a
drop larger than a tenth of the published rows unless --allow-shrink is passed. This runs the real script against
a copy of the real file and proves the file comes back untouched.
"""
import json
import os
import sys
import shutil
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
NEEDED_SCRIPTS = ('live_job.py', 'feed_stamp.py', 'live_identity.py', 'resolve_channel_ids.py', 'team_identity.py')
NEEDED_DATA = ('match_channels.json', 'match_live.json', 'ys_cards.json', 'channels_frequencies.json')


class LiveShrinkGuard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='live-shrink-')
        os.makedirs(os.path.join(self.tmp, 'scripts'))
        # every helper the job imports, without listing them: a new import must not break the test
        for name in os.listdir(os.path.join(ROOT, 'scripts')):
            if name.endswith('.py'):
                shutil.copy2(os.path.join(ROOT, 'scripts', name), os.path.join(self.tmp, 'scripts', name))
        for name in NEEDED_DATA:
            src = os.path.join(ROOT, name)
            if os.path.exists(src):
                shutil.copy2(src, os.path.join(self.tmp, name))
        self.before = open(os.path.join(self.tmp, 'match_live.json'), 'rb').read()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_the_offline_rebuild_leaves_the_published_file_alone(self):
        published = len(json.loads(self.before.decode('utf-8')).get('rows') or [])
        self.assertGreater(published, 50, 'the real file is not big enough for this test to mean anything')
        run = subprocess.run(['python3', os.path.join(self.tmp, 'scripts', 'live_job.py'), '--offline'],
                             capture_output=True, text=True, timeout=180, cwd=self.tmp)
        after = open(os.path.join(self.tmp, 'match_live.json'), 'rb').read()
        self.assertEqual(after, self.before,
                         'the offline rebuild rewrote the published live file: %d rows became %s'
                         % (published, (json.loads(after.decode('utf-8')).get('rows') or '') and
                            len(json.loads(after.decode('utf-8'))['rows'])))
        self.assertEqual(run.returncode, 1, 'the refusal did not fail the run: %s' % run.stdout[-800:])
        self.assertIn('refusing to publish', run.stderr)

    def test_a_run_that_does_not_write_the_file_is_not_failed_by_its_guard(self):
        # Owner 2026-12-07 (parent): refresh-live passes --skip-match-live, so it never writes match_live.json. The
        # guard ran before that branch and failed the whole run - including the ys_cards work in it - for a file the
        # run does not touch. The 13:15Z run died that way with a two-row window.
        published = len(json.loads(self.before.decode('utf-8')).get('rows') or [])
        self.assertGreater(published, 50)
        run = subprocess.run(['python3', os.path.join(self.tmp, 'scripts', 'live_job.py'), '--offline',
                              '--skip-match-live'], capture_output=True, text=True, timeout=180, cwd=self.tmp)
        after = open(os.path.join(self.tmp, 'match_live.json'), 'rb').read()
        self.assertEqual(after, self.before, 'the run wrote the file it said it would not write')
        self.assertEqual(run.returncode, 0,
                         'a run that writes nothing was failed by the guard: %s' % run.stderr[-600:])
        self.assertIn('the guard does not apply', run.stdout)
        self.assertNotIn('refusing to publish', run.stderr)

    def test_a_refusal_names_the_served_stamp_and_the_run(self):
        import importlib.util
        sys.path.insert(0, os.path.join(ROOT, 'scripts'))
        spec = importlib.util.spec_from_file_location('live_job', os.path.join(ROOT, 'scripts', 'live_job.py'))
        lj = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(lj)
        msg = lj.guard_shrink(2, 262, published_stamp='2026-12-07T12:52:07Z', run='47828496427')
        self.assertIn('2026-12-07T12:52:07Z', msg)
        self.assertIn('47828496427', msg)
        self.assertIn('262', msg)

    def test_a_small_drop_is_allowed_and_a_large_one_is_not(self):
        import importlib.util
        sys.path.insert(0, os.path.join(ROOT, 'scripts'))
        spec = importlib.util.spec_from_file_location('live_job', os.path.join(ROOT, 'scripts', 'live_job.py'))
        lj = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(lj)
        self.assertIsNone(lj.guard_shrink(258, 260), 'a two-row drop was refused')
        self.assertIsNone(lj.guard_shrink(234, 260), 'a drop inside the tenth was refused')
        self.assertTrue(lj.guard_shrink(233, 260), 'a drop past the tenth was allowed')
        self.assertIsNone(lj.guard_shrink(2, 260, allow=True), '--allow-shrink did not allow a deliberate drop')
        self.assertIsNone(lj.guard_shrink(2, 0), 'a first build was refused')


if __name__ == '__main__':
    unittest.main()
