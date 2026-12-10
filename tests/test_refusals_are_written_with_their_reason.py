#!/usr/bin/env python3
"""A refusal with no reason is a count nobody can check, and a file nobody reads is not a guard.

The barrier that turns a word for absence into `None` refused silently: the only way to know what it refused was to
read the build again. The record now says which word refused which value, in which field, on which row, which lane
supplied it and which writer recorded it - and whether a later read of the same source can undo it, the difference
between a refusal that fixes itself and one that needs a person.
"""
import importlib.util
import json
import os
import sys
import tempfile
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

_spec = importlib.util.spec_from_file_location('placeholder_values', os.path.join(ROOT, 'scripts',
                                                                                 'placeholder_values.py'))
pv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pv)

KEY = '2026-12-10|20:00|ys:10268|ys:8302'


class EveryRefusalReachesTheFile(unittest.TestCase):
    def setUp(self):
        pv.REFUSALS.reset()
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, 'placeholder_refusals.json')

    def test_every_refusal_is_written_with_the_word_that_caused_it(self):
        values = ['غير مدرج', 'لم يعلن بعد', 'unknown', 'n/a']
        for v in values:
            self.assertIsNone(pv.not_a_placeholder(v, field='commentator_ar', match_key=KEY,
                                                   lane='match_channels'))
        pv.write_refusals(self.path)
        doc = pv.read_refusals(self.path)
        self.assertEqual([r['value'] for r in doc['refusals']], values)
        for r in doc['refusals']:
            self.assertTrue(r['reason'], r)
            self.assertTrue(r['why'], r)
            self.assertEqual(r['field'], 'commentator_ar')
            self.assertEqual(r['match_key'], KEY)
            self.assertEqual(r['lane'], 'match_channels')
            self.assertEqual(r['source'], 'build_match_center')

    def test_a_value_that_says_something_is_not_written(self):
        self.assertEqual(pv.not_a_placeholder('محمد بركات', field='commentator_ar'), 'محمد بركات')
        self.assertEqual(pv.refusals(), [])

    def test_the_reason_separates_a_refusal_that_fixes_itself_from_one_that_needs_a_person(self):
        self.assertIsNone(pv.not_a_placeholder('لم يعلن بعد', field='commentator_ar'))
        self.assertIsNone(pv.not_a_placeholder('غير مدرج', field='commentator_ar'))
        rows = {r['value']: r for r in pv.refusals()}
        self.assertEqual(rows['لم يعلن بعد']['kind'], 'transient')
        self.assertEqual(rows['غير مدرج']['kind'], 'permanent')
        self.assertEqual(rows['غير مدرج']['reason'], 'غير مدرج')

    def test_the_counts_split_the_two_kinds_and_name_the_fields_and_the_writer(self):
        pv.not_a_placeholder('لم يعلن بعد', field='commentator_ar')
        pv.not_a_placeholder('غير مدرج', field='venue_ar')
        pv.not_a_placeholder('غير مدرج', field='commentator_ar')
        c = pv.REFUSALS.counts()
        self.assertEqual((c['total'], c['transient'], c['permanent']), (3, 1, 2))
        self.assertEqual(c['by_field']['commentator_ar'], 2)
        self.assertEqual(c['by_reason']['غير مدرج'], 2)
        self.assertEqual(c['by_source']['build_match_center'], 3)

    def test_an_empty_value_is_absence_not_a_refusal(self):
        self.assertIsNone(pv.not_a_placeholder('', field='commentator_ar'))
        self.assertIsNone(pv.not_a_placeholder('   ', field='commentator_ar'))
        self.assertEqual(pv.refusals(), [])

    def test_a_probe_without_a_field_writes_nothing(self):
        self.assertIsNone(pv.not_a_placeholder('غير مدرج'))
        self.assertEqual(pv.refusals(), [])


class TheFileReadIsTheFileWritten(unittest.TestCase):
    def setUp(self):
        pv.REFUSALS.reset()
        self.tmp = tempfile.mkdtemp()

    def test_the_reader_reads_the_same_file_the_writer_writes(self):
        original = pv.REFUSAL_FILE
        pv.REFUSAL_FILE = os.path.join(self.tmp, 'placeholder_refusals.json')
        try:
            pv.not_a_placeholder('غير مدرج', field='commentator_ar', match_key=KEY)
            self.assertEqual(pv.write_refusals(), pv.REFUSAL_FILE)
            doc = pv.read_refusals()
            self.assertEqual(len(doc['refusals']), 1)
            self.assertEqual(doc['refusals'][0]['reason'], 'غير مدرج')
        finally:
            pv.REFUSAL_FILE = original

    def test_a_refusal_that_did_not_change_leaves_the_file_alone(self):
        path = os.path.join(self.tmp, 'placeholder_refusals.json')
        pv.not_a_placeholder('غير مدرج', field='commentator_ar')
        pv.write_refusals(path)
        first = open(path, encoding='utf-8').read()
        pv.REFUSALS.reset()
        pv.not_a_placeholder('غير مدرج', field='commentator_ar')
        pv.write_refusals(path)
        self.assertEqual(open(path, encoding='utf-8').read(), first)

    def test_a_new_refusal_rewrites_the_file(self):
        path = os.path.join(self.tmp, 'placeholder_refusals.json')
        pv.not_a_placeholder('غير مدرج', field='commentator_ar')
        pv.write_refusals(path)
        pv.not_a_placeholder('لم يعلن بعد', field='commentator_ar')
        pv.write_refusals(path)
        self.assertEqual(len(pv.read_refusals(path)['refusals']), 2)

    def test_the_file_is_json_and_names_its_schema(self):
        path = os.path.join(self.tmp, 'placeholder_refusals.json')
        pv.not_a_placeholder('unknown', field='referee_ar')
        pv.write_refusals(path)
        doc = json.load(open(path, encoding='utf-8'))
        self.assertEqual(doc['schema'], 1)
        self.assertEqual(doc['counts']['total'], 1)
        self.assertEqual(doc['counts']['by_field'], {'referee_ar': 1})
        self.assertTrue(doc['generated_at'])

    def test_a_missing_file_reads_as_no_record_rather_than_an_error(self):
        self.assertEqual(pv.read_refusals(os.path.join(self.tmp, 'never-written.json')), {})

    def test_a_run_that_refused_nothing_still_writes_the_record(self):
        path = os.path.join(self.tmp, 'placeholder_refusals.json')
        self.assertEqual(pv.write_refusals(path), path)
        doc = pv.read_refusals(path)
        self.assertEqual(doc['counts']['total'], 0)
        self.assertEqual(doc['refusals'], [])
        self.assertTrue(doc['generated_at'])

    def test_a_second_empty_run_leaves_the_record_alone(self):
        path = os.path.join(self.tmp, 'placeholder_refusals.json')
        pv.write_refusals(path)
        first = open(path, encoding='utf-8').read()
        pv.write_refusals(path)
        self.assertEqual(open(path, encoding='utf-8').read(), first)


class TwoWritersOneFile(unittest.TestCase):
    """The centre build and the commentator job refuse values. Neither opens the file on its own."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, 'placeholder_refusals.json')

    def test_each_writer_keeps_the_other_writers_rows(self):
        centre = pv.RefusalLog('build_match_center')
        job = pv.RefusalLog('commentator_job')
        centre.record('غير مدرج', 'commentator_ar', KEY, 'match_channels')
        centre.flush(self.path)
        job.record('لم يعلن بعد', 'commentator_ar', '2026-12-10|21:00|ys:1|ys:2', 'ysscores page')
        job.flush(self.path)
        rows = pv.read_refusals(self.path)['refusals']
        self.assertEqual(sorted(r['source'] for r in rows), ['build_match_center', 'commentator_job'])
        centre.flush(self.path)
        self.assertEqual(len(pv.read_refusals(self.path)['refusals']), 2)

    def test_two_writers_flushing_at_the_same_time_lose_no_row(self):
        def writer(name):
            log = pv.RefusalLog(name)
            for i in range(20):
                log.record('غير مدرج', 'commentator_ar', '%s-%d' % (name, i), 'lane')
            for _ in range(10):
                log.flush(self.path)

        threads = [threading.Thread(target=writer, args=(n,))
                   for n in ('build_match_center', 'commentator_job')]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        rows = pv.read_refusals(self.path)['refusals']
        self.assertEqual(len(rows), 40, rows)
        self.assertEqual(len({r['match_key'] for r in rows}), 40)
        self.assertEqual(sorted(pv.read_refusals(self.path)['counts']['by_source']),
                         ['build_match_center', 'commentator_job'])

    def test_a_writer_that_refused_nothing_does_not_erase_the_other(self):
        centre = pv.RefusalLog('build_match_center')
        centre.record('غير مدرج', 'commentator_ar', KEY, 'match_channels')
        centre.flush(self.path)
        pv.RefusalLog('commentator_job').flush(self.path)
        self.assertEqual(len(pv.read_refusals(self.path)['refusals']), 1)


class TheBuildWritesWhatItRefused(unittest.TestCase):
    """The build is a caller, not a writer: a value refused on a real row reaches the file the reader reads."""

    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location('bmc_for_refusals', os.path.join(ROOT, 'scripts',
                                                                                     'build_match_center.py'))
        cls.bmc = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.bmc)

    def written(self, key):
        path = os.path.join(tempfile.mkdtemp(), 'placeholder_refusals.json')
        self.bmc.write_refusals(path)
        return [r for r in pv.read_refusals(path)['refusals'] if r['match_key'] == key]

    def test_a_commentator_refused_on_a_real_row_reaches_the_file(self):
        key = '2026-12-10|21:00|ys:1|ys:2'
        rec = {'match_key': key}
        moved = self.bmc.set_commentator(rec, 'غير مدرج', 'match_channels', 'match_channels.json')
        self.assertEqual(moved, 0)
        self.assertNotIn('commentator_ar', rec)
        rows = [r for r in self.bmc.refusals() if r['match_key'] == key]
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]['field'], rows[0]['value'], rows[0]['kind'], rows[0]['lane']),
                         ('commentator_ar', 'غير مدرج', 'permanent', 'match_channels'))
        self.assertEqual([r['value'] for r in self.written(key)], ['غير مدرج'])

    def test_a_refusal_that_fixes_itself_is_written_as_transient(self):
        key = '2026-12-10|21:15|ys:3|ys:4'
        rec = {'match_key': key}
        self.bmc.set_commentator(rec, 'لم يعلن بعد', 'match_channels', 'match_channels.json')
        rows = [r for r in self.bmc.refusals() if r['match_key'] == key]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['kind'], 'transient')

class TheJobWritesThroughTheSameFunction(unittest.TestCase):
    """The commentator job is the second caller: its refusals land in the same record under its own name."""

    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location('commentator_job_for_refusals',
                                                      os.path.join(ROOT, 'scripts', 'commentator_job.py'))
        cls.cj = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.cj)

    def test_the_job_records_its_refusal_under_its_own_name(self):
        key = '2026-12-10|22:00|ys:5|ys:6'
        self.assertIsNone(self.cj.not_a_placeholder('غير مدرج', field='commentator_ar', match_key=key,
                                                   lane='ysscores page'))
        row = [r for r in self.cj.JOB_REFUSALS.rows() if r['match_key'] == key][-1]
        self.assertEqual((row['source'], row['field'], row['reason']), ('commentator_job', 'commentator_ar',
                                                                        'غير مدرج'))

    def test_the_job_and_the_build_share_one_record_without_erasing_each_other(self):
        path = os.path.join(tempfile.mkdtemp(), 'placeholder_refusals.json')
        centre = pv.RefusalLog('build_match_center')
        centre.record('غير مدرج', 'commentator_ar', KEY, 'match_channels')
        centre.flush(path)
        self.cj.JOB_REFUSALS.record('لم يعلن بعد', 'commentator_ar', '2026-12-10|22:30|ys:9|ys:10', 'ysscores page')
        self.cj.JOB_REFUSALS.flush(path)
        rows = pv.read_refusals(path)['refusals']
        self.assertIn('build_match_center', {r['source'] for r in rows})
        self.assertIn('commentator_job', {r['source'] for r in rows})

    def test_the_job_parses_a_page_that_prints_a_word_for_absence(self):
        page = ('<div class="match-info-item sub"><div class="title"><a href="#" channel_id="1">beIN 1</a></div>'
                '<div class="content">غير مدرج</div></div>')
        chans = self.cj.parse_channels(page, match_key='2026-12-10|23:00|ys:7|ys:8')
        self.assertEqual([c['commentator_ar'] for c in chans], [None])
