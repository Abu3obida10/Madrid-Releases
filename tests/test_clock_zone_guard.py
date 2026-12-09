#!/usr/bin/env python3
"""Every kickoff in the feed was read in one zone, and the gate says which.

Owner 2026-12-09 (parent): "الأوقات كلها بتتحوّل من ساعة خام + clock_zone، والـclock_zone ده بيجي من الصفحة حسب جلسة
الطالب (IP). كل الـ٦٠٧ صف America/Los_Angeles لأن الـrunner في LA. لو الـrunner اتنقل، كل الفيد بيتزحزح بنفس الشكل
المعقول — مفيش حاجة هتبان غلط. الحارس هو اللي هيقول."

That is the shape of the failure this check exists for: not one wrong row that looks wrong, but every row wrong by
the same plausible amount. So the test has to prove the gate goes red when the zone moves, and stays green when it
does not - and that the zone it holds to is one line in the repo, not a number buried in the condition.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'feed_gate'))
import validate_feeds as V  # noqa: E402

LA = 'America/Los_Angeles'


def row(key, zone, value='2026-12-10T20:00:00Z'):
    return (key, {'match_key': key, 'kickoff_utc': value,
                  'kickoff_sources': [{'kind': 'listing_read', 'feed': 'ys_day', 'value_utc': value,
                                       'clock_zone': zone, 'read_at_utc': '2026-12-09T05:06:09Z'}]})


def blank():
    return {'errors': [], 'warnings': [], 'metrics': []}


class AZoneNobodyChoseTurnsTheGateRed(unittest.TestCase):
    def test_a_row_read_in_another_zone_is_an_error(self):
        res = blank()
        V.check_clock_zone(res, [row('k1', LA), row('k2', 'Europe/London')], {})
        self.assertEqual(len(res['errors']), 1)
        e = res['errors'][0]
        self.assertEqual(e['check'], 'clock_zone_changed')
        self.assertEqual(e['count'], 1)
        self.assertEqual(e['detail'], '1 rows read in Europe/London instead of America/Los_Angeles')

    def test_the_count_is_rows_not_source_entries(self):
        res = blank()
        one = {'match_key': 'k1', 'kickoff_sources': [{'clock_zone': 'Europe/London'}, {'clock_zone': 'Asia/Cairo'}]}
        V.check_clock_zone(res, [('k1', one), row('k2', LA)], {})
        self.assertEqual(res['errors'][0]['count'], 1, 'one row read twice in a wrong zone is still one row')
        self.assertIn('Asia/Cairo, Europe/London', res['errors'][0]['detail'])

    def test_a_feed_read_in_the_expected_zone_is_green(self):
        res = blank()
        V.check_clock_zone(res, [row('k1', LA), row('k2', LA)], {})
        self.assertEqual(res['errors'], [])

    def test_a_row_with_no_sources_is_not_a_zone_change(self):
        res = blank()
        V.check_clock_zone(res, [('k1', {'match_key': 'k1'}), ('k2', {'kickoff_sources': [{'value_utc': 'x'}]})], {})
        self.assertEqual(res['errors'], [])

    def test_the_expected_zone_is_one_line_in_the_repo(self):
        src = open(os.path.join(ROOT, 'scripts', 'feed_gate', 'validate_feeds.py'), encoding='utf-8').read()
        self.assertEqual(src.count('EXPECTED_CLOCK_ZONE = '), 1, 'the zone is one constant, not a literal in a check')
        self.assertIn('EXPECTED_CLOCK_ZONE = "%s"' % LA, src)

    def test_the_check_reads_the_constant_rather_than_a_literal(self):
        """Move the line and the same rows flip: the gate follows the constant, not a copy of it."""
        res = blank()
        was = V.EXPECTED_CLOCK_ZONE
        try:
            V.EXPECTED_CLOCK_ZONE = 'Europe/London'
            V.check_clock_zone(res, [row('k1', LA)], {})
        finally:
            V.EXPECTED_CLOCK_ZONE = was
        self.assertEqual(len(res['errors']), 1)
        self.assertEqual(res['errors'][0]['detail'],
                         '1 rows read in America/Los_Angeles instead of Europe/London')

    def test_it_fails_the_run_and_does_not_merely_warn(self):
        self.assertIn('clock_zone_changed', V.FAILING_CHECKS)
        self.assertNotIn('clock_zone_changed', V.REPORTING_CHECKS)
        self.assertTrue(V.is_blocking('clock_zone_changed'))

    def test_it_is_wired_into_the_centre(self):
        self.assertIn(V.check_clock_zone, V.CUSTOM['match_center.json'])

    def test_the_served_centre_reads_in_the_expected_zone_today(self):
        """The baseline is 0, and this is what holds it there: the real file, through the real check."""
        path = os.path.join(ROOT, 'match_center.json')
        if not os.path.exists(path):
            self.skipTest('no centre in this checkout')
        doc = json.load(open(path, encoding='utf-8'))
        rows = [(m.get('match_key'), m) for m in doc.get('matches') or []]
        res = blank()
        V.check_clock_zone(res, rows, {})
        self.assertEqual(res['errors'], [], 'the served centre is read in a zone nobody chose')


class AFeedThatForgetsItsZoneIsBlind(unittest.TestCase):
    """A row that names its sources and not their zone is a row the zone check cannot see.

    The count this class used to hold was an absolute: 607 rows carried a zone when it was measured, and the guard
    went red below that. A single row leaving the file - quarantined, dropped - turned it red while every row that
    named sources still carried its zone, and a row could lose its zone as long as another row somewhere had one.
    The guard now asks about the rows themselves, so what moves it is a row that stopped saying its zone.
    """

    def test_a_row_that_names_sources_and_no_zone_fails(self):
        res = blank()
        rows = [row('k%d' % i, LA) for i in range(V.CLOCK_ZONE_COVERAGE - 1)]
        rows.append(('kx', {'match_key': 'kx', 'kickoff_sources': [{'kind': 'listing_read', 'value_utc': 'x'}]}))
        self.assertEqual(len(rows), V.CLOCK_ZONE_COVERAGE, 'the feed is its usual size; one row lost its zone')
        V.check_clock_zone_coverage(res, rows, {})
        self.assertEqual(len(res['errors']), 1)
        e = res['errors'][0]
        self.assertEqual(e['check'], 'clock_zone_missing_on_a_row_with_sources')
        self.assertEqual(e['count'], 1)
        self.assertIn('kx', e['detail'])

    def test_every_row_carrying_its_zone_is_green(self):
        rows = [row('k%d' % i, LA) for i in range(V.CLOCK_ZONE_COVERAGE)]
        res = blank()
        V.check_clock_zone_coverage(res, rows, {})
        self.assertEqual(res['errors'], [])

    def test_a_row_leaving_the_file_does_not_turn_it_red(self):
        """A quarantined row leaves the document; every row still there says its zone. That is not a blind feed."""
        rows = [row('k%d' % i, LA) for i in range(V.CLOCK_ZONE_COVERAGE + 1)]
        rows.pop()  # one row held back, as the quarantine does
        res = blank()
        V.check_clock_zone_coverage(res, rows, {})
        self.assertEqual(res['errors'], [])

    def test_a_row_with_no_sources_is_not_a_zone_finding(self):
        """A row that names no source cannot say a zone: pinned records and no-time rows live here."""
        rows = [row('k%d' % i, LA) for i in range(V.CLOCK_ZONE_COVERAGE - 2)]
        rows += [('k9', {'match_key': 'k9'}), ('k10', {'match_key': 'k10', 'kickoff_sources': []})]
        res = blank()
        V.check_clock_zone_coverage(res, rows, {})
        self.assertEqual(res['errors'], [])

    def test_a_small_fixture_is_not_a_coverage_finding(self):
        """Three rows is a test fixture, not a feed that went blind: the number is about the served centre."""
        res = blank()
        V.check_clock_zone_coverage(res, [('k1', {'match_key': 'k1'}), ('k2', {'match_key': 'k2'})], {})
        self.assertEqual(res['errors'], [])

    def test_the_number_is_a_line_in_the_file_with_its_measurement(self):
        src = open(os.path.join(ROOT, 'scripts', 'feed_gate', 'validate_feeds.py'), encoding='utf-8').read()
        self.assertIn('CLOCK_ZONE_COVERAGE = 607', src)
        self.assertIn('CLOCK_ZONE_COVERAGE_MEASURED = "2026-12-09', src)

    def test_it_reports_first_and_says_so(self):
        """It reports while four already-played rows carry the debt, and it says out loud that it is not blocking.

        It becomes blocking in the same commit that gives those four rows their zone, so a feed that still carries a
        blind row stops the run from that commit on.
        """
        self.assertIn('clock_zone_missing_on_a_row_with_sources', V.REPORTING_CHECKS)
        self.assertFalse(V.is_blocking('clock_zone_missing_on_a_row_with_sources'))
        self.assertNotIn('clock_zone_missing_on_a_row_with_sources', V.FAILING_CHECKS)

    def test_the_served_centre_reads_in_the_expected_zone_today(self):
        """The baseline is 0, and this is what holds it there: the real file, through the real check."""
        path = os.path.join(ROOT, 'match_center.json')
        if not os.path.exists(path):
            self.skipTest('no centre in this checkout')
        doc = json.load(open(path, encoding='utf-8'))
        rows = [(m.get('match_key'), m) for m in doc.get('matches') or []]
        res = blank()
        V.check_clock_zone(res, rows, {})
        self.assertEqual(res['errors'], [], 'the served centre is read in a zone nobody chose')


    def test_it_is_wired_into_the_centre(self):
        self.assertIn(V.check_clock_zone_coverage, V.CUSTOM['match_center.json'])

    def test_the_served_centre_still_carries_its_zone(self):
        """Every row in the real file that names sources says its zone - and the four that did not are named."""
        path = os.path.join(ROOT, 'match_center.json')
        if not os.path.exists(path):
            self.skipTest('no centre in this checkout')
        doc = json.load(open(path, encoding='utf-8'))
        rows = [(m.get('match_key'), m) for m in doc.get('matches') or []]
        res = blank()
        V.check_clock_zone_coverage(res, rows, {})
        # The debt is named, not tolerated: these rows are the whole of it, and another key appearing here
        # fails the test instead of joining a number nobody reads.
        # four -> two on two rows, and the two that left did not lose their zone - the
        # 34-competition filter removed their fixtures from the centre because neither competition is among the 34:
        # 2026-12-07|12:15|ys:1699506|ys:582823 and 2026-12-07|14:30|ys:272869|ys:6354 were both
        # دوري الدرجة الأولى السعودي. The two that remain are دوري أبطال آسيا للنخبة and الدوري المصري, which are
        # followed. Measured on the pre-filter centre (1064 rows) and on the filtered one (695): the same four keys
        # were the debt before, the same two are now.
        got = sorted(k for e in res['errors'] for k in (e.get('detail') or '').split(': ', 1)[-1].split(', '))
        self.assertEqual(got, ['2026-12-07|18:15|ys:101614|ys:102145',
                               '2026-12-10|18:00|ys:101752|ys:101745'],
                         'the rows that name sources and not their zone changed')


if __name__ == '__main__':
    unittest.main()
