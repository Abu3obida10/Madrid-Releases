#!/usr/bin/env python3
"""A finished row's score must be a read taken after the whistle, and its goals must say what they are.

Owner 2026-12-08 (parent 08:29 and 08:43): two finished matches published a score read while they were still being
played. 2026-12-06|11:15|ys:10228|ys:7788 published 0-1 (a minute-75 read; the result was 2-1) and
2026-12-06|13:30|ys:6433|ys:8611 published 1-1 (a minute-84 read; the result was 3-2). Both rows were internally
consistent - the score, the goal list and the state agreed with each other - so no check inside the file could see
them; only a comparison against another source could.

Two things came out of it and both are pinned here: a correction is a record with a page behind it and the values it
replaces (data/score_corrections.json), and every finished row now carries the read time relative to its kickoff plus
a goals_state that separates "no goals" from "not known".
"""
import json
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'feed_gate'))

import build_match_center as C  # noqa: E402
import validate_feeds as V  # noqa: E402


FULL_FEED = 400  # enough finished rows that the ceiling branches are reached, no longer a constant in the gate

def row(home=1, away=1, kickoff='2026-12-06T13:30:00Z', read='2026-12-06T15:30:00Z',
        status='finished', scorers=None, absent=None):
    rec = {'match_key': '2026-12-06|13:30|ys:1|ys:2', 'kickoff_utc': kickoff, 'status': status,
           'score_home': home, 'score_away': away, 'score': {'home': home, 'away': away, 'as_of': read},
           # Owner 2026-12-09 (parent 18:07): the read-time ceiling only judges rows whose kickoff the feed can
           # defend, so this fixture carries the match-page read a verified row carries. The unverified side - a
           # listing read reporting instead of blocking - is pinned in tests/test_gate_kickoff_confidence.py.
           'kickoff_source_kind': 'own_read', 'kickoff_source_agreement': 'single_source'}
    if scorers is not None:
        rec['scorers'] = scorers
    if absent is not None:
        rec['absent'] = absent
    return rec


class TheReadIsMeasuredFromKickoff(unittest.TestCase):
    def test_a_read_at_minute_84_on_a_finished_row_is_flagged(self):
        rec = row(home=1, away=1, read='2026-12-06T14:54:00Z')
        C.annotate_score_read([rec])
        self.assertEqual(rec['score_read_minutes'], 84)
        self.assertTrue(rec['score_read_before_end'])

    def test_a_read_after_the_whistle_is_not_flagged(self):
        rec = row(read='2026-12-06T15:40:00Z')
        C.annotate_score_read([rec])
        self.assertEqual(rec['score_read_minutes'], 130)
        self.assertFalse(rec['score_read_before_end'])

    def test_a_read_before_the_floor_minute_is_flagged_and_one_at_it_is_not(self):
        early, at_floor = row(read='2026-12-06T15:04:00Z'), row(read='2026-12-06T15:05:00Z')
        C.annotate_score_read([early, at_floor])
        self.assertTrue(early['score_read_before_end'])
        self.assertFalse(at_floor['score_read_before_end'])

    def test_a_row_with_no_read_time_says_null_and_is_not_guessed(self):
        rec = row(read=None)
        counts = C.annotate_score_read([rec])
        self.assertIsNone(rec['score_read_minutes'])
        self.assertIsNone(rec['score_read_before_end'])
        self.assertEqual(counts['no_read_time'], 1)

    def test_an_unfinished_row_is_measured_but_never_flagged(self):
        rec = row(status='live', read='2026-12-06T14:00:00Z')
        C.annotate_score_read([rec])
        self.assertEqual(rec['score_read_minutes'], 30)
        self.assertIsNone(rec['score_read_before_end'])


class TheGoalsSayWhichKindOfAbsence(unittest.TestCase):
    def test_a_list_that_is_there_is_recorded(self):
        rec = row(scorers={'home': [{'player': 'a'}], 'away': [{'player': 'b'}]})
        C.annotate_goals_state([rec])
        self.assertEqual(rec['goals_state'], 'recorded')

    def test_a_nil_nil_needs_no_list(self):
        rec = row(home=0, away=0, scorers={'home': [], 'away': []})
        C.annotate_goals_state([rec])
        self.assertEqual(rec['goals_state'], 'zero_zero')

    def test_a_row_that_says_why_the_goals_are_missing_is_not_recorded(self):
        rec = row(absent={'goals': 'needs_review: the list does not add up to the score'})
        C.annotate_goals_state([rec])
        self.assertEqual(rec['goals_state'], 'not_recorded')

    def test_a_short_list_is_not_recorded_not_recorded(self):
        rec = row(home=2, away=0, scorers={'home': [{'player': 'a'}], 'away': []},
                  absent={'goals_incomplete.home': {'expected': 2, 'found': 1}})
        C.annotate_goals_state([rec])
        self.assertEqual(rec['goals_state'], 'not_recorded')

    def test_a_score_with_no_list_and_no_reason_is_missing(self):
        rec = row(home=2, away=1, scorers={'home': [], 'away': []})
        counts = C.annotate_goals_state([rec])
        self.assertEqual(rec['goals_state'], 'missing')
        self.assertEqual(counts['missing'], 1)

    def test_every_finished_row_with_a_score_gets_a_value_from_the_four(self):
        rows = [row(), row(home=0, away=0), row(absent={'goals': 'x'}), row(scorers={'home': [], 'away': []})]
        C.annotate_goals_state(rows)
        for rec in rows:
            self.assertIn(rec['goals_state'], C.GOALS_STATES)


class ACorrectionCarriesItsProof(unittest.TestCase):
    GOOD = {'match_key': 'k', 'home': 2, 'away': 1, 'source': 'ysscores',
            'source_url': 'https://www.ysscores.com/ar/match/1/x', 'read_at_utc': '2026-12-08T06:43:00Z',
            'superseded': {'home': 0, 'away': 1}}

    def _write(self, payload):
        import tempfile
        p = tempfile.mkdtemp()
        with open(os.path.join(p, 'score_corrections.json'), 'w', encoding='utf-8') as fh:
            json.dump(payload, fh)
        return p

    def _load(self, corrections):
        import tempfile
        p = tempfile.mkdtemp()
        path = os.path.join(p, 'score_corrections.json')
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump({'schema': 'score-corrections/1', 'corrections': corrections}, fh)
        was = C.SCORE_CORRECTIONS
        C.SCORE_CORRECTIONS = path
        try:
            return C.load_score_corrections()
        finally:
            C.SCORE_CORRECTIONS = was

    def test_a_complete_record_is_loaded(self):
        self.assertIn('k', self._load([self.GOOD]))

    def test_a_record_with_no_page_is_refused(self):
        bad = dict(self.GOOD)
        bad.pop('source_url')
        self.assertEqual(self._load([bad]), {})

    def test_a_record_with_no_read_time_is_refused(self):
        bad = dict(self.GOOD)
        bad.pop('read_at_utc')
        self.assertEqual(self._load([bad]), {})

    def test_a_record_that_does_not_say_what_it_replaces_is_refused(self):
        bad = dict(self.GOOD)
        bad.pop('superseded')
        self.assertEqual(self._load([bad]), {})

    def test_applying_keeps_the_superseded_value_on_the_row(self):
        rec = row(home=0, away=1, scorers={'home': [], 'away': [{'player': 'x'}]})
        C.apply_score_corrections(rec, self.GOOD)
        self.assertEqual((rec['score_home'], rec['score_away']), (2, 1))
        self.assertEqual(rec['score_superseded'], {'home': 0, 'away': 1})
        self.assertEqual(rec['score']['source'], 'ysscores')
        self.assertEqual(rec['score']['verified_url'], self.GOOD['source_url'])
        self.assertEqual(rec['score']['corrected_by'], 'data/score_corrections.json')

    def test_a_corrected_score_marks_the_list_that_no_longer_adds_up(self):
        rec = row(home=0, away=1, scorers={'home': [], 'away': [{'player': 'x'}]})
        C.apply_score_corrections(rec, self.GOOD)
        self.assertIn('goals', rec['absent'])
        C.annotate_goals_state([rec])
        self.assertEqual(rec['goals_state'], 'not_recorded')

    def test_a_correction_that_leaves_the_list_intact_adds_no_marker(self):
        rec = row(home=2, away=1, scorers={'home': [{'player': 'a'}, {'player': 'b'}], 'away': [{'player': 'c'}]})
        C.apply_score_corrections(rec, self.GOOD)
        self.assertNotIn('absent', rec)

    def test_the_served_corrections_file_is_valid_and_carries_evidence(self):
        doc = json.load(open(os.path.join(ROOT, 'data', 'score_corrections.json'), encoding='utf-8'))
        self.assertEqual(doc.get('schema'), 'score-corrections/1')
        for rec in doc['corrections']:
            self.assertTrue(rec.get('source_url'))
            self.assertTrue(rec.get('read_at_utc'))
            self.assertIsInstance(rec.get('superseded'), dict)
            self.assertIn(rec['match_key'], json.dumps(rec, ensure_ascii=False))


class TheGateFailsBothWays(unittest.TestCase):
    def _res(self):
        return {'status': 'ok', 'records': 0, 'complete': 0, 'partial': 0, 'empty': 0,
                'fields': {}, 'metrics': {}, 'errors': [], 'warnings': []}

    def _run(self, rows):
        res = self._res()
        V.check_score_read(res, [(r['match_key'], r) for r in rows], {})
        return res

    def test_the_floor_is_the_same_number_in_the_builder_and_the_gate(self):
        self.assertEqual(V.SCORE_READ_FLOOR_MIN_GATE, C.SCORE_READ_FLOOR_MIN)

    def test_one_more_early_read_than_the_ceiling_fails(self):
        rows = [row(read='2026-12-06T14:54:00Z') for _ in range(V.SCORE_READ_BEFORE_END_CEILING + 1)]
        C.annotate_score_read(rows)
        checks = {e['check'] for e in self._run(rows)['errors']}
        self.assertIn('score_read_before_end_up', checks)

    def _full_feed(self, early, missing):
        """The number of finished rows the ceilings were measured on, with the counts under test inside it."""
        listed = {'home': [{'player': 'a'}], 'away': [{'player': 'b'}]}
        rows = [row(read='2026-12-06T14:54:00Z', scorers=listed) for _ in range(early)]
        rows += [row(home=2, away=1, scorers={'home': [], 'away': []}) for _ in range(missing)]
        rows += [row(scorers=listed) for _ in range(FULL_FEED - early - missing)]
        C.annotate_score_read(rows)
        C.annotate_goals_state(rows)
        return rows

    def test_one_fewer_than_the_ceiling_fails_as_stale(self):
        # The shipped ceiling is 0, so the stale direction is exercised against a ceiling the file can be short of:
        # the branch still has to work the day a tolerance comes back.
        with mock.patch.object(V, 'SCORE_READ_BEFORE_END_CEILING', 4):
            rows = self._full_feed(3, V.GOALS_MISSING_CEILING)
            checks = {e['check'] for e in self._run(rows)['errors']}
        self.assertIn('score_read_before_end_ceiling_stale', checks)

    def test_a_small_document_is_judged_too(self):
        """2026-12-10: the finished-rows baseline that used to skip this on a small document is gone. It sat at 364
        while the centre carried 293 finished rows, so it skipped the check on every run and nothing said so. The
        stale line now fires on any document, and it names the rows at fault apart from the ceiling - a small
        document reads "rows at fault: 0; recorded ceiling: 2", not "two broken rows"."""
        rows = [row(scorers={'home': [{'player': 'a'}], 'away': [{'player': 'b'}]})]
        C.annotate_score_read(rows)
        C.annotate_goals_state(rows)
        res = self._run(rows)
        checks = {e['check'] for e in res['errors']}
        self.assertIn('goals_missing_ceiling_stale', checks)
        stale = [e for e in res['errors'] if e['check'] == 'goals_missing_ceiling_stale'][0]
        self.assertIn('rows at fault: 0', stale['detail'])
        # the score-read ceiling is 0, so its stale direction (len(early) < 0) is unreachable by construction
        self.assertNotIn('score_read_before_end_ceiling_stale', checks)

    def test_the_stale_line_names_the_rows_and_the_ceiling_apart(self):
        # Owner 2026-12-09 (parent): the number printed used to be the ceiling, so "2" read as two broken rows when
        # the file carried one. The line now names the rows at fault and the ceiling separately.
        rows = self._full_feed(V.SCORE_READ_BEFORE_END_CEILING, V.GOALS_MISSING_CEILING - 1)
        res = self._run(rows)
        stale = [e for e in res['errors'] if e['check'] == 'goals_missing_ceiling_stale']
        self.assertEqual(len(stale), 1)
        self.assertIn('rows at fault: 1', stale[0]['detail'])
        self.assertIn('recorded ceiling: 2', stale[0]['detail'])

    def test_the_stale_score_read_line_names_the_rows_and_the_ceiling_apart(self):
        # Owner 2026-12-09 (parent): the same rule as the goals ceiling. The count is the gap, and the line names the
        # rows at fault and the ceiling apart from it, so "3" cannot read as a ceiling or "4" as broken rows.
        with mock.patch.object(V, 'SCORE_READ_BEFORE_END_CEILING', 4):
            rows = self._full_feed(3, V.GOALS_MISSING_CEILING)
            res = self._run(rows)
        stale = [e for e in res['errors'] if e['check'] == 'score_read_before_end_ceiling_stale']
        self.assertEqual(len(stale), 1)
        self.assertEqual(stale[0]['count'], 1)
        self.assertIn('rows at fault: 3', stale[0]['detail'])
        self.assertIn('recorded ceiling: 4', stale[0]['detail'])
        self.assertIn('gap: 1', stale[0]['detail'])

    def test_the_shipped_ceiling_is_zero(self):
        # Owner 2026-12-09 (parent): measured 0 rows at fault on 552b08a while the recorded ceiling was 4, so the gate
        # read a gap of 4 and blocked the publish over a number nobody was at fault for. A ceiling above the file is a
        # guard that allows rows that are no longer there.
        self.assertEqual(V.SCORE_READ_BEFORE_END_CEILING, 0)

    def test_at_zero_any_early_read_fails_and_nothing_can_read_as_stale(self):
        rows = self._full_feed(1, V.GOALS_MISSING_CEILING)
        checks = {e['check'] for e in self._run(rows)['errors']}
        self.assertIn('score_read_before_end_up', checks)
        self.assertNotIn('score_read_before_end_ceiling_stale', checks)

    def test_a_finished_row_without_goals_state_is_an_error(self):
        res = self._run([row()])
        self.assertIn('goals_state_absent', {e['check'] for e in res['errors']})

    def test_one_more_missing_goal_list_than_the_ceiling_fails(self):
        rows = [row(home=2, away=1, scorers={'home': [], 'away': []})
                for _ in range(V.GOALS_MISSING_CEILING + 1)]
        C.annotate_score_read(rows)
        C.annotate_goals_state(rows)
        checks = {e['check'] for e in self._run(rows)['errors']}
        self.assertIn('goals_missing_up', checks)

    def test_the_served_number_of_both_passes(self):
        rows = self._full_feed(V.SCORE_READ_BEFORE_END_CEILING, V.GOALS_MISSING_CEILING)
        res = self._run(rows)
        self.assertEqual([e['check'] for e in res['errors']], [])


if __name__ == '__main__':
    unittest.main()


class OneCorrectionsFileFeedsEveryScoreBuilder(unittest.TestCase):
    """Owner 2026-12-08 (parent 08:47): the centre said 3-2 and match_scorers said 1-1 for the same match, and both
    reach the screen. The file and the refusal live in scripts/score_corrections.py so no builder can carry its own."""

    def setUp(self):
        import build_match_scorers as S
        import score_corrections as SC
        self.S, self.SC = S, SC

    def test_the_shared_reader_refuses_a_record_with_no_page(self):
        import tempfile
        p = os.path.join(tempfile.mkdtemp(), 'score_corrections.json')
        with open(p, 'w', encoding='utf-8') as fh:
            json.dump({'schema': 'score-corrections/1', 'corrections': [
                {'match_key': 'k', 'home': 2, 'away': 1, 'read_at_utc': '2026-12-08T06:43:00Z',
                 'superseded': {'home': 0, 'away': 1}}]}, fh)
        self.assertEqual(self.SC.load(p), {})

    def test_the_shared_reader_refuses_a_wrong_schema(self):
        import tempfile
        p = os.path.join(tempfile.mkdtemp(), 'score_corrections.json')
        with open(p, 'w', encoding='utf-8') as fh:
            json.dump({'schema': 'something-else/1', 'corrections': []}, fh)
        self.assertEqual(self.SC.load(p), {})

    def test_the_centre_reads_through_the_shared_reader(self):
        self.assertEqual(C.load_score_corrections(), self.SC.load(C.SCORE_CORRECTIONS))
        # a hard count has to be edited on every correction and then guards nothing; the guard is that the
        # centre's own reader returns the record with the value the record carries.
        got = C.load_score_corrections()
        self.assertIn('2026-12-05|15:00|ys:8404|ys:8402', got)
        self.assertEqual((got['2026-12-05|15:00|ys:8404|ys:8402']['home'],
                          got['2026-12-05|15:00|ys:8404|ys:8402']['away']), (1, 4))

    def test_the_scorers_builder_corrects_the_final_score_and_withholds_the_short_list(self):
        doc = {'rows': [{'match_key': '2026-12-06|11:15|ys:10228|ys:7788', 'final_score': [0, 1],
                         'scorers': [{'side': 'away', 'player_name_ar': 'x'}], 'scorers_state': 'parsed'}]}
        doc, st = self.S.apply_score_corrections(doc)
        row = doc['rows'][0]
        self.assertEqual(st, {'applied': 1, 'held': 1})
        self.assertEqual(row['final_score'], [2, 1])
        self.assertEqual(row['final_score_superseded'], [0, 1])
        self.assertEqual(row['scorers'], [])
        self.assertEqual(row['scorers_state'], 'needs_review')

    def test_a_row_whose_list_still_adds_up_keeps_its_list(self):
        doc = {'rows': [{'match_key': '2026-12-06|11:15|ys:10228|ys:7788', 'final_score': [2, 1],
                         'scorers': [{'side': 'home'}, {'side': 'home'}, {'side': 'away'}],
                         'scorers_state': 'parsed'}]}
        doc, st = self.S.apply_score_corrections(doc)
        self.assertEqual(st, {'applied': 1, 'held': 0})
        self.assertEqual(len(doc['rows'][0]['scorers']), 3)
        self.assertEqual(doc['rows'][0]['scorers_state'], 'parsed')

    def test_the_comparison_names_a_disagreement(self):
        import tempfile
        centre = os.path.join(tempfile.mkdtemp(), 'match_center.json')
        with open(centre, 'w', encoding='utf-8') as fh:
            json.dump({'matches': [{'match_key': 'k', 'score_home': 3, 'score_away': 2}]}, fh)
        agree, disagree, diffs = self.S.compare_with_centre({'rows': [{'match_key': 'k', 'final_score': [1, 1]}]},
                                                            centre)
        self.assertEqual((agree, disagree), (0, 1))
        self.assertEqual(diffs, [('k', [1, 1], [3, 2])])


class TheScoreSaysWhetherItCanBeChecked(unittest.TestCase):
    def test_a_score_with_a_page_behind_it_is_sourced(self):
        rec = row()
        rec['source_url'] = 'https://example.invalid/page'
        C.annotate_score_source_state([rec])
        self.assertEqual(rec['score_source_state'], 'sourced')

    def test_a_score_with_no_page_behind_it_is_unverified_not_none(self):
        rec = row()
        C.annotate_score_source_state([rec])
        self.assertEqual(rec['score_source_state'], 'unverified')

    def test_a_row_with_no_score_says_nothing(self):
        # Owner 2026-12-08 (parent): the absence of a score is null, not the word 'none'. The field carried a value
        # that looked like data on 8 published rows, so a reader asking "does this row have a score" had to know the
        # word to answer. This test held the old spelling and is updated with the decision, not loosened.
        rec = {'match_key': 'k', 'status': 'not_started'}
        C.annotate_score_source_state([rec])
        self.assertIsNone(rec['score_source_state'])


class AScoreWithNoSourceGetsThePageThatProvesIt(unittest.TestCase):
    """Owner 2026-12-08 (parent 08:51): 22 finished rows carried a score whose source was none or unstated. Sixteen had
    a match page in the details file, six had none and were checked against 365scores, and all 22 agreed. The record is
    the page, not a correction: no value moved, and a page that disagrees must leave the row unverified."""

    def setUp(self):
        import score_corrections as SC
        self.SC = SC

    def _write(self, verified):
        import tempfile
        p = os.path.join(tempfile.mkdtemp(), 'score_corrections.json')
        with open(p, 'w', encoding='utf-8') as fh:
            json.dump({'schema': 'score-corrections/1', 'corrections': [], 'verified': verified}, fh)
        return p

    def test_a_record_with_no_page_is_refused(self):
        p = self._write([{'match_key': 'k', 'home': 1, 'away': 1, 'read_at_utc': '2026-12-08T06:51:00Z'}])
        self.assertEqual(self.SC.load_verified(p), {})

    def test_the_served_file_carries_six_verified_records(self):
        recs = self.SC.load_verified()
        self.assertEqual(len(recs), 6)
        for rec in recs.values():
            self.assertTrue(rec['source_url'].startswith('https://'))
            self.assertTrue(rec['read_at_utc'])

    def test_a_record_that_agrees_turns_the_row_sourced(self):
        rec = row(home=1, away=1)
        rec['match_key'] = '2026-12-06|13:00|ys:316413|ys:102107'
        C.annotate_score_verification([rec])
        C.annotate_score_source_state([rec])
        self.assertTrue(rec['score_verification']['agrees'])
        self.assertEqual(rec['score_source_state'], 'sourced')

    def test_a_record_that_disagrees_leaves_the_row_unverified(self):
        rec = row(home=3, away=3)
        rec['match_key'] = '2026-12-06|13:00|ys:316413|ys:102107'
        C.annotate_score_verification([rec])
        C.annotate_score_source_state([rec])
        self.assertFalse(rec['score_verification']['agrees'])
        self.assertEqual(rec['score_source_state'], 'unverified')

    def test_the_scorers_builder_reads_the_same_records(self):
        import build_match_scorers as S
        doc = {'rows': [{'match_key': '2026-12-07|20:00|ys:10251|ys:8548', 'final_score': [1, 2]},
                        {'match_key': '2026-12-06|13:00|ys:316413|ys:102107', 'final_score': [0, 0]}]}
        counts = S.annotate_score_verification(doc)
        self.assertEqual(counts, {'agrees': 1, 'disagrees': 1, 'no_row': 0})
        self.assertTrue(doc['rows'][0]['score_verification']['agrees'])
        self.assertFalse(doc['rows'][1]['score_verification']['agrees'])
