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

from live_from_lane import stale_of_row, mark_disputed_score, normalise_lane_rows, parse_utc  # noqa: E402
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
        # 2026-12-17 (parent 20:30 EET): the window is READ_WINDOW_MIN (10 min), not 180 s, so a match in play is not
        # exposed for being one quiet cycle. Measured on the served file: a read 4.3 minutes old had flipped true.
        r = agreed_row()
        r['status'] = 'LIVE'
        self.assertEqual(stale_of_row(r, 10), (False, 'live_fresh'))
        self.assertEqual(stale_of_row(r, 200), (False, 'live_fresh'))
        self.assertEqual(stale_of_row(r, 700), (True, 'live_source_quiet'))

    def test_a_row_nobody_read_says_never_read_and_makes_no_claim(self):
        """2026-12-17 (parent 20:30 EET): "الصف اللي مالوش قراية يتكتب عليه unread صريح، مش stale: false."

        A row with neither a read instant nor an age is not stale and it is not settled either: it is unread, and the
        word goes on the row.
        """
        r = agreed_row()
        r['status'] = 'NS'
        r['coverage'] = 'score_only'
        self.assertEqual(stale_of_row(r), (False, 'never_read'))
        r['stale'] = False
        normalise_lane_rows({'matches': {'k': r}})
        self.assertEqual(r['read_state'], 'never_read')
        self.assertNotIn('stale', r, 'an unread row does not publish a freshness claim either way')
        self.assertEqual(r['stale_reason'], 'never_read')

    def test_a_score_only_row_that_was_read_is_still_exposed(self):
        r = agreed_row()
        r['status'] = 'NS'
        r['coverage'] = 'score_only'
        r['score_read_age_s'] = 600
        self.assertEqual(stale_of_row(r), (True, 'score_only_claim'))

    def test_a_verified_score_cannot_sit_on_a_row_with_no_read_instant(self):
        r = agreed_row()
        r['status'] = 'NS'
        r['score_read_age_s'] = 600
        r['score_verified'] = True
        normalise_lane_rows({'matches': {'k': r}})
        self.assertFalse(r['score_verified'], 'a verified score names the read it was checked against')
        self.assertIn('read_at_utc', r['score_verified_refused'])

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

    def test_on_the_served_file_no_row_claims_what_it_cannot_back(self):
        """The properties, on the file itself. 2026-12-17 (parent 20:30 EET): the ceiling is gone, because a
        ceiling asks "how many rows moved?" and that number is an artefact of which rows happened to carry
        `stale: false` - it measured 44 of 436 while 411 rows had no read instant at all. What holds is what a row
        may claim:

          * every row says which read state it is in, from the same function the counter uses;
          * a row with no read instant never claims a verified score;
          * a row in play is never stale for being one quiet cycle;
          * an agreed finished row is settled and a disputed one is exposed, with its evidence.
        """
        path = os.path.join(HERE, '..', 'live_ticks.json')
        if not os.path.exists(path):
            self.skipTest('no served live_ticks.json in this checkout')
        import json
        with open(path, encoding='utf-8') as fh:
            doc = json.load(fh)
        rows = {k: v for k, v in (doc.get('matches') or {}).items() if isinstance(v, dict)}
        normalise_lane_rows(doc)
        from live_from_lane import read_state_of_row, row_has_read  # noqa: E402
        for k, r in rows.items():
            self.assertIn(r.get('read_state'), ('never_read', 'read', 'read_stale'), k)
            self.assertEqual(r['read_state'], read_state_of_row(r), k)
            if not r.get('read_at_utc'):
                self.assertIsNot(r.get('score_verified'), True, k)
            if not row_has_read(r):
                self.assertNotIn('stale', r, k)
            if str(r.get('status') or '').upper() in ('LIVE', 'HT', '1H', '2H'):
                # in play: stale exactly when the silence is longer than the window, never for one quiet cycle, and
                # measured on the freshest read the row carries - a batch age older than the row's own instant is
                # not evidence of silence.
                from live_from_lane import row_read_age_s  # noqa: E402
                age = row_read_age_s(r, parse_utc(doc.get('generated_utc')))
                if age is not None:
                    self.assertEqual(r.get('stale') is True, age > 600, '%s read %ss ago' % (k, age))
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
        # 2026-12-17 (parent 20:30 EET): the in-play window is READ_WINDOW_MIN (600 s), so the fixture's silence has
        # to be longer than that to be the case this test is about; 400 s was quiet against the old 180 s window.
        lane['matches']['c']['source_quiet_s'] = 700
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
