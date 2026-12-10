#!/usr/bin/env python3
"""A page slot holds a page, and a domain match is on the boundary, never a substring.

2026-12-10: 179 events carried the word `fotmob` where the page belongs - the string itself, no URL
- and 137 of them were `two_source_agree` on the strength of it. A witness that is not a page was adding
confidence that did not exist. FotMob is not a source this repo may use, so its trace is removed, not labelled.
624 events carried their page as a bare string, which is why half the witnesses in the file had a page and no
moment at all.
"""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

_spec = importlib.util.spec_from_file_location('build_match_events', os.path.join(ROOT, 'scripts',
                                                                                  'build_match_events.py'))
B = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(B)

YS = 'https://www.ysscores.com/ar/match/6050016/x'
FG = 'https://www.filgoal.com/matches/1/x'


def ev(urls, state='two_source_agree'):
    return {'type': 'goal', 'state': state, 'source_urls': urls}


def run(events):
    rows = [{'events': events}]
    return B.normalise_event_pages(rows), rows[0]['events']


class ADomainIsADomain(unittest.TestCase):
    def test_filgoal_is_not_goal_com(self):
        # the trap: 'filgoal.com' contains the letters 'goal.com', and a substring test counted 244 pages as
        # goal.com before this existed. The check belongs in a test, not in a head.
        self.assertEqual(B._page_host('https://www.filgoal.com/matches/1/x'), 'www.filgoal.com')

    def test_a_word_is_not_a_host(self):
        self.assertIsNone(B._page_host('fotmob'))
        self.assertIsNone(B._page_host(''))
        self.assertIsNone(B._page_host(None))

    def test_the_centre_reads_goal_com_on_the_boundary_too(self):
        sys.path.insert(0, os.path.join(ROOT, 'scripts'))
        import importlib.util as u
        spec = u.spec_from_file_location('bmc', os.path.join(ROOT, 'scripts', 'build_match_center.py'))
        C = u.module_from_spec(spec)
        spec.loader.exec_module(C)
        name = 'عصام الشوالي'
        filgoal = {'pairs': [{'commentator': name, 'sources': ['x'], 'source_url': FG}]}
        self.assertFalse(C.goal_com_sourced(filgoal, name), 'a filgoal page is not a goal.com page')
        goal = {'pairs': [{'commentator': name, 'sources': ['x'],
                           'source_url': 'https://www.goal.com/ar/جدول'}]}
        self.assertTrue(C.goal_com_sourced(goal, name))


class AWordIsNotAWitness(unittest.TestCase):
    def test_the_fotmob_word_is_removed(self):
        c, e = run([ev([YS, 'fotmob'])])
        self.assertEqual(e[0]['source_urls'], [{'url': YS, 'read_at_utc': None,
                                                'read_at_state': 'not_recorded_by_the_writer', 'source': None}])
        self.assertEqual(c['fotmob_removed'], 1)

    def test_losing_the_second_witness_drops_the_agreement(self):
        c, e = run([ev([YS, 'fotmob'])])
        self.assertEqual(e[0]['state'], 'single_source_ysscores')
        self.assertEqual(e[0]['state_downgraded_from'], 'two_source_agree')
        self.assertEqual(c['downgraded_to_single_source'], 1)

    def test_two_real_pages_keep_the_agreement(self):
        c, e = run([ev([YS, 'fotmob', FG])])
        self.assertEqual(e[0]['state'], 'two_source_agree', 'two real pages still agree')
        self.assertEqual(c['agreement_kept'], 1)

    def test_a_real_fotmob_url_is_removed_too(self):
        c, e = run([ev(['https://www.fotmob.com/match/1', YS])])
        self.assertEqual(c['fotmob_removed'], 1)
        self.assertEqual([x['url'] for x in e[0]['source_urls']], [YS])

    def test_an_event_whose_only_witness_was_a_word_has_no_page_and_says_so(self):
        c, e = run([ev(['fotmob'])])
        self.assertEqual(e[0]['source_urls'], [])
        self.assertEqual(e[0]['state'], 'no_source_page')
        self.assertEqual(e[0]['source_urls_reason'], 'the_only_other_witness_was_not_a_page')
        self.assertEqual(c['left_with_no_page'], 1)


class APageWithoutAMomentSaysSo(unittest.TestCase):
    def test_a_bare_string_page_becomes_a_page_with_no_moment(self):
        c, e = run([ev([FG], state='single_source_filgoal_only')])
        self.assertEqual(e[0]['source_urls'][0]['url'], FG)
        self.assertIsNone(e[0]['source_urls'][0]['read_at_utc'], 'no moment is invented')
        self.assertEqual(e[0]['source_urls'][0]['read_at_state'], 'not_recorded_by_the_writer')
        self.assertEqual(c['pages_without_a_moment'], 1)

    def test_a_page_with_its_moment_is_untouched(self):
        entry = {'url': YS, 'read_at_utc': '2026-12-09T10:00:00Z', 'source': '365scores'}
        c, e = run([ev([entry], state='confirmed')])
        self.assertEqual(e[0]['source_urls'], [entry])
        self.assertEqual(c['pages_without_a_moment'], 0)

    def test_a_second_run_changes_nothing(self):
        c1, e = run([ev([YS, 'fotmob', FG])])
        before = [dict(x) for x in e[0]['source_urls']]
        c2, e2 = run([ev([dict(x) for x in before])])
        self.assertEqual(c2['fotmob_removed'], 0)
        self.assertEqual([x['url'] for x in e2[0]['source_urls']], [x['url'] for x in before])


if __name__ == '__main__':
    unittest.main()
