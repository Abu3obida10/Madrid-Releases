# -*- coding: utf-8 -*-
"""The resolver writes an id only when the page it opened proves the fixture, and says no_source otherwise.

Owner 2026-12-08: 15 rows carried a real score and no ysscores id anywhere in the repo, so the job dropped them
before it opened a page. The resolver reads the team's own page (the team id is already in the match key) and then
the match page, and needs the match page's own home/away team ids, its kickoff and the row's score to agree. These
tests are for the class, not the case: any fixture whose page disagrees on any of the three writes no id.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_scorers as M  # noqa: E402


def team_page(rows):
    out = ['<html><body>']
    for date_label, mid, home, away, hid, aid in rows:
        out.append('<span class="date">%s</span>' % date_label)
        out.append('<a href="https://www.ysscores.com/ar/match/%s/x" home_name="%s" away_name="%s" '
                   'home_link="https://www.ysscores.com/ar/team/%s/X" '
                   'away_link="https://www.ysscores.com/ar/team/%s/Y"></a>' % (mid, home, away, hid, aid))
    out.append('</body></html>')
    return '\n'.join(out)


def match_page(home, away, hid, aid, start, title):
    ld = {'@type': 'SportsEvent', 'name': '%s vs %s' % (home, away), 'startDate': start,
          'homeTeam': {'@type': 'SportsTeam', 'name': home,
                       'url': 'https://www.ysscores.com/ar/team/%s/X' % hid},
          'awayTeam': {'@type': 'SportsTeam', 'name': away,
                       'url': 'https://www.ysscores.com/ar/team/%s/Y' % aid}}
    return ('<html><head><title>%s</title></head><body><script type="application/ld+json">%s</script>'
            '</body></html>' % (title, json.dumps(ld, ensure_ascii=False)))


def fetcher(pages):
    def fetch(url):
        for key, html in pages.items():
            if key in url:
                return html
        return None
    return fetch


ROW = {'match_key': '2026-12-04|15:25|ys:102123|ys:102119', 'date': '2026-12-04',
       'kickoff_utc': '2026-12-04T15:25:00Z', 'home_name_ar': 'النصر', 'away_name_ar': 'شباب الأهلي دبي',
       'home_slug': 'ys:102123', 'away_slug': 'ys:102119', 'final_score': [0, 1]}

FIXTURE = [('الجمعة 04-12-2026', '6366064', 'النصر', 'شباب الأهلي', '102123', '102119')]


def pages_with(page):
    return {'/ar/team/102123': team_page(FIXTURE), '/ar/match/6366064': page}


class ResolverWritesNoGuess(unittest.TestCase):
    def test_resolves_when_the_page_agrees(self):
        page = match_page('النصر', 'شباب الأهلي', '102123', '102119', '2026-12-04T15:25:00+00:00',
                          'نتيجة مباراة النصر وشباب الأهلي 0-1 | الدوري الإماراتي')
        mid, why = M.resolve_match_id(dict(ROW), fetcher(pages_with(page)))
        self.assertEqual(mid, '6366064', why)
        self.assertIn('kicks off', why)

    def test_a_different_arabic_spelling_does_not_block_it(self):
        """The row spells the away side 'شباب الأهلي دبي' and the page 'شباب الأهلي'; the team id is the same."""
        page = match_page('النصر', 'شباب الأهلي', '102123', '102119', '2026-12-04T15:25:00+00:00',
                          'نتيجة مباراة النصر وشباب الأهلي 0-1 | الدوري الإماراتي')
        self.assertEqual(M.resolve_match_id(dict(ROW), fetcher(pages_with(page)))[0], '6366064')

    def test_the_page_naming_other_teams_writes_no_id(self):
        page = match_page('النصر', 'الأهلي', '102123', '999', '2026-12-04T15:25:00+00:00',
                          'نتيجة مباراة النصر والأهلي 0-1')
        mid, why = M.resolve_match_id(dict(ROW), fetcher(pages_with(page)))
        self.assertIsNone(mid)
        self.assertIn('not this fixture', why)

    def test_a_page_on_another_day_writes_no_id(self):
        page = match_page('النصر', 'شباب الأهلي', '102123', '102119', '2026-12-05T15:25:00+00:00',
                          'نتيجة مباراة النصر وشباب الأهلي 0-1')
        mid, why = M.resolve_match_id(dict(ROW), fetcher(pages_with(page)))
        self.assertIsNone(mid)
        self.assertIn('not 2026-12-04', why)

    def test_a_page_with_another_kickoff_time_writes_no_id(self):
        page = match_page('النصر', 'شباب الأهلي', '102123', '102119', '2026-12-04T18:00:00+00:00',
                          'نتيجة مباراة النصر وشباب الأهلي 0-1')
        mid, why = M.resolve_match_id(dict(ROW), fetcher(pages_with(page)))
        self.assertIsNone(mid)
        self.assertIn('the row says', why)

    def test_a_page_with_another_score_writes_no_id(self):
        page = match_page('النصر', 'شباب الأهلي', '102123', '102119', '2026-12-04T15:25:00+00:00',
                          'نتيجة مباراة النصر وشباب الأهلي 2-1')
        mid, why = M.resolve_match_id(dict(ROW), fetcher(pages_with(page)))
        self.assertIsNone(mid)
        self.assertIn('row score', why)

    def test_no_team_id_in_the_key_writes_no_id(self):
        row = {'match_key': '2026-12-04|12:45|h2dd7acbe|h5ec90146', 'date': '2026-12-04',
               'home_name_ar': 'عجمان', 'away_name_ar': 'يونايتد إف سي', 'home_slug': 'h2dd7acbe',
               'away_slug': 'h5ec90146', 'final_score': [1, 1]}
        mid, why = M.resolve_match_id(row, fetcher({}))
        self.assertIsNone(mid)
        self.assertIn('no ysscores team id', why)

    def test_a_failed_row_keeps_its_list_and_says_no_source(self):
        doc = {'rows': [dict(ROW, scorers=[{'player_name_ar': 'x'}], scorers_state='not_parsed')]}
        doc, counts = M.resolve_missing_ids(doc, fetch=fetcher({}), pace=0.0, budget=5)
        row = doc['rows'][0]
        self.assertEqual(counts, {'resolved': 0, 'no_source': 1})
        self.assertFalse(row.get('ys_match_id'))
        self.assertEqual(row['scorers_state'], 'not_parsed')
        self.assertTrue(row['ys_match_id_note'].startswith('2026-12-08: no_source'))


if __name__ == '__main__':
    unittest.main()
