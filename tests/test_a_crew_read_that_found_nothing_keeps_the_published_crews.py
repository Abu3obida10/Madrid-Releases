#!/usr/bin/env python3
"""A crew read that found nothing keeps the crews the file already publishes.

Owner 2026-12-18 (parent 07:10 EET). A pass wrote `crew: []` over the two crews published for 2026-12-15 -
محمد عباس قابيل (المقاولون العرب × مودرن سبورت) and عبد الرحمن صالح (إنبي × طلائع الجيش) - and the counters went
from `stories_listed 278 · read 9 · found 2 · written 2` to `262 · 4 · 0 · 0`. The page listed fewer stories that
morning; that says nothing about the appointments it printed yesterday.

Same rule as `carry_failed_forward` in `scripts/read_row_pages.py`: a read that found nothing is not evidence that
nothing is there. A row leaves only when a read that succeeded covered its own article day and named no crew for
that fixture.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import read_youm7_referee_crews as R  # noqa: E402

PUBLISHED = [
    {'article_date_cairo': '2026-12-15', 'home_ar': 'المقاولون العرب', 'away_ar': 'مودرن سبورت',
     'referee_ar': 'محمد عباس قابيل', 'source': 'youm7.com',
     'source_url': 'https://www.youm7.com/story/2026/12/15/a', 'read_at_utc': '2026-12-16T09:00:00Z'},
    {'article_date_cairo': '2026-12-15', 'home_ar': 'إنبي', 'away_ar': 'طلائع الجيش',
     'referee_ar': 'عبد الرحمن صالح', 'source': 'youm7.com',
     'source_url': 'https://www.youm7.com/story/2026/12/15/b', 'read_at_utc': '2026-12-16T09:00:00Z'},
]


class AReadThatFoundNothingKeepsWhatIsPublished(unittest.TestCase):
    def test_a_pass_that_read_no_day_carries_every_row_and_says_so(self):
        out = R.carry_forward(PUBLISHED, [], set())
        self.assertEqual([r['referee_ar'] for r in out], ['محمد عباس قابيل', 'عبد الرحمن صالح'])
        for row in out:
            self.assertIs(row.get('not_retried_this_cycle'), True)
            self.assertEqual(row['read_at_utc'], '2026-12-16T09:00:00Z', 'the old read time must survive')

    def test_a_pass_that_read_another_day_carries_them_too(self):
        out = R.carry_forward(PUBLISHED, [], {'2026-12-18'})
        self.assertEqual(len(out), 2)

    def test_a_row_leaves_only_when_a_successful_read_covered_its_day(self):
        out = R.carry_forward(PUBLISHED, [], {'2026-12-15'})
        self.assertEqual(out, [], 'a day that was read and named no crew is the one case that removes a row')

    def test_a_row_printed_again_is_taken_fresh_not_carried(self):
        fresh = dict(PUBLISHED[1], read_at_utc='2026-12-18T05:00:00Z')
        out = R.carry_forward(PUBLISHED, [fresh], {'2026-12-15'})
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]['read_at_utc'], '2026-12-18T05:00:00Z')
        self.assertNotIn('not_retried_this_cycle', out[0])

    def test_the_written_file_still_holds_both_crews_after_a_zero_result_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'youm7_referee_crews.json')
            with open(path, 'w', encoding='utf-8') as fh:
                json.dump({'schema': 'referee-crews/1', 'counts': {}, 'crew': PUBLISHED}, fh, ensure_ascii=False)
            old_out, old_stories, old_get = R.OUT, R.stories, R._get
            R.OUT = path
            R.stories = lambda pages=6, pause=0: [('/story/2026/12/18/c', 'حكم مباراة اليوم')]
            R._get = lambda url, timeout=25: '<html><body>لا شيء</body></html>'
            try:
                R.main([])
            finally:
                R.OUT, R.stories, R._get = old_out, old_stories, old_get
            with open(path, encoding='utf-8') as fh:
                doc = json.load(fh)
            self.assertEqual(len(doc['crew']), 2, 'the pass wiped the published crews')
            self.assertEqual(doc['counts']['rows_carried'], 2)
            self.assertEqual(doc['counts']['charges_found'], 0)
            self.assertIn('2026-12-18', doc['counts']['days_read'])


if __name__ == '__main__':
    unittest.main()
