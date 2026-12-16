"""Three lanes are out of the shared push queue, because the queue was killing them.

Measured 2026-12-15 15:19-15:29Z: `push-main` carried fifteen runs from nine workflows in ten minutes, and the lanes
behind it died in their own slot rather than running - mirror run 49576186633's job started and completed in the same
second (15:27:57Z), 49575523712 lived 17 s. A queue that makes every lane pay for its wait by being killed protects
nothing. The experiment is the parent's: three lanes leave the queue, everything else stays, and the number that
decides is how many runs of those three succeed in the next twenty minutes.

What must stay: each lane's own workflow-level group, so a lane cannot overlap itself.
"""

import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_OF_THE_QUEUE = ('live-lane-mirror', 'live-goals', 'refresh-news-ticker')


def source(name):
    return open(os.path.join(ROOT, '.github', 'workflows', '%s.yml' % name), encoding='utf-8').read()


def test_the_three_lanes_carry_no_job_level_push_main_group():
    for name in OUT_OF_THE_QUEUE:
        text = source(name)
        assert 'group: push-main' not in text, '%s is still queued behind every other lane' % name


def test_each_lane_keeps_its_own_workflow_level_group():
    for name in OUT_OF_THE_QUEUE:
        text = source(name)
        head = text.split('\njobs:', 1)[0]
        assert re.search(r'^concurrency:', head, re.M), '%s lost the group that stops it overlapping itself' % name
        # Owner 2026-12-16 17:00 (parent): live-lane-mirror is cut when a newer run enters its group, because a
        # queued run held it for 20 minutes and 5 of its runs had been queued since 2026-12-07. The other lanes keep
        # `false`: they are not the lane that publishes a whole file from a fresh read and pushes it in one commit.
        want = 'true' if name == 'live-lane-mirror' else 'false'
        assert 'cancel-in-progress: %s' % want in head, (
            '%s should carry cancel-in-progress: %s' % (name, want))


def test_the_rest_of_the_lanes_are_still_in_the_queue():
    """The experiment is three lanes against a baseline: the other lanes must still be queued, or nothing is measured."""
    workflows = os.path.join(ROOT, '.github', 'workflows')
    queued = [f for f in os.listdir(workflows)
              if f.endswith('.yml') and 'group: push-main' in open(os.path.join(workflows, f), encoding='utf-8').read()]
    assert len(queued) >= 8, 'only %d workflows still share the queue: %s' % (len(queued), sorted(queued))
