import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_scorers as M

KEY = '2026-12-07|18:15|ys:111|ys:222'


def ld(home, away, start):
    return ('<script type="application/ld+json"> {"@context": "https://schema.org", "@type": "SportsEvent",'
            ' "homeTeam": {"@type": "SportsTeam", "name": "A", "url": "https://www.ysscores.com/ar/team/%s/A"},'
            ' "awayTeam": {"@type": "SportsTeam", "name": "B", "url": "https://www.ysscores.com/ar/team/%s/B"},'
            ' "startDate": "%s"} </script>' % (home, away, start))


def goal(side, eid, minute, name):
    return ('<div class="match-event-item goal for-team-%s">'
            '<a role="button" class="t-side team-%s comm_pop" event_name="\u0647\u062f\u0641" event_id="%s" '
            'status="1" player_a="%s" min="%s"></a></div>' % (side, side, eid, name, minute))


def page(goals=2, home='111', away='222', start='2026-12-07T18:15:00+00:00'):
    body = ld(home, away, start)
    for i in range(goals):
        body += goal('a', 100 + i, 10 + i, 'player%d' % i)
    return body


def row(final=(2, 0), **kw):
    r = {'match_key': KEY, 'ys_match_id': None, 'final_score': list(final), 'scorers': []}
    r.update(kw)
    return r


class VerifiedIds(unittest.TestCase):
    def attach(self, rows):
        rec = {'accepted': [{'match_key': KEY, 'ys_match_id': '6050109',
                             'verified': {'teams_and_order': 'ok', 'date': 'ok',
                                          'page_goals_counted': [2, 0], 'our_score': [2, 0]}}]}
        f = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8')
        json.dump(rec, f)
        f.close()
        try:
            doc, filled = M.attach_verified_ids({'rows': rows}, path=f.name)
        finally:
            os.unlink(f.name)
        return doc, filled

    def test_the_id_from_the_team_pages_is_attached_as_a_candidate(self):
        doc, filled = self.attach([row()])
        self.assertEqual(filled, 1)
        self.assertEqual(doc['rows'][0]['ys_match_id'], '6050109')
        self.assertEqual(doc['rows'][0]['ys_id_source'], 'verified_team_pages')

    def test_an_id_already_on_the_row_is_not_overwritten(self):
        doc, filled = self.attach([row(ys_match_id='999')])
        self.assertEqual(filled, 0)
        self.assertEqual(doc['rows'][0]['ys_match_id'], '999')

    def test_page_identity_reads_the_two_teams_in_order_and_the_date(self):
        self.assertEqual(M.page_identity(page()),
                         {'home': '111', 'away': '222', 'start': '2026-12-07T18:15:00+00:00'})

    def test_a_page_that_agrees_on_teams_order_date_and_score_fills_the_list(self):
        doc, _ = self.attach([row((2, 0))])
        out, st = M.build(doc, fetch=lambda url: page(goals=2))
        self.assertEqual(len(out['rows'][0]['scorers']), 2)
        self.assertNotIn('id_refused', st)

    def test_a_page_with_the_teams_the_other_way_round_is_refused(self):
        doc, _ = self.attach([row((2, 0))])
        out, st = M.build(doc, fetch=lambda url: page(goals=2, home='222', away='111'))
        r = out['rows'][0]
        self.assertEqual(r['scorers'], [])
        self.assertEqual(r['ys_id_refused']['teams_and_order'], False)
        self.assertNotIn('ys_match_id', r)
        self.assertEqual(len(st['id_refused']), 1)

    def test_a_page_for_another_date_is_refused(self):
        doc, _ = self.attach([row((2, 0))])
        out, st = M.build(doc, fetch=lambda url: page(goals=2, start='2026-12-08T18:15:00+00:00'))
        self.assertEqual(out['rows'][0]['ys_id_refused']['date_agrees'], False)
        self.assertEqual(out['rows'][0]['scorers'], [])

    def test_a_page_whose_goals_do_not_add_up_to_our_score_is_refused(self):
        doc, _ = self.attach([row((3, 0))])
        out, st = M.build(doc, fetch=lambda url: page(goals=2))
        r = out['rows'][0]
        self.assertEqual(r['scorers'], [])
        self.assertEqual(r['ys_id_refused']['page_goals_counted'], [2, 0])
        self.assertEqual(r['ys_id_refused']['our_score'], [3, 0])

    def test_a_page_that_agrees_but_carries_no_goal_event_is_marked_absent_at_source(self):
        doc, _ = self.attach([row((2, 0))])
        out, st = M.build(doc, fetch=lambda url: page(goals=0))
        r = out['rows'][0]
        self.assertEqual(r['scorers_absence'], 'absent_at_source')
        self.assertEqual(r['scorers'], [])

    def test_a_row_with_no_id_is_still_counted_as_no_page(self):
        out, st = M.build({'rows': [row(ys_match_id=None)]}, fetch=lambda url: page())
        self.assertEqual(st['no_page'], 1)


if __name__ == '__main__':
    unittest.main()
