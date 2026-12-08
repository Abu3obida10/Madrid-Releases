"""The cup panels: what the builder must never turn into a blank, and never turn into a claim.

Owner 2026-12-08 (main): the panel is the product for the competitions where the source says hasStandings false, so
each rule below is a rule about what a reader is allowed to conclude from the file.
"""
import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_cup_panels as B  # noqa: E402

NO_SOURCE = 'المصدر ماعندهوش بطولة للمسابقة دي'
NO_BRACKET = 'المصدر مابينشرش مسار البطولة للمسابقة دي'


def comp(**kw):
    c = {'name_ar': 'كأس تجريبي', 'competition_id': '553',
         'scorers': {'available': True, 'rows': 3, 'sample': {'rank': 1}},
         'assists': {'available': True, 'rows': 3, 'sample': {'rank': 1}},
         'bracket': {'available': True, 'reason_ar': NO_BRACKET}}
    c.update(kw)
    return c


def payload(stages, cid='553'):
    return {'brackets': [{'competitionId': int(cid), 'stages': stages}]}


def stage(name, groups):
    return {'name': name, 'num': 1, 'groups': groups}


def group(num, name, participants, games):
    return {'num': num, 'name': name, 'participants': participants, 'games': games}


class Bracket(unittest.TestCase):
    def test_a_true_flag_with_an_empty_payload_is_a_read_failure_not_an_absence(self):
        cache = {'553': payload([])}
        p = B.panel(comp(), cache)
        self.assertTrue(p['bracket_failure'])
        self.assertNotIn('rounds', p['bracket'])
        self.assertIn('عطل في القراءة', p['bracket']['sentence_ar'])
        self.assertNotIn(NO_BRACKET, p['bracket']['sentence_ar'])

    def test_a_true_flag_with_no_entry_for_the_competition_is_the_same_failure(self):
        cache = {'553': payload([], cid='28')}
        p = B.panel(comp(), cache)
        self.assertTrue(p['bracket_failure'])
        self.assertNotIn('rounds', p['bracket'])

    def test_a_false_flag_draws_nothing_even_when_a_payload_would_draw(self):
        def boom(url):
            raise AssertionError('a false flag must not fetch a bracket')
        real, B.fetch = B.fetch, boom
        try:
            cache = {'553': payload([stage('النهائي', [group(1, 'G', [], [{'startTime': 'x'}])])])}
            p = B.panel(comp(bracket={'available': False, 'reason_ar': NO_BRACKET}), cache)
        finally:
            B.fetch = real
        self.assertNotIn('rounds', p['bracket'])
        self.assertNotIn('bracket_failure', p)
        self.assertEqual(p['bracket']['sentence_ar'], NO_BRACKET)

    def test_an_empty_stage_is_dropped_and_the_drop_is_logged(self):
        stages = [stage('تصفيات', []),
                  stage('دور الـ 32', [group(1, 'G1', [{'competitorId': 7, 'name': 'بيراميدز'}],
                                             [{'startTime': '2026-08-21T19:00:00'}, {'startTime': '2026-08-22T19:00:00'}])])]
        buf = io.StringIO()
        with redirect_stdout(buf):
            p = B.panel(comp(), {'553': payload(stages)})
        self.assertEqual([r['round'] for r in p['bracket']['rounds']], ['دور الـ 32'])
        self.assertEqual(p['bracket']['games'], 2)
        self.assertIn('dropped 1 empty stage', buf.getvalue())
        self.assertIn('تصفيات', buf.getvalue())

    def test_a_tie_names_its_sides_by_id(self):
        stages = [stage('نصف النهائي', [group(1, 'G', [{'competitorId': 9930, 'name': 'فالتهوف مانهايم'},
                                                      {'competitorId': 364, 'name': 'كايزرسلاوترن'}],
                                             [{'startTime': '2026-08-21T19:00:00'}])])]
        p = B.panel(comp(), {'553': payload(stages)})
        ids = [x['competitor_id'] for x in p['bracket']['rounds'][0]['ties'][0]['participants']]
        self.assertEqual(ids, [9930, 364])
        self.assertEqual(p['bracket']['rounds'][0]['ties'][0]['games'][0]['start_time'], '2026-08-21T19:00:00')


class Sentences(unittest.TestCase):
    def test_a_competition_the_source_has_nothing_for_says_so_on_all_three_panels(self):
        c = {'name_ar': 'مباراة ودية', 'competition_id': None,
             'scorers': {'available': False, 'reason_ar': NO_SOURCE},
             'assists': {'available': False, 'reason_ar': NO_SOURCE},
             'bracket': {'available': False, 'reason_ar': NO_SOURCE}}
        p = B.panel(c, {})
        for k in ('scorers', 'assists', 'bracket'):
            self.assertEqual(p[k]['sentence_ar'], NO_SOURCE)
            self.assertNotIn('rows', p[k])
        self.assertNotIn('rounds', p.get('bracket', {}))
        self.assertNotIn([], list(p.values()))

    def test_assists_carry_their_own_label_wherever_they_appear(self):
        p = B.panel(comp(), {'553': payload([])})
        self.assertEqual(p['assists']['subtitle_ar'], 'ترتيب المسابقة، مش تمرير لكل هدف')

    def test_a_conflict_is_drawn_on_the_panel(self):
        p = B.panel(comp(conflict=True, conflict_note_ar='مصدرين مختلفين على الأرقام'), {'553': payload([])})
        self.assertEqual(p['banner_ar'], 'مصدرين مختلفين على الأرقام')


if __name__ == '__main__':
    unittest.main()
