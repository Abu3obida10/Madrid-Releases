#!/usr/bin/env python3
"""The early channel read writes a channel and a read time, and nothing else.

the lane reads each fixture's own page days before kickoff, so the channel is
known before the ten-minute window opens. These tests hold the three limits the lane was authorised with: the
channel only (never a commentator), no value for a page that said «غير مدرج», and no write over a row that already
has a channel, because the window read is the verdict.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'scripts'))

import channel_early_reads as cer  # noqa: E402

KEY = '2026-12-10|20:00|ys:8564|ys:8472'


def read_row(**kw):
    row = {'match_key': KEY, 'channel_state': 'named', 'channel_ar': 'بي إن سبورت 1', 'channel_id': '1',
           'source_url': 'https://www.ysscores.com/ar/match/5970215/x', 'read_at_utc': '2026-12-09T22:12:41Z'}
    row.update(kw)
    return row


def fixture(**kw):
    rec = {'match_key': KEY, 'home_ar': 'ميلان', 'away_ar': 'سندرلاند', 'channel_ar': None}
    rec.update(kw)
    return rec


class ItFillsWhatIsEmpty(unittest.TestCase):
    def test_the_channel_and_the_read_time_are_written_with_the_page_named(self):
        rec = fixture()
        n = cer.apply([rec], {KEY: read_row()})
        self.assertEqual(n['applied'], 1)
        self.assertEqual(rec['channel_ar'], 'بي إن سبورت 1')
        self.assertEqual(rec['channel_read_at_utc'], '2026-12-09T22:12:41Z')
        self.assertEqual(rec['channel_provenance']['source'], 'early_page_read')
        self.assertEqual(rec['channel_provenance']['source_url'],
                         'https://www.ysscores.com/ar/match/5970215/x')
        # the page's own id for the channel travels in the provenance, not as a field of its own on the row
        self.assertEqual(rec['channel_provenance']['channel_id'], '1')
        self.assertNotIn('channel_id', rec)

    def test_a_state_saying_nothing_was_announced_is_cleared_where_a_channel_is_written(self):
        rec = fixture(channel_state='not_published_yet', channel_state_note_ar='لم يُعلن ناقل هذه المباراة بعد')
        cer.apply([rec], {KEY: read_row()})
        self.assertNotIn('channel_state', rec)
        self.assertNotIn('channel_state_note_ar', rec)


class ItNeverOverwritesTheWindowRead(unittest.TestCase):
    def test_a_row_that_already_has_a_channel_keeps_it(self):
        rec = fixture(channel_ar='بي إن سبورت 2', channel_provenance={'source': 'live_lane'})
        n = cer.apply([rec], {KEY: read_row()})
        self.assertEqual(n['applied'], 0)
        self.assertEqual(n['already_had_channel'], 1)
        self.assertEqual(rec['channel_ar'], 'بي إن سبورت 2')
        self.assertEqual(rec['channel_provenance']['source'], 'live_lane')

    def test_a_carried_forward_provenance_is_lifted_to_the_page_that_produced_the_value(self):
        rec = fixture(channel_ar='بي إن سبورت 1', channel_provenance={'source': 'carried_forward'})
        cer.apply([rec], {KEY: read_row()})
        self.assertEqual(rec['channel_provenance']['source'], 'early_page_read')


class ItWritesNoValueWhereThePageStatedNone(unittest.TestCase):
    def test_a_page_that_said_not_listed_writes_no_channel_and_records_the_read(self):
        # Pipeline parent 2026-12-11: this test used to pin `writes nothing at all`. That left the row saying
        # `not_published_yet` with no read time, and the centre published it as `not_checked` - an unread fixture - on
        # a fixture that had been read. The value is still never written; the read and its verdict now are.
        rec = fixture()
        n = cer.apply([rec], {KEY: read_row(channel_state='not_listed', channel_ar=None)})
        self.assertEqual(n['not_listed'], 1)
        self.assertEqual(n['applied'], 0)
        self.assertIsNone(rec['channel_ar'])
        self.assertEqual(rec['channel_read_at_utc'], read_row()['read_at_utc'])
        self.assertEqual(rec['channel_state'], 'not_listed')

    def test_a_failed_read_cannot_carry_a_value(self):
        rec = fixture()
        n = cer.apply([rec], {KEY: read_row(channel_state='read_failed')})
        self.assertEqual(n['read_failed'], 1)
        self.assertIsNone(rec['channel_ar'])

    def test_a_value_with_no_read_time_is_not_published(self):
        rec = fixture()
        n = cer.apply([rec], {KEY: read_row(read_at_utc=None)})
        self.assertEqual(n['no_read_time'], 1)
        self.assertIsNone(rec['channel_ar'])


class ItTouchesNothingElse(unittest.TestCase):
    def test_no_commentator_key_is_written(self):
        rec = {'match_key': KEY, 'home_ar': 'ميلان', 'away_ar': 'سندرلاند'}
        before = set(rec)
        cer.apply([rec], {KEY: read_row()})
        written = {k for k in rec if k not in before}
        self.assertEqual(written, {'channel_ar', 'channel_read_at_utc', 'channel_provenance'})
        self.assertFalse([k for k in rec if 'commentator' in k])

    def test_a_commentator_block_in_the_sweep_is_never_read_as_a_name(self):
        rec = fixture()
        cer.apply([rec], {KEY: read_row(commentator_block_seen='حفيظ دراجي')})
        self.assertIsNone(rec.get('commentator_ar'))

    def test_the_writable_list_is_the_contract(self):
        self.assertEqual(set(cer.WRITABLE), {'channel_ar', 'channel_read_at_utc',
                                             'channel_provenance', 'channel_state', 'channel_state_note_ar'})


class TheNameIsTheRegistrys(unittest.TestCase):
    def test_a_name_the_registry_knows_is_published_under_its_spelling(self):
        rec = fixture()
        cer.apply([rec], {KEY: read_row(channel_ar='BEIN SPORTS XTRA 1')}, resolve=lambda n: 'بي إن سبورت إكسترا 1')
        self.assertEqual(rec['channel_ar'], 'بي إن سبورت إكسترا 1')

    def test_a_name_the_registry_does_not_know_is_published_as_the_page_wrote_it(self):
        rec = fixture()
        cer.apply([rec], {KEY: read_row(channel_ar='StarzPlay')}, resolve=lambda n: n)
        self.assertEqual(rec['channel_ar'], 'StarzPlay')


class TheFileItself(unittest.TestCase):
    def test_an_absent_file_changes_nothing(self):
        rec = fixture()
        n = cer.apply([rec], {})
        self.assertEqual(n['applied'], 0)
        self.assertIsNone(rec['channel_ar'])

    def test_the_committed_snapshot_carries_no_commentator_and_no_null_channel(self):
        """The snapshot is shared: the commentator lane writes its own state into the same rows.

        This used to refuse any `commentator` key in the file at all, which was true when this lane was its only
        writer and false since: 47 of 171 rows carry `commentator_state` with `commentator_read_at_utc`, and 20 of
        those say `not_announced_yet` with no name, which is the commentator lane's honest answer rather than a
        half-written claim. The rule that still holds is the one this file is about - this lane never writes a
        commentator field (its WRITABLE list is the contract, tested above), and a name that is published carries
        the time it was read. A blanket ban here failed every run for a fact that is correct.
        """
        rows = cer.load()
        self.assertTrue(rows)
        for key, row in rows.items():
            # a published name is a claim about a read, so it carries the read; a state with no name is a state
            if row.get('commentator_ar'):
                self.assertTrue(row.get('commentator_read_at_utc'), key)
            if row.get('channel_state') == 'not_listed':
                self.assertFalse(row.get('channel_ar'), key)
            if row.get('channel_state') == 'named':
                self.assertTrue(row.get('channel_ar'), key)
                self.assertTrue(row.get('read_at_utc'), key)


if __name__ == '__main__':
    unittest.main()
