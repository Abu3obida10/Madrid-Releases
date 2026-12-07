"""The commentator field holds a person, or nothing.

Owner 2026-12-07: the served centre read «StarzPlay» as the commentator beside the channel «ستارزبلاي» on
ميلان v بارما, and 18 rows carried commentator_state "unknown". The value survived every rebuild because a row
only ever took a commentator into an empty field, so a wrong one was never looked at again. These tests pin the
two rules: a channel name is not a person, and a placeholder is not a state.
"""
import importlib.util
import json
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

_spec = importlib.util.spec_from_file_location('build_match_center', os.path.join(ROOT, 'scripts',
                                                                                 'build_match_center.py'))
bmc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bmc)


class CommentatorIsAPerson(unittest.TestCase):
    def test_a_channel_name_in_the_commentator_field_is_replaced_by_the_source_name(self):
        rec = {'match_key': '2026-12-06|19:45|ys:8564|ys:10167', 'channel_ar': 'ستارزبلاي',
               'commentator_ar': 'StarzPlay', 'commentator_state': None}
        ch = {'channel': 'StarzPlay', 'commentator_ar': 'فارس عوض', 'commentator_state': 'announced',
              'broadcasts': [{'platform': 'StarzPlay', 'channel': 'StarzPlay', 'commentator_ar': 'فارس عوض'}]}
        bmc.apply_channels(rec, ch)
        self.assertEqual(rec['commentator_ar'], 'فارس عوض', 'the channel name was served as the commentator')
        self.assertEqual(rec['commentator_ar_previous'], 'StarzPlay',
                         'the value it replaced has to stay on the row')

    def test_a_placeholder_state_becomes_null(self):
        rec = {'match_key': 'x', 'commentator_ar': None, 'commentator_state': 'unknown'}
        bmc.apply_channels(rec, {'commentator_state': 'unknown'})
        self.assertIsNone(rec['commentator_state'], 'a placeholder is not a state')

    def test_a_placeholder_is_not_kept_as_the_value_it_replaced(self):
        # Owner 2026-12-07 (parent): recording "unknown" under commentator_state_previous put the placeholder back
        # into a rendered field one key over, and the feed gate failed the whole centre on 18 rows for it. A
        # placeholder is not a value the row replaced, so there is nothing to keep.
        rec = {'match_key': 'x', 'commentator_ar': None, 'commentator_state': 'unknown',
               'commentator_state_previous': 'unknown'}
        bmc.apply_channels(rec, {'commentator_state': 'unknown'})
        self.assertIsNone(rec['commentator_state'])
        self.assertNotIn('commentator_state_previous', rec,
                         'the placeholder was kept as the value it replaced')


class ServedCentreCarriesNoPlaceholder(unittest.TestCase):
    def setUp(self):
        self.rows = json.load(open(os.path.join(ROOT, 'match_center.json'), encoding='utf-8'))['matches']

    def test_no_row_serves_a_placeholder_commentator_state(self):
        bad = [(r.get('match_key'), r.get('commentator_state')) for r in self.rows
               if str(r.get('commentator_state') or '').strip().lower() in bmc.PLACEHOLDER_STATES]
        self.assertEqual(bad, [], 'placeholder states on the served card: %s' % bad[:3])

    def test_no_row_serves_its_own_channel_as_the_commentator(self):
        bad = [(r.get('match_key'), r.get('commentator_ar')) for r in self.rows
               if r.get('commentator_ar') and r.get('channel_ar')
               and bmc.norm_channel(r['commentator_ar']) == bmc.norm_channel(r['channel_ar'])]
        self.assertEqual(bad, [], 'a channel served as a commentator: %s' % bad[:3])


if __name__ == '__main__':
    unittest.main()
