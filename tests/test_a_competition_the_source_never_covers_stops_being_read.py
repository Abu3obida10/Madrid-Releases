"""A competition the source has never published an XI for is declared, not read every cycle.

Owner 2026-12-15 (parent 14:25 Cairo). Measured on the published `expected_lineups.json`: 44 of the 70 `none` rows
sit in five competitions with no XI on any fixture, and the 365 page for a finished Egyptian-league match
(`gameId=4804782`, سموحة × الزمالك) answers with `lineups: []`. One row of that competition had been read 159 times.
"""
import datetime
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))

import build_expected_lineups as el  # noqa: E402

NOW = datetime.datetime(2026, 12, 15, 12, 0, 0)


def _row(comp, state='none', reads=3, checked='2026-12-15T09:00:00+00:00'):
    return {'competition_ar': comp, 'state': state, 'checks_without_xi': reads, 'checked_at': checked,
            'checks_without_xi_since': '2026-12-11T15:06:04+00:00', 'match_key': comp + '|' + str(reads)}


def test_a_competition_with_no_xi_on_any_fixture_is_declared_zero_yield():
    prev = [_row('الدوري المصري'), _row('الدوري المصري'), _row('الدوري المصري')]
    zy = el.zero_yield_competitions(prev)
    assert 'الدوري المصري' in zy
    ev = zy['الدوري المصري']
    assert ev['fixtures'] == 3 and ev['with_xi'] == 0 and ev['reads'] == 9
    assert ev['reread_every_hours'] == el.ZERO_YIELD_REREAD_HOURS


def test_one_xi_clears_the_verdict_by_itself():
    prev = [_row('الدوري المصري'), _row('الدوري المصري', state='both', reads=0)]
    assert 'الدوري المصري' not in el.zero_yield_competitions(prev)


def test_a_fixture_read_only_once_does_not_convict_the_competition():
    prev = [_row('الدوري المصري', reads=4), _row('الدوري المصري', reads=1)]
    assert 'الدوري المصري' not in el.zero_yield_competitions(prev)


def test_one_fixture_alone_is_not_a_verdict():
    assert 'الدوري المصري' not in el.zero_yield_competitions([_row('الدوري المصري', reads=9)])


def test_a_competition_that_works_is_never_declared():
    prev = [_row('دوري المؤتمر الأوروبي', state='both', reads=0), _row('دوري المؤتمر الأوروبي', state='both', reads=0)]
    assert 'دوري المؤتمر الأوروبي' not in el.zero_yield_competitions(prev)


def test_the_six_hour_clock_holds_a_read_back_and_then_allows_it():
    fresh = {'checked_at': '2026-12-15T09:00:00+00:00'}          # 3 h before NOW
    stale = {'checked_at': '2026-12-15T03:00:00+00:00'}          # 9 h before NOW
    assert el.zero_yield_due(fresh, NOW) is False
    assert el.zero_yield_due(stale, NOW) is True
    assert el.zero_yield_due({}, NOW) is True, 'a row with no readable read time is always due'


def test_exactly_six_hours_is_not_yet_due():
    assert el.zero_yield_due({'checked_at': '2026-12-15T06:00:00+00:00'}, NOW) is False
