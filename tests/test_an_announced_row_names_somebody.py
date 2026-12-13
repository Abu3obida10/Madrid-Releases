#!/usr/bin/env python3
"""A row that says a commentator is announced names somebody, and the step that empties the field moves the state.

2026-12-13 (parent): "announced + اسم فاضي = حالة مستحيلة" - and the rule behind it, that any step which edits a
field edits the state that describes it in the same step. The builder had one step that did not: the rule that
moves a language description out of the name field wrote the state only when the row carried no state at all, so
a row already called `announced` kept the word after the name left the field. Measured on the served file, one
row: `2026-12-10|17:45|ys:9754|ys:9885`, where `commentator_ar` held «تعليق انجليزي».

Two halves are checked here: the step moves the state, and the measurement on the published file reads zero.
"""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, 'scripts', name + '.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


B = _load('build_match_center')
G = _load('guard_announced_needs_a_name')

LANGUAGE = 'تعليق انجليزي'


def row(state='announced', name=LANGUAGE, page_state='page_printed_the_name', read='2026-12-10T20:26:17Z'):
    rec = {'match_key': '2026-12-10|17:45|ys:9754|ys:9885',
           'commentator_ar': name, 'commentator_state': state,
           'commentator_page_state': page_state,
           'commentator_read_at_utc': read, 'read_at_utc': read,
           'commentators': []}
    return rec


class TheStepMovesTheState(unittest.TestCase):
    def test_announced_does_not_survive_the_name_leaving_the_field(self):
        rec = row()
        self.assertEqual(B.a_language_is_not_a_name(rec), 1)
        self.assertIsNone(rec['commentator_ar'])
        self.assertNotEqual(rec['commentator_state'], 'announced')

    def test_the_word_it_carried_is_kept_beside_the_new_one(self):
        rec = row()
        B.a_language_is_not_a_name(rec)
        self.assertEqual(rec['commentator_state_was'], 'announced')

    def test_the_page_that_printed_a_language_printed_no_person(self):
        rec = row()
        B.a_language_is_not_a_name(rec)
        self.assertEqual(rec['commentator_page_state'], 'page_read_no_name')

    def test_a_page_with_no_read_clock_is_a_gap_not_a_read(self):
        rec = row(read=None)
        rec.pop('read_at_utc')
        B.a_language_is_not_a_name(rec)
        self.assertEqual(rec['commentator_page_state'], 'never_attempted')

    def test_the_finding_itself_is_kept(self):
        rec = row()
        B.a_language_is_not_a_name(rec)
        self.assertEqual(rec['commentator_language_note'], LANGUAGE)

    def test_a_second_run_changes_nothing(self):
        rec = row()
        B.a_language_is_not_a_name(rec)
        after = dict(rec)
        self.assertEqual(B.a_language_is_not_a_name(rec), 0)
        self.assertEqual(rec, after)

    def test_a_real_name_is_left_alone(self):
        rec = row(name='فهد عريشي')
        self.assertEqual(B.a_language_is_not_a_name(rec), 0)
        self.assertEqual(rec['commentator_ar'], 'فهد عريشي')
        self.assertEqual(rec['commentator_state'], 'announced')


class TheMeasurementReadsZero(unittest.TestCase):
    def payload(self, *rows):
        return {'matches': list(rows)}

    def test_a_named_announced_row_is_not_a_contradiction(self):
        r = G.check(self.payload({'match_key': 'a', 'commentator_state': 'announced',
                                  'commentator_ar': 'فهد عريشي'}))
        self.assertEqual(r['no_name_anywhere'], 0)

    def test_an_announced_row_with_no_name_is_one(self):
        r = G.check(self.payload({'match_key': 'a', 'commentator_state': 'announced',
                                  'commentator_ar': None}))
        self.assertEqual(r['no_name_anywhere'], 1)
        self.assertEqual(r['keys'], ['a'])

    def test_a_name_in_the_channel_entries_counts_as_a_name(self):
        r = G.check(self.payload({'match_key': 'a', 'commentator_state': 'announced', 'commentator_ar': None,
                                  'commentators': [{'commentator_ar': 'فهد عريشي', 'channel_ar': 'x'}]}))
        self.assertEqual(r['no_name_anywhere'], 0)
        # the card draws the empty field, so the narrower question still says one
        self.assertEqual(r['empty_field'], 1)

    def test_a_row_with_no_state_is_a_different_question(self):
        r = G.check(self.payload({'match_key': 'a', 'commentator_ar': None}))
        self.assertEqual(r['no_name_anywhere'], 0)


if __name__ == '__main__':
    unittest.main()
