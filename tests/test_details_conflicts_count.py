"""counts.conflicts describes the rows the index publishes, and nothing else.

A row can be built and then dropped from the index (a fixture with no previous row and nothing read for it), and a
total accumulated while the rows are built counts those entries too. The number published is the sum over the rows
the file carries, and what it leaves outside is published beside it as `conflicts_dropped` rather than folded in.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_details_feed as B


class PublishedConflicts(unittest.TestCase):
    def test_sums_the_rows_in_the_index(self):
        rows = {'a': {'conflicts': 2}, 'b': {'conflicts': 0}, 'c': {'conflicts': 1}}
        self.assertEqual(3, B.published_conflicts(rows))

    def test_a_row_that_never_reaches_the_index_is_not_counted(self):
        built = {'a': {'conflicts': 1}, 'dropped': {'conflicts': 4}}
        published = {k: v for k, v in built.items() if k != 'dropped'}
        self.assertEqual(1, B.published_conflicts(published))
        self.assertEqual(5, sum(int(r['conflicts']) for r in built.values()))

    def test_rows_with_no_conflict_key_count_zero(self):
        self.assertEqual(0, B.published_conflicts({'a': {}, 'b': {'conflicts': None}}))

    def test_an_empty_index_is_zero(self):
        self.assertEqual(0, B.published_conflicts({}))
        self.assertEqual(0, B.published_conflicts(None))


if __name__ == '__main__':
    unittest.main()


# ==============================================================================================================
# folded in from test_details_counts_and_index_token.py (2026-12-10): counts read after the write loop, index token.
# The index's counts are read after the last writer of a row's `has`, and a dropped block states why on the row.
#
# 2026-12-10 (owner): the served index said `counts.goals` 383 while 371 rows carried `has.goals: true`. The count was
# taken before the write loop, and `drop_goals_that_contradict_the_score` clears `has.goals` inside that loop on every
# row whose list contradicts its score - twelve rows on the served file. The same guard left
# `has.goals: false` beside `absent.goals: null` on a row whose document said `goals_fewer_than_score`: the token was
# written on the document only.
# ==============================================================================================================

CNT_KEY = '2026-12-09|16:00|ys:102122|ys:102153'
KEY2 = '2026-12-09|20:00|ys:9825|ys:8633'


def cnt_goal(minute, team, player):
    return {'minute': minute, 'team': team, 'player_ar': player, 'type': 'goal', 'state': 'confirmed',
            'source_urls': [{'url': 'https://example.invalid/match', 'read_at_utc': '2026-12-09T22:55:22Z'}]}


def cnt_doc(score_home, score_away, goals, **kw):
    doc = {'match_key': CNT_KEY,
           'score': {'home': score_home, 'away': score_away},
           'goals': goals,
           'goals_witness': {'state': 'none', 'rule': 'kept anyway'}}
    doc.update(kw)
    return doc


def cnt_row(mk, has_goals):
    return {'match_key': mk, 'has': {'venue': True, 'goals': has_goals}, 'has_city': False, 'probed': True,
            'absent': {}}


class CountsAreReadAfterTheWriteLoop(unittest.TestCase):
    def test_a_block_the_guard_drops_stops_being_counted(self):
        rows = {CNT_KEY: cnt_row(CNT_KEY, True), KEY2: cnt_row(KEY2, True)}
        before = B.has_counts(rows)
        self.assertEqual(before['goals'], 2)
        # the guard runs in the write loop, after the count was first taken
        B.drop_goals_that_contradict_the_score(cnt_doc(2, 1, [cnt_goal(21, 'home', 'بنتيكي')]), None, rows[CNT_KEY])
        after = B.has_counts(rows)
        self.assertEqual(after['goals'], 1)
        self.assertEqual(after['venue'], 2)

    def test_a_stopped_row_without_the_keys_does_not_crash_the_count(self):
        rows = {CNT_KEY: {'has': {'goals': True}}}
        counts = B.has_counts(rows)
        self.assertEqual(counts['goals'], 1)
        self.assertEqual(counts['city'], 0)
        self.assertEqual(counts['probed'], 0)


class TheRowSaysWhyItHasNoGoalList(unittest.TestCase):
    def test_the_token_lands_on_the_index_row_too(self):
        row = cnt_row(CNT_KEY, True)
        B.drop_goals_that_contradict_the_score(cnt_doc(2, 1, [cnt_goal(21, 'home', 'بنتيكي')]), None, row)
        self.assertFalse(row['has']['goals'])
        self.assertEqual(row['absent']['goals'], 'goals_fewer_than_score')

    def test_a_row_that_adds_up_keeps_its_list_and_gets_no_token(self):
        row = cnt_row(CNT_KEY, True)
        doc = cnt_doc(1, 0, [cnt_goal(21, 'home', 'بنتيكي')])
        out = B.drop_goals_that_contradict_the_score(doc, None, row)
        self.assertEqual(len(out['goals']), 1)
        self.assertTrue(row['has']['goals'])
        self.assertNotIn('goals', row['absent'])

    def test_more_goals_than_the_score_is_the_other_token(self):
        row = cnt_row(CNT_KEY, True)
        B.drop_goals_that_contradict_the_score(cnt_doc(1, 0, [cnt_goal(21, 'home', 'أ'), cnt_goal(50, 'home', 'ب')]),
                                                None, row)
        self.assertEqual(row['absent']['goals'], 'goals_more_than_score')


if __name__ == '__main__':
    unittest.main()
