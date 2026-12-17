"""A marker that outlived its policy comes off the row, and the row says why.

Owner 2026-12-17 (parent 10:22 Cairo): 226 of 443 `match_h2h.json` rows carried `value_source_banned_host:
www.fotmob.com` while `publish_guard.BANNED_HOSTS` had been empty since 856fc1eb1. The marker is the row's record of
a policy that no longer exists, and while it stays the row reads as "this value may not be restated".
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts'))

import publish_guard  # noqa: E402
import unblock_the_values_a_retired_policy_marked as U  # noqa: E402


class ARetiredBanComesOffTheRow(unittest.TestCase):
    def test_a_row_the_policy_no_longer_bans_is_unblocked(self):
        doc = {'fixtures': [{'match_key': 'k', 'value_source_banned_host': 'www.fotmob.com',
                             'value_source_banned_was': {'was': '/match/5749768', 'host_removed': True}}]}
        touched, hosts = U.unblock(doc, now='2026-12-17T08:00:00Z')
        row = doc['fixtures'][0]
        self.assertEqual(touched, 1)
        self.assertEqual(hosts, {'www.fotmob.com': 1})
        self.assertEqual(row['source_url'], 'https://www.fotmob.com/match/5749768')
        self.assertNotIn('value_source_banned_host', row)
        self.assertNotIn('value_source_banned_was', row)
        self.assertEqual(row['unblocked_at'], '2026-12-17T08:00:00Z')
        self.assertEqual(row['unblocked_reason'], U.REASON)

    def test_a_row_the_policy_still_bans_is_left_alone(self):
        old = publish_guard.BANNED_HOSTS
        publish_guard.BANNED_HOSTS = ('still-banned.invalid',)
        try:
            doc = {'fixtures': [{'match_key': 'k', 'value_source_banned_host': 'still-banned.invalid',
                                 'value_source_banned_was': {'was': '/x'}}]}
            touched, hosts = U.unblock(doc)
            self.assertEqual(touched, 0)
            self.assertEqual(hosts, {})
            self.assertEqual(doc['fixtures'][0]['value_source_banned_host'], 'still-banned.invalid')
        finally:
            publish_guard.BANNED_HOSTS = old

    def test_a_row_with_no_marker_is_not_touched(self):
        doc = {'fixtures': [{'match_key': 'k', 'source_url': 'https://www.fotmob.com/match/1'}]}
        touched, hosts = U.unblock(doc)
        self.assertEqual((touched, hosts), (0, {}))
        self.assertNotIn('unblocked_at', doc['fixtures'][0])

    def test_an_existing_source_url_is_not_overwritten(self):
        doc = {'fixtures': [{'match_key': 'k', 'source_url': 'https://elsewhere.example/x',
                             'value_source_banned_host': 'www.fotmob.com',
                             'value_source_banned_was': {'was': '/match/1'}}]}
        U.unblock(doc)
        self.assertEqual(doc['fixtures'][0]['source_url'], 'https://elsewhere.example/x')


if __name__ == '__main__':
    unittest.main()
