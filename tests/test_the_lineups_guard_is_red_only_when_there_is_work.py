"""The lineups dispatch guard is red only when there is work in the window.

Owner 2026-12-17 (parent 06:58 EET). refresh-centre #3640-#3643 all went red on `last_run_failed` while the record
said `0 kickoff(s) inside 3.0 h`. A guard that is red every cycle in a period with no work makes red meaningless.
"""
import datetime
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))
import guard_lineups_dispatch_result as g  # noqa: E402

NOW = datetime.datetime(2026, 12, 17, 6, 0, 0)


def _record(**kw):
    rec = {'result_checked_at_utc': '2026-12-17T05:59:00Z', 'last_dispatch_result': 'failure',
           'last_run_number': 2545, 'last_run_conclusion': 'failure', 'kickoffs_in_window': 0,
           'window_hours': 3.0, 'last_success_at_utc': None}
    rec.update(kw)
    return rec


def test_a_failed_run_with_no_work_in_the_window_is_not_red():
    ok, code, message = g.judge(_record(kickoffs_in_window=0), {}, NOW)
    assert ok, (code, message)
    assert code == 'no_kickoff_in_window', code


def test_a_failed_run_with_work_in_the_window_is_red():
    ok, code, message = g.judge(_record(kickoffs_in_window=4), {}, NOW)
    assert not ok, (code, message)
    assert code == 'last_run_failed', code


def test_a_record_that_cannot_say_what_came_back_is_still_red():
    ok, code, _ = g.judge(_record(result_checked_at_utc=None, kickoffs_in_window=0), {}, NOW)
    assert not ok, code
    assert code == 'result_not_recorded', code
