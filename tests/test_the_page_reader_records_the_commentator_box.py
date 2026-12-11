"""The page in hand carries the commentator box too, so the attempt on it is recorded beside the channel one.

Pipeline parent 2026-12-11: `not_listed` means "looked and found none", and the file was saying it for fixtures
whose commentator box nobody had read - only the channel box was ever read. The difference between "the page has
not been told yet" (`not_announced_yet`) and "we asked and there is none" (`not_listed`) was an inference from a
missing pair. It becomes a read with a time on it: the reader records what the box said, and the merge takes the
box's own state over the one it would have guessed.
"""
import importlib.util
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, 'scripts', filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


reader = _load('ys_reader_comm', 'read_ys_match_pages.py')
cm = _load('cm_comm_box', 'channel_merge.py')

NAMED_BOX = '<div>القناة</div><div>المعلق</div><div>beIN 1</div><div>خالد المديفر</div>'
EMPTY_BOX = '<div>القناة</div><div>المعلق</div><div>beIN 1</div>'
NO_BOX = '<div>ملعب المباراة</div><div>استاد الاتحاد</div>'


class WhatTheBoxSaid(unittest.TestCase):
    def test_a_box_that_names_someone_records_the_name(self):
        got = reader.commentator_attempt(NAMED_BOX)
        self.assertEqual(got['state'], 'named')
        self.assertEqual(got['commentator_ar'], 'خالد المديفر')

    def test_a_box_that_names_nobody_is_not_announced_yet(self):
        # the page prints the box and leaves the cell empty: it has not been told yet, which is not "none exists"
        self.assertEqual(reader.commentator_attempt(EMPTY_BOX)['state'], 'not_announced_yet')

    def test_a_page_with_no_box_is_its_own_answer(self):
        # the attempt is recorded, the answer is not invented: this is not `not_listed` and not `not_announced_yet`
        self.assertEqual(reader.commentator_attempt(NO_BOX)['state'], 'read_no_commentator_box')


class TheStoreKeepsTheAttempt(unittest.TestCase):
    def test_the_read_is_written_with_its_state_and_time_and_keeps_other_rows(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'early.json')
            json.dump({'rows': [{'match_key': 'old', 'read_at_utc': '2026-12-01T00:00:00Z'}]},
                      open(path, 'w', encoding='utf-8'))
            reader.record_early_read('k1', 'https://example/match/1', '2026-12-11T04:57:33Z',
                                     {'kickoff_utc': '2026-12-12T15:00:00Z'}, http_status=200, path=path,
                                     commentator=reader.commentator_attempt(EMPTY_BOX))
            doc = json.load(open(path, encoding='utf-8'))
            keys = [r['match_key'] for r in doc['rows']]
            self.assertIn('old', keys)
            new = [r for r in doc['rows'] if r['match_key'] == 'k1'][0]
            self.assertEqual(new['commentator_state'], 'not_announced_yet')
            self.assertIsNone(new['commentator_ar'])
            self.assertEqual(new['commentator_read_at_utc'], '2026-12-11T04:57:33Z')
            self.assertEqual(new['http_status'], 200)


class TheRowNamesItsPage(unittest.TestCase):
    def test_a_page_id_comes_from_the_rows_own_pair(self):
        rows = [{'match_key': 'a', 'pairs': [{'source_url': 'https://www.ysscores.com/ar/match/5795563/x'}]}]
        self.assertEqual(list(reader.pages_the_rows_name(rows)), ['5795563'])

    def test_two_rows_naming_one_page_yield_nothing(self):
        rows = [{'match_key': 'a', 'pairs': [{'source_url': 'https://www.ysscores.com/ar/match/1/x'}]},
                {'match_key': 'b', 'pairs': [{'source_url': 'https://www.ysscores.com/ar/match/1/y'}]}]
        self.assertEqual(reader.pages_the_rows_name(rows), {})


class TheBoxsStateBeatsTheGuess(unittest.TestCase):
    def test_a_recorded_pending_box_is_not_announced_yet_even_with_pairs(self):
        # the row carries a pair with no name, which alone reads as `not_listed`; the page was read and said
        # "not told yet", and a read outranks the guess
        r = {'match_key': 'k', 'pairs': [{'channel': 'beIN 1', 'commentator': None}]}
        cm.write_commentator_state([r], {}, {'k': {'state': 'not_announced_yet',
                                                   'read_at_utc': '2026-12-11T04:57:33Z'}})
        self.assertEqual(r['commentator_state'], 'not_announced_yet')

    def test_a_recorded_page_with_no_box_is_unknown(self):
        r = {'match_key': 'k', 'pairs': [{'channel': 'beIN 1', 'commentator': None}]}
        cm.write_commentator_state([r], {}, {'k': {'state': 'read_no_commentator_box',
                                                   'read_at_utc': '2026-12-11T04:57:33Z'}})
        self.assertEqual(r['commentator_state'], 'unknown')

    def test_a_page_that_named_someone_the_row_does_not_carry_is_counted(self):
        r = {'match_key': 'k', 'pairs': [{'channel': 'beIN 1', 'commentator': None}]}
        out = cm.write_commentator_state([r], {}, {'k': {'state': 'named', 'commentator_ar': 'خالد المديفر',
                                                         'read_at_utc': '2026-12-11T04:57:33Z'}})
        self.assertEqual(out['named_not_carried'], 1)

    def test_a_verdict_with_no_time_is_not_a_read(self):
        # a state with no read time cannot be pointed at: it is counted, never written as a read
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'early.json')
            json.dump({'rows': [{'match_key': 'k', 'commentator_state': 'not_announced_yet'}]},
                      open(path, 'w', encoding='utf-8'))
            old = cm.EARLY_READS
            cm.EARLY_READS = path
            try:
                got, health = cm.read_early_page_commentator_verdicts()
            finally:
                cm.EARLY_READS = old
            self.assertEqual(got, {})
            self.assertEqual(health['verdict_with_no_time'], 1)


if __name__ == '__main__':
    unittest.main()
