"""A lane's cadence is written with the measurement that justifies it, and nothing else in the plan moves.

The mirror was dispatched every 300 s and its runs still died: run 4069 lived 315 s and was cancelled, run 4065
finished `failure` after 389 s, and the longest successful run measured 739 s. This tool refuses a cadence faster
than the floor it is handed, so a rebuild cannot quietly restore one.
"""

import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import set_a_lane_cadence as C  # noqa: E402

SRC = (
    "const BUILD='x';\n"
    "const DSP_PLAN=[{wf:'live-lane-mirror',every:300},{wf:'refresh-centre',every:900},"
    "{wf:'refresh-stats',every:300},{wf:'live-goals',every:300}];\n"
    "export default {};\n"
)


def test_one_lane_moves_and_the_others_do_not():
    out = C.set_cadence(SRC, 'live-lane-mirror', 900, floor_s=739)
    assert C.lanes(out) == [('live-lane-mirror', 900), ('refresh-centre', 900), ('refresh-stats', 300), ('live-goals', 300)]
    assert out.replace("every:900},{wf:'refresh-centre'", "every:300},{wf:'refresh-centre'") == SRC


def test_a_cadence_faster_than_the_measured_run_is_refused():
    with pytest.raises(SystemExit) as e:
        C.set_cadence(SRC, 'live-lane-mirror', 300, floor_s=739)
    assert 'faster than its own longest measured run (739 s)' in str(e.value)


def test_an_unknown_lane_is_refused_by_name():
    with pytest.raises(SystemExit) as e:
        C.set_cadence(SRC, 'refresh-nowhere', 300)
    assert 'no lane' in str(e.value)


def test_a_payload_without_a_plan_is_refused():
    with pytest.raises(SystemExit):
        C.lanes("const BUILD='x';\n")


def test_the_committed_payload_dispatches_the_mirror_no_faster_than_it_runs():
    """The artifact, not a fixture: 739 s is the longest mirror run that finished without being cancelled."""
    path = os.path.join(ROOT, 'worker', 'madrid-live.deployed')
    if not os.path.exists(path):
        pytest.skip('no committed payload in this tree')
    plan = dict(C.lanes(open(path, encoding='utf-8').read()))
    assert plan['live-lane-mirror'] * 60 >= 739, 'live-lane-mirror is dispatched every %d s, faster than a 739 s run' % plan['live-lane-mirror']
