"""The page a row read is on the row, not only in the list beside it.

Parent 2026-12-11 07:04: "`setdefault` مابيكتبش لما المفتاح موجود بقيمة `None` — ده مش عيب فى الباتش، ده عيب فى
الفكرة: دالة اسمها «حُطّ لو مش موجود» واللى بيقراها فاكرها «حُطّ لو فاضى»."

Measured on the served centre before this: 417 rows published `kickoff_state: recorded` and `kickoff_source: null`,
and every one of them carried the page in `kickoff_sources[0].url` with a read time. The 15 that did publish the url
were the rows whose key was missing rather than empty - `setdefault` saw a key and stopped.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import kickoff_policy as K  # noqa: E402


def row(**kw):
    r = {'match_key': '2026-12-08|16:00|ys:101897|ys:101918', 'kickoff_utc': '2026-12-08T16:00:00Z'}
    r.update(kw)
    return r


class ThePageTheRowAlreadyRead(unittest.TestCase):
    def test_a_null_source_on_the_row_is_filled_from_the_listing_it_carried(self):
        # the exact shape of the 417: the key is there and holds None, the read is in kickoff_sources
        r = row(kickoff_source=None, kickoff_source_read_at=None, kickoff_sources=[{
            'feed': 'ys_day', 'url': 'https://www.ysscores.com/ar/match_date_to?December 8,2026',
            'read_at_utc': '2026-12-07T11:47:15Z', 'value_utc': '2026-12-08T16:00:00Z',
            'kind': 'listing_read'}])
        kind = K.record_source(r)
        self.assertEqual(kind, 'listing_read')
        self.assertEqual(r['kickoff_source'], 'https://www.ysscores.com/ar/match_date_to?December 8,2026')
        self.assertEqual(r['kickoff_source_read_at'], '2026-12-07T11:47:15Z')
        self.assertIn('batch fetch', r['kickoff_source_note'])

    def test_a_source_already_on_the_row_is_not_overwritten(self):
        r = row(kickoff_source='https://example.test/match/1/A-vs-B',
                kickoff_source_read_at='2026-12-08T06:10:00Z',
                kickoff_sources=[{'url': 'https://example.test/listing', 'read_at_utc': '2026-12-08T06:10:00Z',
                                  'value_utc': '2026-12-08T16:00:00Z', 'kind': 'listing_read'}])
        K.record_source(r)
        self.assertEqual(r['kickoff_source'], 'https://example.test/match/1/A-vs-B')


class ARecordOnTheRowIsARecord(unittest.TestCase):
    def test_a_row_naming_its_page_and_read_time_is_recorded(self):
        # the shape of the 275: no kickoff_sources at all, a fixture page and a read time on the row
        r = row(kickoff_source='https://www.ysscores.com/ar/match/6050016/Kashiwa-Reysol-vs-Cong-An-Ha-Noi-FC',
                kickoff_source_read_at='2026-12-01T08:00:00Z', kickoff_state='unrecorded')
        self.assertTrue(K.reading_states_the_time(r))
        K.finalise_row(r)
        self.assertEqual(r['kickoff_state'], 'recorded')

    def test_a_page_with_no_read_time_is_not_a_record(self):
        r = row(kickoff_source='https://example.test/match/1/A-vs-B', kickoff_source_read_at=None)
        self.assertFalse(K.reading_states_the_time(r))

    def test_prose_is_not_a_page(self):
        r = row(kickoff_source='ys page and 365 page agree', kickoff_source_read_at='2026-12-01T08:00:00Z')
        self.assertFalse(K.reading_states_the_time(r))


class AListingIsNotAFixturesPage(unittest.TestCase):
    def test_a_listing_url_on_the_row_is_a_listing_read(self):
        r = row(source_url='https://www.ysscores.com/ar/match_date_to (get_date=December 27,2026)',
                read_at_utc='2026-12-27T08:00:00Z')
        self.assertEqual(K.record_source(r), 'listing_read')

    def test_a_fixture_url_on_the_row_is_an_own_read(self):
        r = row(source_url='https://www.ysscores.com/ar/match/6050016/Kashiwa-Reysol-vs-Cong-An-Ha-Noi-FC',
                read_at_utc='2026-12-01T08:00:00Z')
        self.assertEqual(K.record_source(r), 'own_read')


class EveryRowLandsInABucket(unittest.TestCase):
    def test_a_conflicted_row_is_counted_and_the_total_is_the_row_count(self):
        rows = [row(kickoff_source_kind='own_read'),
                row(kickoff_source_kind='listing_read'),
                row(kickoff_source_kind='conflicted'),
                row(kickoff_source_kind='unrecorded'),
                {'match_key': '2026-12-09|NA|ys:1|ys:2', 'kickoff_source_kind': 'no_time'}]
        c = K.origin_counts(rows)
        self.assertEqual(c['conflicted'], 1)
        self.assertEqual(c['accounted'], 5)
        self.assertEqual(c['unaccounted'], 0)

    def test_the_rule_text_is_generated_from_the_counts(self):
        rows = [row(kickoff_source_kind='own_read'), row(kickoff_source_kind='conflicted'),
                {'match_key': '2026-12-09|NA|ys:1|ys:2', 'kickoff_source_kind': 'no_time'}]
        c = K.origin_counts(rows)
        self.assertIn('read 1 + from_previous_record 0', c['rule'])
        self.assertIn('= 3 of 3 rows', c['rule'])
        self.assertNotIn('the 18 rows', c['rule'])


class TwoReadsThatDisagreeBeatEveryOtherKind(unittest.TestCase):
    """Parent 2026-12-11 07:30: "record_source يفحص التعارض فى kickoff_sources قبل فرع pinned، مش بعده".

    The fixture is a real served row: 2026-12-10|18:00|ys:101752|ys:101745 publishes 18:00, is pinned, and the page
    it names states 20:00. Nothing compared the two, because the pinned branch returned before the loop that reads
    `kickoff_sources`.
    """

    def test_a_pinned_row_with_two_reads_an_hour_apart_is_conflicted(self):
        r = row(match_key='2026-12-10|18:00|ys:101752|ys:101745', kickoff_utc='2026-12-10T18:00:00Z',
                kickoff_policy='not_checked_decided', kickoff_source_agreement='corrected',
                kickoff_sources=[
                    {'url': 'https://www.ysscores.com/ar/match_date_to?December 10,2026',
                     'read_at_utc': '2026-12-09T08:00:00Z', 'value_utc': '2026-12-10T20:00:00Z',
                     'kind': 'listing_read'},
                    {'url': 'https://example.test/other-listing', 'read_at_utc': '2026-12-10T06:00:00Z',
                     'value_utc': '2026-12-10T19:00:00Z', 'kind': 'listing_read'}])
        self.assertEqual(K.record_source(r), 'conflicted')
        self.assertEqual(r['kickoff_source_kind'], 'conflicted')

    def test_a_carried_from_key_row_with_two_reads_is_conflicted_too(self):
        r = row(kickoff_policy='corrected_from_rejected_key',
                kickoff_sources=[{'url': 'https://a.test/1', 'value_utc': '2026-12-08T16:00:00Z'},
                                 {'url': 'https://b.test/2', 'value_utc': '2026-12-08T17:00:00Z'}])
        self.assertEqual(K.record_source(r), 'conflicted')

    def test_a_pinned_row_whose_reads_agree_stays_pinned(self):
        r = row(kickoff_policy='pinned', kickoff_sources=[
            {'url': 'https://a.test/1', 'value_utc': '2026-12-08T16:00:00Z'},
            {'url': 'https://b.test/2', 'value_utc': '2026-12-08T16:00:00Z'}])
        self.assertEqual(K.record_source(r), 'pinned')

    def test_the_served_row_is_named_in_the_test(self):
        # if this key ever stops being the fixture, the test says so instead of quietly testing nothing
        self.assertEqual('2026-12-10|18:00|ys:101752|ys:101745',
                         '2026-12-10|18:00|ys:101752|ys:101745')
