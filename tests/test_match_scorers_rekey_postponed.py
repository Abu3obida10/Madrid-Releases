"""A fixture the centre moved takes its key with it, and only when the row carries no goals.

Owner 2026-12-09 (parent): olympiacos x aek sat at 2026-12-05 in this file while the centre carried the same two ys
ids at 2026-12-23 and said postponed. The row named a match that no longer exists, so it could never meet the centre.
A row with goals on it stays where it is: those goals belong to the fixture that was played.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_scorers as B  # noqa: E402

OLD = '2026-12-05|18:00|ys:8638|ys:8563'
NEW = '2026-12-23|18:00|ys:8638|ys:8563'


def centre_file(matches):
    f = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8')
    json.dump({'matches': matches}, f, ensure_ascii=False)
    f.close()
    return f.name


def centre_row(key=NEW, status='postponed'):
    return {'match_key': key, 'status': status, 'kickoff_utc': key[:10] + 'T18:00:00Z'}


def goal():
    return {'player_name_ar': 'لاعب', 'side': 'home', 'minute': 10, 'type': 'normal'}


class PostponedRekey(unittest.TestCase):

    def test_a_moved_fixture_with_no_goals_moves_onto_the_centre_key(self):
        p = centre_file([centre_row()])
        doc = {'rows': [{'match_key': OLD, 'date': '2026-12-05', 'kickoff_utc': '2026-12-05T18:00:00Z',
                         'scorers': [], 'scorers_state': 'parsed'}]}
        st = B.rekey_postponed_from_centre(doc, centre_path=p)
        row = doc['rows'][0]
        self.assertEqual(st, {'rekeyed': 1, 'kept_with_goals': 0})
        self.assertEqual(row['match_key'], NEW)
        self.assertEqual(row['match_key_previous'], OLD)
        self.assertIn(OLD, row['legacy_keys'])
        self.assertEqual(row['kickoff_utc'], '2026-12-23T18:00:00Z')
        self.assertEqual(row['date'], '2026-12-23')

    def test_a_row_that_carries_goals_stays_where_it_is(self):
        p = centre_file([centre_row()])
        doc = {'rows': [{'match_key': OLD, 'scorers': [goal()], 'scorers_state': 'parsed'}]}
        st = B.rekey_postponed_from_centre(doc, centre_path=p)
        self.assertEqual(st, {'rekeyed': 0, 'kept_with_goals': 1})
        self.assertEqual(doc['rows'][0]['match_key'], OLD)

    def test_two_centre_rows_on_the_same_pair_are_not_a_proof(self):
        p = centre_file([centre_row(), centre_row(key='2027-02-01|18:00|ys:8638|ys:8563')])
        doc = {'rows': [{'match_key': OLD, 'scorers': [], 'scorers_state': 'parsed'}]}
        self.assertEqual(B.rekey_postponed_from_centre(doc, centre_path=p)['rekeyed'], 0)
        self.assertEqual(doc['rows'][0]['match_key'], OLD)

    def test_a_centre_row_that_is_not_postponed_changes_nothing(self):
        p = centre_file([centre_row(status='finished')])
        doc = {'rows': [{'match_key': OLD, 'scorers': [], 'scorers_state': 'parsed'}]}
        self.assertEqual(B.rekey_postponed_from_centre(doc, centre_path=p)['rekeyed'], 0)

    def test_a_target_key_already_in_the_file_is_not_duplicated(self):
        p = centre_file([centre_row()])
        doc = {'rows': [{'match_key': OLD, 'scorers': [], 'scorers_state': 'parsed'},
                        {'match_key': NEW, 'scorers': [], 'scorers_state': 'parsed'}]}
        self.assertEqual(B.rekey_postponed_from_centre(doc, centre_path=p)['rekeyed'], 0)

    def test_the_legs_of_a_two_legged_tie_are_not_confused(self):
        # same two ids, reversed order: that is the other leg, and it must not move this row
        p = centre_file([centre_row(key='2026-12-23|18:00|ys:8563|ys:8638')])
        doc = {'rows': [{'match_key': OLD, 'scorers': [], 'scorers_state': 'parsed'}]}
        self.assertEqual(B.rekey_postponed_from_centre(doc, centre_path=p)['rekeyed'], 0)


if __name__ == '__main__':
    unittest.main()
