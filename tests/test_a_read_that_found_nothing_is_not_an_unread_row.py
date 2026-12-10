"""A read that found nothing is not an unread row.

Pipeline parent 2026-12-11: the early channel read records a page that says «غير مدرج» as `not_listed`, and the lane
used to write nothing at all for that row. The row kept an older `not_published_yet` word and no read time, so the
centre published it as `not_checked` - "nobody looked at this fixture" - on a fixture that had been read. Measured on
the served centre: the eight English Championship fixtures inside the 24-48h window were all in
pipeline/channel_early_reads.json as `not_listed`, and all eight were published as `not_checked` / `not_published_yet`.

`not_listed` (a read happened and the source named nothing) and `not_checked` (no read at all) are two different
facts. The row has to keep them apart, and this module writes no channel value for either of them.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import channel_early_reads as E  # noqa: E402
import build_match_center as B  # noqa: E402

READ_AT = '2026-12-11T01:00:00Z'


def row(key='2026-12-12|12:30|ys:1|ys:2'):
    """A centre row with no channel, in the shape the previous build left it."""
    return {'match_key': key, 'channel_ar': None, 'channel_state': 'not_published_yet'}


class TestAReadThatFoundNothing(unittest.TestCase):
    def test_the_read_lands_on_the_row_and_no_channel_is_invented(self):
        rec = row()
        counts = E.apply([rec], {rec['match_key']: {'channel_state': 'not_listed', 'read_at_utc': READ_AT}})
        self.assertEqual(counts['not_listed'], 1)
        self.assertEqual(counts['applied'], 0)
        self.assertIsNone(rec.get('channel_ar'))
        self.assertEqual(rec.get('channel_read_at_utc'), READ_AT)
        self.assertEqual(rec.get('channel_state'), 'not_listed')

    def test_the_centre_publishes_it_as_a_read_not_as_an_unread_row(self):
        rec = row()
        E.apply([rec], {rec['match_key']: {'channel_state': 'not_listed', 'read_at_utc': READ_AT}})
        B.settle_channel_provenance({'matches': [rec]})
        prov = rec['channel_provenance']
        self.assertEqual(prov['state'], B.CHANNEL_STATE_NONE_AVAILABLE)
        self.assertEqual(prov['checked_at'], READ_AT)
        self.assertNotEqual(prov['state'], B.CHANNEL_STATE_NOT_CHECKED)

    def test_a_row_nobody_read_still_says_not_checked(self):
        rec = row('2026-12-13|15:00|ys:3|ys:4')
        E.apply([rec], {})
        B.settle_channel_provenance({'matches': [rec]})
        prov = rec['channel_provenance']
        self.assertEqual(prov['state'], B.CHANNEL_STATE_NOT_CHECKED)
        self.assertIsNone(prov['checked_at'])

    def test_the_two_states_are_told_apart_on_one_page(self):
        # the same build, two rows: one read and found nothing, one never read
        read = row('2026-12-12|12:30|ys:1|ys:2')
        unread = row('2026-12-13|15:00|ys:3|ys:4')
        E.apply([read, unread], {read['match_key']: {'channel_state': 'not_listed', 'read_at_utc': READ_AT}})
        B.settle_channel_provenance({'matches': [read, unread]})
        self.assertNotEqual(read['channel_provenance']['state'], unread['channel_provenance']['state'])
        self.assertIsNotNone(read['channel_provenance']['checked_at'])
        self.assertIsNone(unread['channel_provenance']['checked_at'])


if __name__ == '__main__':
    unittest.main()
