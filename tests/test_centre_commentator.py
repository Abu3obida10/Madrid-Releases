"""The commentator field holds a person, or nothing.

Owner 2026-12-07: the served centre read «StarzPlay» as the commentator beside the channel «ستارزبلاي» on
ميلان v بارما, and 18 rows carried commentator_state "unknown". The value survived every rebuild because a row
only ever took a commentator into an empty field, so a wrong one was never looked at again. These tests pin the
two rules: a channel name is not a person, and a placeholder is not a state.
"""
import importlib.util
import json
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

_spec = importlib.util.spec_from_file_location('build_match_center', os.path.join(ROOT, 'scripts',
                                                                                 'build_match_center.py'))
bmc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bmc)


class CommentatorIsAPerson(unittest.TestCase):
    def test_a_channel_name_in_the_commentator_field_is_replaced_by_the_source_name(self):
        rec = {'match_key': '2026-12-06|19:45|ys:8564|ys:10167', 'channel_ar': 'ستارزبلاي',
               'commentator_ar': 'StarzPlay', 'commentator_state': None}
        ch = {'channel': 'StarzPlay', 'commentator_ar': 'فارس عوض', 'commentator_state': 'announced',
              'broadcasts': [{'platform': 'StarzPlay', 'channel': 'StarzPlay', 'commentator_ar': 'فارس عوض'}]}
        bmc.apply_channels(rec, ch)
        self.assertEqual(rec['commentator_ar'], 'فارس عوض', 'the channel name was served as the commentator')
        self.assertEqual(rec['commentator_ar_previous'], 'StarzPlay',
                         'the value it replaced has to stay on the row')

    def test_a_placeholder_state_becomes_null(self):
        rec = {'match_key': 'x', 'commentator_ar': None, 'commentator_state': 'unknown'}
        bmc.apply_channels(rec, {'commentator_state': 'unknown'})
        self.assertIsNone(rec['commentator_state'], 'a placeholder is not a state')

    def test_a_placeholder_is_not_kept_as_the_value_it_replaced(self):
        # Owner 2026-12-07 (parent): recording "unknown" under commentator_state_previous put the placeholder back
        # into a rendered field one key over, and the feed gate failed the whole centre on 18 rows for it. A
        # placeholder is not a value the row replaced, so there is nothing to keep.
        rec = {'match_key': 'x', 'commentator_ar': None, 'commentator_state': 'unknown',
               'commentator_state_previous': 'unknown'}
        bmc.apply_channels(rec, {'commentator_state': 'unknown'})
        self.assertIsNone(rec['commentator_state'])
        self.assertNotIn('commentator_state_previous', rec,
                         'the placeholder was kept as the value it replaced')


class ServedCentreCarriesNoPlaceholder(unittest.TestCase):
    def setUp(self):
        self.rows = json.load(open(os.path.join(ROOT, 'match_center.json'), encoding='utf-8'))['matches']

    def test_no_row_serves_a_placeholder_commentator_state(self):
        bad = [(r.get('match_key'), r.get('commentator_state')) for r in self.rows
               if str(r.get('commentator_state') or '').strip().lower() in bmc.PLACEHOLDER_STATES]
        self.assertEqual(bad, [], 'placeholder states on the served card: %s' % bad[:3])

    def test_no_row_serves_its_own_channel_as_the_commentator(self):
        bad = [(r.get('match_key'), r.get('commentator_ar')) for r in self.rows
               if r.get('commentator_ar') and r.get('channel_ar')
               and bmc.norm_channel(r['commentator_ar']) == bmc.norm_channel(r['channel_ar'])]
        self.assertEqual(bad, [], 'a channel served as a commentator: %s' % bad[:3])


if __name__ == '__main__':
    unittest.main()


class TheReviewDecisionsApplyOnEveryBuild(unittest.TestCase):
    """Owner 2026-12-13 (parent): the 46 fixtures the review settled are applied by the build, not patched into the
    published file once. A patch to `match_center.json` is undone by the next cycle; a rule in the builder is not.
    """

    REVIEWED_AT = '2026-12-13T07:25:00Z'

    def review(self, key='2026-12-14|15:00|ys:205189|ys:80591'):
        return {key: {'match_key': key, 'reason': 'unverified_on_own_source', 'page_state': 'page_read_no_name',
                      'evidence_url': 'https://www.filgoal.com/matches/375959',
                      'evidence_read_at': '2026-12-12T12:07:42Z',
                      'evidence_note': 'the page was read and printed no commentator block',
                      'was': 'أيمن الكاشف'}}

    def test_a_name_the_page_does_not_print_leaves_the_card_and_stays_on_the_row(self):
        rec = {'match_key': '2026-12-14|15:00|ys:205189|ys:80591', 'commentator_ar': 'أيمن الكاشف',
               'commentator_state': 'announced', 'commentators': [{'channel_ar': 'أون سبورت بلس',
                                                                   'commentator_ar': 'أيمن الكاشف'}]}
        n = bmc.settle_commentator_against_its_own_page([rec], self.review())
        self.assertEqual(n, 1)
        self.assertIsNone(rec['commentator_ar'], 'the card still prints a name its page does not carry')
        self.assertEqual(rec['commentator_state'], 'not_announced_yet')
        self.assertEqual(rec['commentators'], [], 'a name taken off the card cannot stay in the list beside it')
        kept = rec['commentator_replaced']
        self.assertEqual(kept['from'], 'أيمن الكاشف', 'the name it displaced has to stay readable on the row')
        self.assertEqual(kept['reason'], 'unverified_on_own_source')
        self.assertEqual(kept['evidence_url'], 'https://www.filgoal.com/matches/375959')
        self.assertEqual(kept['evidence_read_at'], '2026-12-12T12:07:42Z')

    def test_the_page_state_stays_the_one_the_review_found(self):
        # 16 of the 27 were never read; writing page_read_no_name on them would put a read on a row that had none.
        rec = {'match_key': 'k', 'commentator_ar': 'حسن العيدروس', 'commentator_page_state': 'no_link'}
        bmc.settle_commentator_against_its_own_page([rec], {'k': {'match_key': 'k', 'page_state': 'no_link'}})
        self.assertEqual(rec['commentator_page_state'], 'no_link')

    def test_a_row_the_review_does_not_list_is_not_touched(self):
        rec = {'match_key': '2026-12-14|20:00|ys:8558|ys:9910', 'commentator_ar': 'عامر الخوذيري',
               'commentator_state': 'announced'}
        n = bmc.settle_commentator_against_its_own_page([rec], self.review())
        self.assertEqual(n, 0, 'a name the review verified was taken off the card')
        self.assertEqual(rec['commentator_ar'], 'عامر الخوذيري')
        self.assertNotIn('commentator_replaced', rec)

    def test_two_names_in_one_field_keep_the_channel_the_card_prints(self):
        rec = {'match_key': 'k', 'channel_ar': 'بي إن سبورت 3', 'commentator_ar': 'حسن العيدروس · خليل البلوشي',
               'commentators': [{'channel_ar': 'بي إن سبورت 3', 'commentator_ar': 'حسن العيدروس'},
                                {'channel_ar': 'الكأس 5', 'commentator_ar': 'خليل البلوشي'}]}
        n = bmc.settle_commentator_joined_by_middle_dot([rec], self.REVIEWED_AT)
        self.assertEqual(n, 1)
        self.assertEqual(rec['commentator_ar'], 'حسن العيدروس', 'the card names a man of another channel')
        self.assertEqual(rec['commentator_split_from']['field'], 'حسن العيدروس · خليل البلوشي')
        self.assertEqual(rec['commentator_split_from']['moved'], ['خليل البلوشي'])
        self.assertEqual(rec['commentators'][0]['display'] if 'display' in rec['commentators'][0] else None, None,
                         'the man on the displayed channel is not hidden')
        self.assertEqual(rec['commentators'][1]['display'], 'only_with_this_channel',
                         'the other man has to stay reachable on his own channel row')

    def test_the_three_names_the_review_left_alone_are_left_alone(self):
        rows = [{'match_key': 'a', 'commentator_ar': 'محمد المبروكي'},
                {'match_key': 'b', 'commentator_ar': 'نوفل باشي'},
                {'match_key': 'c', 'commentator_ar': 'عبدالله الغامدي'}]
        n = bmc.settle_commentator_spelling(rows, self.REVIEWED_AT)
        self.assertEqual(n, 0, 'a name the review did not correct was rewritten')
        self.assertEqual([r['commentator_ar'] for r in rows],
                         ['محمد المبروكي', 'نوفل باشي', 'عبدالله الغامدي'])
        for r in rows:
            self.assertNotIn('commentator_normalized', r)

    def test_the_three_spellings_are_corrected_and_the_old_one_stays(self):
        rows = [{'match_key': 'a', 'commentator_ar': 'سعيد الكعبي',
                 'commentators': [{'channel_ar': 'x', 'commentator_ar': 'سعيد الكعبي'}]},
                {'match_key': 'b', 'commentator_ar': 'أحمد خير'},
                {'match_key': 'c', 'commentator_ar': 'عيسى الحربين'}]
        n = bmc.settle_commentator_spelling(rows, self.REVIEWED_AT)
        self.assertEqual(n, 3)
        self.assertEqual([r['commentator_ar'] for r in rows],
                         ['علي سعيد الكعبي', 'أحمد الخير', 'عيسى الحربي'])
        self.assertEqual(rows[0]['commentator_normalized']['from'], 'سعيد الكعبي')
        self.assertEqual(rows[0]['commentators'][0]['commentator_ar'], 'علي سعيد الكعبي',
                         'the list entry keeps the spelling the card prints')

    def test_a_second_build_changes_nothing(self):
        rec = {'match_key': 'k', 'channel_ar': 'بي إن سبورت 3', 'commentator_ar': 'حسن العيدروس · خليل البلوشي',
               'commentator_state': 'announced',
               'commentators': [{'channel_ar': 'بي إن سبورت 3', 'commentator_ar': 'حسن العيدروس'},
                                {'channel_ar': 'الكأس 5', 'commentator_ar': 'خليل البلوشي'}]}
        for _ in range(2):
            bmc.settle_commentator_against_its_own_page([rec], self.review())
            bmc.settle_commentator_joined_by_middle_dot([rec], self.REVIEWED_AT)
            bmc.settle_commentator_spelling([rec], self.REVIEWED_AT)
        self.assertEqual(rec['commentator_ar'], 'حسن العيدروس')

    def test_a_review_decision_follows_a_re_keyed_row(self):
        # a row can be re-keyed after the review (a shared clock that turned out to be a page default takes the
        # time out of the key). The decision is about the fixture, so it has to be found by the key the row
        # carried when it was reviewed - otherwise the next build puts the name back.
        rec = {'match_key': '2026-12-17|NA|ys:1|ys:2',
               'legacy_keys': ['2026-12-17|20:00|ys:1|ys:2'],
               'commentator_ar': 'محمد المبروكي', 'commentator_state': 'announced'}
        review = {'2026-12-17|20:00|ys:1|ys:2': {'match_key': '2026-12-17|20:00|ys:1|ys:2',
                                                'reason': 'unverified_on_own_source',
                                                'page_state': 'page_read_no_name'}}
        self.assertEqual(bmc.settle_commentator_against_its_own_page([rec], review), 1,
                         'a re-keyed row lost the decision the review made about it')
        self.assertIsNone(rec['commentator_ar'])
        self.assertEqual(rec['commentator_replaced']['from'], 'محمد المبروكي')

    def test_every_review_row_says_why_and_where_it_was_read(self):
        doc = json.load(open(os.path.join(ROOT, 'pipeline', 'commentator_review.json'), encoding='utf-8'))
        self.assertEqual(len(doc['rows']), 27, 'the review settled 27 fixtures')
        self.assertTrue(doc.get('reviewed_at'))
        for r in doc['rows']:
            self.assertTrue(r.get('match_key'))
            self.assertEqual(r.get('reason'), 'unverified_on_own_source')
            self.assertIn(r.get('page_state'), ('page_read_no_name', 'no_link'),
                          'a row that was never read is not a row that was read')
            self.assertTrue(r.get('evidence_note'))
            if r['page_state'] == 'page_read_no_name':
                self.assertTrue(r.get('evidence_url'), 'a read row has to name the page it read')
                self.assertTrue(r.get('evidence_read_at'))
