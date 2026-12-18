#!/usr/bin/env python3
"""A value dropped under a rule the owner cancelled is read back, not deleted.

Owner 2026-12-18 (parent 15:48 Cairo): «حذف السجل مش إصلاح. السجل `colour_dropped` معناه إن اللون اتشال. لو شيلنا
السجل، اللون مش هيرجع — هيبقى متشال من غير سبب مكتوب.» Measured on `origin/main` at 00e51a0 across 1,375 documents:
474 `<field>_dropped` records say `reason: banned_domain` and 162 more say no reason at all, while
`publish_guard.BANNED_HOSTS` is `()` - the owner's decision of 2026-12-13.

The three things these tests pin:
  * the record carries enough to put the value back without a network read - the team page in `provenance.source_url`
    and the colour in `club_profile/index.json`, the path in `ref` and the images host for a photo;
  * a record that cannot be put back keeps its place and says so, because a field that is missing with no reason is
    worse than a field that is missing with the wrong one;
  * the guard counts the word `banned_domain` where it is actually written - as a `reason` VALUE - and does not count
    `policy_changed_source_allowed`, which is a true sentence about today.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import guard_no_marker_for_a_rule_that_is_gone as G  # noqa: E402
import publish_guard  # noqa: E402
import restore_a_drop_the_policy_no_longer_justifies as R  # noqa: E402


def _drop(field, reason='banned_domain', team=867280, ref=''):
    record = {'dropped': True, 'ref': ref, 'at': '2026-12-13T02:33:46Z',
              'named_by': 'club_profile/index.json (FotMob team page)',
              'provenance': {'source': 'club_profile/index.json (FotMob team page)',
                             'source_url': 'https://www.fotmob.com/teams/%d/overview' % team,
                             'read_at_utc': '2026-12-08T04:33:00Z'}}
    if reason is not None:
        record['reason'] = reason
    return record


def _doc():
    return {'match_key': '2026-11-29|01:30|ys:867280|ys:1427963',
            'teams': {'home': {'colour': None, 'colour_dropped': _drop('colour')}},
            'coaches': {'home': {'photo': None, 'photo_dropped': _drop(
                'photo', ref='/image_resources/playerimages/1840494.png')}}}


COLOURS = {'867280': '#000000'}


class AValueComesBack(unittest.TestCase):
    def test_the_colour_is_read_back_from_the_team_page_the_record_names(self):
        doc = _doc()
        counts = R.restore(doc, COLOURS)
        self.assertEqual(counts['colour'], 1)
        self.assertEqual(doc['teams']['home']['colour'], '#000000')
        self.assertNotIn('colour_dropped', doc['teams']['home'],
                         'the value is there, so a record saying it was removed would be the same lie backwards')

    def test_the_photo_comes_back_from_the_path_the_record_kept(self):
        doc = _doc()
        counts = R.restore(doc, COLOURS)
        self.assertEqual(counts['photo'], 1)
        self.assertEqual(doc['coaches']['home']['photo'],
                         'https://images.fotmob.com/image_resources/playerimages/1840494.png')
        self.assertNotIn('photo_dropped', doc['coaches']['home'])

    def test_a_team_the_profile_does_not_carry_keeps_its_record_and_says_why(self):
        doc = {'teams': {'away': {'colour': None, 'colour_dropped': _drop('colour', team=999999)}}}
        counts = R.restore(doc, COLOURS)
        self.assertEqual(counts['failed'], 1)
        record = doc['teams']['away']['colour_dropped']
        self.assertEqual(record['reason'], R.REASON_A_CANCELLED_RULE)
        self.assertEqual(record['restore'], 'failed')
        self.assertIn('999999', record['restore_note'], 'the note names what was missing')
        self.assertIsNone(doc['teams']['away']['colour'])

    def test_a_record_with_no_reason_gets_one_and_is_counted(self):
        doc = {'teams': {'home': {'colour': None, 'colour_dropped': _drop('colour', reason=None)}}}
        counts = R.restore(doc, COLOURS)
        self.assertEqual(counts['unrecorded'], 1)
        self.assertEqual(doc['teams']['home']['colour'], '#000000', 'and it is still put back when it can be')


class TheGuardCountsTheWordAndNotOnlyTheKey(unittest.TestCase):
    def test_banned_domain_as_a_value_is_a_marker(self):
        doc = _doc()
        found = G.markers(doc)
        self.assertEqual(len(found.get('banned_domain', [])), 2,
                         'the word is in `reason`, which the old walk never asked for')

    def test_a_failed_restore_is_counted_and_is_not_a_marker(self):
        doc = {'teams': {'away': {'colour': None, 'colour_dropped': _drop('colour', team=999999)}}}
        R.restore(doc, COLOURS)
        self.assertEqual(G.markers(doc), {}, 'policy_changed_source_allowed is true today, not a cancelled rule')
        self.assertEqual(G.records_that_could_not_be_put_back(doc), 1)

    def test_a_record_with_no_reason_is_counted_on_its_own_line(self):
        doc = {'teams': {'home': {'colour': None, 'colour_dropped': _drop('colour', reason=None)}}}
        self.assertEqual(G.records_without_a_reason(doc), 1)
        self.assertEqual(G.markers(doc), {}, 'a missing reason is a different defect from a marker that lies')


if __name__ == '__main__':
    unittest.main()
