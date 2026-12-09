#!/usr/bin/env python3
"""history.json serves two purposes, and they keep different amounts.

Owner 2026-12-09 (parent): "last_run: المستند الكامل زي دلوقتي، كل تشغيل... hours: ٧٢٠ صف، وكل صف minimal...
الكتابة: hours لما الساعة تقفل بس... واختبار واحد لازم يبقى مع التغيير: آخر تشغيلين ورا بعض في نفس الساعة →
last_run بيتغير، hours مابيتغيرش."

The witness is what a between-builds collapse and a late revert are read against, so it stays one full record,
rewritten every run. The series is what the fill-ratio question needs, so it is 30 days of minimal hourly lines.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'feed_gate'))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import validate_feeds as V  # noqa: E402


def health(at, records=5, ok=True):
    return {'generated_at': at, 'ok': ok, 'commit': 'abcdef123456',
            'summary': {'errors': 0, 'warnings': 0},
            'files': {'news.json': {'status': 'ok', 'records': records, 'complete': records,
                                    'complete_ratio': 1.0, 'sha256': 'sha-' + at, 'canon': 'canon',
                                    'stamp': at, 'stamps': {}, 'content': 'content', 'metrics': {}}}}


class TheHistoryKeepsAWitnessAndASeries(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, 'history.json')

    def tearDown(self):
        self.tmp.cleanup()

    def read(self):
        with open(self.path, encoding='utf-8') as fh:
            return json.load(fh)

    def test_two_runs_in_the_same_hour_change_the_witness_and_not_the_hour_line(self):
        V.write_history(self.path, health('2026-12-09T10:05:00Z'))
        first = self.read()
        V.write_history(self.path, health('2026-12-09T10:08:00Z', records=6))
        second = self.read()
        self.assertEqual(first['hours'], second['hours'], 'the hour has not closed, so no line is written')
        self.assertNotEqual(first['runs'][-1]['at'], second['runs'][-1]['at'], 'the witness moves every run')
        self.assertEqual(second['runs'][-1]['at'], '2026-12-09T10:08:00Z')
        self.assertEqual(len(second['runs']), 1, 'one full record is kept, not fifty')

    def test_the_hour_that_closed_still_gets_its_line(self):
        # the trim to one record must happen AFTER the hour is closed, or the run that closed it is dropped and
        # the line is never written
        V.write_history(self.path, health('2026-12-09T10:58:00Z'))
        V.write_history(self.path, health('2026-12-09T11:02:00Z'))
        doc = self.read()
        self.assertEqual([h['hour'] for h in doc['hours']], ['2026-12-09T10'])
        self.assertEqual(len(doc['runs']), 1)

    def test_an_hour_line_is_minimal(self):
        V.write_history(self.path, health('2026-12-09T10:58:00Z'))
        V.write_history(self.path, health('2026-12-09T11:02:00Z'))
        line = self.read()['hours'][0]
        self.assertNotIn('files', line, 'a full file map per hour is what makes the file heavy')
        for key in ('hour', 'at', 'ok', 'records'):
            self.assertIn(key, line)

    def test_the_series_is_thirty_days(self):
        self.assertEqual(V.HOURLY_KEEP, 720)

    def test_the_witness_is_the_previous_run(self):
        V.write_history(self.path, health('2026-12-09T10:05:00Z'))
        V.write_history(self.path, health('2026-12-09T10:08:00Z'))
        run = self.read()['runs'][-1]
        self.assertIn('news.json', run['files'])
        self.assertIn('contents', run['files']['news.json'], 'the digest trail rides on the witness')


if __name__ == '__main__':
    unittest.main()
