"""A carried value says which file it came from and how old its read is, and one guard counts the stale ones.

Owner 2026-12-09 (parent): twelve paths copy a value out of a previously published file instead of reading it
again, and each recorded a boolean or a note. A boolean cannot be measured, so nothing counted how much of what
the screen shows is old. These assertions pin the mark (a file name and a read time, not a flag) and the single
number the guard publishes beside a file: carried values, and how many of them rest on a read older than six
hours - or on no recorded read at all, which is the same doubt and is counted with them.
"""
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))

import build_match_details_feed as feed
import build_player_names_ar as names_builder
import carry_mark


NOW = dt.datetime(2026, 12, 9, 12, 0, 0, tzinfo=dt.timezone.utc)


class TheMark(unittest.TestCase):
    def test_a_carried_row_names_its_file_and_its_read(self):
        row = carry_mark.mark({}, 'match_center.json', '2026-12-09T05:00:00Z')
        self.assertEqual(row['carried_from'], 'match_center.json')
        self.assertEqual(row['carried_read_at'], '2026-12-09T05:00:00Z')

    def test_a_row_with_no_read_time_still_names_the_file(self):
        row = carry_mark.mark({}, 'player_names_ar.json', None)
        self.assertEqual(row['carried_from'], 'player_names_ar.json')
        self.assertNotIn('carried_read_at', row)

    def test_a_row_that_was_read_this_cycle_has_no_mark(self):
        row = {'utc': 'u1'}
        self.assertEqual(carry_mark.no_read_block([row])['carried'], 0)


class TheGuardThatExpectsZero(unittest.TestCase):
    """A carried value with no read behind it is the defect. Age alone is not: a name does not change."""

    def test_a_carried_value_with_a_read_is_not_red(self):
        rows = [carry_mark.mark({}, 'a.json', '2026-12-09T10:00:00Z')]
        self.assertEqual(carry_mark.no_read_block(rows)['no_read'], 0)

    def test_a_carried_value_with_no_read_is_red(self):
        rows = [carry_mark.mark({}, 'a.json', None)]
        block = carry_mark.no_read_block(rows)
        self.assertEqual((block['carried'], block['no_read']), (1, 1))
        self.assertIn('name no read at all', block['reason'])

    def test_a_name_ten_hours_old_is_not_red(self):
        # the whole point: a name read ten hours ago is not a defect, and re-reading 3902 names every cycle is waste
        rows = [carry_mark.mark({}, 'player_names_ar.json', '2026-12-09T02:00:00Z', 'read')]
        self.assertEqual(carry_mark.no_read_block(rows)['no_read'], 0)

    def test_an_entry_without_a_mark_is_not_counted_even_when_it_is_old(self):
        rows = {'old': {'ar': 'اسم', 'updated_at': '2026-01-01T00:00:00Z'}}
        self.assertEqual(carry_mark.no_read_block(rows)['no_read'], 0)


class TheAgeGuardIsForTheFieldsThatChange(unittest.TestCase):
    def test_age_is_reported_and_says_it_is_not_a_defect(self):
        rows = {'k1': carry_mark.mark({}, 'match_center.json', '2026-12-09T11:00:00Z'),
                'k2': carry_mark.mark({}, 'match_center.json', '2026-12-08T22:00:00Z')}
        block = carry_mark.stale_block(rows, now=NOW)
        self.assertEqual(block['hours'], 6)
        self.assertEqual(block['carried'], 2)
        self.assertEqual(block['older_than_hours'], 1)
        self.assertIn('not a defect', block['reason'])
        self.assertIn('score', block['fields'])


class TheDetailsIndexMarksWhatItCarries(unittest.TestCase):
    def test_a_carried_entry_names_the_index_and_its_last_write(self):
        prev = {'2026-11-01|12:00|ys:1|ys:2': {'match_key': '2026-11-01|12:00|ys:1|ys:2', 'status': 'finished'}}
        index_rows = {}
        carried = feed.carry_forward(prev, index_rows, '2026-12-08T20:00:00Z')
        self.assertEqual(carried, ['2026-11-01|12:00|ys:1|ys:2'])
        row = index_rows['2026-11-01|12:00|ys:1|ys:2']
        self.assertEqual(row['carried_from'], 'match_details/index.json')
        self.assertEqual(row['carried_read_at'], '2026-12-08T20:00:00Z')
        self.assertTrue(row['carried_forward'])

    def test_an_entry_this_cycle_rebuilt_is_not_marked(self):
        prev = {'k': {'match_key': 'k', 'status': 'finished'}}
        index_rows = {'k': {'match_key': 'k', 'status': 'finished'}}
        self.assertEqual(feed.carry_forward(prev, index_rows, '2026-12-08T20:00:00Z'), [])
        self.assertNotIn('carried_from', index_rows['k'])


class TheNamesFileMarksWhatItCarries(unittest.TestCase):
    def test_a_carried_name_keeps_the_time_it_was_read(self):
        prev = {'Zion Suzuki': {'ar': 'زيون سوزوكي', 'athlete_id': '407632',
                                'read_at': '2026-12-08T19:00:00Z'}}
        out, carried = names_builder.carry_forward({}, prev, '2026-12-09T06:00:00Z')
        self.assertEqual(carried, 1)
        self.assertEqual(out['Zion Suzuki']['carried_from'], 'player_names_ar.json')
        self.assertEqual(out['Zion Suzuki']['carried_read_at'], '2026-12-08T19:00:00Z')
        self.assertEqual(out['Zion Suzuki']['carried_read_at_kind'], 'read')

    def test_a_name_from_a_file_that_recorded_no_read_says_so(self):
        # the file says nothing about when this name was read; the carry names the file's write, and says that is
        # what it is - it is not dressed up as a source read
        prev = {'Zion Suzuki': {'ar': 'زيون سوزوكي'}}
        out, _ = names_builder.carry_forward({}, prev, '2026-12-09T06:00:00Z')
        self.assertEqual(out['Zion Suzuki']['carried_read_at'], '2026-12-09T06:00:00Z')
        self.assertEqual(out['Zion Suzuki']['carried_read_at_kind'], 'file_write')
        self.assertEqual(carry_mark.no_read_block(out)['no_read'], 0)

    def test_a_name_this_build_resolved_is_not_marked(self):
        prev = {'Zion Suzuki': {'ar': 'زيون سوزوكي'}}
        out, carried = names_builder.carry_forward({'Zion Suzuki': {'ar': 'زيون سوزوكي'}}, prev, 'x')
        self.assertEqual(carried, 0)
        self.assertNotIn('carried_from', out['Zion Suzuki'])


if __name__ == '__main__':
    unittest.main()


class TheMarkKeepsTheEarliestRead(unittest.TestCase):
    """A second carry is not a second read: the mark must not be refreshed into looking fresh."""

    def test_a_carried_row_carried_again_keeps_its_original_read(self):
        row = carry_mark.mark({}, 'player_names_ar.json', '2026-12-01T10:00:00Z')
        carry_mark.mark(row, 'player_names_ar.json', '2026-12-09T11:00:00Z')
        self.assertEqual(row['carried_read_at'], '2026-12-01T10:00:00Z')
        self.assertEqual(carry_mark.stale_rows([row], now=NOW), [row])

    def test_a_row_that_was_never_carried_takes_the_first_read_it_is_given(self):
        row = carry_mark.mark({}, 'player_names_ar.json', '2026-12-09T11:00:00Z')
        self.assertEqual(row['carried_read_at'], '2026-12-09T11:00:00Z')
