"""A lane whose only way to be started is a cron stops for good the day the cron stops.

Owner 2026-12-16 (parent 23:39 EET). `match_channels.json` sat 101 minutes old against a 60-minute ceiling: the
cron in its workflow (`5,35 * * * *`) fired zero times between 19:53Z and 23:39Z, and `match-channels-file` was not
in the worker's `DSP_PLAN`, so the dispatch machinery that starts the other eight lanes never asked for it.

These tests hold the script that adds the three missing lanes, so the change is a thing the repo can repeat rather
than a hand edit somebody has to remember. They test `apply` - the payload itself is only changed at a deploy.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import give_every_published_file_a_dispatch_path as patch  # noqa: E402

PLAN = ("const DSP_PLAN=[{wf:'live-lane-mirror',every:900},{wf:'refresh-centre',every:1080},"
        "{wf:'refresh-stats',every:300},{wf:'refresh-match-details',every:1860},{wf:'live-goals',every:300},"
        "{wf:'refresh-commentators',every:3600},{wf:'refresh-match-scorers',every:7200},"
        "{wf:'refresh-logo-column',every:21600}]")


def test_the_three_lanes_are_added():
    out = patch.apply(PLAN)
    for lane in ("match-channels-file", "refresh-news-ticker", "refresh-channels-frequencies"):
        assert "{wf:'%s'" % lane in out, lane


def test_each_lane_is_asked_for_at_its_files_ceiling():
    """`match_channels.json` may reach one hour, so its lane is asked for at 3600 s, not sooner and not later."""
    out = patch.apply(PLAN)
    assert "{wf:'match-channels-file',every:3600}" in out
    assert "{wf:'refresh-news-ticker',every:3600}" in out
    assert "{wf:'refresh-channels-frequencies',every:28800}" in out


def test_the_plan_is_not_doubled_when_the_patch_runs_twice():
    once = patch.apply(PLAN)
    assert patch.apply(once) == once


def test_a_payload_without_the_plan_tail_is_refused():
    try:
        patch.apply('const DSP_PLAN=[]')
    except SystemExit:
        return
    raise AssertionError('the patch accepted a payload with no plan to extend')
