"""A side says when its eleven last changed, not only when it was first seen.

Owner 2026-12-12 (parent): `first_seen_utc` on a published side read 2026-12-10T05:02 for a match on 2026-12-12, and
the source's own `مؤكد` word only arrives after the whistle - so neither stamp could carry an alert that says the
lineup is out. `sheet_last_changed_utc` moves only when the names or the formation move, and is inherited from the
previous build when they do not.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_expected_lineups as B  # noqa: E402


def competitor(names, formation='4-4-2', status='ليس مؤكد', base=100):
    members = []
    for i, n in enumerate(names):
        members.append({'id': base + i, 'name': n, 'statusText': 'Starting',
                        'position': {'id': 2, 'name': 'Defender'}, 'shirtNumber': i + 1})
    return {'id': 1, 'name': 'Liverpool',
            'lineups': {'members': members, 'formation': formation, 'status': status}}


# 2026-12-15 (parent, this lane): a side publishes only as a complete eleven, and a one-letter name is not a
# name the builder will print - so these eleven carry names a source would actually send.
NAMES = ['Ahmed %d' % i for i in range(1, 12)]


def roster(names, base=100):
    """The game's own member list: `player()` reads a man's name from here, keyed by his id, never from the row."""
    return [{'id': base + i, 'name': n} for i, n in enumerate(names)]


class TheSheetSaysWhenItLastChanged(unittest.TestCase):
    def test_a_first_read_stamps_both_fields_the_same(self):
        out, _ = B.side(competitor(NAMES), roster(NAMES), None)
        self.assertEqual(out['first_seen_utc'], out['sheet_last_changed_utc'])

    def test_an_unchanged_sheet_keeps_the_change_time_it_had(self):
        first, _ = B.side(competitor(NAMES), roster(NAMES), None)
        first['sheet_last_changed_utc'] = '2026-12-12T10:00:00+00:00'
        first['first_seen_utc'] = '2026-12-10T05:02:00+00:00'
        again, _ = B.side(competitor(NAMES), roster(NAMES), first)
        self.assertEqual('2026-12-12T10:00:00+00:00', again['sheet_last_changed_utc'],
                         'a sheet that did not change does not claim it just did')
        self.assertEqual('2026-12-10T05:02:00+00:00', again['first_seen_utc'])

    def test_a_changed_eleven_moves_the_change_time(self):
        first, _ = B.side(competitor(NAMES), roster(NAMES), None)
        first['sheet_last_changed_utc'] = '2026-12-12T10:00:00+00:00'
        changed = NAMES[:-1] + ['Late Callup']
        after, _ = B.side(competitor(changed, base=200), roster(changed, base=200), first)
        self.assertNotEqual('2026-12-12T10:00:00+00:00', after['sheet_last_changed_utc'])

    def test_a_changed_formation_moves_the_change_time(self):
        first, _ = B.side(competitor(NAMES, '4-4-2'), roster(NAMES), None)
        first['sheet_last_changed_utc'] = '2026-12-12T10:00:00+00:00'
        after, _ = B.side(competitor(NAMES, '3-5-2'), roster(NAMES), first)
        self.assertNotEqual('2026-12-12T10:00:00+00:00', after['sheet_last_changed_utc'])


if __name__ == '__main__':
    unittest.main()
