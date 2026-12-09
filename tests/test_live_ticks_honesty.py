"""The stale flag on a live_ticks row, and the disagreement block on a disputed score.

Owner 2026-12-09 (parent 00:16Z), after the gate stopped on one row twice:
"الصف اللي بيقول false والدالة بتقول true ده عيب خطير: الشاشة بتقول للمستخدم إن النتيجة مؤكدة وهي متعارضة.
وافرض الحارس على الـ11 صف كلهم، مش الـblocking بس." and
"لو المصدرين متعارضين، النتيجة تطلع موسومة بالخلاف مع مصدر كل رقم — مش رقم واحد وخلاص."

The row under test is the one the gate named, copied field for field from the served
live_ticks.json at 2026-12-09T22:10:02Z: 2026-12-09|18:00|ys:80591|ys:101762.
"""
import copy
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts', 'feed_gate'))

from live_from_lane import stale_of_row, mark_disputed_score, normalise_lane_rows  # noqa: E402
import validate_feeds as gate  # noqa: E402

SPEC = {'disputed_score_path': 'confidence.score', 'disputed_score_values': ('disputed',),
        'finished_status': 'FT', 'live_window_hours': 6}
CTX = {'doc': {'generated_utc': '2026-12-09T22:00:00Z'}}


def served_row():
    """The served row, as it was, including the stale:false the worker's literal wrote."""
    return {
        'status': 'FT',
        'status_text': 'انتهت للتو',
        'minute_at': '2026-12-09T21:59:12.151Z',
        'home_goals': 1,
        'away_goals': 1,
        'score_source': '365_score',
        'score_state': None,
        'score_is_current': True,
        'score_365_folded': {'home': 1, 'away': 1, 'includes': None},
        'covered_by': {'telegram': 'not_seen_yet', '365scores': 'seen'},
        'confidence': {'score': 'disputed', 'baseline': '365scores'},
        'stale': False,
        'status_stale': False,
        'coverage': 'score_only',
    }


def agreed_row():
    r = served_row()
    r['confidence'] = {'score': 'single', 'baseline': '365scores'}
    r['status_text'] = 'FT'
    r['coverage'] = 'full'
    return r


def run_check(rows):
    res = {'errors': [], 'warnings': [], 'metrics': {}, 'sets': {}}
    gate.check_disputed_score_published(res, rows, SPEC, CTX)
    return res


class TheStaleFlag(unittest.TestCase):
    def test_the_served_row_is_stale_and_says_why(self):
        """The row says stale:false; its own fields say the score is disputed, so the flag is true."""
        stale, reason = stale_of_row(served_row())
        self.assertTrue(stale)
        self.assertEqual(reason, 'ft_sources_disagree')

    def test_an_agreed_finished_row_is_settled(self):
        self.assertEqual(stale_of_row(agreed_row()), (False, 'ft_agreed'))

    def test_a_row_that_stopped_short_is_exposed(self):
        r = agreed_row()
        r['status_text'] = 'Suspended'
        self.assertEqual(stale_of_row(r), (True, 'ft_stopped_short'))

    def test_a_row_in_play_goes_stale_only_when_its_source_goes_quiet(self):
        r = agreed_row()
        r['status'] = 'LIVE'
        self.assertEqual(stale_of_row(r, 10), (False, 'live_fresh'))
        self.assertEqual(stale_of_row(r, 200), (True, 'live_source_quiet'))

    def test_a_score_only_row_with_no_read_is_exposed(self):
        r = agreed_row()
        r['status'] = 'NS'
        r['coverage'] = 'score_only'
        self.assertEqual(stale_of_row(r), (True, 'score_only_no_read'))

    def test_a_finished_score_only_row_keeps_a_warning_it_already_carried(self):
        """The worker asks score_only after the finished branch, so an FT row reads ft_agreed there. One served
        row (2026-12-08|20:00|ys:10260|ys:178475) is exactly that shape and carries stale:true. The pass may not
        withdraw it: a finished row never loses an exposure it already had."""
        r = agreed_row()
        r['coverage'] = 'score_only'
        self.assertEqual(stale_of_row(r), (False, 'ft_agreed'))
        r['stale'] = True
        normalise_lane_rows({'matches': {'k': r}})
        self.assertTrue(r['stale'])

    def test_on_the_served_file_the_pass_only_moves_the_flag_towards_true(self):
        """A row in play may go back to false when its source comes back, and an agreed finished row is settled,
        so the property is not about the function: it is about the file. On the served live_ticks.json no row this
        pass touches may lose its true, and every FT row whose own confidence says disputed must end true."""
        path = os.path.join(HERE, '..', 'live_ticks.json')
        if not os.path.exists(path):
            self.skipTest('no served live_ticks.json in this checkout')
        import json
        with open(path, encoding='utf-8') as fh:
            doc = json.load(fh)
        rows = {k: v for k, v in (doc.get('matches') or {}).items() if isinstance(v, dict)}
        before = {k: v.get('stale') for k, v in rows.items()}
        normalise_lane_rows(doc)
        lost = [k for k in rows if before[k] is True and rows[k].get('stale') is False]
        gained = [k for k in rows if before[k] is False and rows[k].get('stale') is True]
        self.assertLessEqual(len(gained), 20, 'the pass is not meant to expose the whole file: %d rows' % len(gained))
        self.assertEqual(lost, [])
        for k, r in rows.items():
            conf = str(((r.get('confidence') or {}).get('score')) or '').lower()
            if str(r.get('status') or '').upper() == 'FT' and conf == 'disputed':
                self.assertTrue(r.get('stale'), k)
                self.assertEqual(r.get('score_state'), 'disputed', k)
                self.assertTrue(r.get('score_evidence'), k)


class TheDisagreementBlock(unittest.TestCase):
    def test_the_number_is_never_changed(self):
        r = served_row()
        mark_disputed_score(r)
        self.assertEqual((r['home_goals'], r['away_goals']), (1, 1))
        self.assertEqual(r['score_state'], 'disputed')

    def test_every_covered_source_is_named_with_its_own_state(self):
        r = served_row()
        mark_disputed_score(r)
        by_source = {e['source']: e for e in r['score_evidence']}
        self.assertIn('365scores', by_source)
        self.assertIn('telegram', by_source)
        self.assertEqual((by_source['365scores']['home'], by_source['365scores']['away']), (1, 1))
        self.assertEqual(by_source['telegram']['state'], 'not_seen_yet')
        self.assertIsNone(by_source['telegram']['home'])
        self.assertEqual(by_source['365scores']['state'], 'seen')

    def test_an_agreed_row_gets_no_block(self):
        r = agreed_row()
        self.assertEqual(mark_disputed_score(r), 0)
        # the served row already carries the field, null when there is nothing to say
        self.assertIsNone(r['score_state'])
        self.assertNotIn('score_evidence', r)


class EveryRowNotOnlyTheBlockingOne(unittest.TestCase):
    def test_the_pass_walks_the_whole_document(self):
        lane = {'matches': {'a': served_row(), 'b': agreed_row(), 'c': agreed_row(), 'd': 'not a row'}}
        lane['matches']['c']['status'] = 'LIVE'
        lane['matches']['c']['source_quiet_s'] = 400
        stale_rows, disputed = normalise_lane_rows(lane)
        self.assertEqual(disputed, 1)
        self.assertEqual(stale_rows, 2)
        self.assertEqual((lane['matches']['a']['stale'], lane['matches']['a']['stale_reason']),
                         (True, 'ft_sources_disagree'))
        self.assertEqual((lane['matches']['b']['stale'], lane['matches']['b']['stale_reason']),
                         (False, 'ft_agreed'))
        self.assertEqual(lane['matches']['c']['stale_reason'], 'live_source_quiet')

    def test_the_served_shape_has_no_row_left_lying(self):
        """Seed the defect in the real shape and watch the pass name it, then confirm the flag flips."""
        lane = {'matches': {'2026-12-09|18:00|ys:80591|ys:101762': served_row()}}
        self.assertFalse(lane['matches']['2026-12-09|18:00|ys:80591|ys:101762']['stale'])
        normalise_lane_rows(lane)
        row = lane['matches']['2026-12-09|18:00|ys:80591|ys:101762']
        self.assertTrue(row['stale'])
        self.assertEqual(row['stale_reason'], 'ft_sources_disagree')


class TheGateKeepsItsTeeth(unittest.TestCase):
    def test_a_bare_disputed_number_still_blocks(self):
        res = run_check([('k', served_row())])
        blocking = [e for e in res['errors'] if e['check'] == 'disputed_score_published' and e.get('blocking')]
        self.assertEqual(len(blocking), 1)

    def test_the_marked_form_does_not_block(self):
        r = served_row()
        normalise_lane_rows({'matches': {'k': r}})
        res = run_check([('k', r)])
        self.assertEqual([e for e in res['errors'] if e['check'] == 'disputed_score_published'], [])
        self.assertEqual(res['metrics']['disputed_score_published']['named_disagreement'], 1)

    def test_a_label_with_no_evidence_still_blocks(self):
        r = served_row()
        r['score_state'] = 'disputed'
        r['score_evidence'] = []
        res = run_check([('k', r)])
        self.assertEqual(len([e for e in res['errors'] if e['check'] == 'disputed_score_published']), 1)

    def test_evidence_that_leaves_a_covered_source_out_still_blocks(self):
        r = served_row()
        normalise_lane_rows({'matches': {'k': r}})
        r['score_evidence'] = [e for e in r['score_evidence'] if e['source'] != 'telegram']
        res = run_check([('k', r)])
        self.assertEqual(len([e for e in res['errors'] if e['check'] == 'disputed_score_published']), 1)


if __name__ == '__main__':
    unittest.main()
