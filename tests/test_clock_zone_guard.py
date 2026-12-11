#!/usr/bin/env python3
"""A kickoff is right when the clock the page printed converts to it, and when a second read agrees.

Pipeline parent 2026-12-10: the check used to hold every row to one zone - EXPECTED_CLOCK_ZONE, the zone the runner
sat in. That asks where the reader was, not whether the time is right, and on the served centre it named 101 rows
whose clocks all convert exactly. The check asks the two questions that catch a wrong clock instead:

  1. the conversion: raw_clock read in clock_zone must be the value_utc the row publishes. This catches a session that
     converted with a zone it was not reading in - but a fake zone that was converted consistently still converts, so
     conversion alone proves the arithmetic is consistent, not that the clock is right.
  2. the crossing: two reads of one fixture must reach the same value_utc. That is what catches the fake zone, and it
     is the only thing that can. A single read is `single_source`: the conversion is checked and the clock is not
     confirmed by anything, and it is never counted as ok.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'feed_gate'))
import validate_feeds as V  # noqa: E402

LA = 'America/Los_Angeles'
YS = 'https://www.ysscores.com/ar/match_date_to?December 10,2026'


def read(zone, raw, value, feed='ys_day', url=YS):
    return {'kind': 'listing_read', 'feed': feed, 'value_utc': value, 'source_display_zone': zone,
            'raw_clock': raw, 'read_at_utc': '2026-12-10T10:50:27Z', 'url': url}


def row(key, reads, value=None):
    return (key, {'match_key': key, 'kickoff_utc': value or (reads[0].get('value_utc') if reads else None),
                  'kickoff_sources': reads})


def zone_row(key, zone, value='2026-12-10T20:00:00Z'):
    """A row shaped the way the coverage check reads it: it names a source and says which zone it read it in."""
    return (key, {'match_key': key, 'kickoff_utc': value,
                  'kickoff_sources': [read(zone, '12:00 م', value)]})


def blank():
    return {'errors': [], 'warnings': [], 'metrics': {}}


class AClockThatDoesNotConvertWasInvented(unittest.TestCase):
    def test_a_clock_that_does_not_convert_fails(self):
        """09:00 in Chicago is 15:00Z; the row publishes 20:00Z, so the row's own read contradicts its clock."""
        res = blank()
        V.check_clock_zone(res, [row('k1', [read('America/Chicago', '09:00 ص', '2026-12-10T20:00:00Z')])], {})
        self.assertEqual([('clock_zone_conversion_off', 1)], [(e['check'], e['count']) for e in res['errors']])

    def test_a_clock_that_converts_is_not_an_error_whatever_its_zone(self):
        res = blank()
        V.check_clock_zone(res, [row('k1', [read('America/Chicago', '09:00 ص', '2026-12-10T15:00:00Z')]),
                                 row('k2', [read('Asia/Riyadh', '01:30 م', '2026-12-10T10:30:00Z')])], {})
        self.assertEqual(res['errors'], [])

    def test_a_read_nobody_can_check_is_counted_and_not_passed(self):
        res = blank()
        V.check_clock_zone(res, [row('k1', [read('America/Chicago', 'noon', '2026-12-10T20:00:00Z')])], {})
        self.assertEqual(res['errors'], [])
        self.assertEqual(res['metrics']['clock_zone_conversion_unchecked']['count'], 1)


class OneReadAgreesWithNothing(unittest.TestCase):
    def test_a_single_read_is_single_source_and_never_ok(self):
        res = blank()
        V.check_clock_zone(res, [row('k1', [read('Asia/Riyadh', '01:30 م', '2026-12-10T10:30:00Z')])], {})
        self.assertEqual(res['errors'], [])
        self.assertEqual(res['metrics']['clock_zone_single_source']['count'], 1)
        self.assertEqual(res['metrics']['clock_zone_ok']['count'], 0)

    def test_two_reads_that_agree_are_ok(self):
        """Two zones, one moment: 09:00 Chicago and 07:00 Los Angeles are both 15:00Z."""
        res = blank()
        V.check_clock_zone(res, [row('k1', [read('America/Chicago', '09:00 ص', '2026-12-10T15:00:00Z'),
                                           read('America/Los_Angeles', '07:00 ص', '2026-12-10T15:00:00Z',
                                                feed='ys_week', url='https://www.ysscores.com/ar/week')])], {})
        self.assertEqual(res['errors'], [])
        self.assertEqual(res['metrics']['clock_zone_ok']['count'], 1)

    def test_two_sources_that_agree_are_ok_too(self):
        """The crossing is by read, not by zone: a second source is the stronger witness."""
        res = blank()
        V.check_clock_zone(res, [row('k1', [read('America/Los_Angeles', '12:30 م', '2026-12-10T20:30:00Z'),
                                           read('America/Los_Angeles', '12:30 م', '2026-12-10T20:30:00Z',
                                                feed='365_game', url='https://webws.365scores.com/web/game/?gameId=1')
                                           ])], {})
        self.assertEqual(res['errors'], [])
        self.assertEqual(res['metrics']['clock_zone_ok']['count'], 1)

    def test_two_reads_that_disagree_fail(self):
        res = blank()
        V.check_clock_zone(res, [row('k1', [read('America/Los_Angeles', '11:30 ص', '2026-12-11T19:30:00Z'),
                                           read('Asia/Riyadh', '01:30 م', '2026-12-11T10:30:00Z')])], {})
        self.assertEqual([('clock_zone_reads_disagree', 1)], [(e['check'], e['count']) for e in res['errors']])

    def test_a_row_with_sources_and_no_zone_is_named_no_zone(self):
        res = blank()
        V.check_clock_zone(res, [row('k1', [{'kind': 'listing_read', 'value_utc': '2026-12-10T15:00:00Z'}])], {})
        self.assertEqual(res['errors'], [])
        self.assertEqual(res['metrics']['clock_zone_no_zone']['count'], 1)

    def test_a_row_with_no_sources_is_not_counted(self):
        res = blank()
        V.check_clock_zone(res, [('k1', {'match_key': 'k1'})], {})
        self.assertEqual(res['metrics']['clock_zone_rows_with_sources']['count'], 0)


class TheZoneIsARecordedFactNotAnError(unittest.TestCase):
    def test_the_expected_zone_and_its_ceiling_are_gone(self):
        src = open(os.path.join(ROOT, 'scripts', 'feed_gate', 'validate_feeds.py'), encoding='utf-8').read()
        self.assertNotIn('EXPECTED_CLOCK_ZONE = "', src, 'a zone nobody chose is not a constant to hold rows to')
        self.assertNotIn('CLOCK_ZONE_CHANGED_CEILING =', src)
        self.assertNotIn('CLOCK_ZONE_CHANGED_CEILING_BY_FILE =', src)

    def test_the_two_real_failures_stop_the_run(self):
        for name in ('clock_zone_conversion_off', 'clock_zone_reads_disagree'):
            self.assertIn(name, V.FAILING_CHECKS)
            self.assertTrue(V.is_blocking(name))
        self.assertNotIn('clock_zone_changed', V.FAILING_CHECKS)

    def test_the_census_is_reported_beside_the_errors(self):
        """A green gate that only checked conversions never confirmed a clock, and it has to say so."""
        self.assertIn('clock_zone_single_source_only', V.REPORTING_CHECKS)
        self.assertFalse(V.is_blocking('clock_zone_single_source_only'))

    def test_it_is_wired_into_the_centre(self):
        self.assertIn(V.check_clock_zone, V.CUSTOM['match_center.json'])

    def test_the_served_centre_converts_and_does_not_disagree(self):
        """The real file, through the real check: the baseline is 0 errors, and this is what holds it there."""
        path = os.path.join(ROOT, 'match_center.json')
        if not os.path.exists(path):
            self.skipTest('no centre in this checkout')
        doc = json.load(open(path, encoding='utf-8'))
        rows = [(m.get('match_key'), m) for m in doc.get('matches') or []]
        res = blank()
        V.check_clock_zone(res, rows, {})
        # Pipeline parent 2026-12-11: the owner kept the four blocks that carry both zone names, counted by name and
        # never blocking, so an empty error list stopped being what "the centre is fine" looks like. What may not be
        # here is a zone error that blocks: a clock that does not convert, or two sources that disagree on the zone.
        blocking = [e for e in res['errors'] if e['check'] not in V.REPORTING_CHECKS]
        self.assertEqual(blocking, [], 'the served centre has a clock that does not convert or two that disagree')


class AFeedThatForgetsItsZoneIsBlind(unittest.TestCase):
    """A row that names its sources and not their zone is a row the zone check cannot see.

    The count this class used to hold was an absolute: 607 rows carried a zone when it was measured, and the guard
    went red below that. A single row leaving the file - quarantined, dropped - turned it red while every row that
    named sources still carried its zone, and a row could lose its zone as long as another row somewhere had one.
    The guard now asks about the rows themselves, so what moves it is a row that stopped saying its zone.
    """

    def test_a_row_that_names_sources_and_no_zone_fails(self):
        res = blank()
        rows = [zone_row('k%d' % i, LA) for i in range(V.CLOCK_ZONE_COVERAGE - 1)]
        rows.append(('kx', {'match_key': 'kx', 'kickoff_sources': [{'kind': 'listing_read', 'value_utc': 'x'}]}))
        self.assertEqual(len(rows), V.CLOCK_ZONE_COVERAGE, 'the feed is its usual size; one row lost its zone')
        V.check_clock_zone_coverage(res, rows, {})
        self.assertEqual(len(res['errors']), 1)
        e = res['errors'][0]
        self.assertEqual(e['check'], 'clock_zone_missing_on_a_row_with_sources')
        self.assertEqual(e['count'], 1)
        self.assertIn('kx', e['detail'])

    def test_every_row_carrying_its_zone_is_green(self):
        rows = [zone_row('k%d' % i, LA) for i in range(V.CLOCK_ZONE_COVERAGE)]
        res = blank()
        V.check_clock_zone_coverage(res, rows, {})
        self.assertEqual(res['errors'], [])

    def test_a_row_leaving_the_file_does_not_turn_it_red(self):
        """A quarantined row leaves the document; every row still there says its zone. That is not a blind feed."""
        rows = [zone_row('k%d' % i, LA) for i in range(V.CLOCK_ZONE_COVERAGE + 1)]
        rows.pop()  # one row held back, as the quarantine does
        res = blank()
        V.check_clock_zone_coverage(res, rows, {})
        self.assertEqual(res['errors'], [])

    def test_a_row_with_no_sources_is_not_a_zone_finding(self):
        """A row that names no source cannot say a zone: pinned records and no-time rows live here."""
        rows = [zone_row('k%d' % i, LA) for i in range(V.CLOCK_ZONE_COVERAGE - 2)]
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
        # the same rule as above: a reported check is not a failure, a blocking one is
        blocking = [e for e in res['errors'] if e['check'] not in V.REPORTING_CHECKS]
        self.assertEqual(blocking, [], 'the served centre is read in a zone nobody chose')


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
        # Pipeline parent 2026-12-11: the debt is now two different facts and it is read from both checks by name.
        # A row that says why it has no zone is not a silent row any more, so it is asserted where it lives instead
        # of being dropped from the test.
        silent = [k for e in res['errors'] if e['check'] == 'clock_zone_missing_on_a_row_with_sources'
                  for k in (e.get('sample') or [])]
        said_why = [k for e in res['errors'] if e['check'] == 'clock_zone_absent_with_reason'
                    for k in (e.get('sample') or [])]
        self.assertEqual(silent, [], 'a row names sources and says neither its zone nor why it has none')
        # التست ده كان بيثبت سلوك قديم، والسلوك القديم كان غلط لأن الصف
        # 2026-12-10|18:00|ys:101752|ys:101745 كان بيسمّي مصادره ومايقولش لا منطقته ولا سبب غيابها، والتست كان
        # بيقبله كدين مسمّى - يعنى كان بيحمي الرقم بدل القاعدة. من 2026-12-11 كل قراية بلا منطقة بتقول ليه
        # (`zone_absent_reason` على القراية نفسها)، فالصفين بقوا "قالوا ليه" بدل واحد صامت وواحد بيتكلم.
        self.assertEqual(said_why, ['2026-12-10|18:00|ys:101752|ys:101745', '2026-12-17|18:00|ys:494050|ys:9867'],
                         'the rows that name sources and not their zone changed')


if __name__ == '__main__':
    unittest.main()
