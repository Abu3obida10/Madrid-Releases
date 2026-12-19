"""A lane that stopped running itself gets dispatched once per window, and never on top of a live run.

Owner 2026-12-19: refresh-channels-30 had 100 of 100 sampled runs on workflow_dispatch back to 2026-12-16 - cron
written, state active, never once on the cron. The decision is one function so it can be held here.
"""
import datetime, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
import dispatch_the_lanes_that_never_run as D

NOW = datetime.datetime(2026, 12, 19, 20, 0, 0)


def run(created, status='completed'):
    return {'created_at': created, 'status': status}


def test_a_lane_past_its_window_is_dispatched():
    go, why = D.decide([run('2026-12-19T19:00:00Z')], NOW, 45)
    assert go is True
    assert '60 min old' in why


def test_a_lane_inside_its_window_is_skipped():
    go, why = D.decide([run('2026-12-19T19:30:00Z')], NOW, 45)
    assert go is False
    assert 'inside its 45 min window' in why


def test_a_lane_with_a_run_in_progress_is_never_dispatched():
    go, why = D.decide([run('2026-12-19T19:55:00Z', 'in_progress'), run('2026-12-19T19:00:00Z')], NOW, 45)
    assert go is False, 'cancel-in-progress means a second dispatch kills the run already working'
    assert 'already in_progress' in why


def test_a_lane_with_no_history_is_dispatched_and_says_so():
    go, why = D.decide([], NOW, 45)
    assert go is True and 'never started' in why


def test_the_window_is_per_lane_not_one_number():
    runs = [run('2026-12-19T19:30:00Z')]
    assert D.decide(runs, NOW, 45)[0] is False
    assert D.decide(runs, NOW, 20)[0] is True


def test_the_lane_list_names_the_ones_measured_stopped():
    names = [w for w, _ in D.LANES]
    for w in ('refresh-channels-30.yml', 'refresh-centre.yml', 'refresh-stats.yml', 'live-lane-mirror.yml',
              'kickoff-map.yml'):
        assert w in names
    assert all(isinstance(m, int) and m > 0 for _, m in D.LANES)
