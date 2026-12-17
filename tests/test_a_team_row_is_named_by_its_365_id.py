"""A team row is named by `id_365`, and the unnameable count cannot exceed the list.

Owner 2026-12-17 (parent 08:19 EET). refresh-match-details #637 refused every push with
`data/team_results_365.json (rows:teams): 284 of 239 row(s) carry none of ...` - the count was taken over the union
of the base and local keys, so it could exceed the list, and no row in that file answered to any identity field.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))
import guard_content_not_lost as g  # noqa: E402


def test_a_row_carrying_only_id_365_is_named():
    assert g.row_identity({'id_365': 5001234, 'team_ar': 'الأهلي'}, 0) != 'row#0'


def test_the_unnameable_count_never_exceeds_the_list():
    rows = [{'game_ids': [1], 'team_ar': 'a'}, {'game_ids': [2], 'team_ar': 'b'}]
    index = {('row#%d' % i): r for i, r in enumerate(rows)}
    unnamed, _fields = g.unnamed_of(index)
    assert unnamed == len(rows), unnamed
    assert unnamed <= len(rows)
