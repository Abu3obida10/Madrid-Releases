import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import fixture_match as F  # noqa: E402


def row(comp, home='العين', away='حتا'):
    return {'match_key': '2026-12-12|12:45|ys:1|ys:2', 'kickoff_utc': '2026-12-12T12:45:00Z',
            'date': '2026-12-12', 'home_ar': home, 'away_ar': away, 'competition_ar': comp}


def game(comp, home='العين', away='حتا'):
    return {'id': 99, 'startTime': '2026-12-12T14:45:00+02:00', 'statusText': 'لم تبدأ',
            'homeCompetitor': {'name': home, 'id': 11}, 'awayCompetitor': {'name': away, 'id': 12},
            'competitionDisplayName': comp}


class TestGateCounts(unittest.TestCase):
    def setUp(self):
        F.reset_gate_stats()

    def test_a_caller_with_no_registry_leaves_the_counter_at_zero(self):
        # this lane's case: the gate never runs, and a zero in the published counts is the evidence of that
        F.pick(row('الدوري الإماراتي'), [game('دوري أدنوك للمحترفين')])
        self.assertEqual(F.gate_stats()['evaluated'], 0)
        self.assertEqual(F.gate_stats()['differs'], 0)

    def test_a_caller_with_the_registry_is_counted_even_when_the_gate_agrees(self):
        index = F.competition_index()
        F.pick(row('دوري الدرجة الأولى الإنجليزي', 'ليدز', 'ميدلسبره'),
               [game('تشامبيونشيب', 'ليدز', 'ميدلسبره')], index)
        self.assertEqual(F.gate_stats()['evaluated'], 1)
        self.assertEqual(F.gate_stats()['differs'], 0)

    def test_two_unknown_labels_are_counted_as_unverified_not_as_agreement(self):
        """The case the owner settled on 2026-12-09: two labels neither of which the registry knows is the absence of
        evidence, so the fixture resolves and the row says `competition_unverified`. It is counted under its own key,
        because a growing `unverified` says the registry is incomplete, not that the match is wrong."""
        index = F.competition_index()
        g, decision = F.pick(row('دوري ززز'), [game('دوري صصص')], index)
        self.assertIsNotNone(g)
        self.assertEqual(decision.get('state'), F.RESOLVED)
        self.assertTrue(decision.get('competition_unverified'))
        self.assertEqual(F.gate_stats()['evaluated'], 1)
        self.assertEqual(F.gate_stats()['unverified'], 1)
        self.assertEqual(F.gate_stats()['differs'], 0)

    def test_a_row_with_no_label_is_counted_apart_and_never_as_an_evaluation(self):
        r = row(None)
        F.pick(r, [game('دوري صصص')], F.competition_index())
        self.assertEqual(F.gate_stats()['no_label'], 1)
        self.assertEqual(F.gate_stats()['evaluated'], 0)
        self.assertEqual(F.gate_stats()['unverified'], 0)

    def test_every_counter_the_gate_can_move_is_published(self):
        self.assertEqual(sorted(F.gate_stats()),
                         ['differs', 'evaluated', 'no_label', 'one_side_differs',
                          'one_side_evaluated', 'one_side_unverified', 'unverified'])

    def test_a_difference_is_counted_and_carries_both_labels(self):
        """The counter is named for what the gate does now. Since the owner's four cases (2026-12-09) a label that
        disagrees does not drop the row - two clubs at one minute are that fixture - so counting `refused` here would
        count a name nothing produces and publish a permanent zero. It counts `differs`, and the row says both
        labels."""
        index = F.competition_index()
        g, decision = F.pick(row('كأس الرابطة الإنجليزية', 'ليدز', 'ميدلسبره'),
                             [game('الدوري الألماني', 'ليدز', 'ميدلسبره')], index)
        self.assertIsNotNone(g)
        self.assertEqual(decision.get('state'), F.RESOLVED)
        self.assertEqual(decision['competition_differs']['ours'], 'كأس الرابطة الإنجليزية')
        self.assertEqual(decision['competition_differs']['theirs'], 'الدوري الألماني')
        self.assertEqual(F.gate_stats()['evaluated'], 1)
        self.assertEqual(F.gate_stats()['differs'], 1)


if __name__ == '__main__':
    unittest.main()
