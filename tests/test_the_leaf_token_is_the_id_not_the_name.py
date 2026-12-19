"""A scorer row is named by player_id, and a name correction is a move - not a lost leaf.

Owner 2026-12-19 (parent 18:00 and 20:48 EET): "مفتاح الورقة لصف الهداف يبقى player_id" / "الترحيل لازم يتقرا من
الاتجاهين". The leaf token was `player_ar` - the very field this repo corrects - so every name fix moved the path and
the guard read it as a lost leaf and refused the push. Measured that evening: competition_scorers.json and
competition_standings.json stopped publishing, refused with `lost 28 leaf/leaves, 0 declared, 4 undeclared`.
"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
import declared_drops as D


def doc(name, pid, goals=3):
    return {'competitions': {'دوري': {'scorers': [{'player_ar': name, 'player_id': pid, 'goals': goals}]}}}


def test_the_token_is_the_id():
    path = [p for p in D.leaves(doc('صلاح', 7))]
    assert all('player_ar=' not in p or 'player_id=' in p for p in path)
    assert any('player_id=7' in p for p in path)


def test_a_corrected_name_is_a_move_not_a_loss():
    verdict = D.check('competition_scorers.json', doc('اسم غلط', 7), doc('الاسم الصح', 7), manifest={'entries': []})
    assert verdict['lost'] == 0, verdict['undeclared']
    assert verdict['refused'] is False
    assert verdict['migrated'], 'the move is counted, not swallowed'


def test_a_row_that_really_left_is_still_a_loss():
    # a replaced row keeps the count per (owner, field) and is a change, not a drop - the rule this file already
    # states. A row that leaves and is not replaced takes leaves with it, and that is what must still be refused.
    new = {'competitions': {'دوري': {'scorers': []}}}
    verdict = D.check('competition_scorers.json', doc('صلاح', 7), new, manifest={'entries': []})
    assert verdict['lost'] > 0
    assert verdict['refused'] is True


def test_the_migration_count_is_printed():
    verdict = D.check('competition_scorers.json', doc('اسم غلط', 7), doc('الاسم الصح', 7), manifest={'entries': []})
    assert any('migrated' in line for line in D.describe(verdict))
