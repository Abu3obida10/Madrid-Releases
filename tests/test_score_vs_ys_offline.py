#!/usr/bin/env python3
"""The score audit runs off the committed cache: same file, same number, no network.

Parent 2026-12-08: "a number nobody can reproduce is not evidence". The audit is the only check that proves a score
correction reached the file, so it ships with the cache it reads and refuses to open a socket unless `--online` says
so. These tests pin both halves: the default never fetches, and each verdict comes from the cache rather than from
whatever a page says today.
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts', 'audit'))

import score_vs_ys as A  # noqa: E402


def row(key, home_id, away_id, score, date='2026-12-05', ys_match_id=None):
    rec = {'match_key': key, 'date': date, 'status': 'finished', 'home_team_id': home_id,
           'away_team_id': away_id, 'score_home': score[0], 'score_away': score[1]}
    if ys_match_id:
        rec['ys_match_id'] = ys_match_id
    return rec


def build(tmp, rows):
    days = os.path.join(tmp, 'days')
    pages = os.path.join(tmp, 'pages')
    os.makedirs(days)
    os.makedirs(pages)
    json.dump({'day': '2026-12-05', 'fixtures': [
        {'match_id': '111', 'home': 'أ', 'away': 'ب', 'home_id': 'ys:1', 'away_id': 'ys:2',
         'home_score': 1, 'away_score': 4},
        {'match_id': '222', 'home': 'ج', 'away': 'د', 'home_id': 'ys:3', 'away_id': 'ys:4',
         'home_score': 2, 'away_score': 0}]},
        open(os.path.join(days, '2026-12-05.json'), 'w', encoding='utf-8'), ensure_ascii=False)
    json.dump({'match_id': '333', 'source_url': 'https://example.invalid/333',
               'read_at_utc': '2026-12-08T09:11:51Z', 'score': [0, 2],
               'home_id': 'ys:5', 'away_id': 'ys:6', 'home_name': 'ه', 'away_name': 'و',
               'goals': {'home': 0, 'away': 2}, 'disallowed_minutes': []},
              open(os.path.join(pages, '333.json'), 'w', encoding='utf-8'), ensure_ascii=False)
    centre = os.path.join(tmp, 'match_center.json')
    json.dump({'matches': rows}, open(centre, 'w', encoding='utf-8'), ensure_ascii=False)
    return centre, tmp


class TheDefaultIsOffline(unittest.TestCase):
    def test_nothing_is_fetched_without_the_flag(self):
        def boom(url):
            raise AssertionError('the audit opened a socket without --online: %s' % url)
        original, A.fetch = A.fetch, boom
        try:
            with tempfile.TemporaryDirectory() as tmp:
                centre, cache = build(tmp, [row('k|ids', 'ys:1', 'ys:2', (1, 4)),
                                            row('k|nopage', 'ys:9', 'ys:10', (0, 0))])
                out = A.judge(centre, cache)
        finally:
            A.fetch = original
        self.assertEqual(out['finished_with_score'], 2)
        self.assertEqual(len(out['agree']), 1)
        self.assertEqual(len(out['unjudged']), 1)


class EveryVerdictSaysWhereItCameFrom(unittest.TestCase):
    def test_a_day_listing_settles_a_row(self):
        with tempfile.TemporaryDirectory() as tmp:
            centre, cache = build(tmp, [row('k|ids', 'ys:1', 'ys:2', (1, 4))])
            out = A.judge(centre, cache)
        self.assertEqual(len(out['agree']), 1)
        self.assertEqual(out['agree'][0]['joined_by'], 'ids')
        self.assertEqual(out['agree'][0]['ys'], (1, 4))

    def test_a_listing_that_disagrees_is_a_disagreement_not_a_warning(self):
        with tempfile.TemporaryDirectory() as tmp:
            centre, cache = build(tmp, [row('k|ids', 'ys:1', 'ys:2', (2, 4))])
            out = A.judge(centre, cache)
            self.assertEqual(A.main(['--centre', centre, '--cache', cache]), 1)
        self.assertEqual(len(out['disagree']), 1)
        self.assertEqual(out['disagree'][0]['centre'], (2, 4))
        self.assertEqual(out['disagree'][0]['ys'], (1, 4))

    def test_a_page_settles_a_row_only_when_it_names_the_rows_own_two_ids(self):
        # the page states 0-2 and the row says 0-2: one verdict, joined on the page
        with tempfile.TemporaryDirectory() as tmp:
            centre, cache = build(tmp, [row('k|page', 'ys:5', 'ys:6', (0, 2), ys_match_id='333')])
            out = A.judge(centre, cache)
        self.assertEqual(len(out['agree']), 1)
        self.assertEqual(out['agree'][0]['joined_by'], 'page')
        self.assertEqual(out['agree'][0]['read_at_utc'], '2026-12-08T09:11:51Z')

    def test_a_page_naming_another_fixture_leaves_the_row_unjudged(self):
        with tempfile.TemporaryDirectory() as tmp:
            centre, cache = build(tmp, [row('k|page', 'ys:5', 'ys:7', (0, 2), ys_match_id='333')])
            out = A.judge(centre, cache)
        self.assertEqual(len(out['unjudged']), 1)
        self.assertIn('names', out['unjudged'][0]['why'])


if __name__ == '__main__':
    unittest.main()
