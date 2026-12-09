"""The scope on a club alias, and the refusal that keeps a non-club out of the table.

Owner 2026-12-09: «إيطاليا تحت 17» is not a club, and a table with no scope is "last one wins" - it holds today only
because nothing conflicts. So the scope is read off the name on the learning path, a pair whose two spellings name
different kinds of entity is refused on load, `same_club` compares the scope as well as the spelling, and
`build_canon` refuses to teach a name whose scope is not a club's - recording the refusal with its scope instead of
closing the row.
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))
import build_canon  # noqa: E402
import club_alias_365 as A  # noqa: E402


def write(doc):
    f = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8')
    json.dump(doc, f, ensure_ascii=False)
    f.close()
    return f.name


def pair(ours, theirs, team_id='ys:1'):
    return {'ours': ours, 'c365': theirs, 'team_id': team_id,
            'evidence': [{'match_key': '2026-12-13|05:00|ys:1|ys:2', 'kickoff_utc': '2026-12-13T05:00:00Z',
                          'c365_id': 9, 'our_opponent': 'كيوتو سانغا'}]}


class Scope(unittest.TestCase):

    def test_a_name_that_says_under_17_is_a_national_team_not_a_club(self):
        self.assertEqual(A.scope_of('إيطاليا تحت 17'), ('national-team', 'under-17'))
        self.assertEqual(A.scope_of('البرازيل تحت 17'), ('national-team', 'under-17'))
        self.assertEqual(A.scope_of('إيطاليا'), ('club', None))
        self.assertEqual(A.scope_of('ماينتس'), ('club', None))

    def test_every_documented_pair_is_a_club(self):
        for p in A.load()['pairs']:
            self.assertEqual(p['scope'], {'entity': 'club', 'age_group': None}, p['ours'])

    def test_a_pair_that_mixes_a_club_and_a_national_team_is_refused_on_load(self):
        t = A.load(write({'pairs': [pair('إيطاليا', 'إيطاليا تحت 17')]}))
        self.assertEqual(t['pairs'], [])
        self.assertIn('different kinds of entity', t['refused'][0]['reason'])

    def test_same_club_compares_the_scope_not_only_the_spelling(self):
        # a table written by hand, bypassing load(): the reader still refuses to merge two different kinds of team
        real = A._LOADED
        A._LOADED = {'pairs': [], 'refused': [], 'generated_at': None, 'map': {
            A.norm('إيطاليا'): {'other': A.norm('إيطاليا تحت 17'), 'name': 'إيطاليا تحت 17', 'team_id': 'x',
                                'entity': 'club', 'age_group': None},
            A.norm('إيطاليا تحت 17'): {'other': A.norm('إيطاليا'), 'name': 'إيطاليا', 'team_id': 'x',
                                       'entity': 'national-team', 'age_group': 'under-17'}}}
        try:
            self.assertFalse(A.same_club('إيطاليا', 'إيطاليا تحت 17'))
            self.assertFalse(A.same_club('إيطاليا تحت 17', 'إيطاليا'))
        finally:
            A._LOADED = real

    def test_the_documented_pair_still_resolves_after_the_scope_check(self):
        self.assertTrue(A.same_club('تشيبا', 'جيف يونايتد إيتشيهارا'))


class Refusal(unittest.TestCase):

    def test_a_national_team_name_is_refused_with_its_age_group(self):
        r = build_canon.alias_refusal('إيطاليا تحت 17', 'ys:1')
        self.assertEqual(r['reason'], 'national_team_under_17')
        self.assertEqual(r['scope'], {'entity': 'national-team', 'age_group': 'under-17'})
        self.assertEqual(r['name'], 'إيطاليا تحت 17')

    def test_a_name_documented_to_another_club_is_refused_and_names_that_club(self):
        # ماينتس is in the table against its own 365 id: teaching it to a different team would put one name on two clubs
        documented = A.entry('ماينتس')
        self.assertTrue(documented.get('team_id'))
        r = build_canon.alias_refusal('ماينتس', 'ys:999999')
        self.assertEqual(r['reason'], 'documented_other_club')
        self.assertEqual(r['documented_team_id'], documented['team_id'])

    def test_a_plain_club_is_not_refused(self):
        self.assertIsNone(build_canon.alias_refusal('ماينتس', A.entry('ماينتس')['team_id']))
        self.assertIsNone(build_canon.alias_refusal('نادي لم يوثّق قط', 'ys:1'))

    def test_the_published_refusal_counts_by_the_reason_the_code_produces(self):
        doc = build_canon.alias_refused_doc([
            {'name': 'أ', 'target': 'ys:1', 'reason': 'national_team_under_17'},
            {'name': 'ب', 'target': 'ys:2', 'reason': 'national_team_under_17'},
            {'name': 'ج', 'target': 'ys:3', 'reason': 'documented_other_club'}])
        self.assertEqual(doc['count'], 3)
        self.assertEqual(doc['by_reason'], {'national_team_under_17': 2, 'documented_other_club': 1})
        self.assertEqual(len(doc['first']), 3)

    def test_an_empty_counter_is_published_as_a_zero_not_as_absent(self):
        self.assertEqual(build_canon.alias_refused_doc([]), {'count': 0, 'by_reason': {}, 'first': []})


if __name__ == '__main__':
    unittest.main()
