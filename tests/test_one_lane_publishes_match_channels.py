"""One lane publishes match_channels.json, and it is named here.

Owner 2026-12-11 (parent): six workflows rebuilt and committed that one file, on their own schedules, in two
different concurrency groups. Run 24 of match-channels-file built it correctly at 10:43Z - the log says "name
corrections applied to match_channels.json: 5 value(s)" - and then failed eight consecutive rebases, because
another lane had committed the same file underneath it. The served copy stood still from 09:56:27Z while every lane
that wrote it made the next one likelier to lose. The rebase failure was the symptom; the writers were the cause.

So the file has one publisher, and this test is what keeps it one. A lane that rebuilds it for its own guards may
still run the builders; what it may not do is stage it. Its reads travel to the publisher through the layer files
the publisher consumes: channel_ys_layer.json, fixture_layer.json, pipeline/ys_day_layer.json,
pipeline/channel_listing_layer.json.

Two directions, because either one alone passes while the file is broken: a second lane staging it fails, and the
named publisher not staging it fails too - otherwise "no lane publishes it" would be green.
"""
import glob
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOWS = os.path.join(ROOT, '.github', 'workflows')

SERVED = 'match_channels.json'
PUBLISHER = 'match-channels-file.yml'
EXCLUDE = ":(exclude)" + SERVED


def stages_path(command, path):
    """Whether this `git add` command would put `path` into the index.

    Owner 2026-12-17 (parent 08:26 EET): the test below used to require a `git add -A` line, so the channels lane
    could not move to an explicit list without going red - a test measuring the shape of the command instead of what
    it does. This answers the question the test means: is the file inside what this command stages?
    """
    if re.search(r'git add\s+(-A|--all)\b', command):
        return path not in command
    if not re.match(r'\s*git add\b', command):
        return False
    return re.search(r'(^|[\s])%s([\s]|$)' % re.escape(path), command) is not None


def staged_commands(text):
    """Every `git add` command in a workflow, with its backslash continuations joined.

    A continuation matters: refresh-channels.yml writes its `git add` across three lines, and a reader that took
    one line at a time would see `git add match_channels.json ...` on the first and judge it correctly, but would
    miss the exclusion written on the second.
    """
    joined = text.replace('\\\n', ' ')
    out = []
    for n, line in enumerate(joined.splitlines(), 1):
        stripped = line.strip()
        if re.match(r'^git add(\s|$)', stripped):
            out.append((n, stripped))
    return out


def stages_the_served_file(command):
    """Whether the command names the served file. `git add -A` is the other test's business.

    A bare `git add -A` stages every modified path in the tree, which includes this file only when the lane changed
    it. Judging that here would flag every lane in the repository for a file it never touches, and a rule that fires
    on thirty lanes is a rule nobody reads. The second test asks the narrower question: does this lane run a channel
    writer AND stage everything?
    """
    if EXCLUDE in command:
        return False
    return re.search(r'(^|\s)' + re.escape(SERVED) + r'(\s|$)', command) is not None


# The scripts that change the served file. A workflow that runs one of them and then stages everything publishes a
# copy of it, whatever it meant to publish - and two lanes publishing one JSON blob lose the rebase on the file they
# are both rebuilding. A lane that runs one of these must exclude the file from its staging and hand what it read over
# in a layer file the publisher consumes.
# Batch 1, the whole-file rebuilds: these lanes rebuilt the served file from the same sources on their own schedules.
# Batch 2 is the stamp-only writers - every lane that runs stamp_feed_freshness.py moves `last_read_at` on this file
# and commits it, and a stamp conflict is a conflict on the whole JSON blob like any other. They are named in the
# lane notes rather than swept here, because each needs its own `git checkout --` beside the exclusion or push.sh
# refuses the dirty tree, and a batch of nine with one forgotten is the hole this test exists to close.
# (script, the flag without which it does not touch the served file). ys_channel_layer.py is the one that has both
# modes: `--backfill` reads pages and writes channel_ys_layer.json only, `--apply` merges that layer into
# match_channels.json. A name-only rule flagged the backfill lane for a file it never opens.
CHANNEL_WRITERS = (
    ('refresh_channels.py', None), ('merge_channel_fill.py', None), ('build_broadcasts.py', None),
    ('channel_merge.py', None), ('channels_side_order.py', None), ('apply_kickoff_contract.py', None),
    ('backfill_pair_pages.py', None), ('kickoff_reread_worker.py', None), ('ys_channel_layer.py', '--apply'),
)


def runs_a_writer(code):
    """Whether the workflow runs a script that changes the served file, in the mode that changes it."""
    for script, flag in CHANNEL_WRITERS:
        for line in code.splitlines():
            if script not in line:
                continue
            if flag is None or flag in line:
                return True
    return False


def code_lines(text):
    """The workflow's lines with comments dropped: a lane that names a writer in a comment does not run it."""
    return '\n'.join(l for l in text.replace('\\\n', ' ').splitlines() if not l.strip().startswith('#'))


class OneLanePublishesTheServedChannelsFile(unittest.TestCase):
    def test_no_other_workflow_stages_it(self):
        offenders = []
        for path in sorted(glob.glob(os.path.join(WORKFLOWS, '*.yml'))):
            name = os.path.basename(path)
            if name == PUBLISHER:
                continue
            with open(path, encoding='utf-8') as f:
                text = f.read()
            for n, command in staged_commands(text):
                if stages_the_served_file(command):
                    offenders.append('%s:%d: %s' % (name, n, command[:120]))
        self.assertEqual(offenders, [],
                         'these lanes stage %s, and only %s publishes it:\n%s'
                         % (SERVED, PUBLISHER, '\n'.join(offenders)))

    def test_a_lane_that_writes_it_does_not_stage_it(self):
        """`git add -A` after a channel writer publishes the file whether the lane meant to or not."""
        offenders = []
        for path in sorted(glob.glob(os.path.join(WORKFLOWS, '*.yml'))):
            name = os.path.basename(path)
            if name == PUBLISHER:
                continue
            with open(path, encoding='utf-8') as f:
                text = f.read()
            code = code_lines(text)
            if not runs_a_writer(code):
                continue
            for n, command in staged_commands(text):
                if re.search(r'git add\s+(-A|--all)\b', command) and EXCLUDE not in command:
                    offenders.append('%s:%d: %s' % (name, n, command[:120]))
        self.assertEqual(offenders, [],
                         'these lanes run a channel writer and stage everything, so they publish %s:\n%s'
                         % (SERVED, '\n'.join(offenders)))

    def test_the_publisher_stages_it(self):
        """The publisher stages everything it built, and the served file has to be inside that.

        It stages with `git add -A -- . ':(exclude)pipeline/lineup_candidates.json'`, so "names the file" is the wrong
        question to ask of it; "stages it" means a command that takes the whole tree and does not exclude it.
        """
        with open(os.path.join(WORKFLOWS, PUBLISHER), encoding='utf-8') as f:
            commands = staged_commands(f.read())
        stages = [c for _, c in commands if stages_path(c, SERVED)]
        self.assertTrue(stages, '%s no longer stages %s, so nothing publishes it' % (PUBLISHER, SERVED))

    def test_the_publisher_is_the_one_that_builds_it(self):
        """A publisher that does not run the builder would publish whatever the tree happened to hold."""
        with open(os.path.join(WORKFLOWS, PUBLISHER), encoding='utf-8') as f:
            text = f.read()
        self.assertIn('scripts/refresh_channels.py', text,
                      '%s publishes %s without running its builder' % (PUBLISHER, SERVED))


if __name__ == '__main__':
    unittest.main()
