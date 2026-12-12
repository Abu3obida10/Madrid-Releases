"""A predicted XI may not read the match it predicts, may never pass as a team sheet, and may not wear a
formation label its own eleven contradicts.

Owner 2026-12-13: a predicted XI on every fixture, including fixtures days away, computed from our own
confirmed XIs. Three ways that can go wrong are silent on screen:

  * a prediction built from lineups at or after its own kickoff looks better than the method allows - for
    a finished match it is the team sheet with a different label - so the as-of rule is asserted here,
    not left to the builder's own counting;
  * a prediction that renders as confirmed is a lie about a team sheet, so every predicted side must say
    it is predicted and every non-prediction must say why it is not one;
  * a label the eleven does not match is a lie about the shape on the pitch, so `formation` is null unless
    the eleven really is that shape, and `formation_history` keeps the common formation either way.

This reads the published file only: no network, no arguments, no writes.
"""
import collections
import datetime
import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PUBLISHED = os.path.join(ROOT, 'predicted_lineups_history.json')
CENTRE = os.path.join(ROOT, 'match_center.json')
SIDES = ('home', 'away')


def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def key_when(match_key):
    parts = str(match_key or '').split('|')
    if len(parts) != 4:
        return None
    try:
        datetime.date.fromisoformat(parts[0])
    except ValueError:
        return None
    if parts[1] in ('NA', '', 'None'):
        return parts[0] + 'T00:00'
    return parts[0] + 'T' + parts[1]


class PredictedXI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = load(PUBLISHED)
        cls.matches = cls.doc['matches']
        cls.centre = {r['match_key']: r for r in load(CENTRE)['matches']}

    def test_it_covers_the_whole_feed(self):
        """One row per fixture in the feed, and no row the feed does not carry."""
        self.assertEqual(len(self.matches), len(self.centre),
                         'the file must carry the feed\'s fixtures, not a window of them')
        self.assertEqual({m['match_key'] for m in self.matches}, set(self.centre))

    def test_no_prediction_reads_its_own_match_or_a_later_one(self):
        """Every lineup used is strictly before the kickoff of the fixture being predicted."""
        checked = 0
        for m in self.matches:
            cut = key_when(m['match_key'])
            if cut is None:
                continue
            for side in SIDES:
                for used in m[side].get('lineups_used') or []:
                    when = used.get('kickoff_local') or key_when(used['match_key'])
                    self.assertIsNotNone(when, 'a used lineup must say when it was played: %s' % used)
                    self.assertLess(when, cut,
                                    '%s used %s, which is not before its own kickoff %s'
                                    % (m['match_key'], used['match_key'], cut))
                    checked += 1
        self.assertGreater(checked, 0, 'no prediction was checked: the assertion proved nothing')

    def test_a_predicted_side_never_passes_as_confirmed(self):
        """predicted_from_history, confirmed false and the predicted label travel together, with 11 starters."""
        predicted = 0
        for m in self.matches:
            for side in SIDES:
                s = m[side]
                if not s.get('predicted_from_history'):
                    continue
                predicted += 1
                self.assertIs(s.get('confirmed'), False,
                              '%s %s is predicted and must not be confirmed' % (m['match_key'], side))
                self.assertEqual(s.get('status'), 'predicted')
                self.assertEqual(s.get('status_label_ar'), 'متوقعة')
                self.assertEqual(len(s['starters']), 11,
                                 '%s %s has %d starters' % (m['match_key'], side, len(s['starters'])))
                self.assertEqual(len({p['player_key'] for p in s['starters']}), 11,
                                 '%s %s names a player twice' % (m['match_key'], side))
                self.assertGreaterEqual(s['lineups_available'], 2,
                                        'a prediction needs at least 2 confirmed XIs')
                self.assertTrue(s.get('lineups_used'), 'a prediction must carry the keys it was built from')
                self.assertEqual(len(s['lineups_used']), s['lineups_used_count'])
                self.assertTrue(all(p.get('of') == s['lineups_used_count'] for p in s['starters']),
                                'every starter is scored out of the same window')
        self.assertGreater(predicted, 0, 'no predicted side was checked')

    def test_a_label_is_only_printed_when_the_eleven_is_that_shape(self):
        """formation is either absent or exactly the shape of the eleven; the history is kept either way."""
        labelled = 0
        unlabelled = 0
        for m in self.matches:
            for side in SIDES:
                s = m[side]
                if not s.get('predicted_from_history'):
                    continue
                groups = collections.Counter(p['position'] for p in s['starters'])
                shape = '%d-%d-%d' % (groups.get('DF', 0), groups.get('MF', 0), groups.get('FW', 0))
                self.assertEqual(s.get('formation_from_xi'), shape)
                self.assertTrue(s.get('formation_history'),
                                '%s %s must keep the formation it read from history' % (m['match_key'], side))
                if s.get('formation'):
                    labelled += 1
                    self.assertTrue(s['formation_matches_xi'],
                                    '%s %s prints %s over an eleven of %s'
                                    % (m['match_key'], side, s['formation'], shape))
                    parts = [int(x) for x in s['formation'].split('-') if x.isdigit()]
                    want = '1-%d-%d-%d' % (parts[0], sum(parts[1:-1]), parts[-1])
                    self.assertEqual('1-' + shape, want,
                                     '%s %s: label %s does not describe %s'
                                     % (m['match_key'], side, s['formation'], shape))
                else:
                    unlabelled += 1
                    self.assertFalse(s['formation_matches_xi'],
                                     '%s %s has no label and claims its shape matches one'
                                     % (m['match_key'], side))
                    self.assertTrue(s.get('shape_shortfall') or s.get('shape_locked') is False,
                                    '%s %s drops the label without saying what it could not fill'
                                    % (m['match_key'], side))
                self.assertIsInstance(s.get('shape_filled'), bool)
        self.assertGreater(labelled, 0, 'no labelled side was checked')
        print('labelled %d, unlabelled %d' % (labelled, unlabelled))

    def test_a_side_without_a_prediction_says_why(self):
        """No empty XI and no silent null: a reason and an Arabic reason, and the count it was measured on."""
        for m in self.matches:
            for side in SIDES:
                s = m[side]
                if s.get('predicted_from_history'):
                    self.assertIsNone(s.get('reason'))
                    continue
                self.assertFalse(s.get('starters'), 'a side with no prediction carries no XI')
                self.assertTrue(s.get('reason'), '%s %s has no reason' % (m['match_key'], side))
                self.assertTrue(s.get('reason_ar'), '%s %s has no Arabic reason' % (m['match_key'], side))
                self.assertIsInstance(s.get('lineups_available'), int)

    def test_the_counts_match_the_rows(self):
        """The printed counts are the rows, so a quiet number cannot stand for a measurement."""
        c = self.doc['counts']
        both = sum(1 for m in self.matches if m['state'] == 'both')
        one = sum(1 for m in self.matches if m['state'] == 'one')
        none = sum(1 for m in self.matches if m['state'] == 'none')
        self.assertEqual((c['matches_both_sides'], c['matches_one_side'], c['matches_no_side']),
                         (both, one, none))
        self.assertEqual(both + one + none, len(self.matches))
        predicted = [m[s] for m in self.matches for s in SIDES if m[s].get('predicted_from_history')]
        self.assertEqual(c['sides_predicted'], len(predicted))
        self.assertEqual(c['sides_predicted'] + c['sides_none'], len(self.matches) * 2)
        self.assertEqual(sum(c['sides_by_reason'].values()), c['sides_none'])
        q = c['quality']
        self.assertEqual(q['sides_checked'], len(predicted))
        self.assertEqual(q['shape_filled'], sum(1 for s in predicted if s['shape_filled']))
        self.assertEqual(q['no_formation_label_pool_could_not_field_a_shape'],
                         sum(1 for s in predicted if not s.get('formation')))
        self.assertEqual(q['with_a_formation_label'],
                         sum(1 for s in predicted if s.get('formation')))
        self.assertEqual(q['label_is_the_most_common_formation']
                         + q['label_is_a_less_common_formation_the_pool_can_field']
                         + q['label_is_the_nearest_fillable_shape'],
                         q['with_a_formation_label'])
        self.assertEqual(q['label_is_the_most_common_formation'],
                         sum(1 for s in predicted if s.get('formation')
                             and s['formation_source'] == 'history'
                             and s['formation'] == s['formation_history']))
        self.assertEqual(q['label_is_the_nearest_fillable_shape'],
                         sum(1 for s in predicted if s.get('formation_source') == 'nearest_fillable_shape'))
        self.assertEqual(q['one_goalkeeper'],
                         sum(1 for s in predicted if sum(1 for p in s['starters'] if p['position'] == 'GK') == 1))


if __name__ == '__main__':
    unittest.main()
