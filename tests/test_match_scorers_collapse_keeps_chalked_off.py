"""The collapse to one row per fixture: what it treats as the same, and what it must not take with it.

c6da1406e collapsed 229 duplicate rows out of match_scorers.json. The collapse itself
is right - every one of those 229 pairs is one fixture the centre lists under two keys - but it also took 19
disallowed entries over 17 fixtures with it, because it keeps one copy and a chalked-off goal the other copy saw
was simply dropped. These tests pin both halves: the entry key (so a real goal is never called a duplicate) and
the carried chalked-off entries (so the collapse stays lossless where it can be).
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_scorers as M


def goal(side, minute, name, type_='normal'):
    return {'side': side, 'minute': minute, 'type': type_, 'player_name_ar': name}


def copy(key, scorers, final=(1, 1), source='match_center'):
    return {'match_key': key, 'match_key_source': source, 'final_score': list(final), 'scorers': scorers,
            'scorers_state': 'parsed', 'home_slug': key.split('|')[-2], 'away_slug': key.split('|')[-1],
            'date': key.split('|')[0]}


class TheEntryKey(unittest.TestCase):
    """dedupe(): the exact fields that make two entries one goal."""

    def test_the_key_is_side_name_minute_and_type(self):
        a = goal('home', 30, 'محمد سالم')
        self.assertEqual(M.dedupe([a, dict(a)]), [a])
        # the same goal written with a different spelling of the same name is still one goal
        self.assertEqual(len(M.dedupe([a, goal('home', 30, 'محمد  سالِم')])), 1)

    def test_two_players_in_one_minute_are_two_goals(self):
        two = [goal('home', 90, 'آدم وارتون'), goal('home', 90, 'يورغن ستراند لارسن')]
        self.assertEqual(len(M.dedupe(two)), 2)

    def test_one_player_at_two_minutes_is_two_goals(self):
        two = [goal('home', 60, 'توم سنغ'), goal('home', 80, 'توم سنغ')]
        self.assertEqual(len(M.dedupe(two)), 2)

    def test_the_two_sides_are_never_one_goal(self):
        two = [goal('home', 30, 'محمد سالم'), goal('away', 30, 'محمد سالم')]
        self.assertEqual(len(M.dedupe(two)), 2)

    def test_a_penalty_and_a_goal_are_two_entries(self):
        two = [goal('home', 30, 'محمد سالم'), goal('home', 30, 'محمد سالم', 'penalty')]
        self.assertEqual(len(M.dedupe(two)), 2)

    def test_an_unnamed_entry_is_never_dropped(self):
        two = [goal('home', 30, None), goal('home', 30, None)]
        self.assertEqual(len(M.dedupe(two)), 2)


class TheCollapse(unittest.TestCase):
    """merge_duplicate_fixtures(): one row per fixture, and nothing that counts lost on the way."""

    def doc(self):
        return {'rows': [
            copy('2026-12-03|15:00|petrol-asyut|el-mokawloon-sc',
                 [goal('away', 22, 'حسن شاكوش', 'disallowed'),
                  goal('away', 40, 'محمد سالم'),
                  goal('away', 63, 'محمد سالم', 'disallowed'),
                  goal('away', 88, 'جواكيم أوجيرا')], final=(0, 2), source=None),
            copy('2026-12-03|15:00|ys:139526|ys:101757',
                 [goal('away', 40, 'محمد سالم'),
                  goal('away', 88, 'جواكيم أوجيرا')], final=(0, 2)),
        ]}

    def key_index(self):
        canon = '2026-12-03|15:00|ys:139526|ys:101757'
        return {canon: canon, '2026-12-03|15:00|petrol-asyut|el-mokawloon-sc': canon}

    def test_the_duplicate_row_is_still_removed(self):
        doc, merged, report = M.merge_duplicate_fixtures(self.doc(), self.key_index())
        self.assertEqual(len(doc['rows']), 1)
        self.assertEqual(merged, 1)
        self.assertEqual(report['exact'], 1)

    def test_the_row_still_adds_up_to_its_own_score(self):
        doc, _, _ = M.merge_duplicate_fixtures(self.doc(), self.key_index())
        row = doc['rows'][0]
        self.assertEqual(M._side_counts(row), (0, 2))
        self.assertEqual(row['scorers_state'], 'parsed')

    def test_the_chalked_off_goals_are_carried_over(self):
        doc, _, report = M.merge_duplicate_fixtures(self.doc(), self.key_index())
        row = doc['rows'][0]
        self.assertEqual([(e['minute'], e['type']) for e in row['scorers']],
                         [(22, 'disallowed'), (40, 'normal'), (63, 'disallowed'), (88, 'normal')])
        self.assertEqual(report['chalked_off_carried'], 2)

    def test_the_collapse_reports_no_chalked_off_goal_dropped(self):
        # the number publish_integrity is named for: a build that would publish a loss refuses to write
        _, _, report = M.merge_duplicate_fixtures(self.doc(), self.key_index())
        self.assertEqual(report['chalked_off_dropped'], 0)

    def test_a_chalked_off_goal_both_copies_saw_is_not_doubled(self):
        d = self.doc()
        d['rows'][1]['scorers'].append(goal('away', 22, 'حسن شاكوش', 'disallowed'))
        doc, _, report = M.merge_duplicate_fixtures(d, self.key_index())
        self.assertEqual(report['chalked_off_carried'], 1)
        self.assertEqual(len(doc['rows'][0]['scorers']), 4)

    def test_the_other_key_stays_findable(self):
        doc, _, _ = M.merge_duplicate_fixtures(self.doc(), self.key_index())
        self.assertIn('2026-12-03|15:00|petrol-asyut|el-mokawloon-sc', doc['rows'][0]['legacy_keys'])


if __name__ == '__main__':
    unittest.main()
