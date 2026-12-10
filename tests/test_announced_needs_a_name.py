#!/usr/bin/env python3
"""`announced` needs a name behind it.

03:30 Cairo (parent): six served rows said `commentator_state: announced` with `commentator_ar`
null, and the row's own `commentators` entry said «غير مدرج» - the state contradicted the evidence printed beside
it. The old rule wrote a state only into an empty field, so an `announced` set by an earlier build outlived every
rebuild that had no name for the row: a state nobody re-reads is a claim, not a fact. These tests pin the rule that
replaces it - the state is derived from the name, `announced` is never inherited, and a row whose list was read and
named nobody says `not_listed` instead.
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

# the shape of the six rows: the page listed the channel, and its commentator column said «غير مدرج»
NOT_LISTED_ENTRY = [{'channel_ar': 'beIN Xtra 5', 'commentator_ar': 'غير مدرج'}]


class AnnouncedIsNeverInherited(unittest.TestCase):
    def test_a_carried_announced_with_no_name_becomes_not_listed(self):
        rec = {'match_key': 'k', 'commentator_ar': None, 'commentator_state': 'announced',
               'commentators': NOT_LISTED_ENTRY}
        bmc.apply_channels(rec, {'pairs': [{'channel': 'beIN Xtra 5', 'commentator': None}]})
        self.assertEqual(rec['commentator_state'], 'not_listed',
                         'a row with no name cannot say a commentator was announced')
        self.assertIsNone(rec.get('commentator_ar'))

    def test_a_carried_announced_with_no_read_at_all_becomes_null(self):
        rec = {'match_key': 'k', 'commentator_ar': None, 'commentator_state': 'announced'}
        bmc.apply_channels(rec, {})
        self.assertIsNone(rec['commentator_state'],
                          'nothing was read, so the row states no state rather than a placeholder')

    def test_the_sources_own_state_outranks_the_carried_announced(self):
        rec = {'match_key': 'k', 'commentator_ar': None, 'commentator_state': 'announced'}
        bmc.apply_channels(rec, {'commentator_state': 'not_listed',
                                 'pairs': [{'channel': 'beIN Xtra 5', 'commentator': None}]})
        self.assertEqual(rec['commentator_state'], 'not_listed')

    def test_a_placeholder_name_is_not_a_name(self):
        rec = {'match_key': 'k', 'commentator_ar': 'غير مدرج', 'commentator_state': None,
               'commentators': NOT_LISTED_ENTRY}
        bmc.apply_channels(rec, {'pairs': [{'channel': 'beIN Xtra 5', 'commentator': None}]})
        self.assertNotEqual(rec['commentator_state'], 'announced',
                            '«غير مدرج» is a word for having nothing, not a commentator')


class ANameStillAnnounces(unittest.TestCase):
    def test_a_named_row_is_announced_whatever_it_carried(self):
        rec = {'match_key': 'k', 'commentator_ar': 'بلال علام', 'commentator_state': None}
        bmc.apply_channels(rec, {'pairs': [{'channel': 'أون سبورت', 'commentator': 'بلال علام'}]})
        self.assertEqual(rec['commentator_state'], 'announced')

    def test_a_named_row_keeps_announced_over_a_quieter_source_state(self):
        rec = {'match_key': 'k', 'commentator_ar': 'بلال علام', 'commentator_state': 'not_listed'}
        bmc.apply_channels(rec, {'commentator_state': 'not_listed'})
        self.assertEqual(rec['commentator_state'], 'announced')


class ARealStateIsKept(unittest.TestCase):
    def test_a_state_that_is_not_announced_and_not_a_placeholder_survives(self):
        rec = {'match_key': 'k', 'commentator_ar': None, 'commentator_state': 'no_broadcast_info'}
        bmc.apply_channels(rec, {})
        self.assertEqual(rec['commentator_state'], 'no_broadcast_info')

    def test_not_listed_already_on_the_row_survives_a_rebuild(self):
        rec = {'match_key': 'k', 'commentator_ar': None, 'commentator_state': 'not_listed',
               'commentators': NOT_LISTED_ENTRY}
        bmc.apply_channels(rec, {'pairs': [{'channel': 'beIN Xtra 5', 'commentator': None}]})
        self.assertEqual(rec['commentator_state'], 'not_listed')


if __name__ == '__main__':
    unittest.main()
