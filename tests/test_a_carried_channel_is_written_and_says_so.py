"""A channel the centre carries from an earlier build is written into the channel file, and says so.

Pipeline parent 2026-12-11 02:05: two fixtures published a channel the centre had carried forward while the
channel file carried no entry for either, so the two files disagreed about the same card. Deleting the channel
would drop a fact the owner can see; leaving it centre-only keeps the disagreement. So the value is written into
both, marked `source: carried_forward`, with the read time of the read that produced it when the centre still holds
one and `read_at: null` with the reason when it does not.

What is pinned here: the value is written and stays marked, it is never presented as a fresh read, a lane that
states the same channel in this run takes the slot back, the centre keeps calling the row carried instead of
promoting it to `named`, and the guard passes the row while listing it.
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
import build_match_center as B  # noqa: E402

KEY = '2027-01-07|20:00|ys:10260|ys:10261'
KEY2 = '2027-01-15|NA|ys:101667|ys:101745'


def centre_row(key=KEY, channel='بي إن سبورت 2', alt=None, read_at=None, source='carried_forward'):
    row = {'match_key': key, 'kickoff_utc': '2027-01-07T20:00:00Z', 'home_ar': 'مانشستر يونايتد',
           'away_ar': 'نيوكاسل', 'home_team_id': 10260, 'away_team_id': 10261,
           'competition_ar': 'الدوري الإنجليزي', 'channel_ar': channel, 'channel_primary': channel,
           'channel_alt': alt, 'channel_provenance': {'source': source, 'source_label': None}}
    if read_at:
        row['channel_read_at_utc'] = read_at
    return row


def channel_row(key=KEY, broadcasts=None, pairs=None):
    return {'match_key': key, 'kickoff_utc': '2027-01-07T20:00:00Z', 'home_name_ar': 'مانشستر يونايتد',
            'away_name_ar': 'نيوكاسل', 'home_team_id': 10260, 'away_team_id': 10261,
            'broadcasts': broadcasts or [], 'pairs': pairs or []}


class TheCarriedChannelIsWritten(unittest.TestCase):
    def read(self, centre_doc, rows):
        old = C.CENTRE
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'match_center.json')
            json.dump(centre_doc, open(path, 'w', encoding='utf-8'), ensure_ascii=False)
            C.CENTRE = path
            try:
                return C.read_centre_carried(rows)
            finally:
                C.CENTRE = old

    def test_a_carried_channel_becomes_a_broadcast_on_the_row(self):
        got, health = self.read({'matches': [centre_row()]}, [channel_row()])
        self.assertEqual(got[KEY][0]['channel'], 'بي إن سبورت 2')
        self.assertEqual(health['records'], 1)

    def test_the_entry_says_it_is_carried(self):
        got, _health = self.read({'matches': [centre_row()]}, [channel_row()])
        self.assertEqual(got[KEY][0]['source'], 'carried_forward')

    def test_the_read_time_is_the_one_the_centre_kept(self):
        got, health = self.read({'matches': [centre_row(read_at='2026-12-05T23:06:52Z')]}, [channel_row()])
        self.assertEqual(got[KEY][0]['read_at'], '2026-12-05T23:06:52Z')
        self.assertEqual(health['no_read_time'], 0)

    def test_no_read_time_is_null_and_the_reason_is_written(self):
        got, health = self.read({'matches': [centre_row()]}, [channel_row()])
        self.assertIsNone(got[KEY][0]['read_at'])
        self.assertIn('لا يُدّعى لها وقت قراءة', got[KEY][0]['read_at_reason'])
        self.assertEqual(health['no_read_time'], 1)

    def test_every_channel_the_centre_publishes_is_written(self):
        got, _health = self.read({'matches': [centre_row(channel='بي إن سبورت 3', alt='TIME Sport')]},
                                 [channel_row()])
        # the card prints the registry's Arabic name for a channel the book knows, so the expected name is the
        # registry's - read from the registry (its Arabic name and its aliases), not typed here
        known = {}
        for c in C.registry_channels():
            for s in [c.get('channel_ar')] + list(c.get('aliases_ar') or []):
                if s:
                    known.setdefault(C._rid(s), c.get('channel_ar') or s)
        alt = known.get(C._rid('TIME Sport'), 'TIME Sport')
        self.assertEqual(sorted(e['channel'] for e in got[KEY]), sorted(['بي إن سبورت 3', alt]))
        self.assertEqual(len(got[KEY]), 2)

    def test_a_channel_the_row_already_carries_is_confirmed_not_written_twice(self):
        # This test used to assert that a lane which found the value already carried handed the merge nothing at
        # all. That old behaviour was wrong because silence is indistinguishable from a lane that never looked:
        # the merge dropped the row's Arabic name, the Latin spelling another lane hands in took the slot, and
        # the collapse then removed the slot with its platform - one platform value lost every cycle. The record
        # is handed in now, says `already_carried`, and is still not counted as a new write.
        row = channel_row(broadcasts=[{'channel': 'بي إن سبورت 2', 'source': 'ysscores'}])
        got, health = self.read({'matches': [centre_row()]}, [row])
        self.assertEqual(health['already_carried'], 1)
        self.assertEqual(health['records'], 0, 'a confirmation is not a new record')
        self.assertEqual([e['channel'] for e in got[KEY]], ['بي إن سبورت 2'])
        self.assertTrue(got[KEY][0]['already_carried'])
        self.assertEqual(got[KEY][0]['source'], C.CARRIED)

    def test_a_row_read_this_build_is_not_carried(self):
        got, _health = self.read({'matches': [centre_row(source='ysscores')]}, [channel_row()])
        self.assertEqual(got, {})

    def test_a_fixture_this_run_does_not_carry_is_counted_not_invented(self):
        got, health = self.read({'matches': [centre_row(key=KEY2)]}, [channel_row()])
        self.assertEqual(got, {})
        self.assertEqual(health['not_in_this_run'], 1)


class TheEntryStaysCarriedThroughTheMerge(unittest.TestCase):
    def merged(self, recs_by_source, rows):
        ids = C.channel_ids()
        return C.merge_match(recs_by_source, ids)

    def test_the_broadcast_carries_the_mark(self):
        got = self.merged({'centre_carried': [{'platform': None, 'channel': 'بي إن سبورت 2', 'commentator': None,
                                               'source': 'carried_forward', 'read_at': None,
                                               'read_at_reason': C.NO_READ_REASON}]}, [channel_row()])
        self.assertEqual(got[0]['source'], 'carried_forward')
        self.assertIsNone(got[0]['read_at'])
        self.assertEqual(got[0]['read_at_reason'], C.NO_READ_REASON)

    def test_a_carried_copy_does_not_confirm_itself(self):
        got = self.merged({'centre_carried': [{'platform': None, 'channel': 'بي إن سبورت 2', 'commentator': None,
                                               'source': 'carried_forward', 'read_at': None}]}, [channel_row()])
        self.assertNotEqual(got[0]['state'], 'confirmed')

    def test_a_fresh_read_of_the_same_channel_takes_the_slot(self):
        got = self.merged({'centre_carried': [{'platform': None, 'channel': 'بي إن سبورت 2', 'commentator': None,
                                               'source': 'carried_forward', 'read_at': None}],
                           'ysscores': [{'platform': 'beIN', 'channel': 'بي إن سبورت 2', 'commentator': None}]},
                          [channel_row()])
        self.assertNotEqual(got[0].get('source'), 'carried_forward')
        self.assertNotIn('read_at_reason', got[0])


class TheCentreKeepsSayingCarried(unittest.TestCase):
    def test_a_row_whose_channel_comes_from_a_carried_entry_keeps_the_carried_state(self):
        rec = {'channel_ar': 'بي إن سبورت 2'}
        ch = {'broadcasts': [{'channel': 'بي إن سبورت 2', 'source': 'carried_forward', 'read_at': None}]}
        B.label_provenance(rec, None, ch)
        self.assertEqual(rec['channel_provenance']['source'], 'carried_forward')
        self.assertEqual(rec['channel_state'], 'carried_forward')
        self.assertTrue(rec['channel_state_note_ar'])

    def test_a_fresh_broadcast_is_still_labelled_match_channels(self):
        rec = {'channel_ar': 'بي إن سبورت 2'}
        ch = {'broadcasts': [{'channel': 'بي إن سبورت 2', 'source': None, 'state': 'single'}]}
        B.label_provenance(rec, None, ch)
        self.assertEqual(rec['channel_provenance']['source'], 'match_channels')
        self.assertNotIn('channel_state', rec)

    def test_the_read_label_does_not_promote_a_carried_entry(self):
        # the channels file states this channel because the centre carried it there; a checked_at on the entry does
        # not turn it into a read this build
        rec = {'channel_ar': 'بي إن سبورت 2',
               'channel_provenance': {'source': 'carried_forward', 'source_label': None}}
        ch = {'broadcasts': [{'channel': 'بي إن سبورت 2', 'source': 'carried_forward', 'read_at': None,
                              'checked_at': '2026-12-05T23:06:52Z'}]}
        B.apply_channel_read(rec, ch)
        self.assertEqual(rec['channel_provenance']['source'], 'carried_forward')
        self.assertIsNone(rec['channel_provenance']['read_at'])
        self.assertEqual(rec['channel_state'], 'carried_forward')
        self.assertTrue(rec['channel_state_note_ar'])

    def test_a_fresh_entry_still_promotes_the_label(self):
        rec = {'channel_ar': 'بي إن سبورت 2',
               'channel_provenance': {'source': 'carried_forward', 'source_label': None}}
        ch = {'broadcasts': [{'channel': 'بي إن سبورت 2', 'checked_at': '2026-12-10T20:00:00Z'}]}
        B.apply_channel_read(rec, ch)
        self.assertEqual(rec['channel_provenance']['source'], 'match_channels')
        self.assertNotIn('channel_state', rec)


class TheGuardPassesItAndListsIt(unittest.TestCase):
    def test_a_carried_entry_is_not_an_offender(self):
        centre = {'matches': [centre_row()]}
        channels = {'matches': [channel_row(broadcasts=[{'channel': 'بي إن سبورت 2',
                                                         'source': 'carried_forward', 'read_at': None}])]}
        self.assertEqual(G.offenders(centre, channels), [])
        held = G.carried_entries(centre, channels)
        self.assertEqual(len(held), 1)
        self.assertEqual(held[0][2]['channel'], 'بي إن سبورت 2')

    def test_a_published_channel_the_file_does_not_carry_is_still_an_offender(self):
        centre = {'matches': [centre_row()]}
        channels = {'matches': [channel_row()]}
        self.assertEqual(len(G.offenders(centre, channels)), 1)
        self.assertEqual(G.carried_entries(centre, channels), [])


if __name__ == '__main__':
    unittest.main()
