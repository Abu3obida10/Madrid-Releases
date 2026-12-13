"""The ban is on the source, not on the fact: a value with no permitted source comes off the card, the row keeps it.

2026-12-12 (parent): "المنع على المصدر، مش على الحقيقة." A value a permitted source can supply is re-sourced and stays.
These fields have no permitted source at all - a club colour and a coach's photo - so they are dropped, and the row
keeps the value with the host that made it unpublishable, the same shape a referee name leaves behind.

Measured on the published tree at f90bcb960: 1,751 coach photos filled, 1,688 of them naming a banned host. The guard
must drop 1,688 and leave the 63 a permitted source supplied - if it drops those too, it is counting the field and not
the source.
"""
import os
import sys
import json
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_match_details_feed as B  # noqa: E402

BANNED = {'source': 'FotMob team page', 'source_url': 'not_permitted_source',
          'value_source_banned_was': 'https://www.fotmob.com/teams/1/overview',
          'value_source_banned_host': 'www.fotmob.com'}


def doc(photo_prov, colour_prov):
    return {'match_key': 'k',
            'coaches': {'home': {'name_ar': 'مدرب', 'photo': 'https://x/p.png',
                                 'provenance': {'photo': dict(photo_prov)}}},
            'teams': {'home': {'name_latin': 'A', 'colour': '#ffffff',
                               'provenance': {'colour': dict(colour_prov)}}}}


class AValueWithNoPermittedSourceComesOff(unittest.TestCase):
    def setUp(self):
        # 2026-12-13 (parent): these cases carry a marker in the document and used to pass on it alone - the
        # marker was read as the policy. With the owner's decision (856fc1eb1) only `publish_guard.BANNED_HOSTS`
        # bans a host, so the ban is set here and each case tests the behaviour its name states: a value whose
        # source is refused comes off, a value a permitted source supplied is left exactly as it is.
        self._banned_hosts = B.publish_guard.BANNED_HOSTS
        B.publish_guard.BANNED_HOSTS = ('fotmob.com',)

    def tearDown(self):
        B.publish_guard.BANNED_HOSTS = self._banned_hosts


    def test_a_banned_colour_is_dropped_and_the_row_keeps_it(self):
        d = doc(BANNED, BANNED)
        got = B.drop_a_value_whose_only_source_is_banned(d)
        self.assertEqual(2, len(got))
        self.assertIsNone(d['teams']['home']['colour'])
        kept = d['teams']['home']['colour_dropped']
        # Owner 2026-12-13 (parent), decision (a): the record of a drop says what was there and not how to reach it.
        # The guard that refuses a forbidden host anywhere in the document is right, and it was tripping on the
        # record that exists to prove the value was removed. The shape is {dropped, reason, ref, at}.
        self.assertEqual('banned_domain', kept['reason'])
        self.assertIs(True, kept['dropped'])
        self.assertIn('at', kept)
        self.assertNotIn('value', kept, 'the record may not carry the value it removed')
        # the colour is not a url, so there is no path to keep: the record says a value was dropped and cannot say
        # where it lived. A photo dropped by the same rule keeps its path with the host cut off.
        self.assertEqual('', kept['ref'])

    def test_a_photo_a_permitted_source_supplied_is_left_exactly_as_it_is(self):
        ok = {'source': 'filgoal match page', 'source_url': 'https://www.filgoal.com/x',
              'read_at_utc': '2026-12-12T00:00:00Z'}
        d = doc(ok, BANNED)
        got = B.drop_a_value_whose_only_source_is_banned(d)
        self.assertEqual(1, len(got), 'only the colour had a banned source')
        self.assertEqual('https://x/p.png', d['coaches']['home']['photo'])
        self.assertNotIn('photo_dropped', d['coaches']['home'])

    def test_a_field_the_owner_did_not_name_is_never_touched(self):
        d = {'teams': {'home': {'name_latin': 'A', 'provenance': {'name_latin': dict(BANNED)}}}}
        self.assertEqual([], B.drop_a_value_whose_only_source_is_banned(d))
        self.assertEqual('A', d['teams']['home']['name_latin'])

    def test_an_empty_value_is_not_a_drop(self):
        d = {'teams': {'home': {'colour': None, 'provenance': {'colour': dict(BANNED)}}}}
        self.assertEqual([], B.drop_a_value_whose_only_source_is_banned(d))


if __name__ == '__main__':
    unittest.main()
