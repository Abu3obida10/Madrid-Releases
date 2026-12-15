"""A refused push re-sends the built file; it never replays this lane's commit with a rebase.

2026-12-15 (parent 18:51 Cairo). match_channels.json had not moved since 12:39:33Z while its lane ran every few
minutes, because the build succeeded and the push failed every time: run 285 logged "could not push after 8
attempts", with attempts 6, 7 and 8 all refused.

The loop was retrying with `git rebase -q origin/main`. A rebase replays this lane's commit on top of a main that
four other lanes move every few seconds; the moment one of them touched a file this lane also staged, the rebase
conflicts and the step exits - the same failure the workflow's own comments record from runs 157 and 338. The wait
between attempts was 1-4 seconds, which lines the next attempt up with the same collision.

What the loop does now: the files the build produced are copied out before the first attempt, a refused push is
followed by `git fetch` + `git reset --hard origin/main`, the copies are put back and re-committed, the wait grows
with the attempt, and the cap is 12 rather than 8. This test holds those four things, and holds that the loop still
gives up loudly instead of pretending it published.
"""
import os
import re
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW = os.path.join(HERE, '.github', 'workflows', 'match-channels-file.yml')


def push_step():
    text = open(WORKFLOW, encoding='utf-8').read()
    start = text.index('      - name: State, commit, push')
    end = text.index('      - name:', start + 10)
    return text[start:end]


class ThePushLoopResendsTheBuiltFile(unittest.TestCase):
    def setUp(self):
        self.step = push_step()

    def test_a_refused_push_resets_to_main_instead_of_rebasing(self):
        self.assertIn('git reset -q --hard origin/main', self.step,
                      'a refused push resets onto the newest main')
        self.assertNotIn('git rebase', self.step,
                         'and never replays the commit with a rebase, which conflicts on a moving main')

    def test_the_built_files_are_carried_across_the_reset(self):
        self.assertIn('KEEP=/tmp/keep-built', self.step, 'the built files are copied out first')
        self.assertIn('cp "$KEEP/${f#./}" "${f#./}"', self.step, 'and put back after the reset')
        # the snapshot has to happen before the loop, or the first reset throws the build away
        self.assertLess(self.step.index('KEEP=/tmp/keep-built'), self.step.index('for i in $(seq 1'),
                        'the copy-out is taken before the first attempt')

    def test_the_wait_grows_with_the_attempt(self):
        self.assertIn('sleep $(( (RANDOM % 10) + i * 5 ))', self.step,
                      'the wait grows with the attempt and stays jittered')

    def test_the_cap_is_twelve_and_giving_up_is_loud(self):
        self.assertIn('for i in $(seq 1 12); do', self.step, 'twelve attempts')
        self.assertIn('could not push after 12 attempts', self.step, 'and the failure names the cap')
        self.assertRegex(self.step, r'exit 1\s*$', 'the step still fails rather than reporting a publish')

    def test_the_commit_message_is_the_lane_s_own(self):
        # once for the first commit, once for the re-send after a refused push: the same words both times, so the
        # history does not read as two different things having happened
        self.assertEqual(len(re.findall(r'channels: the served file, built in its own lane', self.step)), 2,
                         'the re-sent commit carries the same message as the first one')


if __name__ == '__main__':
    unittest.main()
