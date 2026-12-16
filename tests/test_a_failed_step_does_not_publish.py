"""A file is published only with proof that its mandatory step succeeded in this run.

2026-12-16 (parent 22:00 and 22:15 EET). Run 49878999098 recorded `channel_merge` exit 1 at 19:27:23Z, the push
step committed the file anyway, and `check_lane_steps.py` failed the run after the push - a red run reporting a
file already published. And "no recent failure" is not proof of success: a missing record, a record from another
run and an unreadable record all look like silence. These tests hold the rule that closes both: the record must
exist, be readable, belong to this run (run id when the record carries one, otherwise a stamp inside this run) and
say `exit_code 0`; anything else, with the file modified, withholds that one file from HEAD and nothing else.
"""
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, 'scripts', 'withhold_a_file_a_failed_step_built.py')
WORKFLOW = os.path.join(ROOT, '.github', 'workflows', 'match-channels-file.yml')
RUN_STARTED = '2026-12-16T19:01:04Z'
RUN_ID = '49878999098'


def sha(path):
    with open(path, 'rb') as fh:
        return hashlib.sha256(fh.read()).hexdigest()


class APublishedFileIsTheOneThatWasProven(unittest.TestCase):
    def tree(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        os.makedirs(os.path.join(tmp, 'scripts'))
        os.makedirs(os.path.join(tmp, 'data', 'lane_steps'))
        shutil.copy(SCRIPT, os.path.join(tmp, 'scripts', 'withhold_a_file_a_failed_step_built.py'))
        self.write(tmp, 'match_channels.json',
                   {'generated_utc': '2026-12-16T19:27:24Z', 'last_read_at': '2026-12-16T19:27:04Z',
                    'matches': [{'match_key': 'k'}]})
        self.write(tmp, 'channel_ys_layer.json', {'fetched_at': '2026-12-16T19:24:49Z'})
        self.git(tmp, 'init')
        self.git(tmp, 'add', '-A')
        self.git(tmp, '-c', 'user.email=t@t', '-c', 'user.name=t', 'commit', '-m', 'base')
        return tmp

    def write(self, tmp, name, doc):
        path = os.path.join(tmp, name)
        os.makedirs(os.path.dirname(path) or tmp, exist_ok=True)
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump(doc, fh, ensure_ascii=False)

    def read(self, tmp, name):
        with open(os.path.join(tmp, name), encoding='utf-8') as fh:
            return json.load(fh)

    def git(self, tmp, *args):
        return subprocess.run(('git',) + args, cwd=tmp, capture_output=True, text=True)

    def record(self, tmp, exit_code, stamp, run_id=None, attempt=None, raw=None):
        if raw is not None:
            with open(os.path.join(tmp, 'data', 'lane_steps', 'channel_merge.json'), 'w', encoding='utf-8') as fh:
                fh.write(raw)
            return
        doc = {'step': 'channel_merge', 'last_run_at': stamp, 'ran_at': stamp, 'exit_code': exit_code,
               'ok': exit_code == 0, 'log_tail': ['REFUSED: platform value would fall to 31 from the 42']}
        if run_id:
            doc['extra'] = {'run_id': run_id, 'attempt': attempt or '1'}
        self.write(tmp, os.path.join('data', 'lane_steps', 'channel_merge.json'), doc)

    def build(self, tmp):
        self.write(tmp, 'match_channels.json', {'generated_utc': '2026-12-16T21:57:00Z', 'matches': []})
        self.write(tmp, 'channel_ys_layer.json', {'fetched_at': '2026-12-16T21:55:00Z'})

    def run_step(self, tmp, steps='channel_merge', run_id=RUN_ID, attempt='1', run_started=RUN_STARTED):
        env = dict(os.environ, RUN_STARTED_UTC=run_started or '', GITHUB_RUN_ID=run_id or '',
                   GITHUB_RUN_ATTEMPT=attempt or '')
        return subprocess.run((sys.executable,
                               os.path.join(tmp, 'scripts', 'withhold_a_file_a_failed_step_built.py'),
                               '--file', 'match_channels.json', '--steps', steps),
                              cwd=tmp, capture_output=True, text=True, env=env)

    def published_sha(self, tmp):
        return sha(os.path.join(tmp, 'match_channels.json'))

    def test_a_failed_merge_publishes_the_bytes_already_on_main(self):
        tmp = self.tree()
        published = self.published_sha(tmp)
        self.record(tmp, 1, '2026-12-16T19:27:23Z')
        self.build(tmp)
        out = self.run_step(tmp)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn('WITHHELD match_channels.json', out.stdout)
        self.assertEqual(self.published_sha(tmp), published)
        restored = self.read(tmp, 'match_channels.json')
        self.assertEqual(restored['generated_utc'], '2026-12-16T19:27:24Z')
        self.assertEqual(restored['last_read_at'], '2026-12-16T19:27:04Z')
        kept = self.read(tmp, os.path.join('data', 'lane_steps', 'channel_merge.json'))
        self.assertEqual(kept['exit_code'], 1)
        self.assertEqual(kept['log_tail'][0][:8], 'REFUSED:')
        self.assertEqual(self.read(tmp, 'channel_ys_layer.json')['fetched_at'], '2026-12-16T21:55:00Z')

    def test_a_missing_record_withholds(self):
        tmp = self.tree()
        published = self.published_sha(tmp)
        self.build(tmp)
        out = self.run_step(tmp)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn('MISSING', out.stdout)
        self.assertIn('WITHHELD match_channels.json', out.stdout)
        self.assertEqual(self.published_sha(tmp), published)

    def test_a_record_from_an_earlier_run_withholds(self):
        tmp = self.tree()
        published = self.published_sha(tmp)
        self.record(tmp, 0, '2026-12-16T18:37:18Z')
        self.build(tmp)
        out = self.run_step(tmp)
        self.assertIn('STALE', out.stdout)
        self.assertEqual(self.published_sha(tmp), published)

    def test_an_unreadable_record_withholds(self):
        tmp = self.tree()
        published = self.published_sha(tmp)
        self.record(tmp, 0, '', raw='{"step": "channel_merge", "exit_code": 0')
        self.build(tmp)
        out = self.run_step(tmp)
        self.assertIn('UNREADABLE', out.stdout)
        self.assertEqual(self.published_sha(tmp), published)

    def test_a_record_from_another_run_id_withholds_even_when_it_is_green(self):
        tmp = self.tree()
        published = self.published_sha(tmp)
        self.record(tmp, 0, '2026-12-16T19:27:23Z', run_id='11111111111', attempt='1')
        self.build(tmp)
        out = self.run_step(tmp)
        self.assertIn('ANOTHER RUN', out.stdout)
        self.assertEqual(self.published_sha(tmp), published)

    def test_a_record_from_another_attempt_of_the_same_run_withholds(self):
        tmp = self.tree()
        published = self.published_sha(tmp)
        self.record(tmp, 0, '2026-12-16T19:27:23Z', run_id=RUN_ID, attempt='1')
        self.build(tmp)
        out = self.run_step(tmp, attempt='2')
        self.assertIn('ANOTHER ATTEMPT', out.stdout)
        self.assertEqual(self.published_sha(tmp), published)

    def test_the_restore_comes_from_head_not_from_the_index(self):
        tmp = self.tree()
        published = self.published_sha(tmp)
        self.record(tmp, 1, '2026-12-16T19:27:23Z')
        self.write(tmp, 'match_channels.json', {'generated_utc': '2026-12-16T21:57:00Z', 'matches': []})
        self.git(tmp, 'add', 'match_channels.json')
        out = self.run_step(tmp)
        self.assertIn('WITHHELD', out.stdout)
        self.assertEqual(self.published_sha(tmp), published, "the worktree holds HEAD's bytes")
        staged = self.git(tmp, 'diff', '--cached', '--quiet', 'HEAD', '--', 'match_channels.json')
        self.assertEqual(staged.returncode, 0, 'the index was restored too, so a later add cannot re-stage it')

    def probe(self):
        """The script loaded in-process with a failed record, so a failure path can be forced without git games."""
        spec = importlib.util.spec_from_file_location(
            'withhold_probe', os.path.join(ROOT, 'scripts', 'withhold_a_file_a_failed_step_built.py'))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.STEPS_DIR = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, mod.STEPS_DIR, ignore_errors=True)
        with open(os.path.join(mod.STEPS_DIR, 'channel_merge.json'), 'w', encoding='utf-8') as fh:
            json.dump({'step': 'channel_merge', 'last_run_at': '2026-12-16T19:27:23Z', 'exit_code': 1}, fh)
        mod.differs_from_head = lambda rel: True
        return mod

    def test_a_restore_that_cannot_be_done_fails_the_step(self):
        """Loud is not protection: if the committed bytes cannot be put back, the step fails so the push does not
        run - `success()` on the push step is what turns this into a stopped publish."""
        mod = self.probe()
        mod.restore_from_head = lambda rel: (False, 'fatal: pathspec did not match anything')
        mod.head_sha = lambda rel: 'a' * 64
        mod.worktree_sha = lambda rel: 'b' * 64
        code = mod.main(['--file', 'match_channels.json', '--steps', 'channel_merge',
                         '--run-started', RUN_STARTED, '--run-id', '', '--attempt', ''])
        self.assertEqual(code, 1, 'a failed restore must fail the step, not just print')

    def test_a_byte_mismatch_after_the_restore_fails_the_step(self):
        """The restore can succeed and still give the wrong bytes; the verification is what counts."""
        mod = self.probe()
        mod.restore_from_head = lambda rel: (True, '')
        mod.head_sha = lambda rel: 'a' * 64
        mod.worktree_sha = lambda rel: 'b' * 64
        code = mod.main(['--file', 'match_channels.json', '--steps', 'channel_merge',
                         '--run-started', RUN_STARTED, '--run-id', '', '--attempt', ''])
        self.assertEqual(code, 1, 'a byte mismatch must fail the step')

    def test_a_successful_merge_publishes_what_it_built(self):
        tmp = self.tree()
        self.record(tmp, 0, '2026-12-16T19:27:23Z')
        self.build(tmp)
        built = self.published_sha(tmp)
        out = self.run_step(tmp)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn('publishing match_channels.json', out.stdout)
        self.assertEqual(self.published_sha(tmp), built)

    def test_a_green_record_bound_to_this_run_id_publishes(self):
        tmp = self.tree()
        self.record(tmp, 0, '2026-12-16T19:27:23Z', run_id=RUN_ID, attempt='1')
        self.build(tmp)
        built = self.published_sha(tmp)
        out = self.run_step(tmp)
        self.assertIn('PASSED', out.stdout)
        self.assertEqual(self.published_sha(tmp), built)

    def test_an_untouched_file_needs_no_proof(self):
        tmp = self.tree()
        published = self.published_sha(tmp)
        out = self.run_step(tmp)
        self.assertIn('nothing to withhold', out.stdout)
        self.assertEqual(self.published_sha(tmp), published)

    def test_a_failure_in_a_step_that_is_not_named_does_not_withhold(self):
        """Scope: the file is held to the steps it depends on, not to every step in the lane."""
        tmp = self.tree()
        self.record(tmp, 1, '2026-12-16T19:27:23Z')                     # channel_merge failed this run
        self.write(tmp, os.path.join('data', 'lane_steps', 'build_broadcasts.json'),
                   {'step': 'build_broadcasts', 'last_run_at': '2026-12-16T19:27:15Z', 'exit_code': 0, 'ok': True})
        self.build(tmp)
        built = self.published_sha(tmp)
        out = self.run_step(tmp, steps='build_broadcasts')
        self.assertIn('PASSED', out.stdout)
        self.assertIn('publishing match_channels.json', out.stdout)
        self.assertEqual(self.published_sha(tmp), built)


class ThePublishStepSitsBeforeTheCommit(unittest.TestCase):
    def test_the_withholding_step_runs_after_the_build_and_before_the_push(self):
        with open(WORKFLOW, encoding='utf-8') as fh:
            text = fh.read()
        build = text.index('- name: Build match_channels.json')
        withhold = text.index('- name: A file whose mandatory step failed is not published')
        push = text.index('- name: State, commit, push')
        self.assertLess(build, withhold, 'the withholding step must come after the build')
        self.assertLess(withhold, push, 'the withholding step must come before the commit and push')

    def test_the_step_names_the_file_the_step_and_the_run(self):
        with open(WORKFLOW, encoding='utf-8') as fh:
            text = fh.read()
        self.assertIn('--file match_channels.json', text)
        self.assertIn('--steps channel_merge', text)
        self.assertIn('--run-id "$GITHUB_RUN_ID"', text)
        self.assertIn('--attempt "$GITHUB_RUN_ATTEMPT"', text)

    def test_the_push_step_requires_success_so_a_failed_withhold_stops_it(self):
        """A custom `if` replaces the implicit success(); without it the push runs after a failed step."""
        with open(WORKFLOW, encoding='utf-8') as fh:
            text = fh.read()
        start = text.index('- name: State, commit, push')
        condition = text[start:start + 700]
        self.assertIn('if: success() && steps.gate.outputs.fresh', condition)


if __name__ == '__main__':
    unittest.main(verbosity=2)
