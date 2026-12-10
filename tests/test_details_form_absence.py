#!/usr/bin/env python3
"""Every published row that is short a form block says so, and says which side.

The reason was written only when the whole block was missing, so a row whose form
came for one side and not the other published with an empty half and no `absent.form` at all. Measured on the
published tree at 9bbe56fc: 117 rows had form for one side only and none of them said why, while all 439 rows
missing the whole block did. A reader could not tell a data gap from a branch nobody covers.

These assertions pin the three states of a present-but-short block, the three states of a missing block, and the
one acceptance condition the published tree has to meet after the next build: no row short a form block without
`absent.form`.
"""
import glob
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_details_feed as b  # noqa: E402


def rows(*sides):
    """A form block carrying the sides named."""
    return {side: {'last5': [{'opponent': 'x'}]} for side in sides}


class FormAbsenceTest(unittest.TestCase):
    def test_a_row_with_both_sides_says_nothing(self):
        self.assertIsNone(b.form_absence({'form': rows('home', 'away')}, '1', '2', {}))

    def test_a_row_short_the_away_side_says_which_side(self):
        self.assertEqual(b.form_absence({'form': rows('home')}, '1', '2', {}), 'no_block_for_away_side')

    def test_a_row_short_the_home_side_says_which_side(self):
        self.assertEqual(b.form_absence({'form': rows('away')}, '1', '2', {}), 'no_block_for_home_side')

    def test_a_present_block_with_no_side_on_it_is_both_sides(self):
        self.assertEqual(b.form_absence({'form': {'home': {'last5': []}}}, '1', '2', {}),
                         'no_block_for_both_sides')

    def test_a_row_with_no_block_at_all_keeps_the_three_block_states(self):
        self.assertEqual(b.form_absence({}, '', '', {}), 'no_fotmob_team_id')
        self.assertEqual(b.form_absence({}, '1', '2', {}), 'no_team_page')
        self.assertEqual(b.form_absence({}, '1', '2', {'1': {'form': []}}), 'team_page_without_form')

    def test_a_row_with_no_form_key_at_all_is_a_missing_block(self):
        self.assertEqual(b.form_absence({'form': None}, '1', '2', {}), 'no_team_page')


class StaleReasonTest(unittest.TestCase):
    """The pass that drops a reason beside a value must not drop it beside half a value."""

    def test_the_reason_survives_a_block_that_carries_one_side(self):
        doc = {'form': rows('home'), 'absent': {'form': 'no_block_for_away_side'}}
        b.stale_absent_dropped(doc, doc['absent'])
        self.assertEqual(doc['absent'].get('form'), 'no_block_for_away_side')

    def test_the_reason_goes_once_both_sides_carry_one(self):
        doc = {'form': rows('home', 'away'), 'absent': {'form': 'no_block_for_away_side'}}
        b.stale_absent_dropped(doc, doc['absent'])
        self.assertNotIn('form', doc['absent'])
        self.assertEqual((doc.get('absent_dropped') or {}).get('form'), 'no_block_for_away_side')


class PublishedTreeTest(unittest.TestCase):
    """The condition the next build has to meet, checked on whatever tree it runs on."""

    def test_no_published_row_is_short_a_form_block_without_saying_why(self):
        bad = []
        checked = 0
        for path in sorted(glob.glob(os.path.join(ROOT, 'match_details', '*.json'))):
            if path.endswith('index.json'):
                continue
            with open(path, encoding='utf-8') as f:
                doc = json.load(f)
            if not doc.get('match_key'):
                # A file under match_details/ with no fixture key is not a row: it has no sides, no kickoff and no
                # source to be short of, so counting it here would report a missing form block on something that
                # was never a match. The test below names such a file for what it is.
                continue
            form = doc.get('form') or {}
            missing = [side for side in ('home', 'away')
                       if not ((form.get(side) or {}).get('last5'))]
            if not missing:
                continue
            checked += 1
            if not (doc.get('absent') or {}).get('form'):
                bad.append(os.path.basename(path))
        if bad:
            self.fail('%d of %d published rows are short a form block and carry no absent.form, e.g. %s'
                      % (len(bad), checked, ', '.join(bad[:3])))
        self.assertGreater(checked, 0, 'no row was short a form block, so the check proved nothing')

    def test_every_file_under_match_details_is_a_row(self):
        """A file in the published directory carries a fixture key, or it is not a document this feed serves.

        `match_details/m1.json` sat there as `{"built": "match_details"}` - a test fixture's marker - and the
        form-absence check counted it as a row short of a form block, which is how a stray file came to look like a
        data gap. A stray file is named here instead, so it cannot pass for a row either way.
        """
        stray = []
        for path in sorted(glob.glob(os.path.join(ROOT, 'match_details', '*.json'))):
            if path.endswith('index.json'):
                continue
            with open(path, encoding='utf-8') as f:
                doc = json.load(f)
            if not doc.get('match_key'):
                stray.append(os.path.basename(path))
        self.assertEqual([], stray, 'files under match_details/ with no match_key: %s' % ', '.join(stray[:5]))


if __name__ == '__main__':
    unittest.main()
