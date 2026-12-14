"""A club written one way in Arabic and another in Latin needs both halves of the table.

2026-12-14 (parent 21:45 Cairo): the Pyramids x Bank El Ahly row carried covered_by.365scores
'not_mapped_or_not_live' and coverage 'score_only' because the 365 side spells the club National Bank.
The additions file could only carry name_ar, and the crosswalk matches on names_latin - so the alias
could not be written in the half of the table the 365 matcher reads.
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_canon  # noqa: E402


def _teams():
    return {'ys:687954': {'cid': 'ys:687954', 'names_ar': ['البنك الأهلي'], 'names_latin': ['Bank El Ahly'],
                          'fotmob_ids': [], 'source': 'team_crests.json'}}


def test_a_latin_name_is_added_to_an_existing_row(tmp_path):
    doc = {'additions': [{'cid': 'ys:687954', 'name_latin': 'National Bank', 'source': 'test'}]}
    p = tmp_path / 'adds.json'
    p.write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')
    teams = _teams()
    added, created = build_canon.apply_alias_additions(teams, path=str(p))
    assert created == 0
    assert added == 1
    assert 'National Bank' in teams['ys:687954']['names_latin']
    assert teams['ys:687954']['names_ar'] == ['البنك الأهلي'], 'the Arabic half is untouched'


def test_the_same_latin_name_is_not_added_twice():
    teams = _teams()
    teams['ys:687954']['names_latin'].append('National Bank')
    added, created = build_canon.apply_alias_additions(teams)
    assert teams['ys:687954']['names_latin'].count('National Bank') == 1


def test_the_shipped_additions_file_carries_the_national_bank_alias():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    doc = json.load(open(os.path.join(root, 'data', 'canon_alias_additions.json'), encoding='utf-8'))
    rows = [a for a in doc['additions'] if a.get('cid') == 'ys:687954']
    assert rows, 'the Bank El Ahly row must carry its Latin alias'
    assert any(a.get('name_latin') == 'National Bank' for a in rows)
    assert all(a.get('source') for a in rows), 'every addition says where it came from'
