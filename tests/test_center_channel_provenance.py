"""Every row with no channel says why it has none, and a row nobody read does not pretend otherwise.

The old file published a null `channel_ar` beside a state word, so "nobody looked" and "a source was read and named no
broadcaster" arrived the same. `channel_provenance` carries `{state, reason, checked_at}` and the two states stay
distinct: `not_checked` is published as it is, with the row's own token as its reason, while `none_available` carries
the note the read produced.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_center as bmc  # noqa: E402

NOTE_ANNOUNCED = 'لم يذكر أي مصدر ناقلاً لهذه المباراة'
NOTE_WAITING = 'لم يُعلن ناقل هذه المباراة بعد، والمسابقة مستمرة'


def row(state=None, note=None, read_at=None, channel=None, prov=None):
    r = {'match_key': 'k', 'channel_ar': channel}
    if state:
        r['channel_state'] = state
    if note:
        r['channel_state_note_ar'] = note
    if read_at:
        r['read_at_utc'] = read_at
    if prov is not None:
        r['channel_provenance'] = prov
    return r


class TheReasonARowHasNoChannel(unittest.TestCase):
    def test_a_row_nothing_read_is_not_checked_and_does_not_borrow_the_note(self):
        doc = {'matches': [row(state='not_published_yet', note=NOTE_WAITING)]}
        nc, na = bmc.settle_channel_provenance(doc)
        self.assertEqual((nc, na), (1, 0))
        prov = doc['matches'][0]['channel_provenance']
        self.assertEqual(prov['state'], 'not_checked')
        # the note claims the broadcaster has not been announced; a row nobody read cannot stand behind that
        self.assertEqual(prov['reason'], 'not_published_yet')
        self.assertIsNone(prov['checked_at'])
        # and the row's own note is still where it was
        self.assertEqual(doc['matches'][0]['channel_state_note_ar'], NOTE_WAITING)

    def test_a_row_a_source_read_and_found_empty_is_none_available(self):
        doc = {'matches': [row(state='no_broadcaster_named', note=NOTE_ANNOUNCED,
                               read_at='2026-12-10T09:00:00Z')]}
        nc, na = bmc.settle_channel_provenance(doc)
        self.assertEqual((nc, na), (0, 1))
        prov = doc['matches'][0]['channel_provenance']
        self.assertEqual(prov['state'], 'none_available')
        self.assertEqual(prov['reason'], NOTE_ANNOUNCED)
        self.assertEqual(prov['checked_at'], '2026-12-10T09:00:00Z')

    def test_the_state_word_alone_is_not_evidence_of_a_read(self):
        """All 15 rows saying `no_broadcaster_named` on the served file carry no read time: the word is a claim."""
        doc = {'matches': [row(state='no_broadcaster_named', note=NOTE_ANNOUNCED)]}
        nc, na = bmc.settle_channel_provenance(doc)
        self.assertEqual((nc, na), (1, 0))
        prov = doc['matches'][0]['channel_provenance']
        self.assertEqual(prov['state'], 'not_checked')
        self.assertEqual(prov['reason'], 'no_broadcaster_named')
        self.assertIsNone(prov['checked_at'])

    def test_a_row_with_no_state_at_all_still_says_it_was_not_read(self):
        doc = {'matches': [row()]}
        bmc.settle_channel_provenance(doc)
        prov = doc['matches'][0]['channel_provenance']
        self.assertEqual(prov['state'], 'not_checked')
        self.assertEqual(prov['reason'], bmc.CHANNEL_NOTHING_READ)

    def test_a_row_that_has_a_channel_is_left_alone(self):
        doc = {'matches': [row(state='not_published_yet', channel='بي إن سبورت 1')]}
        self.assertEqual(bmc.settle_channel_provenance(doc), (0, 0))
        self.assertNotIn('channel_provenance', doc['matches'][0])

    def test_a_provenance_dict_already_on_the_row_keeps_its_keys(self):
        old = {'source': 'match_channels', 'source_label': 'match_channels.json'}
        doc = {'matches': [row(state='not_published_yet', prov=old)]}
        bmc.settle_channel_provenance(doc)
        prov = doc['matches'][0]['channel_provenance']
        self.assertEqual(prov['source'], 'match_channels')
        self.assertEqual(prov['source_label'], 'match_channels.json')
        self.assertEqual(prov['state'], 'not_checked')

    def test_a_row_that_was_read_but_whose_box_passed_is_none_available(self):
        """The 48 `box_overdue` rows carry a source url and a read time: a page was read and named no channel."""
        doc = {'matches': [row(state='box_overdue', note=NOTE_WAITING, read_at='2026-12-10T09:00:00Z')]}
        nc, na = bmc.settle_channel_provenance(doc)
        self.assertEqual((nc, na), (0, 1))
        prov = doc['matches'][0]['channel_provenance']
        self.assertEqual(prov['state'], 'none_available')
        self.assertEqual(prov['reason'], NOTE_WAITING)
        self.assertEqual(prov['checked_at'], '2026-12-10T09:00:00Z')

    def test_none_available_never_carries_a_null_checked_at(self):
        doc = {'matches': [row(state='no_broadcaster_named', note=NOTE_ANNOUNCED, read_at='2026-12-10T09:00:00Z'),
                           row(state='no_broadcaster_named', note=NOTE_ANNOUNCED)]}
        bmc.settle_channel_provenance(doc)
        for r in doc['matches']:
            prov = r['channel_provenance']
            if prov['state'] == 'none_available':
                self.assertIsNotNone(prov['checked_at'])
            else:
                self.assertIsNone(prov['checked_at'])

    def test_it_runs_before_the_file_is_written(self):
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts',
                            'build_match_center.py')
        with open(path, encoding='utf-8') as f:
            src = f.read()
        self.assertLess(src.index('settle_channel_provenance(doc)'),
                        src.index('changed, marker = save_feed(CENTER, doc)'))


if __name__ == '__main__':
    unittest.main()
