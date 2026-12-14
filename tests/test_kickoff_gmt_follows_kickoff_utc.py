"""kickoff_gmt is the same fact as kickoff_utc in a second field: it may never disagree with it.

Measured on the 2026-12-14T12:18:50Z centre: 16 of 859 rows carried a kickoff_gmt eleven hours away from their
own kickoff_utc (the Al Ahly row said 09:00 while its kickoff_utc said 18:00Z). This measures the generator rule
that closes it, not the 16 rows.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import build_match_center as bmc  # noqa: E402


def test_gmt_is_taken_from_the_utc_time():
    rows = [
        {'kickoff_utc': '2026-12-14T18:00:00Z', 'kickoff_gmt': '09:00'},
        {'kickoff_utc': '2026-12-12T19:45:00Z', 'kickoff_gmt': '19:45'},
        {'kickoff_utc': None, 'kickoff_gmt': '20:00'},
        {'kickoff_utc': '2026-12-12T16:00:00Z'},
    ]
    fixed = bmc.sync_kickoff_gmt(rows)
    assert fixed == 2, fixed
    assert rows[0]['kickoff_gmt'] == '18:00'
    assert rows[0]['kickoff_gmt_was'] == '09:00'
    assert rows[1]['kickoff_gmt'] == '19:45'
    assert 'kickoff_gmt_was' not in rows[1]
    assert rows[2]['kickoff_gmt'] == '20:00', 'a row with no kickoff_utc is left alone'
    assert rows[3]['kickoff_gmt'] == '16:00'


def test_a_second_pass_changes_nothing():
    rows = [{'kickoff_utc': '2026-12-14T18:00:00Z', 'kickoff_gmt': '18:00'}]
    assert bmc.sync_kickoff_gmt(rows) == 0
    assert bmc.sync_kickoff_gmt(rows) == 0
