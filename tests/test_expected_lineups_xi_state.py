#!/usr/bin/env python3
"""Three worlds, three labels: an XI the source published, an XI it has not published, and an empty parse of ours.

Owner 2026-12-09 07:55 Cairo (parent): `side()` returned None for two different worlds and the file called both
`none`. "The source has not named an XI yet" is a wait the user can sit through; "I read the page, it called men
starting, and I produced zero players" is our defect and has to show. The 34 `none` fixtures on the 05:33Z file all
carried zero members, so the label was true that day - the condition is live, not hypothetical.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import build_expected_lineups as b  # noqa: E402

PHOTOS = [{'id': 1, 'name': 'لاعب أول'}, {'id': 2, 'name': 'لاعب تاني'}]


def comp(members, status='ليس مؤكد'):
    return {'id': 5, 'name': 'فريق', 'lineups': {'members': members, 'status': status}}


def starter(pid=1, pos=1):
    return {'id': pid, 'position': {'id': pos}, 'statusText': 'starting', 'jerseyNumber': 9}


class TheThreeWorlds(unittest.TestCase):
    def test_a_source_that_published_an_xi_is_parsed(self):
        out, how = b.side(comp([starter()]), PHOTOS, None)
        self.assertEqual(how, b.XI_PARSED)
        self.assertTrue(out['starters'])

    def test_a_page_with_no_starting_row_is_not_published(self):
        out, how = b.side(comp([]), PHOTOS, None)
        self.assertIsNone(out)
        self.assertEqual(how, b.XI_NOT_PUBLISHED)

    def test_a_bench_only_page_is_not_published(self):
        # the page names substitutes and no XI: nothing is starting, so there is no XI to draw yet
        bench = dict(starter(), statusText='substitute')
        out, how = b.side(comp([bench]), PHOTOS, None)
        self.assertIsNone(out)
        self.assertEqual(how, b.XI_NOT_PUBLISHED)

    def test_a_page_that_calls_men_starting_and_yields_none_is_read_zero(self):
        # position id 99 is not one this builder can place, so every member parses to nothing
        out, how = b.side(comp([starter(pos=99), starter(pid=2, pos=98)]), PHOTOS, None)
        self.assertIsNone(out)
        self.assertEqual(how, b.XI_READ_ZERO)


class TheRowState(unittest.TestCase):
    def test_both_sides_parsed(self):
        self.assertEqual(b.xi_row_state({'x': 1}, {'y': 1}, b.XI_PARSED, b.XI_PARSED), ('both', None))

    def test_one_side_parsed(self):
        state, reason = b.xi_row_state({'x': 1}, None, b.XI_PARSED, b.XI_NOT_PUBLISHED)
        self.assertEqual((state, reason), ('one_side', None))

    def test_an_empty_parse_is_never_none(self):
        state, reason = b.xi_row_state(None, None, b.XI_READ_ZERO, b.XI_NOT_PUBLISHED)
        self.assertEqual(state, b.XI_READ_ZERO)
        self.assertNotEqual(state, 'none')
        self.assertEqual(reason, b.READ_ZERO_AR)

    def test_nothing_published_on_either_side_is_none(self):
        self.assertEqual(b.xi_row_state(None, None, b.XI_NOT_PUBLISHED, b.XI_NOT_PUBLISHED),
                         ('none', b.NO_XI_AR))

    def test_the_two_states_do_not_share_a_reason(self):
        self.assertNotEqual(b.READ_ZERO_AR, b.NO_XI_AR)


if __name__ == '__main__':
    unittest.main()
