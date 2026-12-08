#!/usr/bin/env python3
"""The display layer is wired into the paths that publish a competition label.

Owner 2026-12-08 (parent): one competition had two names on the screen - the centre published the display name while
one match-details row and its match file still published the raw source string with the pipe in it. The rule lives in
scripts/competition_display.py; these tests pin the paths that have to read it.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_match_details_feed as b  # noqa: E402
import competition_display  # noqa: E402


class DetailsFeedPublishesTheDisplayName(unittest.TestCase):
    def test_the_pipe_label_is_published_as_one_readable_name(self):
        self.assertEqual(b.competition_label('الدوري الإنجليزي | الدرجة الأولى'),
                         'دوري الدرجة الأولى الإنجليزي')

    def test_an_unknown_label_passes_through_untouched(self):
        self.assertEqual(b.competition_label('الدوري المصري'), 'الدوري المصري')

    def test_a_missing_label_stays_missing(self):
        self.assertIsNone(b.competition_label(None))

    def test_the_rule_has_one_owner(self):
        # the feed must not keep a second copy of the map
        self.assertIs(b.competition_label('الدوري الإنجليزي | الدرجة الأولى'),
                      competition_display.display_ar('الدوري الإنجليزي | الدرجة الأولى'))
