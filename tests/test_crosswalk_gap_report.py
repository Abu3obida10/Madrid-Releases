#!/usr/bin/env python3
"""The crosswalk is the input the exact id rule runs on, so the gap in it has to be a number.

2026-12-10 04:34 Cairo: `resolve()` in build_expected_lineups.py already tries both ys ids through
ys_365_crosswalk before any name is compared, and accepts a single game carrying that pair even when the kickoff
disagrees. What it cannot do is resolve a side the crosswalk never saw; it falls back to names, and a name the
source spells differently loses the fixture. Measured on 2026-12-09T23:08Z the crosswalk held 392 pairs and only
54 of the 110 fixtures inside the window had both sides resolved - and the file said `carried_from_previous_build`
on all 97 rows with a game id, so nothing in the published data could have shown it.
"""
import datetime as dt
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import crosswalk_gap_report as g  # noqa: E402

NOW = dt.datetime(2026, 12, 10, 2, 0, tzinfo=dt.timezone.utc)


def centre(*rows):
    return {'matches': list(rows)}


def match(key, ko, home, away, comp='ليغا'):
    h, a = key.split('|')[2], key.split('|')[3]
    return {'match_key': key, 'kickoff_utc': ko, 'home_ar': home, 'away_ar': away, 'competition_ar': comp,
            'canon': 'x|%s|%s' % (h, a)}


class Gap(unittest.TestCase):
    def run_report(self, rows, cross, **kw):
        return g.report(centre(*rows), cross, NOW, **kw)

    def test_a_fixture_with_both_sides_resolved_is_not_a_gap(self):
        counts, rows = self.run_report([match('2026-12-10|18:00|ys:1|ys:2', '2026-12-10T18:00:00Z', 'أ', 'ب')],
                                       {'ys:1': '11', 'ys:2': '22'})
        self.assertEqual(counts, {'fixtures': 1, 'both': 1, 'one_side': 0, 'neither': 0, 'missing_sides': 0})
        self.assertEqual(rows, [])

    def test_one_missing_side_is_named_with_its_club_and_competition(self):
        counts, rows = self.run_report(
            [match('2026-12-10|18:00|ys:1|ys:2', '2026-12-10T18:00:00Z', 'إيبيريا', 'ريد ستار بلغراد',
                   'دوري المؤتمر الأوروبي')], {'ys:1': '11'})
        self.assertEqual(counts['one_side'], 1)
        self.assertEqual(counts['missing_sides'], 1)
        self.assertEqual(rows[0]['side'], 'away')
        self.assertEqual(rows[0]['name_ar'], 'ريد ستار بلغراد')
        self.assertEqual(rows[0]['ys_id'], 'ys:2')
        self.assertIs(rows[0]['other_side_resolved'], True)
        self.assertEqual(rows[0]['competition_ar'], 'دوري المؤتمر الأوروبي')

    def test_neither_side_resolved_reports_two_sides(self):
        counts, rows = self.run_report(
            [match('2026-12-10|18:00|ys:1|ys:2', '2026-12-10T18:00:00Z', 'أ', 'ب')], {})
        self.assertEqual(counts['neither'], 1)
        self.assertEqual(counts['missing_sides'], 2)
        self.assertEqual({r['side'] for r in rows}, {'home', 'away'})
        self.assertEqual({r['other_side_resolved'] for r in rows}, {False})

    def test_a_fixture_outside_the_window_is_not_measured(self):
        counts, rows = self.run_report(
            [match('2026-12-20|18:00|ys:1|ys:2', '2026-12-20T18:00:00Z', 'أ', 'ب')], {})
        self.assertEqual(counts['fixtures'], 0)
        self.assertEqual(rows, [])

    def test_the_same_club_twice_is_one_id_and_two_fixtures(self):
        counts, rows = self.run_report(
            [match('2026-12-10|18:00|ys:1|ys:2', '2026-12-10T18:00:00Z', 'ديربي كاونتي', 'ب'),
             match('2026-12-10|20:00|ys:1|ys:3', '2026-12-10T20:00:00Z', 'ديربي كاونتي', 'ج')],
            {'ys:2': '22', 'ys:3': '33'})
        ids = g.missing_ids(rows)
        self.assertEqual(list(ids), ['ys:1'])
        self.assertEqual(ids['ys:1']['fixtures'], 2)
        self.assertEqual(ids['ys:1']['name_ar'], 'ديربي كاونتي')

    def test_the_crosswalk_loader_keeps_only_resolved_pairs(self):
        doc = {'pairs': [{'ys_id': 'ys:1', 'c365': '11'}, {'ys_id': 'ys:2'}, {'ys_id': 'ys:3', 'c365': '33'}]}
        fh = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8')
        json.dump(doc, fh)
        fh.close()
        self.addCleanup(os.unlink, fh.name)
        self.assertEqual(g.crosswalk(fh.name), {'ys:1': '11', 'ys:3': '33'})

    def test_the_report_on_disk_says_what_it_measured(self):
        path = os.path.join(ROOT, 'data', 'crosswalk_gaps.json')
        if not os.path.exists(path):
            self.skipTest('no report written yet')
        with open(path, encoding='utf-8') as f:
            doc = json.load(f)
        self.assertEqual(doc.get('schema'), 'crosswalk-gaps/1')
        self.assertTrue(doc.get('generated_at'))
        self.assertIn('crosswalk', doc.get('measured_from') or '')
        c = doc['counts']
        self.assertEqual(c['fixtures'], c['both'] + c['one_side'] + c['neither'])
        self.assertEqual(c['missing_sides'], c['one_side'] + 2 * c['neither'])


if __name__ == '__main__':
    unittest.main()
