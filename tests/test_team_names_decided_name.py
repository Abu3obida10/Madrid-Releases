"""A row that carries its own team id takes the decided name, and only when it is the same word.

Owner 2026-12-11 (parent): 5 published names were identical to the decided name after folding - the decision was
never written, not a different name chosen. The details index is the one file where the row carries its own id, so
the decision reaches it without a crosswalk and without matching a name to a club.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import team_names  # noqa: E402

TABLE = {
    '4681': {'name': 'أيوب سبور', 'method': 'orthography'},
    '8239': {'name': 'النادي الإفريقي', 'method': 'orthography'},
    '10014': {'name': 'نيوكاسل', 'method': 'centre'},
}


def test_orthography_variant_takes_the_decision():
    assert team_names.decided_name('4681', 'أيوبسبور', table=TABLE) == 'أيوب سبور'
    assert team_names.decided_name('8239', 'النادي الأفريقي', table=TABLE) == 'النادي الإفريقي'


def test_a_different_name_is_not_rewritten():
    # a different name is a decision this table took for the card, not a spelling of the table's word
    assert team_names.decided_name('10014', 'نيوكاسل يونايتد', table=TABLE) is None
    assert team_names.decided_name('10014', 'فرنسا تحت 17', table=TABLE) is None


def test_nothing_to_do_is_none_not_an_empty_name():
    assert team_names.decided_name('4681', 'أيوب سبور', table=TABLE) is None
    assert team_names.decided_name('4681', None, table=TABLE) is None
    assert team_names.decided_name('4681', '   ', table=TABLE) is None
    assert team_names.decided_name(None, 'أيوبسبور', table=TABLE) is None
    assert team_names.decided_name('999999', 'أيوبسبور', table=TABLE) is None


def test_the_ys_prefix_on_the_id_does_not_hide_the_decision():
    assert team_names.decided_name('ys:4681', 'أيوبسبور', table=TABLE) == 'أيوب سبور'
