#!/usr/bin/env python3
"""The projection carries every field the card reads, and refuses to write a row that does not.

Four times this file dropped a field the app reads off the route it serves, and each time the screen showed the loss
before anyone found it in code: the team names (2026-12-16 09:52), twenty-one fields down to twelve (10:37),
`goals_state` (11:03), and `channel_state` - which turned every reason for an empty channel into one word, "مش معروف",
on 471 of 880 rows (2026-12-17 11:15). The list of fields is now written down once in `CARD_FIELDS`, and the builder
stops when its own row does not carry all of them.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_center_slim as slim  # noqa: E402


class T(unittest.TestCase):
    def test_the_row_carries_every_field_the_card_reads(self):
        row = slim._row({'match_key': 'k', 'score': {'home': 1, 'away': 0}})
        self.assertEqual([f for f in slim.CARD_FIELDS if f not in row], [])

    def test_the_channel_state_is_copied_and_not_invented(self):
        self.assertIn('channel_state', slim._row({'channel_state': 'not_listed'}))
        self.assertIsNone(slim._row({})['channel_state'])

    def test_a_field_the_card_reads_that_the_row_drops_stops_the_build(self):
        row = slim._row({'match_key': 'k'})
        row.pop('channel_state')
        with self.assertRaises(SystemExit) as caught:
            slim.assert_card_fields(row)
        self.assertIn('channel_state', str(caught.exception))

    def test_the_written_file_keeps_the_fields_on_every_row(self):
        doc = {'matches': [{'match_key': 'a', 'channel_state': 'announced', 'channel_ar': 'بي إن'},
                           {'match_key': 'b', 'channel_state': 'not_listed'}]}
        out = slim.slim(doc)
        for row in out['matches']:
            self.assertEqual([f for f in slim.CARD_FIELDS if f not in row], [])
        self.assertEqual([r['channel_state'] for r in out['matches']], ['announced', 'not_listed'])

    def test_the_note_names_the_fields_it_carries(self):
        for field in ('channel_state', 'channel_app'):
            self.assertIn(field, slim.NOTE)


if __name__ == '__main__':
    unittest.main()
