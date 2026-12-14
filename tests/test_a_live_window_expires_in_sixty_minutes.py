"""A live window expires in 60 minutes; a finished result does not.

Owner 2026-12-14 (parent 12:26 and 12:27 Cairo). Measured on the served match_live.json at 10:26Z: 436 rows, 383
carrying a read clock, 382 of those 383 read more than 60 minutes before the serve, the newest read 02:29:42Z, and the
document carried no `data_as_of` at all. What it carried was `source_read_ok` - "the last attempt to read the source
succeeded", which a reader takes as "the data is current" - and a `stale_after_h` of 24, so a file called live called
itself fresh for a day.

The rule the parent set is two rules, not one:
  - a row inside a live window (in play, or kicked off and not finished) whose read is past 60 minutes is not
    available, and says so in the row;
  - a finished match is a historical fact: its date travels with it, it is never hidden, and freshness is not a
    question anyone asks of it.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

from live_from_lane import (stamp_availability, stamp_tick_availability, availability_for,  # noqa: E402
                            FRESH_STALE_AFTER_MIN, FRESH_STALE_AFTER_H)

NOW = '2026-12-14T10:26:00Z'


def row(**kw):
    base = {'match_key': 'k', 'status': 'LIVE', 'kickoff_utc': '2026-12-14T09:00:00Z',
            'read_at_utc': '2026-12-14T10:00:00Z', 'score_as_of_utc': '2026-12-14T10:00:00Z'}
    base.update(kw)
    return base


def run(rows, now=NOW):
    live = {'rows': rows}
    stamp_availability(live, now)
    return live


class ALiveWindowExpiresInSixtyMinutes(unittest.TestCase):
    def test_the_line_is_sixty_minutes_and_the_published_hours_say_the_same(self):
        self.assertEqual(60, FRESH_STALE_AFTER_MIN)
        self.assertEqual(1.0, FRESH_STALE_AFTER_H, 'stale_after_h is still published; 24 was the defect')

    def test_a_live_row_read_sixty_one_minutes_ago_is_not_available(self):
        live = run([row(read_at_utc='2026-12-14T09:25:00Z')])   # 61 minutes
        a = live['rows'][0]['availability']
        self.assertEqual('not_available', a['state'])
        self.assertEqual('مش متاحة', a['ar'], 'the screen word is the point of the field')
        self.assertEqual('no_read_in_60_min', a['reason'])
        self.assertEqual(61, a['read_age_min'])

    def test_a_live_row_read_fifty_nine_minutes_ago_is_live(self):
        live = run([row(read_at_utc='2026-12-14T09:27:00Z')])   # 59 minutes
        self.assertEqual('live', live['rows'][0]['availability']['state'])

    def test_a_finished_result_eight_days_old_is_not_hidden_and_carries_its_date(self):
        r = row(status='FT', read_at_utc='2026-12-05T23:06:52Z', score_as_of_utc='2026-12-05T23:06:52Z')
        live = run([r])
        a = live['rows'][0]['availability']
        self.assertEqual('finished', a['state'], 'a historical result is not made unavailable by its age')
        self.assertEqual('نتيجة نهائية', a['ar'])
        self.assertEqual('2026-12-05T23:06:52Z', a['as_of'], 'the date travels with the result')
        self.assertIn('rows', live, 'the row is still published')

    def test_a_row_whose_kickoff_passed_and_is_not_finished_is_a_live_window(self):
        r = row(status='not_started', kickoff_utc='2026-12-14T09:30:00Z', read_at_utc='2026-12-14T09:00:00Z')
        a = run([r])['rows'][0]['availability']
        self.assertEqual('not_available', a['state'])
        self.assertEqual(86, a['read_age_min'])

    def test_a_live_row_with_no_read_clock_is_not_available_and_says_why(self):
        r = row(read_at_utc=None)
        a = run([r])['rows'][0]['availability']
        self.assertEqual('not_available', a['state'])
        self.assertEqual('no_read_clock', a['reason'], 'absent is its own state, not a stale one')

    def test_the_document_says_the_newest_read_it_holds(self):
        live = run([row(read_at_utc='2026-12-14T02:29:42Z'), row(match_key='b', read_at_utc='2026-12-14T09:40:00Z')])
        self.assertEqual('2026-12-14T09:40:00Z', live['data_as_of'])
        self.assertEqual(46 * 60, live['data_age_s'])
        self.assertEqual(60, live['stale_after_min'])
        self.assertEqual(1.0, live['rows_read_at_range']['stale_after_h'],
                         'the two published limits must say the same thing')

    def test_the_counts_are_published_per_state(self):
        live = run([row(match_key='a', read_at_utc='2026-12-14T09:25:00Z'),
                    row(match_key='b', read_at_utc='2026-12-14T10:25:00Z'),
                    row(match_key='c', status='FT', read_at_utc='2026-12-05T23:06:52Z'),
                    row(match_key='d', status='not_started', kickoff_utc='2026-12-16T18:00:00Z',
                        read_at_utc='2026-12-14T10:00:00Z')])
        self.assertEqual(1, live['rows_live'])
        self.assertEqual(1, live['rows_not_available'])
        self.assertEqual(1, live['rows_finished'])
        self.assertEqual(1, live['rows_upcoming'])


class TheTickCarriesTheSameVerdict(unittest.TestCase):
    def test_a_tick_read_past_the_hour_is_not_available(self):
        lane = {'matches': {'k': {'status': 'LIVE', 'kickoff_utc': '2026-12-14T09:00:00Z',
                                  'read_at_utc': '2026-12-14T09:00:00Z'}}}
        stamp_tick_availability(lane, NOW)
        a = lane['matches']['k']['availability']
        self.assertEqual('not_available', a['state'])
        self.assertEqual('مش متاحة', a['ar'])

    def test_a_tick_read_just_now_is_live(self):
        lane = {'matches': {'k': {'status': 'LIVE', 'kickoff_utc': '2026-12-14T09:00:00Z',
                                  'read_at_utc': '2026-12-14T10:25:00Z'}}}
        stamp_tick_availability(lane, NOW)
        self.assertEqual('live', lane['matches']['k']['availability']['state'])

    def test_the_worker_row_and_the_file_row_are_decided_by_one_function(self):
        row = {'status': 'FT', 'read_at_utc': '2026-12-05T23:06:52Z', 'score_as_of_utc': '2026-12-05T23:06:52Z'}
        self.assertEqual(availability_for(row, __import__('datetime').datetime(2026, 12, 14, 10, 26,
                                                                             tzinfo=__import__('datetime').timezone.utc)),
                         {'state': 'finished', 'ar': 'نتيجة نهائية', 'reason': None, 'read_age_min': 12199,
                          'as_of': '2026-12-05T23:06:52Z'})


if __name__ == '__main__':
    unittest.main(verbosity=2)
