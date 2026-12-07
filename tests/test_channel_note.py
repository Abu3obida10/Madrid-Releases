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
    def test_a_served_sentence_is_not_moved_to_the_sidecar(self):
        import build_broadcasts as B
        src = B.__file__
        text = open(src, encoding='utf-8').read()
        self.assertIn('SERVED_NOTES', text)
        # the sentence is skipped before the pop, so the row keeps it
        self.assertLess(text.index('node.get(f) in SERVED_NOTES'), text.index("v = node.pop(f, None)"))


if __name__ == '__main__':
    unittest.main()
