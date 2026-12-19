"""A page-read log may lose a row without freezing the file that reads it.

Owner 2026-12-19 (parent 22:32 EET option B; 23:06 after it was measured): run 3933 declared the three rows that left
`data/row_page_reads.json`'s `failed` list - `removed: data/row_page_reads.json <key>` for each - and the guard printed
`3 declared removal(s) in 1 file(s)` and then refused the same three rows with `nothing on the row proves it is over,
and the commit does not declare it`. Two consecutive lines contradicting each other.

The rows are page reads: they carry a url, an error and `state: read_ok`. They have no status and no score, so no
declaration can ever satisfy the window rule for them. `row_page_reads.json` is a record of what a run did, which is
the category this guard already has (`LOG_FILES`), and that is where it belongs.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import guard_content_not_lost as G  # noqa: E402


class AReadLogIsNotContent(unittest.TestCase):
    def test_the_page_read_log_is_a_log(self):
        self.assertIn('row_page_reads.json', G.LOG_FILES)

    def test_the_channel_merge_log_stays_where_it_was(self):
        self.assertIn('channel_merge_log.json', G.LOG_FILES)

    def test_a_published_content_file_is_not_a_log(self):
        for name in ('match_center.json', 'match_channels.json', 'competition_standings.json'):
            self.assertNotIn(name, G.LOG_FILES, '%s is content a reader is shown, and the window rule still holds' % name)


if __name__ == '__main__':
    unittest.main()
