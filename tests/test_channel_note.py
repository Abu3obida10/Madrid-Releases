"""The channel note the card shows: four statements, and silence when the read failed.

Owner 2026-12-07 (parent): the note was English, written for a log, and build_broadcasts moved it off the row
into a sidecar the worker never serves - a sentence written for the screen that reached nothing. These tests
hold the two halves: the sentence is the reader's language and names which case it is, and the served
sentences stay on the row.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import merge_channel_fill as M  # noqa: E402


class NoteForStateTests(unittest.TestCase):
    def test_a_source_that_was_read_and_carries_no_channel_says_so(self):
        self.assertEqual(M.channel_note_for({'channel_state': 'source_has_none'}), M.NOTE_NO_CHANNEL)

    def test_a_source_that_says_it_is_not_announced_yet_says_that(self):
        for state in ('pending', 'pending_announcement', 'not_announced', 'for_announcement'):
            self.assertEqual(M.channel_note_for({'channel_state': state}), M.NOTE_PENDING, state)

    def test_a_match_the_source_does_not_carry_says_that(self):
        for state in ('not_in_source', 'match_absent', 'absent'):
            self.assertEqual(M.channel_note_for({'channel_state': state}), M.NOTE_NOT_IN_SOURCE, state)

    def test_a_failed_read_carries_no_note_at_all(self):
        # our failure is not a fact about the match: "no channel" here could be wrong and the user cannot check it
        for state in ('not_read', 'read_error', 'error', 'failed', None, ''):
            self.assertIsNone(M.channel_note_for({'channel_state': state}), state)

    def test_the_three_served_sentences_are_arabic_and_distinct(self):
        notes = M.SERVED_NOTES
        self.assertEqual(len(set(notes)), 3)
        for n in notes:
            self.assertRegex(n, r'[\u0600-\u06ff]', n)


class ServedNoteStaysOnTheRow(unittest.TestCase):
    """build_broadcasts moves a note off the row only when it names a source. The card's sentence stays."""

    def test_the_guard_is_a_latin_check_and_runs_before_the_pop(self):
        import build_broadcasts as B
        text = open(B.__file__, encoding='utf-8').read()
        guard = text.index("_re.search(r'[A-Za-z]'")
        pop = text.index("v = node.pop(f, None)")
        self.assertLess(guard, pop, 'the served note must be skipped before it is popped')

    def test_the_arabic_sentences_carry_no_latin_and_the_diagnostics_do(self):
        import re
        for n in M.SERVED_NOTES:
            self.assertIsNone(re.search(r'[A-Za-z]', n), n)
        self.assertIsNotNone(re.search(r'[A-Za-z]', 'no broadcaster in goal.com/ar daily table (checked 19:02)'))


if __name__ == '__main__':
    unittest.main()
