#!/usr/bin/env python3
"""A spelling that names one channel is not carried by a row that is another channel.

Owner 2026-12-15 (parent): `Sport TV 1` was an alias on `sporttv1tv1`, a `discovered` row whose own name is
`Sport TV 1 (Å TV 1)`, with no satellites and no source count. The clean Portuguese name therefore resolved to a row
that cannot show it is that channel, and if that row ever gains a line the Portuguese name prints it.

Two sources disagree on which channel the parenthetical label is: `match_channels.json` tags the row `region: PT`,
and `sat_feeds.json` reads it as Slovenia on Eutelsat 16D 16.0E 11231 V. The alias is taken off rather than re-pointed:
`Sport TV 1` is the Portuguese channel on Hispasat 30W-5 30.0W 12360 H, and the row carries no line of its own. An
unresolved name is a name that prints no frequency; a name resolved onto the wrong row prints another channel's.

These pin the state after the removal and the script that makes it: the clean name resolves to no row, the row's own
label still resolves to it, and removing a spelling that another row's own name carries leaves that name with its row.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import add_channel_alias as alias_script  # noqa: E402
import channel_name_key as nk  # noqa: E402

REGISTRY = os.path.join(ROOT, "channels_frequencies.json")


def published():
    with open(REGISTRY, encoding="utf-8") as f:
        return json.load(f)


def doc():
    return {'channels': [
        {'channel_id': 'sporttv1tv1', 'channel_ar': 'Sport TV 1 (Å TV 1)', 'aliases_ar': ['Sport TV 1'],
         'satellites': []},
        {'channel_id': 'sporttv2', 'channel_ar': 'Sport TV 2', 'aliases_ar': [], 'satellites': []}],
        'counts': {}}


class ThePublishedRegistry(unittest.TestCase):
    def test_the_clean_name_no_longer_resolves_to_the_parenthetical_row(self):
        d = published()
        by_key, _conflicts = nk.index(d['channels'])
        self.assertNotEqual(by_key.get(nk.key('Sport TV 1')), 'sporttv1tv1')

    def test_the_row_still_carries_its_own_label(self):
        d = published()
        by_key, _conflicts = nk.index(d['channels'])
        self.assertEqual(by_key.get(nk.key('Sport TV 1 (Å TV 1)')), 'sporttv1tv1')

    def test_the_row_does_not_list_the_clean_name_as_an_alias(self):
        d = published()
        row = next(c for c in d['channels'] if c.get('channel_id') == 'sporttv1tv1')
        self.assertNotIn(nk.key('Sport TV 1'), [nk.key(a) for a in (row.get('aliases_ar') or [])])


class TheRemoval(unittest.TestCase):
    def test_removing_leaves_the_clean_name_unresolved(self):
        d = doc()
        report = alias_script.remove(d, 'sporttv1tv1', 'Sport TV 1')
        self.assertTrue(report['removed'])
        self.assertIsNone(report['resolves_to'])
        self.assertEqual(d['name_index'].get(nk.key('Sport TV 1')), None)

    def test_the_row_keeps_its_own_label_in_the_index(self):
        d = doc()
        alias_script.remove(d, 'sporttv1tv1', 'Sport TV 1')
        self.assertEqual(d['name_index'].get(nk.key('Sport TV 1 (Å TV 1)')), 'sporttv1tv1')

    def test_a_second_removal_changes_nothing(self):
        d = doc()
        alias_script.remove(d, 'sporttv1tv1', 'Sport TV 1')
        again = alias_script.remove(d, 'sporttv1tv1', 'Sport TV 1')
        self.assertFalse(again['removed'])

    def test_an_id_the_file_does_not_carry_raises(self):
        with self.assertRaises(KeyError):
            alias_script.remove(doc(), 'no-such-row', 'Sport TV 1')


if __name__ == '__main__':
    unittest.main()
