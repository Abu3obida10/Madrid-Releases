"""A finished row whose page answered 404 is read again, up to three attempts, and then says so by name.

Owner 2026-12-19 (parent 20:21 EET): "أعِد قراية صف finished اللي فشل. الفشل مش قرار نهائي - ده محاولة." Measured that
evening: of the 26 rows in match_stats.json saying `http 404`, 23 ids answer 200 today and their pages carry the
numbers, 2 ids are genuinely wrong, 1 row has no id. A row that failed once was closed forever.
"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
import build_match_stats as S


def row(reason, attempts=None):
    old = {'stats_absent': {'state': 'finished', 'reason': reason}}
    if attempts is not None:
        old['read_attempts'] = attempts
    return old


def test_a_row_refused_with_a_404_gets_another_try():
    assert S.a_404_gets_another_try(row('http 404')) is True


def test_a_row_refused_by_the_named_reader_reason_gets_another_try():
    assert S.a_404_gets_another_try(row('fotmob_rejected_the_read: http 404 on https://x')) is True


def test_a_row_that_already_used_its_three_attempts_does_not():
    assert S.a_404_gets_another_try(row('http 404', attempts=3)) is False
    assert S.a_404_gets_another_try(row('http 404', attempts=2)) is True


def test_a_row_with_another_reason_is_left_alone():
    assert S.a_404_gets_another_try(row('the match is finished and neither source carries stats')) is False
    assert S.a_404_gets_another_try({}) is False


def test_the_ceiling_state_has_a_written_reason():
    assert 'stats_unreadable_after_3' in S.EMPTY_STATS_REASON
    assert 'three separate attempts' in S.EMPTY_STATS_REASON['stats_unreadable_after_3']
