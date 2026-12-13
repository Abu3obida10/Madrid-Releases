"""A competition's state is what its last real attempt said, not what an older run left behind.

Parent 2026-12-13: `مباراة ودية` was published `unreachable`, which tells the viewer to wait for a table that no source
has. And the four competitions that answered 200 with a standings block were published `unreachable` too, because the
name that came back was not word for word the name we asked with - so the screen said "not available" about a table we
were holding. Three separate defects, one rule: the state is computed from the last attempt, the type decides before
the attempt, and a state that changes names the state it replaced.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_competition_tables as B  # noqa: E402


class TheTypeDecidesBeforeTheRead(unittest.TestCase):
    def test_a_friendly_has_no_table_and_says_so(self):
        state, reason = B.empty_state_for('مباراة ودية', 'no verified 365 id yet')
        self.assertEqual(state, 'no_table_in_source')
        self.assertIn('ودية', reason)

    def test_a_knockout_cup_has_no_table(self):
        self.assertTrue(B.type_says_no_table('كأس خروج مغلوب'))

    def test_a_league_has_no_type_verdict(self):
        self.assertIsNone(B.type_says_no_table('الدوري الأردني للمحترفين'))
        self.assertIsNone(B.type_says_no_table('دوري أبطال أفريقيا'))

    def test_a_friendly_name_still_reaches_the_state(self):
        # the marker is the word, not the whole name: a friendly recorded with a date beside it is the same type
        self.assertTrue(B.type_says_no_table('مباراة ودية - 2026-12-12'))


class ANameThatDiffersIsARefusalUntilSomeoneRecordsIt(unittest.TestCase):
    """Parent 2026-12-13: a competition published under the wrong name is worse than one published with no rows, so
    resemblance is never enough. The three pairs below look like the same competition and are still refused, because
    nobody has recorded that they are; the moment a pair is in data/competition_name_aliases.json the rows publish."""

    PAIRS = [
        ('الدوري الأردني', 'الدوري الأردني للمحترفين'),
        ('الدوري البلجيكي الدرجة الأولى', 'الدوري البلجيكي'),
        ('دوري الدرجة الأولى التشيكي', 'الدوري التشيكي الدرجة الأولى'),
    ]

    def test_a_resembling_name_is_refused_until_recorded(self):
        for got, expect in self.PAIRS:
            self.assertFalse(B.names_agree(got, expect), '%r vs %r' % (got, expect))

    def test_a_recorded_pair_is_accepted_in_either_direction(self):
        pair = ('الاسم عند المصدر', 'اسمنا')
        B._NAME_ALIASES.add(pair)
        try:
            self.assertTrue(B.names_agree(*pair))
            self.assertTrue(B.names_agree(pair[1], pair[0]))
        finally:
            B._NAME_ALIASES.discard(pair)

    def test_the_same_name_needs_no_record(self):
        self.assertTrue(B.names_agree('الدوري المصري', 'الدوري المصري'))

    def test_two_unrelated_names_stay_a_refusal(self):
        # 365 answered id 561 with 'الدرجة الأولى' - a name with no relation to the Iranian league we asked for.
        self.assertFalse(B.names_agree('الدرجة الأولى', 'الدوري الإيراني'))

    def test_an_empty_name_never_agrees(self):
        self.assertFalse(B.names_agree('', 'الدوري المصري'))
        self.assertFalse(B.names_agree('الدوري المصري', None))


class AChangedStateNamesTheOneItReplaced(unittest.TestCase):
    def test_the_old_state_moves_to_previous_status(self):
        doc = {'competitions': {}}
        B.store_competition(doc, 'x', {'status': 'no_table_in_source'}, {'x': {'status': 'unreachable'}})
        self.assertEqual(doc['competitions']['x']['previous_status'], 'unreachable')

    def test_an_unchanged_state_adds_nothing(self):
        doc = {'competitions': {}}
        B.store_competition(doc, 'x', {'status': 'ok'}, {'x': {'status': 'ok'}})
        self.assertNotIn('previous_status', doc['competitions']['x'])

    def test_a_first_write_adds_nothing(self):
        doc = {'competitions': {}}
        B.store_competition(doc, 'x', {'status': 'ok'}, {})
        self.assertNotIn('previous_status', doc['competitions']['x'])


if __name__ == '__main__':
    unittest.main()


class TheLastTableIsKeptRatherThanBlanked(unittest.TestCase):
    """Parent 2026-12-13: a build that takes a table away because one read came back empty republishes a blank where
    a viewer was reading a table, and the blank cannot say whether the source changed or the read failed."""

    def test_a_lost_table_is_kept_and_dated(self):
        doc = {'updated_at': '2026-12-13T02:00:00Z',
               'competitions': {'د': {'status': 'no_table_in_source', 'tables': [], 'reason': 'none this cycle'}}}
        prev = {'د': {'status': 'league', 'tables': [{'rows': [1, 2]}], 'row_count': 2,
                      'fetched_at': '2026-12-12T22:00:00Z'}}
        kept = B.keep_last_table(doc, prev)
        rec = doc['competitions']['د']
        self.assertEqual(kept, 1)
        self.assertEqual(rec['tables'], [{'rows': [1, 2]}])
        self.assertEqual(rec['row_count'], 2)
        self.assertEqual(rec['stale_since'], '2026-12-12T22:00:00Z')
        self.assertEqual(doc['standings_lost_today'], 1)

    def test_a_table_that_came_back_clears_the_stale_mark(self):
        doc = {'competitions': {'د': {'tables': [{'rows': [3]}], 'stale_since': '2026-12-12T22:00:00Z',
                                              'stale_reason': 'kept'}}}
        B.keep_last_table(doc, {})
        self.assertNotIn('stale_since', doc['competitions']['د'])
        self.assertNotIn('stale_reason', doc['competitions']['د'])
        self.assertEqual(doc['standings_lost_today'], 0)

    def test_a_competition_that_never_had_a_table_is_not_counted(self):
        doc = {'competitions': {'د': {'tables': []}}}
        self.assertEqual(B.keep_last_table(doc, {'د': {'tables': []}}), 0)
        self.assertEqual(doc['standings_lost_today'], 0)
