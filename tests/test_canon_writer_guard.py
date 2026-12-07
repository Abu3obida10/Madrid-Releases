"""The canon table and the alias table must not contradict each other.

Owner 2026-12-07. These are the refusals that keep the two tables from disagreeing: one club on two ids, two clubs
on one id, and a merge that drops the Arabic name of the club it merged.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import canon_writer_guard as guard  # noqa: E402


def team(cid, ar=(), lat=(), merged=()):
    return {'cid': cid, 'names_ar': list(ar), 'names_latin': list(lat), 'merged_from': list(merged)}


ALIASES = {'clubs': [{'canonical': 'الرجاء', 'aliases': ['الرجاء البيضاوي']}],
           'do_not_alias': [{'a': 'الأهلي', 'b': 'الأهلي طرابلس'}]}


def names(problems):
    return [p[0] for p in problems]


class Guard(unittest.TestCase):
    def test_one_club_on_two_ids_is_refused(self):
        teams = [team('ys:1', ['الرجاء']), team('ys:2', ['الرجاء البيضاوي'])]
        self.assertEqual(names(guard.check(teams, ALIASES)), ['one_club_two_ids'])

    def test_one_club_on_one_id_is_fine(self):
        teams = [team('ys:1', ['الرجاء', 'الرجاء البيضاوي'])]
        self.assertEqual(guard.check(teams, ALIASES), [])

    def test_two_clubs_on_one_id_is_refused(self):
        teams = [team('ys:1', ['الأهلي', 'الأهلي طرابلس'])]
        self.assertEqual(names(guard.check(teams, ALIASES)), ['two_clubs_one_id'])

    def test_an_age_group_name_never_shares_the_senior_id(self):
        teams = [team('ys:1', ['فرنسا', 'فرنسا تحت 17'])]
        self.assertEqual(names(guard.check(teams, {'clubs': []})), ['two_clubs_one_id'])

    def test_a_merge_that_dropped_the_arabic_name_is_refused(self):
        teams = [team('ys:1585', [], ['Kalamata'], ['n:كالاماتا', 'n:كالاماتا'])]
        self.assertEqual(names(guard.check(teams, {'clubs': []})), ['arabic_name_lost'])

    def test_a_latin_only_club_with_no_merge_is_not_a_contradiction(self):
        self.assertEqual(guard.check([team('ys:1', [], ['Panathinaikos'])], {'clubs': []}), [])

    def test_the_repo_files_do_not_contradict_each_other(self):
        canon = json.load(open(os.path.join(ROOT, 'team_canon.json'), encoding='utf-8'))
        aliases = json.load(open(os.path.join(ROOT, 'data', 'club_name_aliases.json'), encoding='utf-8'))
        found = names(guard.check(canon.get('teams') or [], aliases))
        self.assertEqual([n for n in found if n in ('one_club_two_ids', 'two_clubs_one_id')], [])


if __name__ == '__main__':
    unittest.main()
