#!/usr/bin/env python3
"""The live lane applies the commentator names from the fill file, so the file it owns is the only one it writes.

Owner 2026-12-18 (parent 09:13 EET). `match_live.json` read `23:01:16Z` for ten hours while `live_ticks.json` was
minutes old, and the last commit that touched it was the commentator lane's (`live: commentator_ar refresh`,
18bb0a4c at 06:27:51Z): that lane merged `commentator_ar` into the rows and pushed a copy of a document it never
rebuilt, overwriting the live lane's fresher one. A file that says it is live and is ten hours old is worse than no
file, because the screen shows it as current.

So the live lane is the writer, and the name comes from the file the commentator lane does own:
`pipeline/commentator_fill.json` rows carry `match_key`, `commentator_ar` and `state`.

The property that makes applying it every cycle safe: a row that already carries the name is not written again, so a
cycle that reads the same fill changes nothing.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import live_from_lane as L  # noqa: E402


def _root(fills):
    root = tempfile.mkdtemp()
    os.makedirs(os.path.join(root, 'pipeline'))
    with open(os.path.join(root, 'pipeline', 'commentator_fill.json'), 'w', encoding='utf-8') as fh:
        json.dump({'rows': fills}, fh, ensure_ascii=False)
    return root


def _live(names=()):
    return {'rows': [{'match_key': 'k1', 'score': {'home': 1, 'away': 0}},
                     {'match_key': 'k2', 'score': {'home': 0, 'away': 0}}]}


class TheLiveLaneCarriesTheCommentatorName(unittest.TestCase):
    def test_an_announced_name_reaches_its_row(self):
        root = _root([{'match_key': 'k1', 'commentator_ar': 'بكر علوان', 'state': 'announced'}])
        live = _live()
        self.assertEqual(L.apply_the_commentator_names_the_fill_file_carries(live, root), 1)
        self.assertEqual(live['rows'][0]['commentator_ar'], 'بكر علوان')
        self.assertEqual(live['rows'][0]['commentator_source'], 'commentator_fill.json')

    def test_the_same_fill_applied_twice_writes_nothing_the_second_time(self):
        root = _root([{'match_key': 'k1', 'commentator_ar': 'بكر علوان', 'state': 'announced'}])
        live = _live()
        L.apply_the_commentator_names_the_fill_file_carries(live, root)
        self.assertEqual(L.apply_the_commentator_names_the_fill_file_carries(live, root), 0)

    def test_a_row_with_no_name_in_the_fill_is_left_alone(self):
        root = _root([{'match_key': 'k1', 'commentator_ar': '', 'state': 'announced'},
                      {'match_key': 'k2', 'commentator_ar': 'x', 'state': 'not_announced'}])
        live = _live()
        self.assertEqual(L.apply_the_commentator_names_the_fill_file_carries(live, root), 0)
        self.assertNotIn('commentator_ar', live['rows'][0])

    def test_no_fill_file_is_no_change(self):
        empty = tempfile.mkdtemp()
        self.assertEqual(L.apply_the_commentator_names_the_fill_file_carries(_live(), empty), 0)




class TheFileSaysWhenItWasLastRead(unittest.TestCase):
    """A quiet morning must not make a live file look dead.

    Owner 2026-12-18 (parent 09:27 EET): the served `match_live.json` read `generated_utc` and `last_read_utc`
    23:01:16Z at 07:27Z - ten hours old - while the lane had read its source every five minutes and published the
    same bytes, because `save_feed` moves the marker only when the content changes. `read_at` is the second clock:
    `last_read_at` says the lane looked, the marker says the rows moved.
    """

    def test_save_feed_is_given_the_read_clock(self):
        path = os.path.join(ROOT, 'scripts', 'live_from_lane.py')
        with open(path, encoding='utf-8') as fh:
            body = '\n'.join(ln for ln in fh.read().splitlines() if not ln.strip().startswith('#'))
        call = [ln for ln in body.splitlines() if 'save_feed(p, live' in ln]
        self.assertTrue(call, 'the match_live write is not found')
        self.assertIn('read_at=now', ' '.join(call),
                      'the write does not carry the read clock, so a quiet cycle publishes the same bytes and the '
                      'file ages without anything being wrong')


if __name__ == '__main__':
    unittest.main()
