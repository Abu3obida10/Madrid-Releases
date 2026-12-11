"""A row keyed before the kickoff was known is a stale snapshot, and dropping it is a record.

`match_scorers.json` carried the same fixture twice: `2026-12-10|NA|ys:101752|ys:101745`, a live snapshot read
before the clock was known, with no score and five goal entries; and `2026-12-10|18:00|ys:101752|ys:101745`, the
centre's key, finished 1-2, with three. One match, two cards.

The merge already collapses duplicates, and it could not see this pair. All three of its joins miss it: the centre
does not list the NA form in its legacy_keys, the stale copy carries a `ys_match_id` the clocked copy does not, and
the slug join includes the kickoff, which is exactly the field the stale copy is missing. Measured on the served
file at fdba8500d: 358 rows, 358 groups.

So the identity learns one narrow rule - same date, same two team ids, one key with NA for the time and another with
a clock - and the merge takes the key from the centre instead of the snapshot. The two chalked-off goals the stale
copy saw are carried over, its key stays in legacy_keys, and the drop is named in
`scorer_rows_dropped_stale_snapshot` with its count, its reason and the fields only that copy carried. A fix that
erases the original is not a fix: the row goes, the sentence beside it stays, and a build that drops nothing today
does not erase the row it dropped yesterday.
"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_scorers as B  # noqa: E402
from feed_gate import validate_feeds as V  # noqa: E402

NA_KEY = '2026-12-10|NA|ys:101752|ys:101745'
CLOCK_KEY = '2026-12-10|18:00|ys:101752|ys:101745'
LONE_NA = '2027-01-08|NA|ys:102049|ys:101745'


def goal(side, minute, name, kind='normal'):
    return {'player_name_ar': name, 'side': side, 'minute': minute, 'added': None, 'type': kind,
            'photo': None, 'assist_ar': None, 'state': 'two_source_agree', 'unverified': False}


def stale_row():
    return {'match_key': NA_KEY, 'match_key_source': 'match_live not_started', 'date': '2026-12-10',
            'kickoff_utc': None, 'competition': 'الدوري المصري', 'home_name_ar': 'غزل المحلة',
            'away_name_ar': 'الأهلي', 'home_slug': 'ys:101752', 'away_slug': 'ys:101745',
            'filgoal_id': None, 'ys_match_id': '5996781', 'final_score': None,
            'scorers_state': 'parsed', 'kickoff_state': 'not_announced',
            'kickoff_reason_ar': 'الوقت المعلن من المصدر مش من أوقات البطولة', 'kickoff_time_unknown': True,
            'match_key_previous': CLOCK_KEY,
            'scorers': [goal('home', 11, 'أحمد حامد شوشة'), goal('away', 15, 'علي محمود'),
                        goal('away', 33, 'محمود صلاح', 'disallowed'), goal('away', 69, 'أحمد سيد زيزو'),
                        goal('away', 89, 'عمر الساعي', 'disallowed')]}


def clocked_row():
    return {'match_key': CLOCK_KEY, 'match_key_source': 'match_center', 'date': '2026-12-10',
            'kickoff_utc': '2026-12-10T18:00:00Z', 'competition': 'الدوري المصري',
            'home_name_ar': 'غزل المحلة', 'away_name_ar': 'الأهلي المصري',
            'home_slug': 'ys:101752', 'away_slug': 'ys:101745', 'filgoal_id': None, 'ys_match_id': None,
            'final_score': [1, 2], 'scorers_state': 'parsed',
            'scorers': [goal('home', 11, 'احمد شوشة'), goal('away', 15, 'علي محمود'),
                        goal('away', 69, 'أحمد سيد زيزو')]}


def lone_na_row():
    return {'match_key': LONE_NA, 'match_key_source': 'match_channels: the record carries this fixture with both '
                                                       'ys team ids',
            'date': '2027-01-08', 'kickoff_utc': None, 'competition': 'كأس الكونفيدرالية',
            'home_name_ar': 'الرجاء الرياضي', 'away_name_ar': 'الأهلي',
            'home_slug': 'ys:102049', 'away_slug': 'ys:101745', 'final_score': None,
            'scorers': [], 'scorers_state': 'parsed', 'kickoff_state': 'not_announced',
            'kickoff_reason_ar': 'كاف نزّل نافذة من غير يوم ولا وقت'}


class TheIdentitySeesThePair(unittest.TestCase):
    def test_a_row_keyed_at_na_is_the_same_fixture_as_the_clocked_one(self):
        groups = B.fixture_identity_groups([stale_row(), clocked_row()])
        self.assertEqual(1, len(groups), 'the NA key and the clocked key are one fixture')
        self.assertEqual({NA_KEY, CLOCK_KEY}, {r['match_key'] for r in groups[0]})

    def test_the_rule_is_narrow_both_keys_have_to_disagree_about_the_time(self):
        # a different away id and no shared match id too, so neither the older slug join nor the ys_match_id join
        # can be the one that answers: the only join left that could merge these is the one this test is about.
        both_na = dict(stale_row(), match_key='2026-12-10|NA|ys:101752|ys:101605', away_slug='ys:101605',
                       ys_match_id=None)
        groups = B.fixture_identity_groups([stale_row(), both_na])
        self.assertEqual(2, len(groups), 'two NA keys for one fixture are not merged by this rule')

    def test_an_na_row_with_no_clocked_twin_is_left_alone(self):
        groups = B.fixture_identity_groups([lone_na_row(), stale_row(), clocked_row()])
        sizes = sorted(len(g) for g in groups)
        self.assertEqual([1, 2], sizes, 'the five legitimately NA fixtures have no clocked copy to meet')


class TheMergeTakesTheKeyFromTheCentre(unittest.TestCase):
    def setUp(self):
        doc = {'rows': [stale_row(), clocked_row()]}
        self.doc, self.merged, self.report = B.merge_duplicate_fixtures(doc, {})

    def test_one_row_survives_on_the_centres_key(self):
        self.assertEqual(1, self.merged)
        self.assertEqual(1, len(self.doc['rows']))
        self.assertEqual(CLOCK_KEY, self.doc['rows'][0]['match_key'])

    def test_the_dropped_key_stays_on_the_row_in_legacy_keys(self):
        self.assertIn(NA_KEY, self.doc['rows'][0].get('legacy_keys') or [],
                      'a reader that looks the row up by the old key must still find it')

    def test_the_chalked_off_goals_the_stale_copy_saw_are_carried_over(self):
        row = self.doc['rows'][0]
        self.assertEqual(5, len(row['scorers']), 'three that count and the two the stale copy saw chalked off')
        self.assertEqual(2, sum(1 for g in row['scorers'] if g['type'] == 'disallowed'))
        self.assertEqual((1, 2), B._side_counts(row), 'nothing that counts in the score was added')
        self.assertEqual([1, 2], row['final_score'])

    def test_the_drop_is_named_with_its_count_and_its_reason(self):
        self.assertEqual(1, self.report.get('stale_snapshot_dropped'))
        entry = self.report['stale_snapshot'][0]
        self.assertEqual(NA_KEY, entry['match_key'])
        self.assertEqual(CLOCK_KEY, entry['kept_key'])
        self.assertIn('NA in the key', entry['why'])
        self.assertEqual(0, self.report.get('chalked_off_dropped'), 'the collapse lost no chalked-off goal')

    def test_the_fields_only_the_dropped_copy_carried_are_named(self):
        entry = self.report['stale_snapshot'][0]
        fields = entry['fields_only_on_the_dropped_row']
        self.assertIn('ys_match_id', fields, 'the match id only the stale copy carried is named, not silently lost')
        self.assertIn('kickoff_reason_ar', fields)
        self.assertNotIn('scorers', fields, 'the goals the merge carries are not a loss')

    def test_a_lookup_path_moves_onto_the_row_that_survives(self):
        row = self.doc['rows'][0]
        self.assertEqual('5996781', row.get('ys_match_id'),
                         'a reader that looks the page up by the id finds it on the row that is published')
        self.assertEqual(['ys_match_id'], self.report['stale_snapshot'][0]['carried_to_kept_row'])
        self.assertIn('ys_match_id', self.report['stale_snapshot'][0]['fields_only_on_the_dropped_row'],
                      'the row gains the id and the record still says where it came from')

    def test_a_note_about_the_read_does_not_move_onto_the_row(self):
        row = self.doc['rows'][0]
        for f in ('kickoff_state', 'kickoff_reason_ar', 'kickoff_time_unknown', 'match_key_previous'):
            self.assertNotIn(f, row, '%s describes the stale read, not the fixture the row publishes' % f)
        self.assertEqual([], [f for f in self.report['stale_snapshot'][0]['carried_to_kept_row']
                              if f != 'ys_match_id'])


class TheGateNamesTwoKeysForOneMatch(unittest.TestCase):
    def _run(self, rows):
        res = {'errors': [], 'metrics': []}
        V.check_scorer_rows_two_keys_one_match(res, rows, {})
        return res

    def test_two_keys_for_one_fixture_are_named(self):
        res = self._run([(NA_KEY, stale_row()), (CLOCK_KEY, clocked_row())])
        hits = [e for e in res['errors'] if e['check'] == 'scorer_rows_two_keys_one_match']
        self.assertEqual(1, len(hits))
        self.assertEqual(1, hits[0]['count'])
        self.assertIn(NA_KEY, json.dumps(hits[0]['sample']))

    def test_one_row_per_fixture_reads_zero(self):
        res = self._run([(CLOCK_KEY, clocked_row()), (LONE_NA, lone_na_row())])
        self.assertEqual([], [e for e in res['errors'] if e['check'] == 'scorer_rows_two_keys_one_match'])

    def test_the_check_has_a_decided_severity(self):
        self.assertIn('scorer_rows_two_keys_one_match', V.FAILING_CHECKS | V.REPORTING_CHECKS,
                      'a check nobody classified is the silent default this gate refuses')

    def test_the_served_file_reads_zero(self):
        with open(os.path.join(ROOT, 'match_scorers.json'), encoding='utf-8') as fh:
            doc = json.load(fh)
        res = self._run([(r.get('match_key'), r) for r in doc['rows']])
        self.assertEqual([], [e for e in res['errors'] if e['check'] == 'scorer_rows_two_keys_one_match'],
                         'the served file carries one row per fixture')


class TheServedFileKeepsTheRecord(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(ROOT, 'match_scorers.json'), encoding='utf-8') as fh:
            self.doc = json.load(fh)

    def test_the_stale_key_is_not_a_row_any_more(self):
        keys = {r.get('match_key') for r in self.doc['rows']}
        self.assertNotIn(NA_KEY, keys)

    def test_the_row_that_survives_is_the_clocked_one(self):
        row = next(r for r in self.doc['rows'] if r.get('match_key') == CLOCK_KEY)
        self.assertEqual([1, 2], row.get('final_score'))
        self.assertIn(NA_KEY, row.get('legacy_keys') or [])
        self.assertEqual(5, len(row.get('scorers') or []))
        self.assertEqual('5996781', row.get('ys_match_id'), 'the match id the stale copy read is on the row that '
                                                          'is served, not only in the record beside it')

    def test_the_block_names_the_drop_and_counts_what_it_holds(self):
        block = self.doc.get('scorer_rows_dropped_stale_snapshot')
        self.assertIsInstance(block, dict, 'the drop is a record in the file, not a message in a build log')
        self.assertEqual(len(block['rows']), block['count'], 'the count is the length of the list, never a number '
                                                             'typed beside it')
        self.assertEqual(1, block['count'])
        self.assertEqual(NA_KEY, block['rows'][0]['match_key'])
        self.assertEqual(CLOCK_KEY, block['rows'][0]['kept_key'])
        self.assertTrue(block.get('rule'))

    def test_every_row_the_file_still_carries_has_a_key(self):
        for r in self.doc['rows']:
            self.assertTrue(str(r.get('match_key') or '').count('|') == 3, r.get('match_key'))


if __name__ == '__main__':
    unittest.main()
