"""A rolling window that comes back shorter is held, not refused, and three short reads in a row accept it.

Owner 2026-12-11 (parent): `form` is a last-N list, so its length is a property of how many matches the source
returned, not of what happened on the pitch. Two chips becoming one is a partial read far more often than it is news,
and a single short read must not freeze a 31,000-leaf file: on 2026-12-11 one team's form came back one shorter and
competition_standings.json stood at 09:55:02Z for eighty minutes while the refusal counter climbed to 7.

So the published value is written back, the row says it held and for how many consecutive reads, and the third
consecutive shorter read publishes the source as it states it and keeps the value it replaced. Three reads at the
lane's twenty-minute cadence is an hour of patience: long enough for a source that blinked, short enough that a real
reset is not hidden for a day.
"""
import copy
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_competition_tables as B  # noqa: E402


def row(name, form, read_at='2026-12-11T11:10:37Z'):
    return {'name_ar': name, 'form': list(form), 'read_at': read_at, 'rank': 1}


def doc(rows, merged=None):
    tables = [{'name_ar': 'المجموعة ج', 'rows': rows}]
    rec = {'tables': tables}
    if merged:
        rec['merged_entries'] = {'CAF Confederation Cup': {'tables': [{'name_ar': 'المجموعة ج', 'rows': merged}]}}
    return {'competitions': {'كأس الكونفيدرالية': rec}}


class AShorterFormIsHeld(unittest.TestCase):
    def test_one_short_read_keeps_the_published_value_and_says_so(self):
        published = doc([row('شباب بلوزداد', ['L', 'W'])])
        fresh = doc([row('شباب بلوزداد', ['L'])])
        held = B.hold_shorter_forms(fresh, published)
        r = fresh['competitions']['كأس الكونفيدرالية']['tables'][0]['rows'][0]
        self.assertEqual(held, 1)
        self.assertEqual(r['form'], ['L', 'W'], 'the published window is kept')
        self.assertEqual(r['form_held']['reads'], 1)
        self.assertEqual(r['form_held']['since'], '2026-12-11T11:10:37Z')
        self.assertNotIn('form_short_accepted', r)

    def test_the_second_short_read_counts_up_and_still_holds(self):
        published = doc([row('شباب بلوزداد', ['L', 'W'])])
        published['competitions']['كأس الكونفيدرالية']['tables'][0]['rows'][0]['form_held'] = {
            'value': ['L', 'W'], 'reads': 1, 'since': '2026-12-11T11:10:37Z'}
        fresh = doc([row('شباب بلوزداد', ['L'])])
        B.hold_shorter_forms(fresh, published)
        r = fresh['competitions']['كأس الكونفيدرالية']['tables'][0]['rows'][0]
        self.assertEqual(r['form'], ['L', 'W'])
        self.assertEqual(r['form_held']['reads'], 2)

    def test_the_third_short_read_accepts_the_source_and_keeps_what_it_replaced(self):
        published = doc([row('شباب بلوزداد', ['L', 'W'])])
        published['competitions']['كأس الكونفيدرالية']['tables'][0]['rows'][0]['form_held'] = {
            'value': ['L', 'W'], 'reads': 2, 'since': '2026-12-11T11:10:37Z'}
        fresh = doc([row('شباب بلوزداد', ['L'])])
        B.hold_shorter_forms(fresh, published)
        r = fresh['competitions']['كأس الكونفيدرالية']['tables'][0]['rows'][0]
        self.assertEqual(r['form'], ['L'], 'three consecutive short reads are the source stating itself')
        self.assertNotIn('form_held', r)
        self.assertEqual(r['form_held_before'], ['L', 'W'])
        self.assertEqual(r['form_short_accepted']['reads'], 3)

    def test_a_window_back_at_its_length_clears_the_hold(self):
        published = doc([row('شباب بلوزداد', ['L'])])
        published['competitions']['كأس الكونفيدرالية']['tables'][0]['rows'][0]['form_held'] = {
            'value': ['L', 'W'], 'reads': 2, 'since': '2026-12-11T11:10:37Z'}
        fresh = doc([row('شباب بلوزداد', ['L', 'W'])])
        held = B.hold_shorter_forms(fresh, published)
        r = fresh['competitions']['كأس الكونفيدرالية']['tables'][0]['rows'][0]
        self.assertEqual(held, 0)
        # 2026-12-19 (parent 03:26): the block used to be removed here, and removing it took ten leaves out of
        # competition_standings.json - `form_held` and its five values - so declared_drops refused the file on every
        # run for 150 minutes. The hold still ends; the record of it stays, marked released, so the leaves are still
        # there and a reader can see the hold ended rather than find a hole where it was.
        self.assertIn('form_held', r)
        self.assertTrue(r['form_held']['released'])
        self.assertEqual(r['form_held']['value'], ['L', 'W'])

    def test_the_merged_spellings_are_held_too(self):
        """The same row is published under the competition and every spelling merged into it, and each is a path."""
        published = doc([row('شباب بلوزداد', ['L', 'W'])], merged=[row('شباب بلوزداد', ['L', 'W'])])
        fresh = doc([row('شباب بلوزداد', ['L'])], merged=[row('شباب بلوزداد', ['L'])])
        held = B.hold_shorter_forms(fresh, published)
        self.assertEqual(held, 2)
        entry = fresh['competitions']['كأس الكونفيدرالية']['merged_entries']['CAF Confederation Cup']
        self.assertEqual(entry['tables'][0]['rows'][0]['form'], ['L', 'W'])

    def test_a_row_that_was_not_published_before_is_left_alone(self):
        published = doc([row('شباب بلوزداد', ['L', 'W'])])
        fresh = doc([row('شباب بلوزداد', ['L']), row('فريق جديد', ['L'])])
        B.hold_shorter_forms(fresh, published)
        new = fresh['competitions']['كأس الكونفيدرالية']['tables'][0]['rows'][1]
        self.assertEqual(new['form'], ['L'])
        self.assertNotIn('form_held', new)

    def test_with_nothing_on_disk_nothing_is_touched(self):
        fresh = doc([row('شباب بلوزداد', ['L'])])
        before = copy.deepcopy(fresh)
        self.assertEqual(B.hold_shorter_forms(fresh, None), 0)
        self.assertEqual(fresh, before)


if __name__ == '__main__':
    unittest.main()
