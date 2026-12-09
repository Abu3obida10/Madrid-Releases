"""Every published row gets its freshness asked again, and the two numbers that describe the lane stop lying.

Measured on the served live_ticks.json of 2026-12-09: 0 of 216 rows carried a stale_reason, while the code that
writes one runs only inside the loop over the live map - so the rows the tick did not touch kept a value from
whichever read last wrote them, and the rows built as coverage:'score_only' were written stale:false in the literal
that created them. The same file's header computed stale_ms from every read the worker makes, so one successful
channel fetch set the whole file's age back to zero while every row inside it was hours old.
"""
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKER = os.path.join(ROOT, 'worker', 'madrid-live.deployed')


class TheWorkerSourceSaysWhatItDoes(unittest.TestCase):
    def setUp(self):
        with open(WORKER, encoding='utf-8') as fh:
            self.src = fh.read()

    def test_every_published_row_is_judged_after_the_overlays(self):
        self.assertIn('for(const k of Object.keys(ms)){', self.src)
        i = self.src.index('for(const k of Object.keys(ms)){')
        block = self.src[i:i + 700]
        self.assertIn('staleFlag(__r', block)
        self.assertIn("__r.stale_reason=__sf.reason", block)
        self.assertIn("__r.source_quiet_s=__sf.quiet_s", block)
        self.assertIn("__r.score_read_age_s=", block)

    def test_the_pass_runs_after_the_schedule_built_rows_and_before_decorate(self):
        judged = self.src.index('for(const k of Object.keys(ms)){')
        synth = self.src.index("status:'delayed',status_source:'schedule'")
        decorate = self.src.index('this.decorate(ms,now,wantDetail)', synth)
        self.assertLess(synth, judged)
        self.assertLess(judged, decorate)

    def test_a_score_only_row_is_not_born_saying_it_is_trustworthy(self):
        i = self.src.index("coverage:'score_only'}; }")
        self.assertNotIn('stale:false', self.src[i - 200:i + 20])
        self.assertIn("coverage)||'')==='score_only'", self.src)
        self.assertIn("reason:'score_only_no_read'", self.src)

    def test_health_is_split_into_channels_and_sources(self):
        self.assertIn('return {channels:ch,sources:sr};', self.src)
        self.assertNotIn('configured:cf.has(k)', self.src)

    def test_stale_ms_comes_from_the_row_reads_in_both_files(self):
        self.assertEqual(self.src.count('const lastRowRead=Math.max(0,'), 2)
        self.assertIn('stale_ms:lastRowRead?now-lastRowRead:null,stale_from:', self.src)
        self.assertIn('const stale_ms=lastRowRead?now-lastRowRead:null;', self.src)

    def test_the_response_age_is_not_read_off_the_content_age(self):
        self.assertIn('response_age_s:(lastOk?Math.round((now-lastOk)/1000):null)', self.src)


if __name__ == '__main__':
    unittest.main()
