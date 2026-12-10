"""The reread worker: a clock is converted in the zone its page named, and every correction it builds carries a reason.

Owner 2026-12-09 (parent 07:41). Two defects are pinned here, both found by reading the worker against the reader:

  - `ys_day_fixtures.kickoff_utc` takes the zone the page printed for that session, and this worker called it with
    two arguments and read `ydf.PACIFIC` to choose a day page. Applying the reader fix alone would have taken the
    worker down on its first run - a correct gate over a broken caller.
  - the correction it built carried no `kickoff_policy`, which is the field the applier asks for, so every correction
    from this lane would have been refused the moment that gate landed. The reason is not invented in the worker: a
    move back to a value the row's own kickoff_sources[] records is `restored_from_source`; a move to a time nothing
    on the row records has no name yet and is refused out loud instead of written without one.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import kickoff_policy as KP  # noqa: E402
import kickoff_reread_worker as W  # noqa: E402
import ys_day_fixtures as YDF  # noqa: E402

ROW = {'match_key': '2026-12-10|19:45|ys:8468|ys:10264', 'kickoff_utc': '2026-12-10T19:45:00Z',
       'kickoff_sources': [{'kind': 'listing_read', 'url': 'u1', 'read_at_utc': '2026-12-08T12:32:24Z',
                            'value_utc': '2026-12-10T17:45:00Z'}]}
IDS = ['8468', '10264']   # the listing prints the bare ids; the key adds the ys: prefix


def listing(clock, zone='Africa/Cairo'):
    return {'2026-12-10': {'rows': [{'ids': IDS, 'clock': clock}], 'url': 'u2',
                           'read_at_utc': '2026-12-09T05:06:09Z', 'zone': zone}}


class NoZoneMeansNoTime(unittest.TestCase):
    def test_a_listing_that_prints_no_zone_converts_nothing_and_says_why(self):
        plan = W.plan([ROW], listing(('07', '45', 'م'), zone=None))
        self.assertEqual(plan['corrections'], [])
        self.assertEqual(len(plan['refused']), 1)
        self.assertIn('zone', plan['refused'][0]['why'])

    def test_the_day_page_is_chosen_with_the_fallback_that_is_not_a_conversion(self):
        self.assertEqual(YDF.LISTING_ZONE_FALLBACK.key, 'America/Los_Angeles')
        self.assertFalse(hasattr(YDF, 'PACIFIC'), 'the conversion constant is back: a clock has no fixed zone')
        self.assertEqual(W.listing_day(ROW), '2026-12-10')


class EveryCorrectionCarriesAReason(unittest.TestCase):
    def test_a_move_back_to_a_recorded_value_is_restored_from_source(self):
        plan = W.plan([ROW], listing(('07', '45', 'م')))
        self.assertEqual(len(plan['corrections']), 1)
        c = plan['corrections'][0]
        self.assertEqual(c['kickoff_utc'], '2026-12-10T17:45:00Z')
        self.assertEqual(c['reason'], KP.SLOT_RESTORED)
        row = W.correction_patch(c)['corrections'][0]['row']
        self.assertEqual(row['kickoff_policy'], 'restored_from_source')
        self.assertEqual(row['match_key'], '2026-12-10|17:45|ys:8468|ys:10264')

    def test_a_new_time_comes_with_the_read_that_gave_it(self):
        # Owner 2026-12-09 (parent 07:45): a name alone would authorise a write, so `replaced_by_newer_read` is only
        # allowed together with a complete new source record on the same op - the time and its evidence move together.
        # Pipeline parent 2026-12-10: the fixture moved from 08:45 to 08:15 on purpose. A read exactly one hour from
        # the row's previous reading is now refused as a display zone, so the correction path is exercised with a
        # half-hour gap - the shape a moved kickoff actually has.
        plan = W.plan([ROW], listing(('08', '15', 'م')))
        self.assertEqual(len(plan['corrections']), 1)
        c = plan['corrections'][0]
        self.assertEqual(c['kickoff_utc'], '2026-12-10T18:15:00Z')
        self.assertEqual(c['reason'], KP.REASON_REPLACED_BY_NEWER_READ)
        self.assertEqual(c['entry']['value_utc'], '2026-12-10T18:15:00Z')
        row = W.correction_patch(c)['corrections'][0]['row']
        self.assertEqual(row['kickoff_policy'], 'replaced_by_newer_read')
        self.assertEqual([x['value_utc'] for x in row['kickoff_sources']], ['2026-12-10T18:15:00Z'])

    def test_a_new_time_without_a_complete_source_record_is_refused(self):
        # the read that produced the clock is what makes the correction checkable; without it there is nothing to move
        broken = listing(('08', '15', 'م'))
        broken['2026-12-10']['read_at_utc'] = ''
        plan = W.plan([ROW], broken)
        self.assertEqual(plan['corrections'], [])
        self.assertEqual(len(plan['refused']), 1)
        self.assertIn('move together or neither moves', plan['refused'][0]['why'])

    def test_two_reads_of_one_page_a_whole_number_of_hours_apart_are_refused(self):
        """The 2026-12-10 case, as a test: the row's previous read says 19:30Z in America/Los_Angeles and the same
        page printed 01:30 م under a label of Asia/Riyadh, nine hours from the published time. Nine is not in
        ZONE_TRAP_HOURS, which is why the old rule let it through."""
        row = {'match_key': '2026-12-11|10:30|ys:9790|ys:10189', 'kickoff_utc': '2026-12-11T19:30:00Z',
               'fixture_layer_source': {'kind': 'listing_read', 'url': 'u1', 'read_at_utc': '2026-12-08T12:32:24Z',
                                        'value_utc': '2026-12-11T19:30:00Z', 'source_display_zone': 'America/Los_Angeles',
                                        'raw_clock': '11:30 ص'}}
        got = {'2026-12-11': {'rows': [{'ids': ['9790', '10189'], 'clock': ('01', '30', 'م')}], 'url': 'u1',
                              'read_at_utc': '2026-12-10T10:50:27Z', 'zone': 'Asia/Riyadh'}}
        plan = W.plan([row], got)
        self.assertEqual(plan['corrections'], [])
        self.assertEqual(1, len(plan['refused']))
        why = plan['refused'][0]['why']
        self.assertIn('two reads of the same page are 9 hours apart', why)
        self.assertIn('America/Los_Angeles', why)
        self.assertIn('Asia/Riyadh', why)
        self.assertEqual(9, plan['refused'][0]['zone_offset_hours'])

    def test_a_whole_hour_is_enough_and_a_half_hour_is_a_moved_kickoff(self):
        self.assertTrue(W.is_a_zone_shift(1.0))
        self.assertTrue(W.is_a_zone_shift(-9.0))
        self.assertFalse(W.is_a_zone_shift(0.5))
        self.assertFalse(W.is_a_zone_shift(0.0))
        self.assertFalse(W.is_a_zone_shift(None))

    def test_a_listing_that_agrees_records_the_read_and_moves_nothing(self):
        plan = W.plan([ROW], listing(('09', '45', 'م')))
        self.assertEqual(plan['corrections'], [])
        self.assertEqual(len(plan['recorded']), 1)


if __name__ == '__main__':
    unittest.main()
