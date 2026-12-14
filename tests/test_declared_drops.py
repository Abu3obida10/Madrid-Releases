#!/usr/bin/env python3
"""A shrink is allowed only where the manifest names every leaf it removes, for a reason already on main.

Pipeline parent 2026-12-11: the thinning guard cannot tell a correction from a loss, so it blocks the correction and
the wrong value stays - on the served tree it had frozen competition_standings.json for eleven hours. These tests
pin the escape and, more importantly, pin the four ways it must still refuse:

  * a leaf that disappears with nothing naming it, even when the totals add up;
  * a declaration whose leaf is still present;
  * a declaration whose recorded value is not the value on disk;
  * a reason that is not in data/drop_rules.json.

And one way it must not refuse: a row inserted at the top of a list moves every row below it, and that is not a
leaf disappearing.
"""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

_spec = importlib.util.spec_from_file_location('declared_drops', os.path.join(ROOT, 'scripts', 'declared_drops.py'))
D = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(D)

RULES = {'rules': [
    {'id': 'venue-name-generated', 'why': 'the name was written by this pipeline, not read from a source'},
    {'id': 'referee-not-published', 'why': 'the appointment is carried without a source that names it'},
]}


def served(rows, venue='ملعب'):
    return {'matches': [{'match_key': 'k%d' % i, 'venue': venue, 'referee': 'حكم %d' % i} for i in range(rows)]}


class ADeclaredDropIsChecked(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.rules = os.path.join(self.tmp, 'drop_rules.json')
        with open(self.rules, 'w', encoding='utf-8') as fh:
            json.dump(RULES, fh, ensure_ascii=False)
        self._rules, self._manifests, self._consumed = D.RULES, D.MANIFEST_DIR, D.CONSUMED
        D.RULES = self.rules
        D.MANIFEST_DIR = os.path.join(self.tmp, 'declared_drops')
        D.CONSUMED = os.path.join(self.tmp, 'consumed.jsonl')
        self.out = os.path.join(self.tmp, 'match_table.json')

    def tearDown(self):
        D.RULES, D.MANIFEST_DIR, D.CONSUMED = self._rules, self._manifests, self._consumed
        shutil.rmtree(self.tmp, ignore_errors=True)

    def declare(self, entries):
        os.makedirs(D.MANIFEST_DIR, exist_ok=True)
        with open(D.manifest_path(self.out), 'w', encoding='utf-8') as fh:
            json.dump({'schema': D.SCHEMA, 'file': 'match_table.json', 'entries': entries}, fh,
                      ensure_ascii=False)

    def check(self, on_disk, doc):
        return D.check(self.out, on_disk, doc)

    # ---- the four refusals ---------------------------------------------------------------------------------

    def test_a_leaf_that_disappears_with_nothing_naming_it_is_refused(self):
        on_disk = served(3)
        doc = served(3)
        doc['matches'][1]['venue'] = None
        v = self.check(on_disk, doc)
        self.assertTrue(v['refused'])
        self.assertEqual(v['undeclared'], ['matches/match_key=k1/venue'])
        self.assertEqual(v['reason'], 'a leaf disappeared and nothing declared it')

    def test_a_declared_leaf_that_is_still_present_fails(self):
        on_disk = served(3)
        doc = served(3)
        doc['matches'][1]['venue'] = None
        self.declare([{'path': 'matches/match_key=k1/venue', 'value': 'ملعب', 'rule': 'venue-name-generated'},
                      {'path': 'matches/match_key=k2/venue', 'value': 'ملعب', 'rule': 'venue-name-generated'}])
        v = self.check(on_disk, doc)
        self.assertTrue(v['refused'])
        self.assertEqual(v['unfired'], ['matches/match_key=k2/venue'], 'a declaration that did not fire is a lie about the file')
        self.assertEqual(v['reason'], 'a declared leaf is still present')

    def test_a_declaration_whose_value_is_not_the_value_on_disk_fails(self):
        on_disk = served(3)
        doc = served(3)
        doc['matches'][1]['venue'] = None
        self.declare([{'path': 'matches/match_key=k1/venue', 'value': 'ملعب تاني', 'rule': 'venue-name-generated'}])
        v = self.check(on_disk, doc)
        self.assertTrue(v['refused'])
        self.assertEqual(len(v['mismatched']), 1)
        self.assertEqual(v['reason'], 'a declared value does not match the value on disk')

    def test_a_reason_that_is_not_on_main_fails(self):
        on_disk = served(3)
        doc = served(3)
        doc['matches'][1]['venue'] = None
        self.declare([{'path': 'matches/match_key=k1/venue', 'value': 'ملعب', 'rule': 'because I said so'}])
        v = self.check(on_disk, doc)
        self.assertTrue(v['refused'])
        self.assertEqual(v['reason'], 'a declared reason is not on main')

    def test_a_declared_drop_does_not_cover_an_extra_hidden_loss(self):
        # the totals would balance - two leaves gone, two declared - but one of the two that went was never named.
        on_disk = served(3)
        doc = served(3)
        doc['matches'][1]['venue'] = None
        doc['matches'][2]['referee'] = None
        self.declare([{'path': 'matches/match_key=k1/venue', 'value': 'ملعب', 'rule': 'venue-name-generated'},
                      {'path': 'matches/match_key=k2/venue', 'value': 'ملعب', 'rule': 'venue-name-generated'}])
        v = self.check(on_disk, doc)
        self.assertTrue(v['refused'], 'a declaration covered a loss it did not name')
        self.assertEqual(v['undeclared'], ['matches/match_key=k2/referee'])

    def test_a_value_that_moves_to_another_competition_is_a_loss(self):
        # the file carries the same number of that value before and after - it just moved to another competition -
        # so a document-wide count would wave it through. The owning row is part of the identity, so it does not.
        on_disk = {'competitions': {
            'A': {'rows': [{'name_ar': 'صف', 'value': 7}]},
            'B': {'rows': [{'name_ar': 'صف', 'value': 1}]}}}
        doc = {'competitions': {
            'A': {'rows': [{'name_ar': 'صف'}]},
            'B': {'rows': [{'name_ar': 'صف', 'value': 1}, {'name_ar': 'صف تاني', 'value': 7}]}}}
        v = self.check(on_disk, doc)
        self.assertTrue(v['refused'], 'a value moved out of its competition and the guard said nothing')
        self.assertEqual(v['undeclared'], ['competitions/A/rows/name_ar=صف/value'])

    def test_a_row_that_only_changed_its_own_name_is_not_a_loss(self):
        # a corrected name changes the row's identity; the values it carries did not move anywhere
        on_disk = {'competitions': {'A': {'rows': [{'name_ar': 'صلاح محسن', 'value': 5}]}}}
        doc = {'competitions': {'A': {'rows': [{'name_ar': 'صلاح', 'value': 5}]}}}
        v = self.check(on_disk, doc)
        self.assertFalse(v['refused'], 'a corrected row name was read as lost data')

    # ---- and the one shape it must not refuse --------------------------------------------------------------

    def test_a_row_inserted_at_the_top_is_not_a_leaf_disappearing(self):
        on_disk = served(3)
        doc = served(4)
        doc['matches'].insert(0, {'match_key': 'new', 'venue': 'ملعب', 'referee': 'حكم جديد'})
        v = self.check(on_disk, doc)
        self.assertFalse(v['refused'], 'a moved row was read as lost data: %r' % (v['undeclared'][:5],))
        self.assertEqual(v['lost'], 0)

    # ---- a complete declaration ----------------------------------------------------------------------------

    def test_every_declared_leaf_lets_the_shrink_through(self):
        on_disk = served(3)
        doc = served(3)
        for i in range(3):
            doc['matches'][i]['venue'] = None
        self.declare([{'path': 'matches/match_key=k%d/venue' % i, 'value': 'ملعب', 'rule': 'venue-name-generated'}
                      for i in range(3)])
        v = self.check(on_disk, doc)
        self.assertFalse(v['refused'])
        self.assertEqual(v['declared_leaves'], 3)
        self.assertEqual(v['undeclared'], [])
        self.assertEqual(len(v['entries']), 3)

    def test_the_declarations_are_consumed_and_the_trail_is_kept(self):
        on_disk = served(2)
        doc = served(2)
        for i in range(2):
            doc['matches'][i]['venue'] = None
        self.declare([{'path': 'matches/match_key=k%d/venue' % i, 'value': 'ملعب', 'rule': 'venue-name-generated'}
                      for i in range(2)])
        v = self.check(on_disk, doc)
        self.assertFalse(v['refused'])
        record = D.consume(self.out, v, 'abc123')
        self.assertEqual(len(record['entries']), 2)
        self.assertEqual(record['commit'], 'abc123')
        left = D.load_manifest(self.out)
        self.assertEqual(left['entries'], [], 'a consumed manifest must not stay a standing licence')
        with open(D.CONSUMED, encoding='utf-8') as fh:
            lines = [json.loads(x) for x in fh if x.strip()]
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]['commit'], 'abc123')
        self.assertEqual([e['path'] for e in lines[0]['entries']], ['matches/match_key=k0/venue', 'matches/match_key=k1/venue'])

    # ---- the rules file itself -----------------------------------------------------------------------------

    def test_an_empty_or_missing_rule_list_refuses_everything(self):
        with open(self.rules, 'w', encoding='utf-8') as fh:
            json.dump({'rules': []}, fh)
        with self.assertRaises(SystemExit):
            D.check(self.out, served(2), served(2))

    def test_a_rule_with_no_reason_is_not_a_rule(self):
        with open(self.rules, 'w', encoding='utf-8') as fh:
            json.dump({'rules': [{'id': 'venue-name-generated', 'why': ''}]}, fh)
        with self.assertRaises(SystemExit):
            D.check(self.out, served(2), served(2))


if __name__ == '__main__':
    unittest.main()
