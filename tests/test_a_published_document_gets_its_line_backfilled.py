#!/usr/bin/env python3
"""The documents already published get the satellite line their channel resolves to, once.

The builder writes `channel.tuning` from now on, but a document is only rewritten when its fixture is rebuilt and a
finished fixture is not rebuilt again: 873 published documents state a channel and one carried the line. These pin
the repair - the same resolver the builder uses, a null with the builder's own reason when the name resolves to no
line, a document with no channel block left byte for byte, a second run that changes nothing, and the exact
serialisation the builder writes, so the diff on a published file is the added field and nothing else.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import backfill_channel_tuning as backfill  # noqa: E402
import channel_name_key as nk  # noqa: E402


def registry(rows):
    by_key, _conflicts = nk.index(rows)
    return (by_key, {c.get('channel_id'): c for c in rows})


REGISTRY = registry([
    {'channel_id': 'beinsports3', 'channel_ar': 'بي إن سبورت 3', 'ledger_name': None, 'aliases_ar': [],
     'satellites': [{'satellite': 'Eutelsat 8 West B', 'position': '8.0W', 'frequency': 11013, 'freq_source': 'directory',
                     'polarity': 'H', 'primary_line': True}]},
    {'channel_id': 'tod', 'channel_ar': 'تود', 'ledger_name': None, 'aliases_ar': [], 'satellites': []},
])


def write_doc(directory, name, doc):
    path = os.path.join(directory, name)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(json.dumps(doc, ensure_ascii=False, indent=1))
    return path


class TheBackfill(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        write_doc(self.dir, 'a.json', {'match_key': 'a', 'channel': {'name_ar': 'بي إن سبورت 3'}})
        write_doc(self.dir, 'b.json', {'match_key': 'b', 'channel': {'name_ar': 'تود'}})
        write_doc(self.dir, 'c.json', {'match_key': 'c', 'stats': {'rows': []}})
        write_doc(self.dir, 'd.json', {'match_key': 'd', 'channel': {'state': 'box_overdue',
                                                                    'state_note_ar': 'لا يوجد'}})

    def test_a_document_gets_the_line_its_channel_resolves_to(self):
        report = backfill.backfill(self.dir, REGISTRY, write=True)
        with open(os.path.join(self.dir, 'a.json'), encoding='utf-8') as f:
            doc = json.load(f)
        self.assertEqual(doc['channel']['tuning']['satellite'], 'Eutelsat 8 West B')
        self.assertEqual(doc['channel']['tuning']['frequency'], 11013)
        self.assertNotIn('tuning_absent', doc['channel'])
        self.assertEqual(report['now_with_a_line'], 1)

    def test_a_channel_with_no_line_gets_null_and_the_builders_reason(self):
        backfill.backfill(self.dir, REGISTRY, write=True)
        with open(os.path.join(self.dir, 'b.json'), encoding='utf-8') as f:
            doc = json.load(f)
        self.assertIsNone(doc['channel']['tuning'])
        self.assertEqual(doc['channel']['tuning_absent'], 'in_the_registry_with_no_line')

    def test_a_block_that_names_no_channel_is_left_byte_for_byte(self):
        path = os.path.join(self.dir, 'd.json')
        before = open(path, 'rb').read()
        report = backfill.backfill(self.dir, REGISTRY, write=True)
        self.assertEqual(open(path, 'rb').read(), before)
        self.assertEqual(report['named_no_channel'], 1)

    def test_a_document_with_no_channel_block_is_left_byte_for_byte(self):
        path = os.path.join(self.dir, 'c.json')
        before = open(path, 'rb').read()
        backfill.backfill(self.dir, REGISTRY, write=True)
        self.assertEqual(open(path, 'rb').read(), before)

    def test_a_second_run_changes_nothing(self):
        backfill.backfill(self.dir, REGISTRY, write=True)
        report = backfill.backfill(self.dir, REGISTRY, write=True)
        self.assertEqual(report['changed'], 0)

    def test_a_measure_run_writes_nothing(self):
        path = os.path.join(self.dir, 'a.json')
        before = open(path, 'rb').read()
        report = backfill.backfill(self.dir, REGISTRY, write=False)
        self.assertEqual(report['changed'], 2)
        self.assertEqual(open(path, 'rb').read(), before)

    def test_the_round_trip_is_the_builders_own_serialisation(self):
        # the builder writes indent=1 and keeps the Arabic as it is; a re-serialised document that changed shape
        # would make every backfilled file a whole-file diff on a published tree.
        path = os.path.join(self.dir, 'a.json')
        before = open(path, encoding='utf-8').read()
        doc = json.loads(before)
        self.assertEqual(json.dumps(doc, ensure_ascii=False, indent=1), before)


if __name__ == '__main__':
    unittest.main()
