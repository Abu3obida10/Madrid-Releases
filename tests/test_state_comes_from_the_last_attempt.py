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


class ANameThatDiffersIsNotANetworkFailure(unittest.TestCase):
    def test_the_four_published_as_unreachable_are_the_same_competition(self):
        pairs = [
            ('الدوري الأردني', 'الدوري الأردني للمحترفين'),
            ('الدوري البلجيكي الدرجة الأولى', 'الدوري البلجيكي'),
            ('دوري الدرجة الأولى التشيكي', 'الدوري التشيكي الدرجة الأولى'),
        ]
        for got, expect in pairs:
            self.assertTrue(B.names_agree(got, expect), '%r vs %r' % (got, expect))

    def test_two_unrelated_names_stay_a_refusal(self):
        # 365 answered id 561 with 'الدرجة الأولى' - a name with no relation to the Iranian league we asked for.
        # Accepting that would publish one competition's table under another's name.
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
