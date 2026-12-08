"""`corroborated` is a claim about sources, so the row has to name them.

Owner 2026-12-08 (parent): "البوابة لازم ترفض أي corroborated مش بيسمّي المصدرين." The word is not a value of
match_center's kickoff_source_kind at all (pinned / own_read / listing_read / conflicted / unrecorded), so the
0-of-1063 reading was true and empty. It lives in kickoff_map.json, which the gate did not read: 173 rows, 65
corroborated, and no rule that the word had to be earned.

Reporting for now, by the parent's ordering: it blocks in its own commit on the first cycle the count is zero.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'feed_gate'))
import validate_feeds as V  # noqa: E402


def row(state, sources, key='2026-12-08|12:15|ys:1|ys:2'):
    return {'match_key': key, 'kickoff_state': state, 'agreeing_sources': sources}


def run(rows, write=True):
    with tempfile.TemporaryDirectory() as d:
        if write:
            json.dump({'rows': len(rows), 'matches': rows}, open(os.path.join(d, 'kickoff_map.json'), 'w'))
        res = V.check_kickoff_map_provenance(d)
    errs = {e['check']: e['count'] for e in (res['errors'] if res else [])}
    warns = {w['check']: w['count'] for w in (res['warnings'] if res else [])}
    return res, errs, warns


class CorroboratedNeedsTwoSources(unittest.TestCase):
    def test_two_sites_is_corroborated(self):
        res, errs, warns = run([row('corroborated', ['filgoal', 'arbkoora'])])
        self.assertEqual(errs, {})
        self.assertEqual(warns, {})
        self.assertEqual(res['records'], 1)
        self.assertEqual(res['complete'], 1)

    def test_one_source_is_not_corroborated(self):
        res, errs, _ = run([row('corroborated', ['arbkoora'])])
        self.assertEqual(errs, {'kickoff_corroborated_one_source': 1})
        self.assertEqual(res['complete'], 0)
        self.assertEqual(len(res['sets']['kickoff_corroborated_one_source']), 1)

    def test_no_source_is_not_corroborated(self):
        _, errs, _ = run([row('corroborated', [])])
        self.assertEqual(errs, {'kickoff_corroborated_one_source': 1})

    def test_two_labels_for_one_site_are_one_source(self):
        # The real labels look like "ysscores (match_live)"; two of those are one reading, not two.
        _, errs, _ = run([row('corroborated', ['ysscores (match_live)', 'ysscores (listing)'])])
        self.assertEqual(errs, {'kickoff_corroborated_one_source': 1})

    def test_the_rule_is_only_about_corroborated_rows(self):
        res, errs, _ = run([row('single_source', ['arbkoora']), row('not_claimable', [], 'k2')])
        self.assertEqual(errs, {})
        self.assertEqual(res['records'], 0)

    def test_a_file_that_does_not_parse_says_it_compared_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            open(os.path.join(d, 'kickoff_map.json'), 'w').write('{not json')
            res = V.check_kickoff_map_provenance(d)
        self.assertEqual({w['check'] for w in res['warnings']}, {'kickoff_map_not_compared'})
        self.assertEqual(res['errors'], [])

    def test_no_file_is_no_result(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(V.check_kickoff_map_provenance(d))

    def test_both_new_rules_report_and_do_not_block(self):
        for check in ('channel_name_not_centre_name', 'kickoff_corroborated_one_source'):
            self.assertIn(check, V.REPORTING_CHECKS)
            self.assertFalse(V.is_blocking(check), check)


if __name__ == '__main__':
    unittest.main()
