#!/usr/bin/env python3
"""A row whose `channel_alt` holds the platform label keeps the channel name the card reads.

Owner 2026-12-18 (parent 03:08). Measured on the published centre at 00:43:22Z: three rows carried
`channel_alt: "ثمانية"` beside a correct `channel_ar: "ثمانية 1"` / `"ثمانية 2"`, and the quarantine emptied both
fields - so a row that knew its channel published with none, in `channel_state: announced`, which is the one state
the centre refuses to write.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import centre_row_checks as checks  # noqa: E402
import quarantine_centre_rows as q  # noqa: E402


def _row(**kw):
    row = {'match_key': '2026-12-05|14:40|ys:582739|ys:101911', 'channel_state': 'announced', 'status': 'finished',
           'channel_ar': 'ثمانية 1', 'channel_alt': 'ثمانية'}
    row.update(kw)
    return row


class TheLabelIsTheDefect(unittest.TestCase):
    def test_the_channel_name_survives(self):
        fixed = q._fill_the_field(_row(), [{'test': checks.PLATFORM_LABEL, 'match_key': 'k'}], {}, set())
        self.assertEqual('ثمانية 1', fixed['channel_ar'])
        self.assertIsNone(fixed['channel_alt'])
        self.assertEqual([], checks.row_failures_of(fixed, {}, set()))

    def test_a_latin_channel_name_still_leaves_the_arabic_field(self):
        fixed = q._fill_the_field(_row(channel_ar='Eleven Sports 1', channel_alt=None),
                                  [{'test': checks.LATIN_CHANNEL, 'match_key': 'k'}], {}, set())
        self.assertIsNone(fixed['channel_ar'])
        self.assertEqual('Eleven Sports 1', fixed['channel_name_unresolved'])


if __name__ == '__main__':
    unittest.main()
