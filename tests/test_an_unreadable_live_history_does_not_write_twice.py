"""A live-history file this run cannot read must not turn every row into a new one.

Owner 2026-12-17 (parent): `record_live_history.already_seen` returned `False` when it could not open the history, and
`False` means "not seen before" - so one unreadable file wrote every row in play a second time, and the duplicate is
permanent because the next run sees both. The answer on a read failure is `True`: skip the row for this cycle. One lost
minute is recoverable; a history that records every minute twice is not.
"""
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import record_live_history as R  # noqa: E402


class AnUnreadableHistoryDoesNotWriteTwice(unittest.TestCase):
    def test_a_history_that_cannot_be_opened_reads_as_seen(self):
        d = tempfile.mkdtemp()
        path = os.path.join(d, 'live_history.jsonl')
        os.makedirs(path)  # opening a directory raises OSError, which is what a broken history looks like
        self.assertTrue(R.already_seen(path, 'k1', 45),
                        'an unreadable history must not report the row as new')

    def test_a_row_that_is_really_there_is_seen(self):
        d = tempfile.mkdtemp()
        path = os.path.join(d, 'live_history.jsonl')
        with open(path, 'w', encoding='utf8') as fh:
            fh.write('{"match_key": "k1", "minute": 45}\n')
        self.assertTrue(R.already_seen(path, 'k1', 45))
        self.assertFalse(R.already_seen(path, 'k1', 46), 'a different minute is a different reading')

    def test_a_missing_file_is_not_a_broken_one(self):
        d = tempfile.mkdtemp()
        path = os.path.join(d, 'nothing.jsonl')
        self.assertFalse(R.already_seen(path, 'k1', 45),
                         'the first run of the day has no history yet, and that is not a failure')


if __name__ == '__main__':
    unittest.main()
