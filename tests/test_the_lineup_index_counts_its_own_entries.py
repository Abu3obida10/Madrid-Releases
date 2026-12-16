"""The lineup index is a record, and its counts are read from the record, never stored beside it.

Owner 2026-12-15 (parent 19:17 Cairo): commit c49273dd8 (lineups-index-guard) pruned 52 entries whose `file` was
null - 42 `predicted` and 10 `not_covered`. Those are states, not promises the tree cannot keep. Afterwards the
counts block still said `predicted: 42` while no entry was `predicted`: a counter promising rows that did not exist.
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import prune_lineups_index as p  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class AStateIsNotADanglingKey(unittest.TestCase):
    def test_an_entry_with_no_file_is_not_dangling(self):
        index = {'matches': {'k1': {'file': None, 'lineup_type': 'predicted'},
                             'k2': {'file': 'lineups/missing.json', 'lineup_type': 'standard'}}}
        dangling, unlisted, duplicates = p.inspect(index, {})
        self.assertEqual([k for k, _ in dangling], ['k2'])

    def test_the_counts_are_computed_from_the_entries(self):
        entries = {'a': {'file': 'lineups/a.json', 'lineup_type': 'standard'},
                   'b': {'file': None, 'lineup_type': 'predicted'},
                   'c': {'file': None, 'lineup_type': 'predicted'},
                   'd': {'file': None, 'lineup_type': 'not_covered', 'error': 'boom'}}
        counts = p.counts_of(entries)
        self.assertEqual((counts['matches'], counts['predicted'], counts['not_covered']), (4, 2, 1))
        self.assertEqual((counts['with_file'], counts['without_file'], counts['errors']), (1, 3, 1))

    def test_a_state_entry_the_prune_dropped_comes_back(self):
        index = {'matches': {'a': {'file': 'lineups/a.json'}}}
        old = {'matches': {'a': {'file': 'lineups/a.json'},
                           'b': {'file': None, 'lineup_type': 'predicted', 'note': 'the row took it'}}}
        self.assertEqual(p.restore_states(index, old), 1)
        self.assertIsNone(index['matches']['b']['file'])

    def test_the_window_recount_derives_every_number_too(self):
        """Owner 2026-12-16 (parent 14:12 Cairo): the index lane carried four of its numbers from the block it found.

        Measured on the served file of 2026-12-16T09:28Z: `standard: 474` beside 486 standard rows, `with_file: 474`
        beside 486, `without_file: 52` beside 49, `not_covered: 10` beside 5. A counter in a published file is
        generated from the file's content after it is complete, never carried from what was in memory.
        """
        import index_lineups_window as W
        index = {'matches': {'a': {'file': 'lineups/a.json', 'lineup_type': 'standard'},
                             'b': {'file': None, 'lineup_type': 'predicted'},
                             'c': {'file': None, 'lineup_type': 'not_covered', 'error': 'boom'}},
                 'counts': {'standard': 99, 'with_file': 99, 'without_file': 0, 'not_covered': 99}}
        counts = W.recount(index)
        self.assertEqual((counts['standard'], counts['with_file'], counts['without_file'],
                          counts['not_covered'], counts['matches']), (1, 1, 2, 1, 3))

    def test_the_published_index_agrees_with_itself(self):
        with open(os.path.join(ROOT, 'lineups_index.json'), encoding='utf-8') as fh:
            doc = json.load(fh)
        entries = doc.get('matches') or {}
        counts = doc.get('counts') or {}
        for name in ('predicted', 'not_covered', 'standard'):
            want = sum(1 for e in entries.values() if str((e or {}).get('lineup_type') or 'standard') == name)
            self.assertEqual(counts.get(name, 0), want,
                             'counts.%s says %r and the entries say %r' % (name, counts.get(name), want))
        self.assertEqual(counts.get('matches'), len(entries))
        self.assertEqual(counts.get('with_file'),
                         sum(1 for e in entries.values() if str((e or {}).get('file') or '').strip()))
        self.assertEqual(counts.get('without_file'), len(entries) - counts.get('with_file'))


if __name__ == '__main__':
    unittest.main()
