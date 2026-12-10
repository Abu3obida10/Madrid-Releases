#!/usr/bin/env python3
"""A gap state belongs to a row that has a gap.

03:47 Cairo (parent): 17 published rows carried a channel name and a `channel_state` that said no
channel was named («لم يُعلن ناقل هذه المباراة بعد» / «لم يذكر أي مصدر ناقلاً لهذه المباراة»). `label_channel_gaps`
labels only rows WITHOUT a channel, so the state a row carried from the cycle when it had none stayed on it for good
- the same defect as `commentator_state: announced` beside an empty name: a field that describes the row it was on
two builds ago. Ten of those rows also still carried `channel_name_unresolved` beside the Arabic name that answered
it.
"""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

_spec = importlib.util.spec_from_file_location('build_match_center', os.path.join(ROOT, 'scripts',
                                                                                 'build_match_center.py'))
bmc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bmc)

GAP_NOTE = 'لم يُعلن ناقل هذه المباراة بعد، والمسابقة تنشر خانة الناقل'


class AGapStateCannotOutliveTheGap(unittest.TestCase):
    def test_a_row_that_holds_a_channel_loses_the_state_that_says_it_has_none(self):
        rec = {'match_key': 'k', 'channel_ar': 'بي إن سبورت إكسترا 5',
               'channel_state': 'not_published_yet', 'channel_state_note_ar': GAP_NOTE}
        bmc.apply_channels(rec, {})
        self.assertIsNone(rec.get('channel_state'), 'a row with a channel still says no channel was named')
        self.assertNotIn('channel_state_note_ar', rec)

    def test_every_gap_state_is_covered(self):
        for state in bmc.GAP_STATES:
            rec = {'match_key': 'k', 'channel_ar': 'أون سبورت', 'channel_state': state}
            bmc.apply_channels(rec, {})
            self.assertIsNone(rec.get('channel_state'), state)

    def test_a_row_without_a_channel_keeps_its_state(self):
        rec = {'match_key': 'k', 'channel_ar': None, 'channel_state': 'not_published_yet',
               'channel_state_note_ar': GAP_NOTE}
        bmc.apply_channels(rec, {})
        self.assertEqual(rec.get('channel_state'), 'not_published_yet')
        self.assertEqual(rec.get('channel_state_note_ar'), GAP_NOTE)

    def test_the_name_that_was_unresolved_is_retired_once_it_is_resolved(self):
        rec = {'match_key': 'k', 'channel_ar': 'بي إن سبورت إكسترا 5', 'channel_name_unresolved': 'beIN Xtra 5'}
        bmc.apply_channels(rec, {})
        self.assertNotIn('channel_name_unresolved', rec, 'the row still says the name is unresolved')
        self.assertEqual(rec.get('channel_as_listed'), 'beIN Xtra 5', 'the name the source printed is kept')

    def test_a_listed_name_already_on_the_row_is_not_overwritten(self):
        rec = {'match_key': 'k', 'channel_ar': 'بي إن سبورت إكسترا 5', 'channel_name_unresolved': 'beIN Xtra 5',
               'channel_as_listed': 'beIN Xtra 5 HD'}
        bmc.apply_channels(rec, {})
        self.assertEqual(rec.get('channel_as_listed'), 'beIN Xtra 5 HD')
        self.assertNotIn('channel_name_unresolved', rec)


if __name__ == '__main__':
    unittest.main()
