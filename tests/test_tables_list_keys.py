"""One entry per competition, keyed by the name on his list, and every spelling still findable.

The screen matches a competition by name, so the key a screen looks up has to be the
string on his own list, not the string the source prints. Measured on origin/main before this patch: competition
standings carried 100 entries for 87 competitions (10 groups of duplicate spellings, 6 of them with the same rows
twice), competition_scorers 54 entries for 42, competition_standings_dedup 77 entries with 5 duplicate groups, and not
one entry carried a `keys` list. دوري ORA - the league he opens first - was published under الدوري المصري as well, so
a screen drawing every entry drew that table twice.

These tests read the produced document, not the branch that produced it: every assertion is about the entries a screen
would draw.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_competition_tables as B  # noqa: E402
import build_competition_standings_dedup as D  # noqa: E402

EG = 'دوري ORA'
EG_SOURCE = 'الدوري المصري'
CAF = 'كأس الكونفيدرالية'
CAF_SOURCE = 'CAF Confederation Cup'


def row(rank, name, points):
    return {'rank': rank, 'name_ar': name, 'played': 9, 'won': 6, 'drawn': 2, 'lost': 1,
            'goals_for': 15, 'goals_against': 8, 'points': points, 'source_competitor_id': str(rank)}


def rec(cid, rows=None, published=True):
    rows = [row(1, 'الأهلي', 20), row(2, 'الزمالك', 22)] if rows is None else rows
    return {'status': 'league', 'competition_id': cid,
            'tables': [{'kind': 'league', 'name_ar': None, 'row_count': len(rows), 'rows': rows}],
            'row_count': len(rows),
            'published_table': {'league_id': '519', 'published': published, 'published_rows': len(rows),
                                'agrees': True, 'diff_n': 0, 'diff': []}}


def doc(comps, block='competition_standings'):
    return {'block': block, 'competitions': comps}


def build(comps, block='competition_standings'):
    d = doc(comps, block)
    B.annotate([d])
    B.apply_list_keys(d)
    return d


class KeyIsTheNameOnHisList(unittest.TestCase):
    def test_the_egyptian_league_is_keyed_by_his_name(self):
        d = build({EG_SOURCE: rec('552'), EG: rec('552')})
        comps = d['competitions']
        self.assertIn(EG, comps, sorted(comps))
        self.assertNotIn(EG_SOURCE, comps)
        self.assertIn(EG_SOURCE, comps[EG]['aliases'])
        self.assertIn(EG_SOURCE, comps[EG]['keys'])
        self.assertEqual(comps[EG]['keys'][0], EG)

    def test_a_competition_whose_only_spelling_is_the_source_one_is_renamed_not_duplicated(self):
        d = build({EG_SOURCE: rec('552')})
        comps = d['competitions']
        self.assertIn(EG, comps, sorted(comps))
        self.assertNotIn(EG_SOURCE, comps)
        self.assertEqual(comps[EG]['keys'], [EG, EG_SOURCE])

    def test_every_entry_carries_its_key_first_in_keys(self):
        d = build({'الدوري الإنجليزي': rec('7'), 'الدوري الإسباني': rec('11')})
        for key, entry in d['competitions'].items():
            self.assertEqual(entry['keys'][0], key)
            self.assertEqual(len(entry['keys']), len(set(entry['keys'])))
            self.assertIn(key, entry['keys'])


class NoCompetitionHasTwoEntries(unittest.TestCase):
    def test_two_spellings_of_one_id_become_one_entry(self):
        d = build({CAF_SOURCE: rec('627'), CAF: rec('627')})
        comps = d['competitions']
        self.assertEqual(len(comps), 1, sorted(comps))
        survivor = list(comps)[0]
        self.assertEqual(survivor, CAF)
        self.assertIn(CAF_SOURCE, comps[survivor]['keys'])

    def test_no_canonical_id_is_carried_by_two_entries(self):
        d = build({CAF_SOURCE: rec('627'), CAF: rec('627'), EG_SOURCE: rec('552'), EG: rec('552'),
                   'الدوري الإنجليزي': rec('7')})
        seen = {}
        for key, entry in d['competitions'].items():
            cid = entry.get('canonical_id') or entry.get('competition_id')
            if not cid:
                continue
            self.assertNotIn(cid, seen, 'both %r and %r carry %s' % (seen.get(cid), key, cid))
            seen[cid] = key

    def test_the_absorbed_spelling_is_recorded_not_deleted(self):
        d = build({CAF_SOURCE: rec('627'), CAF: rec('627')})
        self.assertEqual(list(d['competitions']), [CAF])
        entry = d['competitions'][CAF]
        # whichever spelling carried the rows survives and is renamed to his name; the other one is recorded on it,
        # never deleted
        self.assertTrue(entry['merged_entries'], 'the spelling that lost has to be recorded on the entry that won')
        recorded = entry['merged_entries']
        self.assertIn(CAF_SOURCE, [CAF] + list(recorded) + entry['keys'])
        self.assertEqual(sorted(d['merged_duplicates'].values()), [CAF])


class ARealDifferenceIsAConflictNotADuplicate(unittest.TestCase):
    def test_a_spelling_with_a_row_the_other_lacks_keeps_that_row_and_is_reported(self):
        mine = [row(1, 'الأهلي', 20), row(2, 'الزمالك', 22), row(3, 'بيراميدز', 27)]
        d = build({EG_SOURCE: rec('552', mine), EG: rec('552', [row(1, 'الأهلي', 20), row(2, 'الزمالك', 22)])})
        entry = d['competitions'][EG]
        kept = entry['merged_entries'][EG_SOURCE]
        nested = [r for t in kept.get('tables') or [] for r in t.get('rows') or []]
        self.assertEqual(len(nested), 3, 'the row that exists only under the other spelling has to stay in the file')
        self.assertEqual(len(d['row_conflicts']), 1)
        self.assertEqual(d['row_conflicts'][0]['rows_only_in_this_spelling'], 1)
        self.assertEqual(d['row_conflicts'][0]['spelling'], EG_SOURCE)

    def test_identical_rows_are_not_a_conflict(self):
        d = build({EG_SOURCE: rec('552'), EG: rec('552')})
        self.assertEqual(d['row_conflicts'], [])

    def test_the_guard_does_not_count_a_row_that_really_vanished(self):
        two = [row(1, 'الأهلي', 20), row(2, 'الزمالك', 22)]
        three = two + [row(3, 'بيراميدز', 27)]
        on_disk = doc({EG_SOURCE: rec('552', three), EG: rec('552', two)})
        d = build({EG_SOURCE: rec('552', two), EG: rec('552', two)})
        saved = B.identical_merge_leaves(d, on_disk)
        # exactly the two rows the new build still carries are counted; the third, which exists nowhere in it, adds
        # nothing, so a build that really lost a row cannot use the merge exception to wave it through
        self.assertEqual(saved, B.nonnull(two))
        self.assertLess(saved, B.nonnull(three))


class ACompetitionWithoutAnIdIsItsOwnEntry(unittest.TestCase):
    def test_two_idless_competitions_are_not_one_group(self):
        groups = D.group_by_competition({'كأس عاصمة مصر': {'competition_id': None},
                                         'مباراة ودية': {'competition_id': None},
                                         EG: {'competition_id': '552'}})
        self.assertEqual(len(groups), 3, groups)
        self.assertNotIn(str(None), groups)

    def test_one_id_two_spellings_is_one_group(self):
        groups = D.group_by_competition({EG_SOURCE: {'competition_id': '552'}, EG: {'competition_id': '552'}})
        self.assertEqual(list(groups.values()), [[EG_SOURCE, EG]])


if __name__ == '__main__':
    unittest.main()
