"""The last results are computed from the centre, and the file says so.

Owner 2026-12-11 (parent): the form column was empty on every document because its only source was a FotMob team
page and that source is excluded - `source_not_permitted` on 12 of 12 for each of three clubs, while the raw
material (finished matches and their scores) sat in our own centre. The block is now computed from the centre, the
claim is written as a claim (`derived`, `source: match_center`, no read time), and a team with fewer results says
how many it has instead of showing five empty slots.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_match_details_feed as B  # noqa: E402


def rec(key, home, away, kickoff, hs, as_, status='finished', comp='الدوري الإسباني'):
    return {'match_key': key, 'home_ar': home, 'away_ar': away, 'kickoff_utc': kickoff,
            'status': status, 'score': {'home': hs, 'away': as_}, 'competition_ar': comp}


HISTORY = [
    rec('2026-11-01|20:00|ys:1|ys:9', 'ريال مدريد', 'خصم١', '2026-11-01T20:00:00Z', 3, 1),
    rec('2026-11-08|20:00|ys:9|ys:2', 'خصم٢', 'ريال مدريد', '2026-11-08T20:00:00Z', 2, 2),
    rec('2026-11-15|20:00|ys:3|ys:9', 'ريال مدريد', 'خصم٣', '2026-11-15T20:00:00Z', 0, 1),
    rec('2026-11-22|20:00|ys:9|ys:4', 'خصم٤', 'ريال مدريد', '2026-11-22T20:00:00Z', 1, 4),
    rec('2026-11-29|20:00|ys:5|ys:9', 'ريال مدريد', 'خصم٥', '2026-11-29T20:00:00Z', 2, 0),
]
FIXTURE = rec('2026-12-06|20:00|ys:9|ys:6', 'ريال مدريد', 'الخصم', '2026-12-06T20:00:00Z', None, None,
              status='not_started')


class TheBlockIsComputedAndSaysSo(unittest.TestCase):
    def build(self, rows, fixture=FIXTURE, side='home'):
        index, seen = B.form_centre_material(rows)
        doc = {}
        got = B.set_form_side_from_centre(doc, fixture, side, index, computed_at='2026-12-11T04:00:00Z')
        return doc, got, index, seen

    def test_five_results_behind_the_fixture_are_published_and_counted(self):
        doc, got, _, _ = self.build(HISTORY + [FIXTURE])
        self.assertTrue(got)
        block = doc['form']['home']
        self.assertEqual(block['available'], 5)
        self.assertEqual(block['asked'], 5)
        self.assertEqual(len(block['last5']), 5)
        self.assertEqual(block['source'], 'match_center')
        self.assertIs(block['derived'], True)
        self.assertNotIn('read_at_utc', block)          # nothing was read; a read time would be a claim
        self.assertEqual(block['computed_at_utc'], '2026-12-11T04:00:00Z')
        self.assertEqual(block['last5'][0]['date'], '2026-11-29')
        self.assertEqual(block['last5'][0]['result'], 'W')
        self.assertEqual(block['last5'][0]['venue'], 'home')
        self.assertEqual(block['last5'][0]['score'], '2-0')
        self.assertEqual(block['last5'][0]['opponent'], 'خصم٥')
        for row in block['last5']:
            self.assertIn('match_key', row)              # every row points at the centre match it came from

    def test_three_results_are_published_as_three_not_as_five(self):
        doc, got, _, _ = self.build(HISTORY[:3] + [FIXTURE])
        self.assertTrue(got)
        self.assertEqual(doc['form']['home']['available'], 3)
        self.assertEqual(len(doc['form']['home']['last5']), 3)

    def test_a_result_after_the_fixture_is_not_history(self):
        later = rec('2026-12-10|20:00|ys:7|ys:9', 'ريال مدريد', 'خصم٦', '2026-12-10T20:00:00Z', 1, 0)
        doc, got, _, _ = self.build(HISTORY[:2] + [later, FIXTURE])
        self.assertTrue(got)
        self.assertEqual(doc['form']['home']['available'], 2)

    def test_no_result_behind_the_fixture_writes_no_block_and_says_how_many(self):
        doc, got, index, seen = self.build([FIXTURE])
        self.assertFalse(got)
        self.assertNotIn('form', doc)
        why = B.form_absence_from_centre(doc, FIXTURE, index, seen)
        self.assertTrue(why.startswith('insufficient_history:'))
        self.assertIn('(home 0, away 0)', why)
        self.assertTrue(B.absent_says_why({'absent': {'form': why}}, 'form'))

    def test_a_team_the_centre_never_names_is_a_different_fact(self):
        index, seen = B.form_centre_material([FIXTURE])
        doc = {}
        B.set_form_side_from_centre(doc, FIXTURE, 'away', index, computed_at='2026-12-11T04:00:00Z')
        why = B.form_absence_from_centre(doc, FIXTURE, index, seen)
        self.assertTrue(why.startswith('insufficient_history:'))

    def test_one_side_present_names_the_side_that_is_missing(self):
        doc = {}
        index, seen = B.form_centre_material(HISTORY + [FIXTURE])
        B.set_form_side_from_centre(doc, FIXTURE, 'home', index, computed_at='2026-12-11T04:00:00Z')
        why = B.form_absence_from_centre(doc, FIXTURE, index, seen)
        self.assertTrue(why.startswith('insufficient_history:'))
        self.assertIn('the away team (0)', why)


class TheComputedBlockIsNotRetiredAndCountsAsPresent(unittest.TestCase):
    def test_the_retirement_sweep_leaves_a_computed_block_alone(self):
        """The sweep that takes a block out because its only source is excluded must not take this one.

        `form` was in RETIRED_BLOCKS while it was read from a FotMob team page. It is computed from our own centre
        now, so the sweep has nothing to say about it - and if it did, the block would be written and erased in the
        same build.
        """
        index, _ = B.form_centre_material(HISTORY + [FIXTURE])
        doc = {}
        B.set_form_side_from_centre(doc, FIXTURE, 'home', index, computed_at='2026-12-11T04:00:00Z')
        self.assertNotIn('form', B.RETIRED_BLOCKS)
        B.retire_a_block_with_no_permitted_source(doc)
        self.assertIn('form', doc)
        self.assertIsNone((doc.get('absent') or {}).get('form'))
        self.assertTrue(B.block_has_value('form', doc['form']))
