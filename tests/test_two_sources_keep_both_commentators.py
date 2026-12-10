#!/usr/bin/env python3
"""Two sources that name two people keep both, and a name with no page behind it says so.

for one match is not a conflict ... both kept"): the card keeps the name it carries, the second name goes beside
it with its page and read time, and nothing here picks a winner. A spelling difference is not a disagreement -
the card is the only writer of a spelling - and a name nobody can trace carries `page_not_recorded` instead of
an empty provenance.
"""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

_spec = importlib.util.spec_from_file_location('build_match_center', os.path.join(ROOT, 'scripts',
                                                                                 'build_match_center.py'))
B = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(B)

FG = {'name_ar': 'مشاري القرني', 'source': 'filgoal_match_page', 'source_label': 'data/filgoal_match_pages.json',
      'source_url': 'https://www.filgoal.com/matches/374223', 'read_at_utc': '2026-12-07T00:48:58Z'}


def rec(**kw):
    r = {'match_key': 'k', 'commentator_ar': 'عامر عبدالله',
         'commentator_provenance': {'source': 'match_channels', 'source_label': 'match_channels.json'}}
    r.update(kw)
    return r


class Fold(unittest.TestCase):
    def test_one_person_two_spellings_folds_equal(self):
        for a, b in (('جواد بدة', 'جواد بده'), ('محمد أبو كبده', 'محمد أبو كبدة'),
                     ('عبدالله الغامدي', 'عبد الله الغامدي'), ('محمد المبروكي', 'محمد مبروكي')):
            self.assertEqual(B.fold_person_name(a), B.fold_person_name(b), (a, b))

    def test_two_people_do_not_fold_together(self):
        for a, b in (('عامر عبدالله', 'مشاري القرني'), ('أحمد الخير', 'أحمد الحامد'),
                     ('محمد بركات', 'جواد بده')):
            self.assertNotEqual(B.fold_person_name(a), B.fold_person_name(b), (a, b))

    def test_the_word_allah_keeps_its_article(self):
        # stripping a leading `ال` from «الله» turned one man into two on the first run of this rule
        self.assertEqual(B.fold_person_name('عبدالله الغامدي'), B.fold_person_name('عبد الله الغامدي'))
        self.assertIn('الله', B.fold_person_name('عبدالله'))


class Dispute(unittest.TestCase):
    def test_both_names_are_kept_and_neither_is_chosen(self):
        r = rec()
        # two changes now: the dispute block and the state it sets on the row (2026-12-10 04:24: a dispute
        # nobody reads is the same as no dispute, so `commentator_state` says `disputed` and the card keeps its name)
        self.assertEqual(B.apply_commentator_dispute(r, FG), 2)
        self.assertEqual(r['commentator_state'], 'disputed')
        self.assertEqual(r['commentator_ar'], 'عامر عبدالله', 'the card name was overwritten')
        d = r['commentator_dispute']
        self.assertEqual(d['status'], 'both kept: two sources name two people')
        self.assertEqual([v['name_ar'] for v in d['values']], ['عامر عبدالله', 'مشاري القرني'])
        self.assertEqual(d['values'][1]['source_url'], 'https://www.filgoal.com/matches/374223')
        self.assertEqual(d['values'][1]['read_at_utc'], '2026-12-07T00:48:58Z')

    def test_a_spelling_difference_is_a_variant_not_a_dispute(self):
        r = rec(commentator_ar='جواد بدة')
        self.assertEqual(B.apply_commentator_dispute(r, dict(FG, name_ar='جواد بده')), 1)
        self.assertNotIn('commentator_dispute', r)
        v = r['commentator_name_variant']
        self.assertEqual((v['kept'], v['other']), ('جواد بدة', 'جواد بده'))
        self.assertEqual(r['commentator_ar'], 'جواد بدة')

    def test_the_same_name_writes_nothing(self):
        r = rec(commentator_ar='مشاري القرني')
        self.assertEqual(B.apply_commentator_dispute(r, FG), 0)
        self.assertNotIn('commentator_dispute', r)
        self.assertNotIn('commentator_name_variant', r)

    def test_a_stale_dispute_is_cleared_when_the_names_agree(self):
        r = rec(commentator_ar='مشاري القرني', commentator_dispute={'status': 'old'})
        B.apply_commentator_dispute(r, FG)
        self.assertNotIn('commentator_dispute', r)

    def test_no_second_source_writes_nothing(self):
        r = rec()
        self.assertEqual(B.apply_commentator_dispute(r, None), 0)
        self.assertNotIn('commentator_dispute', r)

    def test_an_empty_card_name_is_not_a_disagreement(self):
        r = rec(commentator_ar='')
        self.assertEqual(B.apply_commentator_dispute(r, FG), 0)


class PageNotRecorded(unittest.TestCase):
    def test_a_name_with_no_page_says_so(self):
        r = rec()
        self.assertEqual(B.mark_commentator_page_not_recorded(r), 1)
        self.assertTrue(r['commentator_provenance']['page_not_recorded'])

    def test_a_name_with_a_page_and_a_time_carries_no_marker(self):
        r = rec(commentator_ar='عصام الشوالي',
                commentator_provenance={'source': 'ysscores', 'source_url': 'https://x/1',
                                        'read_at_utc': '2026-12-10T12:00:00Z'})
        self.assertEqual(B.mark_commentator_page_not_recorded(r), 0)
        self.assertNotIn('page_not_recorded', r['commentator_provenance'])

    def test_a_marker_is_removed_once_a_page_arrives(self):
        r = rec(commentator_ar='عصام الشوالي',
                commentator_provenance={'source': 'x', 'page_not_recorded': True,
                                        'source_url': 'https://x/1', 'read_at_utc': '2026-12-10T12:00:00Z'})
        B.mark_commentator_page_not_recorded(r)
        self.assertNotIn('page_not_recorded', r['commentator_provenance'])

    def test_a_row_with_no_name_is_left_alone(self):
        r = rec(commentator_ar='')
        self.assertEqual(B.mark_commentator_page_not_recorded(r), 0)
        self.assertNotIn('page_not_recorded', r['commentator_provenance'])


if __name__ == '__main__':
    unittest.main()
