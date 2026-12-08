"""Every name on his followed list is a key that answers with the competition's own rows.

Owner 2026-12-09 (parent): the tables screen searched «دوري ORA» - the name on his list for the Egyptian league -
and competition_standings.json had no such key at all, so the screen said "no table available for this competition"
about a table that was published under «الدوري المصري» and agreed with the source row for row. The file was right
and the screen still lied, because the name the screen can search has to be a key that carries rows, not a pointer
to one. A spelling that is not on his list stays folded, so the same table is not drawn twice for two spellings
nobody searches, and a competition with no table anywhere gets no rows invented for it.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_competition_tables as B  # noqa: E402


def table_rows(n=20):
    return [{'rank': i + 1, 'name_ar': 'فريق %d' % (i + 1), 'played': 9, 'points': 20 - i}
            for i in range(n)]


def standings_doc():
    return {'block': 'competition_standings', 'competitions': {
        'الدوري المصري': {
            'status': 'league', 'competition_id': '552', 'canonical_id': 'c365:552',
            'display_ar': 'الدوري المصري', 'his_list_name': 'الدوري المصري',
            'his_list_name_source': 'feed+centre', 'in_his_list': True,
            'source_url': 'https://example.invalid/552', 'row_count': 20,
            'tables': [{'title': 'الترتيب', 'rows': table_rows(20), 'row_count': 20}],
        },
    }}


def scorers_doc():
    def rows(prefix, n=20):
        return [{'rank': i + 1, 'player_ar': '%s %d' % (prefix, i + 1), 'team_ar': 'فريق',
                 'value': 20 - i, 'photo': None} for i in range(n)]
    return {'block': 'competition_scorers', 'competitions': {
        'الدوري المصري': {
            'status': 'ok', 'canonical_id': 'c365:552', 'in_his_list': True,
            'his_list_name': 'الدوري المصري', 'his_list_name_source': 'feed+centre',
            'scorers': rows('هداف'), 'assists': rows('صانع'),
        },
    }}


class FollowedNameGetsTheRows(unittest.TestCase):

    def test_his_own_spelling_is_a_key_carrying_the_table(self):
        doc = standings_doc()
        B.carry_followed(doc, ('tables',), 'standings')
        comps = doc['competitions']
        self.assertIn('دوري ORA', comps)
        ora = comps['دوري ORA']
        self.assertEqual(len(ora['tables'][0]['rows']), 20)
        self.assertEqual(ora['row_count'], 20)
        self.assertEqual(ora['alias_of'], 'الدوري المصري')
        self.assertEqual(ora['carried_from'], 'الدوري المصري')
        self.assertTrue(ora['in_his_list'])
        # the name a screen prints stays the clean one, not his list's shorthand
        self.assertEqual(ora['display_ar'], 'الدوري المصري')
        self.assertNotIn('|', ora['display_ar'])

    def test_the_scorers_file_carries_the_list_too(self):
        doc = scorers_doc()
        B.carry_followed(doc, ('scorers', 'assists'), 'scorers')
        ora = doc['competitions']['دوري ORA']
        self.assertEqual(len(ora['scorers']), 20)
        self.assertEqual(len(ora['assists']), 20)

    def test_a_spelling_not_on_his_list_is_not_given_a_key(self):
        doc = standings_doc()
        B.carry_followed(doc, ('tables',), 'standings')
        self.assertNotIn('تشامبيون شيب', doc['competitions'])
        self.assertNotIn('الدوري المصري | الدرجة الأولى', doc['competitions'])

    def test_a_competition_with_no_rows_gets_none_invented(self):
        doc = standings_doc()
        doc['competitions']['كأس مصر'] = {
            'status': 'no_table', 'canonical_id': 'c365:553', 'in_his_list': True,
            'display_ar': 'كأس مصر', 'tables': [], 'row_count': None,
        }
        B.carry_followed(doc, ('tables',), 'standings')
        cup = doc['competitions']['كأس مصر']
        self.assertEqual(cup['status'], 'no_table')
        self.assertEqual(cup['tables'], [])

    def test_a_key_that_already_answers_is_left_alone(self):
        doc = standings_doc()
        before = doc['competitions']['الدوري المصري']['tables'][0]['rows']
        B.carry_followed(doc, ('tables',), 'standings')
        after = doc['competitions']['الدوري المصري']['tables'][0]['rows']
        self.assertEqual(before, after)

    def test_a_name_the_centre_prints_answers_too(self):
        # match_center prints «كأس الكونفدرالية» for c365:627; the list lives under the fuller spelling
        doc = {'block': 'competition_scorers', 'competitions': {
            'كأس الكونفدرالية الإفريقية': {
                'status': 'ok', 'canonical_id': 'c365:627', 'in_his_list': True,
                'scorers': [{'rank': 1, 'player_ar': 'لاعب', 'team_ar': 'فريق', 'value': 3}] * 16,
                'assists': [{'rank': 1, 'player_ar': 'لاعب', 'team_ar': 'فريق', 'value': 2}] * 16,
            },
        }}
        B.carry_followed(doc, ('scorers', 'assists'), 'scorers')
        short = doc['competitions'].get('كأس الكونفدرالية')
        self.assertIsNotNone(short, 'the name the centre prints has no key of its own')
        self.assertEqual(len(short['scorers']), 16)
        self.assertEqual(short['alias_of'], 'كأس الكونفدرالية الإفريقية')


if __name__ == '__main__':
    unittest.main()
