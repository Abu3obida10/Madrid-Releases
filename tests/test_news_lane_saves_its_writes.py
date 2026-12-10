"""The retry loop may not delete a file the lane wrote.

Measured 2026-12-10: `pipeline/graphic_reads.json` is written by every build of the ticker, and its newest row on
main was 2026-12-09T23:22:58Z while the 05:17:58Z build recorded three graphic reads. The loop saved a hand-kept
list (`OWN`) before `git reset --hard origin/main`, the file was not on that list, so every lost push race deleted
it and the run still went green. The loop now reads the paths off its own commit and the tree, and it says so when
a write does not come back.
"""
import io
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW = os.path.join(ROOT, '.github', 'workflows', 'refresh-news-ticker.yml')


PUSH_SH = 'scripts/push.sh'
BARE_PUSH = 'git push origin HEAD:main'


def push_step():
    """The shell of the step that commits and pushes, from its output list to the last attempt."""
    text = io.open(WORKFLOW, encoding='utf-8').read()
    start = text.index('OWN="news.json')
    end = text.index('could not push after 5 attempts')
    return text[start:end]


def is_guarded_push(line):
    """True when the push on this line sits in the condition of an `if ...; then`.

    2026-12-10: this file used to look for one exact string, `if git push origin HEAD:main; then`, and the lane went
    frozen when `scripts/push.sh` became the only way to push and the step's line changed under it - the test raised
    ValueError instead of saying what it wanted. A push is a push whether it is spelled `bash scripts/push.sh` or
    `git push origin HEAD:main`, and what the lane needs is that whichever spelling it uses is guarded, so this reads
    the behaviour: the push appears before the `; then` of an `if`.
    """
    s = line.strip()
    if not s.startswith('if '):
        return False
    at = s.find('; then')
    if at < 0:
        return False
    cond = s[3:at]
    return PUSH_SH in cond or BARE_PUSH in cond


def guarded_push_lines(text):
    """The `if ...; then` lines of a shell block whose condition is a push."""
    return [l.strip() for l in text.split('\n') if is_guarded_push(l)]


class TheRetrySavesEveryWriteNotOnlyTheListedOnes(unittest.TestCase):
    def test_the_save_reads_the_lane_commit_and_the_tree(self):
        step = push_step()
        save = step[step.index('save_lane_writes()'):step.index('restore_lane_writes()')]
        self.assertIn('git diff --name-only HEAD~1 HEAD', save)
        self.assertIn('git status --porcelain', save)
        self.assertNotIn('$OWN', save)

    def test_the_save_runs_before_the_reset_and_the_restore_after_it(self):
        step = push_step()
        reset = step.index('git reset -q --hard origin/main')
        self.assertLess(step.index('save_lane_writes\n'), reset)
        self.assertLess(reset, step.index('restore_lane_writes\n'))

    def test_the_graphic_reads_are_named_in_the_published_list(self):
        self.assertIn('pipeline/graphic_reads.json', push_step().split('\n')[0])

    def test_a_lost_write_fails_the_run_after_the_news_is_published(self):
        step = push_step()
        guarded = guarded_push_lines(step)
        self.assertTrue(guarded, 'the push step has no `if ...; then` that carries a push')
        pushed = step[step.index(guarded[0]):]
        self.assertLess(pushed.index('push_verify.py'), pushed.index('check_lane_writes'))
        self.assertIn('exit 1', pushed)

    def test_every_push_in_the_workflow_is_guarded(self):
        """The unguarded push is the thing that must stay gone: it is what a red suite used to ride into main."""
        text = io.open(WORKFLOW, encoding='utf-8').read()
        carriers = [l for l in text.split('\n')
                    if (PUSH_SH in l or BARE_PUSH in l) and not l.strip().startswith('#')]
        self.assertTrue(carriers, 'no push left in the workflow at all')
        for line in carriers:
            self.assertTrue(is_guarded_push(line), 'a push that is not inside `if ...; then`: %r' % line.strip())

    def test_the_check_lets_the_two_rebuilt_files_differ(self):
        step = push_step()
        check = step[step.index('check_lane_writes()'):step.index('for i in 1 2 3 4 5; do')]
        self.assertIn('state.json|match_satellite_verified.json', check)


if __name__ == '__main__':
    unittest.main()
