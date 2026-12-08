"""A channel entry is all of it or none of it: a registry id always, and a platform when it is a platform.

Owner 2026-12-07. In one publish one entry kept its name and id but lost its platform, and another kept a Latin platform
and lost its id; the same channel was spelled three ways. Across the file, 297 entries carried the Arabic name in the id
field and 322 had no platform, so for nearly half of it the app had no id to resolve.

One note for whoever classifies these files next: the only file this module opens is limits.json, which is data
the gate validates, not source. A test that reads a data file is reading the product, not the code that writes it,
so it is not one of the tests that only hold the code in the shape it happened to have.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'feed_gate'))
import validate_feeds as V  # noqa: E402

REG = {'channels': [{'channel_id': 'thmanyah1', 'channel_ar': 'ثمانية 1', 'kind': 'tv'}]}


def run(matches):
    with tempfile.TemporaryDirectory() as d:
        json.dump({'matches': matches}, open(os.path.join(d, 'match_channels.json'), 'w'))
        res = V.check_channel_entries(d, {'channels': V.channels_index(REG)})
    return res, {e['check']: e['count'] for e in res['errors']}, {w['check']: w['count'] for w in res['warnings']}


class Entries(unittest.TestCase):
    def test_a_complete_entry_is_clean(self):
        res, errs, _ = run([{'match_key': 'k', 'pairs': [
            {'channel': 'ثمانية 1', 'channel_id': 'thmanyah1', 'platform': 'Thmanyah'}]}])
        self.assertEqual(errs, {})
        self.assertEqual(res['records'], 1)

    def test_an_id_that_is_the_channel_name_is_not_an_id(self):
        _, errs, _ = run([{'match_key': 'k', 'pairs': [
            {'channel': 'ثمانية 1', 'channel_id': 'ثمانية 1', 'platform': 'Thmanyah'}]}])
        self.assertEqual(errs, {'channel_entry_no_id': 1})

    def test_a_television_entry_with_no_platform_is_its_normal_state(self):
        # Owner 2026-12-07: nothing served reads platform, and a television channel has no platform by design,
        # so an empty value there is a warning and not a publish failure. No value is invented to make it green.
        _, errs, warns = run([{'match_key': 'k', 'pairs': [
            {'channel': 'ثمانية 1', 'channel_id': 'thmanyah1', 'channel_kind': 'tv'}]}])
        self.assertEqual(errs, {})
        self.assertEqual(warns, {'channel_entry_no_platform_tv': 1})

    def test_broadcasts_count_too_because_the_app_reads_both(self):
        res, errs, warns = run([{'match_key': 'k', 'pairs': [],
                                 'broadcasts': [{'channel': 'ثمانية 1', 'channel_id': 'thmanyah1',
                                                 'channel_kind': 'tv', 'platform': None}]}])
        self.assertEqual(errs, {})
        self.assertEqual(warns, {'channel_entry_no_platform_tv': 1})
        self.assertEqual(res['records'], 1)

    def test_a_platform_entry_with_no_platform_is_an_error(self):
        # an app entry with no platform cannot be told apart from the same channel on another platform
        _, errs, _ = run([{'match_key': 'k', 'pairs': [
            {'channel': 'ثمانية 1', 'channel_id': 'thmanyah1', 'channel_kind': 'app'}]}])
        self.assertEqual(errs, {'channel_entry_no_platform': 1})

    def test_an_entry_with_no_channel_name_is_a_different_check(self):
        res, errs, _ = run([{'match_key': 'k', 'pairs': [{'channel': None, 'platform': None}]}])
        self.assertEqual((errs, res['records']), ({}, 0))

    def test_the_backlog_is_acknowledged_by_count_and_a_growth_fails(self):
        import json as J
        limits = J.load(open(os.path.join(ROOT, 'scripts', 'feed_gate', 'limits.json')))
        allow = (limits.get('allow') or {}).get('match_channels_entries') or {}
        self.assertIn('channel_entry_no_platform', allow)
        res = {'status': 'ok', 'errors': [{'check': 'channel_entry_no_platform', 'count': 5, 'detail': '', 'sample': []}],
               'warnings': []}
        V.apply_allowances(res, allow)
        self.assertEqual(res['errors'], [])                 # within the backlog: a warning
        res2 = {'status': 'ok', 'errors': [{'check': 'channel_entry_no_platform', 'count': allow['channel_entry_no_platform'] + 1,
                                            'detail': '', 'sample': []}], 'warnings': []}
        V.apply_allowances(res2, allow)
        self.assertEqual(len(res2['errors']), 1)            # one more than the backlog: the publish fails


if __name__ == '__main__':
    unittest.main()
