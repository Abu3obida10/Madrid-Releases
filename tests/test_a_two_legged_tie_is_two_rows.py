"""A two-legged tie is two rows, and one key is one row.

Owner 2026-12-15 (parent): Raja vs Al Ahly was one row, `2026-12-20|16:00|ys:101745|ys:102049`, and the return leg
`2027-01-08|17:00|ys:102049|ys:101745` lived only inside its `legacy_keys` - so the centre could never publish the
second leg. The same key was also published twice, one copy with 6 legacy keys and one with 9.

What is pinned here: a tie yields two rows with their own keys, a postponement does not, one key is one row and the
surviving row keeps the union of the legacy lists, and no row's `legacy_keys` is the only place a real fixture
exists.
"""
import copy
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import split_two_legged_ties as S  # noqa: E402

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
CHANNELS = os.path.join(ROOT, 'match_channels.json')


def tie_row():
    return {
        'match_key': '2026-12-20|16:00|ys:101745|ys:102049',
        'date': '2026-12-20',
        'kickoff_gmt': '16:00',
        'kickoff_utc': '2026-12-20T16:00:00Z',
        'competition': 'كأس الكونفيدرالية',
        'home': 'الأهلي المصري',
        'away': 'الرجاء الرياضي',
        'home_slug': 'al-ahly-egypt',
        'away_slug': 'raja-club-athletic',
        'home_crest': 'crest-ahly',
        'away_crest': 'crest-raja',
        'status': 'no-source',
        'channels': None,
        'broadcasts': [],
        'commentator': None,
        'canon': '2026-12-20T16:00:00Z|ys:101745|ys:102049',
        'legacy_keys': [
            '2026-12-20|16:00|al-ahly-egypt|raja-club-athletic',
            '2027-01-08|17:00|raja-club-athletic|al-ahly-egypt',
            '2027-01-08|17:00|ys:102049|ys:101745',
            '2027-01-08|NA|ys:102049|ys:101745',
        ],
    }


class TwoLeggedTie(unittest.TestCase):
    def test_a_two_legged_tie_becomes_two_rows_each_with_its_own_key(self):
        doc = {'matches': [tie_row()]}
        S.apply(doc)
        keys = [r['match_key'] for r in doc['matches']]
        self.assertEqual(keys, ['2026-12-20|16:00|ys:101745|ys:102049',
                                '2027-01-08|17:00|ys:102049|ys:101745'])
        first, second = doc['matches']
        self.assertNotIn('2027-01-08|17:00|ys:102049|ys:101745', first.get('legacy_keys') or [])
        self.assertEqual(first['leg'], 1)
        self.assertEqual(second['leg'], 2)
        self.assertEqual(second['split_from'], first['match_key'])

    def test_the_return_leg_has_the_sides_the_other_way_round(self):
        doc = {'matches': [tie_row()]}
        S.apply(doc)
        second = doc['matches'][1]
        self.assertEqual((second['home'], second['away']), ('الرجاء الرياضي', 'الأهلي المصري'))
        self.assertEqual((second['home_slug'], second['away_slug']), ('raja-club-athletic', 'al-ahly-egypt'))
        self.assertEqual((second['home_crest'], second['away_crest']), ('crest-raja', 'crest-ahly'))
        self.assertEqual(second['kickoff_utc'], '2027-01-08T17:00:00Z')
        self.assertEqual(second['canon'], '2027-01-08T17:00:00Z|ys:102049|ys:101745')

    def test_the_return_leg_claims_no_channel_and_no_read(self):
        doc = {'matches': [tie_row()]}
        S.apply(doc)
        second = doc['matches'][1]
        self.assertEqual(second['status'], 'no-source')
        self.assertIsNone(second['channels'])
        self.assertEqual(second['broadcasts'], [])
        self.assertIsNone(second['commentator'])
        self.assertEqual(second['channel_state'], 'not_yet')
        self.assertIsNone(second['ys_match_id'])
        self.assertIn('legacy_keys', second)  # the leg's other spellings ride along, they are not the leg key

    def test_a_postponement_is_not_a_second_row(self):
        # same two ids in the SAME order, two days later: a rescheduled fixture is one fixture
        row = tie_row()
        row['match_key'] = '2026-12-17|20:00|ys:189689|ys:8633'
        row['home'], row['away'] = 'ريال أفيلا', 'ريال مدريد'
        row['legacy_keys'] = ['2026-12-15|17:00|ys:189689|ys:8633']
        doc = {'matches': [row]}
        report = S.apply(doc)
        self.assertEqual(len(doc['matches']), 1)
        self.assertEqual(doc['matches'][0]['legacy_keys'], ['2026-12-15|17:00|ys:189689|ys:8633'])
        self.assertEqual(report['far_keys_left_alone'],
                         [('2026-12-17|20:00|ys:189689|ys:8633', '2026-12-15|17:00|ys:189689|ys:8633')])

    def test_a_return_leg_that_already_has_a_row_is_linked_not_duplicated(self):
        first = tie_row()
        second = tie_row()
        second['match_key'] = '2027-01-08|17:00|ys:102049|ys:101745'
        second['legacy_keys'] = ['2026-12-20|16:00|ys:101745|ys:102049']
        doc = {'matches': [first, second]}
        S.apply(doc)
        self.assertEqual(len(doc['matches']), 2)
        self.assertEqual(doc['matches'][0]['return_leg_key'], '2027-01-08|17:00|ys:102049|ys:101745')


class OneKeyIsOneRow(unittest.TestCase):
    def test_the_duplicate_key_becomes_one_row_and_keeps_both_legacy_lists(self):
        a = tie_row()
        b = copy.deepcopy(a)
        b['legacy_keys'] = a['legacy_keys'] + ['2026-12-20|16:00|ys:101745|ys:101745']
        b['note'] = 'only the second copy carries this'
        doc = {'matches': [a, b]}
        report = S.apply(doc)
        keys = [r['match_key'] for r in doc['matches']]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(report['duplicate_keys_after'], 0)
        survivor = doc['matches'][0]
        self.assertIn('2026-12-20|16:00|ys:101745|ys:101745', survivor['legacy_keys'])
        self.assertEqual(survivor['note'], 'only the second copy carries this')
        self.assertEqual(survivor['merged_duplicates'][0]['legacy_keys_on_the_copy'], len(b['legacy_keys']))


class ThePublishedFile(unittest.TestCase):
    """The same invariants, run over the file the app reads - after the pass, not before it."""

    def setUp(self):
        self.doc = json.load(open(CHANNELS, encoding='utf-8'))
        S.apply(self.doc)

    def test_no_key_appears_twice(self):
        keys = [r.get('match_key') for r in self.doc['matches']]
        self.assertEqual(len(keys), len(set(keys)))

    def test_no_row_keeps_the_other_legs_key(self):
        rows = self.doc['matches']
        current = {r.get('match_key') for r in rows}
        bad = []
        for r in rows:
            own_day = S.day(r.get('match_key'))
            for lk in (r.get('legacy_keys') or []):
                d = S.day(lk)
                if own_day and d and abs((d - own_day).days) > 1 and S.same_space_reversed(r.get('match_key'), lk):
                    bad.append((r.get('match_key'), lk))
        self.assertEqual(bad, [], 'a return leg is a row, not a legacy key')

    def test_every_far_key_that_names_a_fixture_has_a_row(self):
        # a legacy key promises the same kickoff as the row that carries it. A key that names another date is either
        # another fixture - which must be a row of its own - or a postponement, which is the same fixture in the same
        # side order and stays where it is.
        rows = self.doc['matches']
        current = {r.get('match_key') for r in rows}
        left = []
        for r in rows:
            own_day = S.day(r.get('match_key'))
            for lk in (r.get('legacy_keys') or []):
                d = S.day(lk)
                if own_day and d and abs((d - own_day).days) > 1 and S.is_real_time(S.key_parts(lk)[1]):
                    left.append((r.get('match_key'), lk))
        # what is left is the postponed Real Avila fixture: one row, two spellings of the same retired kickoff, in the
        # same side order - it is one fixture on one row, and this pass does not decide fixtures
        self.assertEqual({x[0] for x in left}, {'2026-12-17|20:00|ys:189689|ys:8633'})
        self.assertEqual(len(left), 2, left)
        for row_key, lk in left:
            self.assertFalse(S.same_space_reversed(row_key, lk))
            self.assertNotIn(lk, current)


if __name__ == '__main__':
    unittest.main()
