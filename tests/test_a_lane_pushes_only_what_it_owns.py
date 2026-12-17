#!/usr/bin/env python3
"""A lane's push carries the files the lane declares, and nothing else.

parent instructed, 2026-12-17: `data/channel_input_stale.json` was written by more than one lane and pushed by
each of them, so every merge conflicted on it - both sides carried 1285 rows and differed only in `checked_at`. The
same shape appeared in the lineups lane's three files. A lane that pushes a file it does not own can push a version
of it its own run never built.

The owner is declared in the workflow file (`owned_paths:`), never in the script: a list in Python would be a
second copy of the truth that has to be kept in step with the YAML.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import a_lane_pushes_only_what_it_owns as owner  # noqa: E402

FREQ = os.path.join(ROOT, '.github', 'workflows', 'refresh-channels-frequencies.yml')
CHANNELS = os.path.join(ROOT, '.github', 'workflows', 'match-channels-file.yml')


class TheDeclaration(unittest.TestCase):
    def test_the_list_is_read_from_the_workflow_itself(self):
        with open(FREQ, encoding='utf-8') as f:
            declared = owner.owned_paths(f.read())
        self.assertIn('channels_frequencies.json', declared)
        self.assertIn('pipeline/kingofsat_channels.json', declared)

    def test_a_workflow_that_declares_nothing_declares_nothing(self):
        self.assertEqual([], owner.owned_paths('name: x\non:\n  schedule: []\n'))

    def test_a_comment_inside_the_list_is_not_an_entry(self):
        text = 'owned_paths:\n  - a.json\n  # the comment\n  - b.json\non:\n'
        self.assertEqual(['a.json', 'b.json'], owner.owned_paths(text))

    def test_the_declaration_lives_in_the_workflow_not_in_the_script(self):
        # the script must not carry a copy of anybody's list
        with open(os.path.join(ROOT, 'scripts', 'a_lane_pushes_only_what_it_owns.py'), encoding='utf-8') as f:
            code = f.read()
        self.assertNotIn('channels_frequencies.json', code)
        self.assertNotIn('match_channels.json', code)


class TheJudgement(unittest.TestCase):
    def test_a_file_the_lane_owns_passes(self):
        declared, unowned = owner.judge(FREQ, ['channels_frequencies.json'])
        self.assertEqual([], unowned)
        self.assertTrue(declared)

    def test_a_file_the_lane_does_not_own_is_named(self):
        declared, unowned = owner.judge(FREQ, ['channels_frequencies.json', 'data/channel_input_stale.json'])
        self.assertEqual(['data/channel_input_stale.json'], unowned)

    def test_the_channels_lane_owns_the_file_it_stages(self):
        declared, unowned = owner.judge(CHANNELS, ['match_channels.json'])
        self.assertEqual(['match_channels.json'], declared)
        self.assertEqual([], unowned)

    def test_a_directory_entry_covers_what_is_under_it(self):
        self.assertTrue(owner.is_owned('data/lane_steps/channel_merge.json', ['data/lane_steps/']))
        self.assertFalse(owner.is_owned('data/lane_steps.json', ['data/lane_steps/']))


class TheCommitThatCausedTheConflict(unittest.TestCase):
    """The guard is measured against the commit that made the merge conflict on 2026-12-17, not against a story."""

    def test_the_commit_that_published_the_stale_record_is_refused(self):
        declared, unowned = owner.judge(FREQ, ['data/channel_input_stale.json'])
        self.assertEqual(['data/channel_input_stale.json'], unowned,
                         'the guard passes the exact commit that cost 1,284 rows of context')


if __name__ == '__main__':
    unittest.main()


class TheRunRecordIsNotData(unittest.TestCase):
    """`data/channel_input_stale.json` is a record of a run, and a record of a run does not live in the tree.

    Measured 2026-12-17 before the decision: one writer (`channel_merge.mark_input_stale`), two lanes running that
    writer (`match-channels-file` and `refresh-channels-30`), the two copies differing only in `checked_at`, and no
    reader of the committed copy anywhere - not in `scripts/`, not in `tests/`, not in `worker/`. A file every lane
    rewrites and nobody reads is a conflict generator.
    """

    def test_the_record_is_not_tracked(self):
        import subprocess
        proc = subprocess.run(['git', 'ls-files', '--error-unmatch', 'data/channel_input_stale.json'],
                              cwd=ROOT, capture_output=True, text=True)
        self.assertNotEqual(0, proc.returncode,
                            'data/channel_input_stale.json is tracked again, and every lane that writes it will '
                            'conflict on it')

    def test_no_lane_declares_it_as_its_own(self):
        import glob
        for path in glob.glob(os.path.join(ROOT, '.github', 'workflows', '*.yml')):
            with open(path, encoding='utf-8') as f:
                declared = owner.owned_paths(f.read())
            self.assertNotIn('data/channel_input_stale.json', declared, os.path.basename(path))
