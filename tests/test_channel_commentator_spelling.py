"""The spelling corrections reach the channels file from the same review file the centre reads.

Owner 2026-12-13 (parent): "مصدر واحد للحقيقة" - `pipeline/commentator_review.json` is the one place a correction is
written, and both builders read it. Six rows carried a spelling the pages do not print. The correction is the same
man: no pair is removed, no channel is touched, and a name the review did not correct is never rewritten.
"""
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

_spec = importlib.util.spec_from_file_location('channel_merge', os.path.join(ROOT, 'scripts', 'channel_merge.py'))
cm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cm)


def row(key, pairs):
    return {'match_key': key, 'channel': pairs[0]['channel'], 'pairs': pairs,
            'broadcasts': [{'channel': pairs[0]['channel'], 'commentator': pairs[0]['commentator']}]}


class TheChannelsFileCarriesTheCorrectedSpelling(unittest.TestCase):
    def test_the_three_reviewed_spellings_are_rewritten(self):
        rows = [row('2026-11-29|16:30|ys:9825|ys:8456', [{'channel': 'بي إن سبورت 1', 'commentator': 'سعيد الكعبي'}]),
                row('2026-12-12|17:00|ys:9888|ys:7943', [{'channel': 'بي إن سبورت 2', 'commentator': 'أحمد خير'}]),
                row('2026-12-01|19:45|ys:9823|ys:8177', [{'channel': 'بي إن سبورت 3', 'commentator': 'عيسى الحربين'}])]
        before = [len(r['pairs']) for r in rows]
        changed = cm.normalise_commentator_spellings(rows)
        self.assertEqual(changed, 6, 'three pairs and the three broadcasts beside them')
        self.assertEqual([p['commentator'] for r in rows for p in r['pairs']],
                         ['علي سعيد الكعبي', 'أحمد الخير', 'عيسى الحربي'])
        self.assertEqual([b['commentator'] for r in rows for b in r['broadcasts']],
                         ['علي سعيد الكعبي', 'أحمد الخير', 'عيسى الحربي'])
        self.assertEqual([len(r['pairs']) for r in rows], before, 'a correction never removes a pair')
        self.assertEqual([r['channel'] for r in rows], ['بي إن سبورت 1', 'بي إن سبورت 2', 'بي إن سبورت 3'],
                         'a correction never touches the channel')

    def test_a_name_the_review_did_not_correct_is_not_rewritten(self):
        rows = [row('k', [{'channel': 'بي إن سبورت 4', 'commentator': 'محمد المبروكي'},
                          {'channel': 'الكأس 5', 'commentator': 'نوفل باشي'},
                          {'channel': 'الكأس 7', 'commentator': 'عبدالله الغامدي'}])]
        self.assertEqual(cm.normalise_commentator_spellings(rows), 0)
        self.assertEqual([p['commentator'] for p in rows[0]['pairs']],
                         ['محمد المبروكي', 'نوفل باشي', 'عبدالله الغامدي'])

    def test_a_second_run_changes_nothing(self):
        rows = [row('k', [{'channel': 'بي إن سبورت 1', 'commentator': 'سعيد الكعبي'}])]
        self.assertEqual(cm.normalise_commentator_spellings(rows), 2)
        self.assertEqual(cm.normalise_commentator_spellings(rows), 0)

    def test_the_table_comes_from_the_review_file(self):
        spellings = cm.load_commentator_spellings()
        self.assertEqual(len(spellings), 3, 'the review carries three spelling corrections')
        self.assertEqual(spellings['سعيد الكعبي'][0], 'علي سعيد الكعبي')
        self.assertTrue(spellings['أحمد خير'][1], 'every correction says where it was checked')


if __name__ == '__main__':
    unittest.main()
