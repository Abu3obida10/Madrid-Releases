"""The duplicate-key counter must read the list that ships, not a list taken before the last pass.

Measured 2026-12-12: run #440 printed `STATS_DUPLICATE_KEYS looked at 396 shipping row(s) | duplicate
key(s): 0` while `test_stats_join_key` counted 398 rows and one repeated key on the same build. The
counter was taken before `lineup_index_merge.merge_rows`, the pass that carries the disk's rows in and
the last one that can add a row.

A counter named for the shipped list has to be taken from the shipped list. These tests read the
builder's own source, because the fault is where the call sits, not what the function computes.
"""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILDER = os.path.join(ROOT, 'scripts', 'build_match_stats.py')


def _source():
    with open(BUILDER, encoding='utf-8') as fh:
        return fh.read()


class TestTheDuplicateCounterCountsTheListThatShips(unittest.TestCase):
    def test_the_counter_is_called_after_the_merge_that_can_add_a_row(self):
        src = _source()
        merge_at = src.find('lineup_index_merge.merge_rows(')
        call_at = src.find('_duplicate_key_report(doc[\'matches\'])')
        assert merge_at != -1, 'the merge that carries the disk rows in is gone from the builder'
        assert call_at != -1, 'the duplicate count is not taken from doc[\'matches\'] after the merge'
        assert call_at > merge_at, (
            'the duplicate count runs before the merge that can add a row: it would count a list that is '
            'not the one that ships, which is the 396-against-398 disagreement measured on run #440')

    def test_the_counter_takes_its_rows_from_the_shipped_list(self):
        src = _source()
        assert "STATS_DUPLICATE_KEYS looked at %d shipping row(s)" in src
        assert "len(rows)" in src, 'the printed row count is not the length of the list handed in'
        assert not re.search(r'STATS_DUPLICATE_KEYS[^\n]*% \(len\(_shipping_rows\)', src), (
            'the counter prints the length of the pre-merge list again')

    def test_the_file_the_counter_prints_is_the_file_the_document_carries(self):
        src = _source()
        assert "'matches': _shipping_rows," in src
        # doc['matches'] starts as _shipping_rows and is replaced by the merge; the count must follow the
        # replacement, so the only call site passes doc['matches'] and never _shipping_rows.
        assert "_duplicate_key_report(_shipping_rows)" not in src
