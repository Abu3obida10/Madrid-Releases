"""The state dictionary has six words, and they are the only six.

Measured 2026-12-11 on 5f5737c: 80 published files carried 97 state-bearing field names and 735 distinct
(field, value) pairs, and the words for "there is no value" were spread over at least twenty of them
(`not_published`, `not_published_yet`, `not_announced`, `not_checked`, `not_attempted`, `unreadable`,
`could_not_read`, `page_read_failed`, `not_probed`, `outside_read_window`, `no_rows`, `no_table`, `no_link`,
`no_fotmob_id`, `no-source`, ...). A guard cannot count a meaning that has twenty names.

This test is the part that lasts: the dictionary is one module, the six words mean one thing each, every reason
code belongs to exactly one of them, and a seventh word cannot be added without failing here first.
"""
import ast
import os
import sys
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
SCRIPTS = os.path.join(ROOT, 'scripts')
sys.path.insert(0, SCRIPTS)
import published_state as P

SIX = {'absent', 'not_read', 'not_probed', 'no_source_id', 'outside_window', 'no_data_at_source'}


class TheSixWords(unittest.TestCase):
    def test_the_dictionary_holds_exactly_the_six(self):
        self.assertEqual(set(P.ABSENCE), SIX)

    def test_each_word_carries_a_meaning_and_a_test(self):
        for word, (means, test) in P.ABSENCE.items():
            self.assertGreater(len(means), 30, word)
            self.assertTrue(test.strip().endswith('?'), '%s has no test a reader can answer' % word)

    def test_the_precedence_is_a_permutation_of_the_six(self):
        self.assertEqual(set(P.ABSENCE_PRECEDENCE), SIX)
        self.assertEqual(len(P.ABSENCE_PRECEDENCE), len(SIX))

    def test_no_word_is_a_synonym_of_another(self):
        meanings = [means for means, _ in P.ABSENCE.values()]
        self.assertEqual(len(set(meanings)), len(meanings))


class TheReasons(unittest.TestCase):
    def test_every_reason_belongs_to_one_of_the_six(self):
        for code, word in P.REASONS.items():
            self.assertIn(word, P.ABSENCE, '%s points at %r' % (code, word))

    def test_every_word_has_at_least_one_reason(self):
        # a word with no code cannot be written, so it is a word nobody can use
        covered = set(P.REASONS.values())
        self.assertEqual(covered, SIX)

    def test_a_reason_is_registered_once(self):
        codes = list(P.REASONS)
        self.assertEqual(len(codes), len(set(codes)))

    def test_the_retry_hints_are_a_closed_list(self):
        self.assertIn('after_kickoff', P.RETRY_HINTS)
        self.assertIn('never', P.RETRY_HINTS)


class BuildingAnAbsence(unittest.TestCase):
    def test_a_good_record_is_built(self):
        rec = P.absence('outside_window', 'before_read_window',
                        detail='kicked off before the 3-day window', retry_hint='after_window_opens')
        self.assertEqual(rec['state'], 'outside_window')
        self.assertEqual(rec['reason'], 'before_read_window')
        self.assertEqual(P.check_absence(rec), [])

    def test_a_seventh_word_is_refused(self):
        with self.assertRaises(P.ContractError):
            P.absence('not_published', 'not_published_yet')

    def test_a_word_with_no_reason_is_refused(self):
        with self.assertRaises(P.ContractError):
            P.absence('absent', None)

    def test_an_unregistered_reason_is_refused(self):
        with self.assertRaises(P.ContractError):
            P.absence('absent', 'not_published')

    def test_a_reason_under_the_wrong_word_is_refused(self):
        # no_fotmob_id is an address we do not hold, not a read that failed
        with self.assertRaises(P.ContractError):
            P.absence('not_read', 'no_fotmob_id')

    def test_an_unregistered_retry_hint_is_refused(self):
        with self.assertRaises(P.ContractError):
            P.absence('absent', 'not_published_yet', retry_hint='soon')

    def test_the_checker_finds_a_missing_reason_and_a_stray_key(self):
        problems = P.check_absence({'state': 'absent', 'note': 'the page said nothing'})
        self.assertTrue(any('no reason code' in p for p in problems), problems)
        self.assertTrue(any('unregistered keys' in p for p in problems), problems)

    def test_a_state_that_names_a_reader_is_refused(self):
        problems = P.check_state_word('single_source_365scores')
        self.assertTrue(any('365scores' in p for p in problems), problems)

    def test_a_clean_state_word_passes(self):
        self.assertEqual(P.check_state_word('single_source'), [])
        self.assertEqual(P.check_state_word('absent'), [])


class TheProvenance(unittest.TestCase):
    def test_a_read_record_is_built(self):
        rec = P.source('365scores', 'https://www.365scores.com/ar/football/match/1',
                       '2026-12-10T18:04:11Z', cycle='2026-12-10T18:03:00Z', http=200, kind='score')
        self.assertEqual(P.check_source(rec, generated_at='2026-12-10T18:05:00Z'), [])

    def test_a_string_is_not_a_source(self):
        problems = P.check_source('channels_frequencies.json: satellite line')
        self.assertTrue(any('is a string' in p for p in problems), problems)

    def test_an_unregistered_reader_is_refused(self):
        with self.assertRaises(P.ContractError):
            P.source('live-lane/365scores', 'https://example.test/x', '2026-12-10T18:04:11Z')

    def test_a_reader_cannot_emit_what_it_does_not_read(self):
        with self.assertRaises(P.ContractError):
            P.source('live-feed', 'https://example.test/x', '2026-12-10T18:04:11Z', kind='score')

    def test_a_read_after_the_file_was_written_fails(self):
        rec = P.source('365scores', 'https://example.test/x', '2026-12-11T14:38:15Z')
        problems = P.check_source(rec, generated_at='2026-12-10T18:05:00Z')
        self.assertTrue(any('after the file' in p for p in problems), problems)

    def test_a_read_outside_the_declared_window_fails(self):
        rec = P.source('365scores', 'https://example.test/x', '2026-12-01T10:00:00Z')
        problems = P.check_source(rec, window={'from': '2026-12-09T00:00:00Z', 'to': '2026-12-12T00:00:00Z'})
        self.assertTrue(any('before the read window' in p for p in problems), problems)

    def test_the_record_needs_a_read_time(self):
        with self.assertRaises(P.ContractError):
            P.source('365scores', 'https://example.test/x', '')


class TheOtherVocabularies(unittest.TestCase):
    def test_no_absence_word_leaks_into_a_value_vocabulary(self):
        # this is the leak that turned `not_parsed` and `needs_review` into states
        for field, values in P.FIELD_VOCAB.items():
            leaked = set(values) & SIX
            self.assertEqual(leaked, set(), '%s carries an absence word: %s' % (field, leaked))

    def test_the_lifecycle_is_closed_and_has_no_state_word(self):
        self.assertIn('scheduled', P.LIFECYCLE)
        self.assertNotIn('not_started', P.LIFECYCLE)
        self.assertEqual(set(P.LIFECYCLE) & SIX, set())

    def test_provenance_has_one_word_for_not_from_a_full_read(self):
        self.assertIn('carried', P.PROVENANCE)
        for word in ('preseeded_from_channels', 'seeded_from_channel', 'appended_by_mirror', 'ticks_fill_only'):
            self.assertNotIn(word, P.PROVENANCE)


class TheCounters(unittest.TestCase):
    def test_a_counter_that_disagrees_is_caught(self):
        @P.register_counter('__test_file__.json', 'rows_with_a_score')
        def _derive(doc):
            return sum(1 for r in doc.get('matches', []) if r.get('score') is not None)

        try:
            doc = {'rows_with_a_score': 5, 'matches': [{'score': '1-0'}, {'score': None}]}
            problems = P.check_counters(doc, '__test_file__.json')
            self.assertTrue(any('rows_with_a_score' in p for p in problems), problems)
        finally:
            P.COUNTERS.pop('__test_file__.json', None)

    def test_a_counter_nobody_publishes_is_caught(self):
        @P.register_counter('__test_file__.json', 'absent_rows')
        def _derive(doc):
            return 0

        try:
            problems = P.check_counters({}, '__test_file__.json')
            self.assertTrue(any('is not published' in p for p in problems), problems)
        finally:
            P.COUNTERS.pop('__test_file__.json', None)


class TheModuleItself(unittest.TestCase):
    def test_the_marker_carries_the_version(self):
        self.assertEqual(P.marker(), {'state_contract': '1'})

    def test_the_dictionary_never_writes(self):
        # §10: a guard returns a verdict. This module is imported by guards and by builders, so it must not be
        # able to open a file for writing, delete, move, or run anything.
        with open(os.path.join(SCRIPTS, 'published_state.py'), encoding='utf-8') as fh:
            tree = ast.parse(fh.read())
        banned = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                fn = node.func
                name = getattr(fn, 'attr', getattr(fn, 'id', ''))
                if name in ('remove', 'unlink', 'rmtree', 'move', 'rename', 'mkdir', 'makedirs', 'system', 'run',
                            'Popen', 'write', 'writelines'):
                    banned.append(name)
                if name == 'open':
                    mode = ''
                    if len(node.args) > 1 and isinstance(node.args[1], ast.Constant):
                        mode = str(node.args[1].value)
                    for kw in node.keywords:
                        if kw.arg == 'mode' and isinstance(kw.value, ast.Constant):
                            mode = str(kw.value.value)
                    if any(c in mode for c in 'wax+'):
                        banned.append('open(%r)' % mode)
        self.assertEqual(banned, [], 'the dictionary writes: %s' % banned)


if __name__ == '__main__':
    unittest.main()
