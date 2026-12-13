"""The fixtures review's kickoff corrections are applied by the build, not patched into the file.

Owner 2026-12-13 (parent): three FA Cup third-round ties were published at 15:00Z from one read of one ysscores day
listing while 365scores and btolat agree on 12:15Z, 17:15Z and 20:00Z for them. The pipeline holds neither of those
two pages, so the review is the evidence and `pipeline/kickoff_review.json` is where it is written. Rayo Vallecano x
Athletic Bilbao is the case the parent kept deliberately: one other source disagreeing is not two sources agreeing,
and a fixture that has already been played is not made unknown to satisfy a rule.
"""
import importlib.util
import json
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

_spec = importlib.util.spec_from_file_location('build_match_center', os.path.join(ROOT, 'scripts',
                                                                                 'build_match_center.py'))
bmc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bmc)

REVIEW = json.load(open(os.path.join(ROOT, 'pipeline', 'kickoff_review.json'), encoding='utf-8'))


def centre_row(key, kickoff):
    return {'match_key': key, 'date': key[:10], 'canon': '%s|ys:1|ys:2' % kickoff, 'kickoff_utc': kickoff,
            'kickoff_state': 'recorded', 'kickoff_time_unknown': False, 'kickoff_source_kind': 'listing_read',
            'kickoff_sources': [{'kind': 'listing_read', 'url': 'https://www.ysscores.com/ar/match_date_to?x',
                                 'read_at_utc': '2026-12-10T11:30:44Z', 'value_utc': kickoff,
                                 'raw_clock': '09:00 ص'}]}


class TheReviewCorrections(unittest.TestCase):
    def review(self):
        return bmc.load_kickoff_review()

    def test_each_of_the_three_rows_takes_the_time_two_sources_state(self):
        for decision in REVIEW['rows']:
            row = centre_row(decision['match_key'], decision['published_kickoff_utc'])
            rows, recorded, at = self.review()
            changed, _n = bmc.settle_kickoff_against_the_review([row], rows, recorded, at)
            self.assertEqual(changed, 1, '%s x %s kept the listing time' % (decision['home_ar'], decision['away_ar']))
            self.assertEqual(row['kickoff_utc'], decision['corrected_kickoff_utc'])
            self.assertEqual(row['match_key'], decision['new_key'], 'a corrected kickoff re-keys the row')
            self.assertEqual(row['kickoff_replaced_from']['value_utc'], decision['published_kickoff_utc'],
                             'the time we published before has to stay on the row')
            self.assertEqual(len(row['kickoff_replaced_from']['sources']), 2)
            self.assertEqual(row['kickoff_source_count'], 2)
            self.assertEqual(row['kickoff_source_agreement'], 'two_independent_sources')
            self.assertIn(decision['match_key'], row['legacy_keys'])

    def test_a_second_build_changes_nothing(self):
        rows, recorded, at = self.review()
        for decision in REVIEW['rows']:
            row = centre_row(decision['match_key'], decision['published_kickoff_utc'])
            bmc.settle_kickoff_against_the_review([row], rows, recorded, at)
            self.assertEqual(bmc.settle_kickoff_against_the_review([row], rows, recorded, at)[0], 0,
                             'the second build applied the correction again')

    def test_the_row_the_review_did_not_apply_keeps_its_time_and_records_the_alternative(self):
        alt = REVIEW['recorded_only_not_applied'][0]
        row = centre_row(alt['match_key'], alt['published_kickoff_utc'])
        rows, recorded, at = self.review()
        changed, recorded_n = bmc.settle_kickoff_against_the_review([row], rows, recorded, at)
        self.assertEqual(changed, 0, 'a row the review did not apply was changed anyway')
        self.assertEqual(recorded_n, 1)
        self.assertEqual(row['kickoff_utc'], alt['published_kickoff_utc'],
                         'one other source disagreeing is not two sources agreeing')
        self.assertEqual(row['kickoff_alternative']['value_utc'], alt['alternative_kickoff_utc'])
        self.assertEqual(len(row['kickoff_alternative']['sources']), 1)
        self.assertFalse(row.get('kickoff_time_unknown'))

    def test_a_row_the_review_does_not_name_is_not_touched(self):
        row = centre_row('2027-01-09|15:00|ys:1|ys:2', '2027-01-09T15:00:00Z')
        before = json.dumps(row, sort_keys=True, ensure_ascii=False)
        rows, recorded, at = self.review()
        bmc.settle_kickoff_against_the_review([row], rows, recorded, at)
        self.assertEqual(json.dumps(row, sort_keys=True, ensure_ascii=False), before,
                         'a row nobody reviewed was changed')

    def test_the_review_names_exactly_three_corrections_and_one_recorded_alternative(self):
        self.assertEqual(len(REVIEW['rows']), 3)
        self.assertEqual(len(REVIEW['recorded_only_not_applied']), 1)
        for d in REVIEW['rows']:
            self.assertEqual(len(d['independent_sources']), 2, 'a correction needs two independent hosts')
            self.assertNotEqual(d['corrected_kickoff_utc'], d['published_kickoff_utc'])


if __name__ == '__main__':
    unittest.main()
