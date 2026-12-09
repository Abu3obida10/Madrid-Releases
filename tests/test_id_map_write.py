#!/usr/bin/env python3
"""The id map is written whenever either half of it changed.

Owner 2026-12-09 (parent): the write asked `resolved_now and write`, so a build that filled the map out of
data/fotmob_id_fixes.json and resolved nothing new of its own wrote nothing. The merge happened in memory and died
with the process: 217 proved ids sat in the resolver's file, every one of them on a row the centre serves, and the
published map never carried them. These pin the gate: either half filling an id is enough, a build that changed
neither writes nothing, and a dry run never writes.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_details_feed as b  # noqa: E402


class TheWriteGate(unittest.TestCase):
    def test_a_merge_only_build_writes(self):
        self.assertTrue(b.id_map_should_write(0, 217, True))

    def test_a_resolve_only_build_writes(self):
        self.assertTrue(b.id_map_should_write(3, 0, True))

    def test_a_build_that_changed_neither_half_writes_nothing(self):
        self.assertFalse(b.id_map_should_write(0, 0, True))

    def test_a_dry_run_never_writes(self):
        self.assertFalse(b.id_map_should_write(5, 5, False))
        self.assertFalse(b.id_map_should_write(0, 217, False))


class TheWriteItself(unittest.TestCase):
    """The call site is the half a test of the gate alone cannot hold: it can be reverted on its own."""

    def setUp(self):
        with open(os.path.join(ROOT, 'scripts', 'build_match_details_feed.py'), encoding='utf-8') as f:
            self.src = f.read()

    def test_the_write_asks_the_gate(self):
        self.assertIn('if id_map_should_write(resolved_now, _fixes_filled, write):', self.src)
        self.assertNotIn('if resolved_now and write:', self.src)

    def test_the_stamp_names_both_halves_and_the_write(self):
        # the document is built by id_map_written: both halves of the change are named, and so is the moment of the
        # write, because the map's generated_at is the file's age to every reader that takes it
        self.assertIn('id_map_written(fotmob_map_doc, fotmob_map, resolved_now, _fixes_filled)', self.src)
        self.assertIn("'count': resolved_now, 'filled_from_fixes': fixes_filled, 'at_utc': at,", self.src)
        self.assertIn("out['generated_at'] = at", self.src)

    def test_the_map_is_written_to_the_constant_a_reader_loads(self):
        self.assertIn("open(os.path.join(ROOT, ID_MAP_FILE), 'w'", self.src)
        self.assertEqual(b.ID_MAP_FILE, 'data/fotmob_match_ids.json')


class TheMergeThatFeedsIt(unittest.TestCase):
    def test_a_proved_fix_fills_and_is_counted(self):
        ids = {}
        filled = b.merge_id_fixes(ids, {'matches': {
            '2026-12-10|12:30|ys:150414|ys:582739': {
                'status': 'found', 'verified': True, 'new_id': '4123456',
                'evidence_url': 'https://www.fotmob.com/match/4123456'}}})
        self.assertEqual(filled, 1)
        self.assertEqual(b.proved_id(ids['2026-12-10|12:30|ys:150414|ys:582739']), '4123456')

    def test_the_gate_opens_on_exactly_that_count(self):
        ids = {}
        filled = b.merge_id_fixes(ids, {'matches': {
            '2026-12-10|12:30|ys:150414|ys:582739': {'status': 'found', 'verified': True, 'new_id': '4123456'}}})
        self.assertTrue(b.id_map_should_write(0, filled, True))


if __name__ == '__main__':
    unittest.main()
