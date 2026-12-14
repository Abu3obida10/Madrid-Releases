"""A label correction on two named registry lines, applied by the one writer of the file.

2026-12-14 (parent 13:41 Cairo): the audit put «تردد إضافي على قمر تاني» on every non-primary line, which is false on
a line sitting on the SAME position as the primary (`mbcaction` 11553.9 V at 7.3W beside 11559 V, `thmanyah1`
12016.2 V at 26.0E). The correction is a `registry_ops` block in a match-channels-patch/1 file, and these tests pin
the three things that make it safe: the named line is found by frequency AND position, a line the file does not
carry is reported instead of invented, and a second run changes nothing.
"""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))


def load():
    spec = importlib.util.spec_from_file_location(
        'afp', os.path.join(ROOT, 'scripts', 'apply_frequencies_patch.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


A = load()

LABEL = 'تردد تاني على نفس القمر — بيتشال من الشاشة، السطر الأساسي هو اللي بيتعرض'


def registry():
    return {
        'channels': [
            {'channel_id': 'mbcaction', 'satellites': [
                {'frequency': 11559.0, 'position': '7.3W', 'role': 'primary', 'label_ar': None},
                {'frequency': 11553.9, 'position': '7.3W', 'role': 'other_position_extra',
                 'label_ar': 'تردد إضافي على قمر تاني'}]},
            {'channel_id': 'thmanyah1', 'satellites': [
                {'frequency': 12016.2, 'position': '26.0E', 'role': 'other_position_extra',
                 'label_ar': 'تردد إضافي على قمر تاني'}]},
        ]}


def patch():
    return {'schema': 'match-channels-patch/1', 'registry_ops': [
        {'channel_id': 'mbcaction', 'ops': [{'list': 'satellites', 'frequency': 11553.9, 'position': '7.3W',
                                             'set': {'role': 'same_position_extra', 'label_ar': LABEL}}]},
        {'channel_id': 'thmanyah1', 'ops': [{'list': 'satellites', 'frequency': 12016.2, 'position': '26.0E',
                                             'set': {'role': 'same_position_extra', 'label_ar': LABEL}}]},
    ]}


def by_id(doc):
    return {c['channel_id']: c for c in doc['channels']}


class RegistryOps(unittest.TestCase):
    def test_the_two_named_lines_take_the_new_role_and_label(self):
        doc = registry()
        res = A.apply_registry_ops(by_id(doc), patch()['registry_ops'])
        self.assertEqual(res['changed'], 4, res['notes'])
        self.assertEqual(res['problems'], [])
        mbc = doc['channels'][0]['satellites'][1]
        self.assertEqual(mbc['role'], 'same_position_extra')
        self.assertEqual(mbc['label_ar'], LABEL)
        self.assertEqual(doc['channels'][1]['satellites'][0]['role'], 'same_position_extra')

    def test_the_primary_line_on_the_same_position_is_not_touched(self):
        doc = registry()
        A.apply_registry_ops(by_id(doc), patch()['registry_ops'])
        primary = doc['channels'][0]['satellites'][0]
        self.assertEqual(primary['role'], 'primary')
        self.assertIsNone(primary['label_ar'])

    def test_a_line_the_file_does_not_carry_is_reported_and_nothing_is_invented(self):
        doc = registry()
        ops = [{'channel_id': 'mbcaction', 'ops': [{'list': 'satellites', 'frequency': 11553.9,
                                                    'position': '13.0E', 'set': {'role': 'same_position_extra'}}]}]
        before = len(doc['channels'][0]['satellites'])
        res = A.apply_registry_ops(by_id(doc), ops)
        self.assertEqual(res['changed'], 0)
        self.assertEqual(len(doc['channels'][0]['satellites']), before, 'no line is added to carry a patch')
        self.assertTrue(res['problems'], 'a miss says so')
        self.assertIn('matches 0 line(s)', res['problems'][0])

    def test_a_channel_the_file_does_not_carry_is_reported(self):
        res = A.apply_registry_ops(by_id(registry()),
                                   [{'channel_id': 'nope', 'ops': [{'list': 'satellites', 'frequency': 1,
                                                                    'position': 'X', 'set': {}}]}])
        self.assertEqual(res['missing_channels'], ['nope'])
        self.assertEqual(res['changed'], 0)

    def test_the_second_run_changes_nothing(self):
        doc = registry()
        A.apply_registry_ops(by_id(doc), patch()['registry_ops'])
        again = A.apply_registry_ops(by_id(doc), patch()['registry_ops'])
        self.assertEqual(again['changed'], 0, 'a patch applied twice is the same content')


if __name__ == '__main__':
    unittest.main(verbosity=2)
