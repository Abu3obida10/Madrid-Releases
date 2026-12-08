# -*- coding: utf-8 -*-
"""A row held for review is published only when the page agrees with the row on the score AND on the list.

Owner 2026-12-08 (main): a held row publishes nothing, which is right, but a held row whose page carries the whole
list is a row we could have published, and three of them had no mark at all. The rule these tests hold is one
sentence: the page's own title score and its own goal list must both equal the row's score. A page that disagrees
keeps the row held and says what it saw, because a list that adds up to a different score is a new disagreement.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_scorers as M  # noqa: E402


def goal(name, minute, side, kind='هدف'):
    return ('<div class="match-event-item goal for-team-%s">'
            '<a event_name="%s" event_id="%s" player_a="%s" min="%d"></a></div>'
            % ('a' if side == 'home' else 'b', kind, '%s%s' % (name, minute), name, minute))


def match_page(home, away, hs, as_, goals):
    return ('<html><head><title>نتيجة مباراة %s و%s %d-%d | مسابقة</title></head><body>%s</body></html>'
            % (home, away, hs, as_, ''.join(goals)))


ROW = {'match_key': '2026-12-07|15:00|ys:685307|ys:1068865', 'date': '2026-12-07',
       'kickoff_utc': '2026-12-07T15:00:00Z', 'home_name_ar': 'مالي', 'away_name_ar': 'السنغال',
       'home_slug': 'ys:685307', 'away_slug': 'ys:1068865', 'final_score': [2, 2],
       'ys_match_id': '6844532', 'scorers': [], 'scorers_state': 'needs_review',
       'note': 'held for review: the centre lists 1 home and 2 away goals against a 2-2 score'}

FULL = [goal('إيسياكا كوني', 40, 'home'), goal('جيجي كويتا', 13, 'home'),
        goal('سيجا مبودجي', 46, 'away'), goal('سيجا مبودجي', 90, 'away')]


def fetch_of(pages):
    def fetch(url):
        for key, html in pages.items():
            if key in url:
                return html
        return None
    return fetch


class ReviewHeal(unittest.TestCase):
    def run_one(self, page):
        doc = {'rows': [dict(ROW)]}
        doc, counts = M.heal_review_rows(doc, fetch=fetch_of({'/ar/match/6844532': page}), pace=0.0, budget=5)
        return doc['rows'][0], counts

    def test_a_page_that_agrees_publishes_its_list(self):
        row, counts = self.run_one(match_page('مالي', 'السنغال', 2, 2, FULL))
        self.assertEqual(row['scorers_state'], 'parsed')
        self.assertEqual(counts['healed'], 1)
        self.assertEqual(len(row['scorers']), 4)
        self.assertIn('healed from the page', row['note'])

    def test_a_page_with_a_different_score_keeps_the_row_held(self):
        row, counts = self.run_one(match_page('مالي', 'السنغال', 1, 4, FULL))
        self.assertEqual(row['scorers_state'], 'needs_review')
        self.assertEqual(row['scorers'], [])
        self.assertEqual(counts['still_held'], 1)
        self.assertIn('1-4', row['note'])
        self.assertIn('stays held', row['note'])

    def test_a_page_whose_list_is_short_keeps_the_row_held(self):
        row, counts = self.run_one(match_page('مالي', 'السنغال', 2, 2, FULL[:2]))
        self.assertEqual(row['scorers_state'], 'needs_review')
        self.assertEqual(counts['still_held'], 1)
        self.assertIn('2-0', row['note'])

    def test_a_disallowed_goal_does_not_count_towards_the_score(self):
        page = match_page('مالي', 'السنغال', 2, 2, FULL + [goal('شيخ تيور', 64, 'away', 'هدف ملغي')])
        row, _ = self.run_one(page)
        self.assertEqual(row['scorers_state'], 'parsed')
        self.assertEqual(M.goal_count(row['scorers'], 'home'), 2)
        self.assertEqual(M.goal_count(row['scorers'], 'away'), 2)

    def test_a_dead_id_is_replaced_only_by_a_proven_one(self):
        team = ('<html><body><span class="date">الاثنين 07-12-2026</span>'
                '<a href="https://www.ysscores.com/ar/match/21950475/x" home_name="الزلفي" away_name="ضمك" '
                'home_link="https://www.ysscores.com/ar/team/1699506/X" '
                'away_link="https://www.ysscores.com/ar/team/582823/Y"></a></body></html>')
        ld = {'@type': 'SportsEvent', 'startDate': '2026-12-07T12:15:00+00:00',
              'homeTeam': {'url': 'https://www.ysscores.com/ar/team/1699506/X'},
              'awayTeam': {'url': 'https://www.ysscores.com/ar/team/582823/Y'}}
        proven = match_page('الزلفي', 'ضمك', 2, 0, [goal('مطير الزهراني', 7, 'home'), goal('دمبا ديالو', 11, 'home')])
        proven = proven.replace('</head>', '<script type="application/ld+json">%s</script></head>'
                                % json.dumps(ld, ensure_ascii=False))
        row = dict(ROW, match_key='2026-12-07|12:15|ys:1699506|ys:582823', ys_match_id='4795531',
                   kickoff_utc='2026-12-07T12:15:00Z',
                   home_slug='ys:1699506', away_slug='ys:582823', final_score=[2, 0],
                   home_name_ar='الزلفي', away_name_ar='ضمك')
        doc = {'rows': [row]}
        pages = {'/ar/team/1699506': team, '/ar/match/21950475': proven}
        doc, counts = M.heal_review_rows(doc, fetch=fetch_of(pages), pace=0.0, budget=5)
        row = doc['rows'][0]
        self.assertEqual(counts['healed'], 1)
        self.assertEqual(row['ys_match_id'], '21950475')
        self.assertIn('404', row['ys_match_id_note'])

    def test_a_row_without_a_score_is_left_alone(self):
        row = dict(ROW, final_score=None)
        doc, counts = M.heal_review_rows({'rows': [row]}, fetch=fetch_of({}), pace=0.0, budget=5)
        self.assertEqual(counts['still_held'], 1)
        self.assertEqual(doc['rows'][0]['scorers_state'], 'needs_review')


if __name__ == '__main__':
    unittest.main()
