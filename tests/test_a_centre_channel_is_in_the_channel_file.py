"""A channel the card publishes is a channel the channel file carries.

Pipeline parent 2026-12-11: 62 rows carried a channel on the card while match_channels carried no broadcast for
the same fixture. The early page lane wrote its read onto the centre and never into the file that carries
channels, so one writer published half the fact: anything reading match_channels for a channel believed the
fixture had none.

Two things are pinned here - the source that writes the read into the file (and skips a channel the row already
carries, because one channel named twice is one channel), and the guard that fails by name when the two files
disagree.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import channel_merge as C  # noqa: E402
import check_centre_channels_are_in_the_channel_file as G  # noqa: E402

KEY = '2026-12-13|19:00|ys:9826|ys:10260'


def centre_row(channel='بي إن سبورت 1', kickoff='2026-12-13T19:00:00Z'):
    return {'match_key': KEY, 'kickoff_utc': kickoff, 'home_ar': 'كريستال بالاس', 'away_ar': 'مانشستر يونايتد',
            'home_team_id': 9826, 'away_team_id': 10260, 'competition_ar': 'الدوري الإنجليزي',
            'channel_ar': channel, 'channel_primary': channel}


def channel_row(broadcasts):
    return {'match_key': KEY, 'canon': '2026-12-13T19:00:00Z|ys:9826|ys:10260',
            'home_name_ar': 'كريستال بالاس', 'away_name_ar': 'مانشستر يونايتد',
            'kickoff_utc': '2026-12-13T19:00:00Z', 'broadcasts': broadcasts, 'pairs': []}


class TheReadIsWrittenIntoTheFile(unittest.TestCase):
    def read(self, rows_doc, rows):
        old = C.EARLY_READS
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'channel_early_reads.json')
            json.dump(rows_doc, open(path, 'w', encoding='utf-8'), ensure_ascii=False)
            C.EARLY_READS = path
            try:
                return C.read_early_page_read(rows)
            finally:
                C.EARLY_READS = old

    def test_a_named_read_becomes_a_broadcast_on_the_row(self):
        got, health = self.read({'rows': [{'match_key': KEY, 'channel_state': 'named',
                                           'channel_ar': 'بي إن سبورت 1'}]},
                                [{'match_key': KEY, 'broadcasts': []}])
        self.assertEqual(got[KEY][0]['channel'], 'بي إن سبورت 1')
        self.assertEqual(health['records'], 1)

    def test_a_read_that_named_nothing_is_not_a_channel(self):
        got, _health = self.read({'rows': [{'match_key': KEY, 'channel_state': 'not_listed',
                                            'channel_ar': None}]},
                                 [{'match_key': KEY, 'broadcasts': []}])
        self.assertEqual(got, {})

    def test_a_channel_the_row_already_carries_is_confirmed_not_written_twice(self):
        # This test used to assert that the early read handed the merge nothing when the row already carried the
        # channel it read. That old behaviour was wrong because silence is indistinguishable from a read that
        # never happened: the merge lost the Arabic name it had just confirmed, the Latin spelling another lane
        # hands in took the slot, and the collapse removed the slot with its platform - one platform value lost
        # every cycle. The read is handed in now, says `already_carried`, and is still not a new record.
        got, health = self.read({'rows': [{'match_key': KEY, 'channel_state': 'named',
                                           'channel_ar': 'بي إن سبورت 1'}]},
                                [{'match_key': KEY, 'broadcasts': [{'channel': 'بي إن سبورت 1'}]}])
        self.assertEqual(health['already_carried'], 1)
        self.assertEqual(health['records'], 0, 'a confirmation is not a new record')
        self.assertEqual([e['channel'] for e in got[KEY]], ['بي إن سبورت 1'])
        self.assertTrue(got[KEY][0]['already_carried'])

    def test_a_fixture_this_run_does_not_carry_is_counted_not_invented(self):
        got, health = self.read({'rows': [{'match_key': '2027-01-15|NA|ys:1|ys:2', 'channel_state': 'named',
                                           'channel_ar': 'بي إن سبورت 3'}]},
                                [{'match_key': KEY, 'broadcasts': []}])
        self.assertEqual(got, {})
        self.assertEqual(health['not_in_this_run'], 1)


class TheGuardFailsByName(unittest.TestCase):
    def test_a_channel_the_file_does_not_carry_is_an_offender(self):
        bad = G.offenders({'matches': [centre_row()]}, {'matches': [channel_row([])]})
        self.assertEqual(len(bad), 1)
        self.assertEqual(bad[0][2], ['بي إن سبورت 1'])

    def test_a_channel_the_file_carries_under_its_own_spelling_is_not_an_offender(self):
        # the file carries the label a source wrote and the card prints the registry's Arabic name: presence,
        # not spelling, is the question
        bad = G.offenders({'matches': [centre_row()]},
                          {'matches': [channel_row([{'channel': 'beIN SPORTS 1'}])]})
        self.assertEqual(bad, [])

    def test_a_row_with_no_channel_on_the_card_is_not_an_offender(self):
        row = centre_row(channel=None)
        self.assertEqual(G.offenders({'matches': [row]}, {'matches': [channel_row([])]}), [])

    def test_a_fixture_the_channel_file_does_not_carry_belongs_to_centre_guard(self):
        # centre_guard already prints it as `centre-only`, and no writer can write onto a row that does not exist
        self.assertEqual(G.offenders({'matches': [centre_row()]}, {'matches': []}), [])


if __name__ == '__main__':
    unittest.main()
