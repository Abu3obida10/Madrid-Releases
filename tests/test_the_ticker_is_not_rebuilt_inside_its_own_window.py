"""A ticker run that arrives inside the ten-minute window exits without building or publishing.

Owner 2026-12-15 (parent 14:18 Cairo). Measured the hour before 12:15Z: 39 runs, 21 cancelled, 9 success, 7 failure,
and every one of them triggered by a completed live-lane-mirror run - the mirror completes every 60-90 seconds while
the cron has not fired in sixteen hours. The trigger cannot go (it is the only one working), so the run has to be
cheap when the file is fresh: the target is one real build every ten minutes, close to 6 runs an hour.
"""
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))

import news_ticker_due as gate  # noqa: E402

NOW = __import__('datetime').datetime(2026, 12, 15, 12, 15, 0)


def test_a_file_younger_than_the_gate_is_not_due():
    doc = {'updated_at': '2026-12-15T12:08:00Z'}
    is_due, age = gate.due(doc, 10, now=NOW)
    assert is_due is False
    assert round(age, 1) == 7.0


def test_a_file_older_than_the_gate_is_due():
    doc = {'updated_at': '2026-12-15T12:00:00Z'}
    is_due, age = gate.due(doc, 10, now=NOW)
    assert is_due is True
    assert round(age, 1) == 15.0


def test_exactly_the_gate_is_due():
    assert gate.due({'updated_at': '2026-12-15T12:05:00Z'}, 10, now=NOW)[0] is True


def test_a_file_that_cannot_be_measured_is_due():
    assert gate.due({}, 10, now=NOW)[0] is True
    assert gate.due({'updated_at': 'yesterday'}, 10, now=NOW)[0] is True
    assert gate.due(None, 10, now=NOW)[0] is True


def test_it_writes_the_step_output(tmp_path):
    news = tmp_path / 'news.json'
    # Owner 2026-12-16 (parent): a fixture with an absolute date that asserts "fresh" is a test that goes red
    # on a calendar day nobody touched. It was 2026-12-15T12:10:00Z and 26 hours later the gate was right and the
    # fixture was wrong. The date is now three minutes before now.
    three_minutes_ago = dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=3)
    news.write_text(json.dumps({'updated_at': three_minutes_ago.strftime('%Y-%m-%dT%H:%M:%SZ')}))
    out = tmp_path / 'out.txt'
    rc = gate.main(['--file', str(news), '--min-age-minutes', '10', '--output', str(out)])
    assert rc == 0
    assert out.read_text().strip() == 'due=false'


def test_an_unreadable_file_is_due_and_still_exits_zero(tmp_path):
    out = tmp_path / 'out.txt'
    rc = gate.main(['--file', str(tmp_path / 'missing.json'), '--min-age-minutes', '10', '--output', str(out)])
    assert rc == 0
    assert out.read_text().strip() == 'due=true'
