"""A source field carries a page, and a kind that says "read" carries one too."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import kickoff_policy as K  # noqa: E402


class ProseInSource(unittest.TestCase):
    def test_prose_moves_to_note_and_the_page_stays(self):
        rec = {'kickoff_utc': '2026-12-06T12:20:00Z',
               'kickoff_source': 'Al Tai official site + ysscores 19378686 + 365scores 4795534',
               'kickoff_source_note': '365scores',
               'source_url': 'https://www.365scores.com/ar/football/game/4795534',
               'read_at_utc': '2026-12-06T00:57:05Z'}
        self.assertEqual(K.record_source(rec), K.KIND_OWN_READ)
        self.assertEqual(rec['kickoff_source'], 'https://www.365scores.com/ar/football/game/4795534')
        self.assertIn('Al Tai official site', rec['kickoff_source_note'])
        self.assertEqual(rec['kickoff_source_read_at'], '2026-12-06T00:57:05Z')
        self.assertEqual(K.source_kind_conflicts([rec]), [])

    def test_prose_with_no_page_is_not_a_source(self):
        rec = {'kickoff_utc': '2026-12-06T12:20:00Z', 'kickoff_source': 'official site + ysscores 1 + 365scores 2'}
        self.assertEqual(K.record_source(rec), K.KIND_UNRECORDED)
        self.assertIsNone(rec['kickoff_source'])
        self.assertEqual(rec['kickoff_source_note'], 'official site + ysscores 1 + 365scores 2')
        self.assertEqual(K.source_kind_conflicts([rec]), [])

    def test_a_page_is_left_alone(self):
        rec = {'kickoff_utc': '2026-12-06T12:20:00Z', 'kickoff_source': 'https://example.test/m/1',
               'source_url': 'https://example.test/m/2', 'read_at_utc': '2026-12-06T00:57:05Z'}
        K.record_source(rec)
        self.assertEqual(rec['kickoff_source'], 'https://example.test/m/1')
        self.assertNotIn('kickoff_source_note', rec)


class TheCounter(unittest.TestCase):
    def test_own_read_without_a_page_is_counted(self):
        rows = [{'match_key': 'a', 'kickoff_source_kind': K.KIND_OWN_READ, 'kickoff_source': None},
                {'match_key': 'b', 'kickoff_source_kind': K.KIND_UNRECORDED,
                 'kickoff_source': 'https://example.test/m/1'},
                {'match_key': 'c', 'kickoff_source_kind': K.KIND_OWN_READ, 'kickoff_source': 'prose'},
                {'match_key': 'd', 'kickoff_source_kind': K.KIND_OWN_READ,
                 'kickoff_source': 'https://example.test/m/2'},
                {'match_key': 'e', 'kickoff_source_kind': None, 'kickoff_source': 'prose from a settled row'}]
        got = [c['match_key'] for c in K.source_kind_conflicts(rows)]
        self.assertEqual(got, ['a', 'b', 'c'])
        self.assertEqual(len(K.source_kind_conflicts([])), 0)

    def test_the_first_five_are_the_ones_reported(self):
        rows = [{'match_key': 'k%d' % i, 'kickoff_source_kind': K.KIND_OWN_READ, 'kickoff_source': None}
                for i in range(7)]
        self.assertEqual(len(K.source_kind_conflicts(rows)), 7)


if __name__ == '__main__':
    unittest.main()


class ASourceListCarriesEverySourceNotTheBestOne(unittest.TestCase):
    """Owner 2026-12-08 (parent 12:09): a row names every source it has, and the weaker one says so.

    `unrecorded` was 148 rows on a file where 77 of them carry a recorded listing read. The fix is not to promote
    those to `own_read` - that would claim a page read that never happened - but to give the row a fourth kind and
    let the gate start its re-reads there.
    """

    def row(self, sources, kickoff='2026-12-09T19:00:00Z'):
        return {'match_key': 'k', 'kickoff_utc': kickoff, 'kickoff_sources': sources}

    def test_a_listing_read_is_its_own_kind(self):
        # the zone the listing printed its clock in: since 2026-12-11 a listing read that names no zone states no
        # time, so a listing read in a test about the kind has to name one.
        rec = self.row([{'kind': 'listing_read', 'url': 'https://www.ysscores.com/ar/match_date_to?December 9,2026',
                         'read_at_utc': '2026-12-07T11:47:15Z', 'value_utc': '2026-12-09T19:00:00Z',
                         'source_display_zone': 'Asia/Riyadh'}])
        self.assertEqual(K.record_source(rec), K.KIND_LISTING_READ)
        self.assertEqual(rec['kickoff_source'], 'https://www.ysscores.com/ar/match_date_to?December 9,2026')
        self.assertEqual(rec['kickoff_source_read_at'], '2026-12-07T11:47:15Z')

    def test_a_page_read_outranks_a_listing_read_on_the_same_value(self):
        rec = self.row([{'kind': 'listing_read', 'url': 'https://e/listing', 'read_at_utc': 't1',
                         'value_utc': '2026-12-09T19:00:00Z'},
                        {'kind': 'own_read', 'url': 'https://e/page', 'read_at_utc': 't2',
                         'value_utc': '2026-12-09T19:00:00Z'}])
        self.assertEqual(K.record_source(rec), K.KIND_OWN_READ)
        self.assertEqual(rec['kickoff_source'], 'https://e/page')

    def test_two_values_is_conflicted_and_no_winner_is_picked(self):
        rec = self.row([{'kind': 'own_read', 'url': 'https://e/page', 'read_at_utc': 't1',
                         'value_utc': '2026-12-09T19:00:00Z'},
                        {'kind': 'own_read', 'url': 'https://e/other', 'read_at_utc': 't2',
                         'value_utc': '2026-12-09T20:00:00Z', 'dissent': True}],
                       kickoff='2026-12-09T19:00:00Z')
        self.assertEqual(K.record_source(rec), K.KIND_CONFLICTED)
        self.assertNotIn('kickoff_source', rec)      # the published value keeps its own pointer, not the dissenter

    def test_a_listing_read_without_a_url_or_a_read_time_is_a_conflict(self):
        for bad in ({'kind': 'listing_read', 'value_utc': '2026-12-09T19:00:00Z',
                     'source_display_zone': 'Asia/Riyadh'},
                    {'kind': 'listing_read', 'url': 'not a url', 'read_at_utc': 't',
                     'value_utc': '2026-12-09T19:00:00Z', 'source_display_zone': 'Asia/Riyadh'}):
            rec = self.row([bad])
            K.record_source(rec)
            found = K.source_kind_conflicts([rec])
            self.assertEqual(len(found), 1, bad)
            self.assertIn('listing', found[0]['why'])

    def test_conflicted_without_two_values_is_a_conflict(self):
        rec = {'match_key': 'k', 'kickoff_utc': '2026-12-09T19:00:00Z', 'kickoff_source_kind': K.KIND_CONFLICTED,
               'kickoff_sources': [{'kind': 'own_read', 'url': 'https://e/page', 'read_at_utc': 't',
                                    'value_utc': '2026-12-09T19:00:00Z'}]}
        found = K.source_kind_conflicts([rec])
        self.assertEqual(len(found), 1)
        self.assertIn('two different values', found[0]['why'])


class TheRecordTravelsWithTheRow(unittest.TestCase):
    """Owner 2026-12-08 (parent 12:10): the centre reads the read that produced the time, and invents nothing."""

    def setUp(self):
        import build_match_center as C
        self.C = C

    def test_a_listing_read_reaches_the_row_and_is_named(self):
        rec = {'match_key': '2026-12-09|19:00|ys:8370|ys:8315', 'kickoff_utc': '2026-12-09T19:00:00Z'}
        lv = {'kickoff_utc': '2026-12-09T19:00:00Z',
              'fixture_layer_source': {'kind': 'listing_read', 'feed': 'ys_day',
                                       'url': 'https://www.ysscores.com/ar/match_date_to?December 9,2026',
                                       'read_at_utc': '2026-12-07T11:47:15Z', 'match_id': '5868088',
                                       'source_display_zone': 'Asia/Riyadh'}}
        self.C.carry_fixture_source(rec, lv)
        self.assertEqual(len(rec['kickoff_sources']), 1)
        self.assertEqual(rec['kickoff_sources'][0]['value_utc'], '2026-12-09T19:00:00Z')
        self.assertEqual(K.record_source(rec), K.KIND_LISTING_READ)
        self.assertEqual(K.source_kind_conflicts([rec]), [])

    def test_a_live_row_with_no_record_leaves_the_row_unrecorded(self):
        rec = {'match_key': 'k', 'kickoff_utc': '2026-12-09T19:00:00Z'}
        lv = {'kickoff_utc': '2026-12-09T19:00:00Z', 'source_url': 'https://example.com/x',
              'read_at_utc': '2026-12-07T11:47:15Z'}
        self.C.carry_fixture_source(rec, lv)
        self.assertNotIn('kickoff_sources', rec)
        self.assertEqual(K.record_source(rec), K.KIND_UNRECORDED)

    def test_a_second_carry_does_not_overwrite_the_first(self):
        rec = {'match_key': 'k', 'kickoff_utc': '2026-12-09T19:00:00Z',
               'kickoff_sources': [{'kind': 'own_read', 'url': 'https://a.example/x',
                                    'read_at_utc': '2026-12-07T00:00:00Z', 'value_utc': '2026-12-09T19:00:00Z'}]}
        self.C.carry_fixture_source(rec, {'fixture_layer_source': {
            'kind': 'listing_read', 'url': 'https://b.example/y', 'read_at_utc': '2026-12-07T11:47:15Z'}})
        self.assertEqual([x['url'] for x in rec['kickoff_sources']], ['https://a.example/x'])


class CorroboratedHasToNameTwoSources(unittest.TestCase):
    """Owner 2026-12-08 (parent 12:09): a row that cannot name its two sources falls to single_source."""

    def setUp(self):
        import build_match_center as C
        self.gate = C.agreement_from_label

    def _row(self, *sources):
        return {'kickoff_utc': '2026-12-09T19:00:00Z', 'kickoff_sources': list(sources)}

    def test_a_label_with_no_source_behind_it_falls(self):
        self.assertEqual(self.gate('corroborated', {'kickoff_utc': '2026-12-09T19:00:00Z'}), 'single_source')

    def test_one_named_source_falls(self):
        row = self._row({'kind': 'own_read', 'url': 'https://a.example/x',
                         'read_at_utc': '2026-12-07T00:00:00Z', 'value_utc': '2026-12-09T19:00:00Z'})
        self.assertEqual(self.gate('corroborated', row), 'single_source')

    def test_two_named_sources_that_agree_keep_the_word(self):
        row = self._row({'kind': 'own_read', 'url': 'https://a.example/x',
                         'read_at_utc': '2026-12-07T00:00:00Z', 'value_utc': '2026-12-09T19:00:00Z'},
                        {'kind': 'own_read', 'url': 'https://b.example/y',
                         'read_at_utc': '2026-12-07T11:00:00Z', 'value_utc': '2026-12-09T19:00:00Z'})
        self.assertEqual(self.gate('corroborated', row), 'corroborated')

    def test_two_named_sources_that_disagree_do_not(self):
        row = self._row({'kind': 'own_read', 'url': 'https://a.example/x',
                         'read_at_utc': '2026-12-07T00:00:00Z', 'value_utc': '2026-12-09T19:00:00Z'},
                        {'kind': 'own_read', 'url': 'https://b.example/y',
                         'read_at_utc': '2026-12-07T11:00:00Z', 'value_utc': '2026-12-09T20:00:00Z'})
        self.assertEqual(self.gate('corroborated', row), 'single_source')

    def test_other_labels_pass_through(self):
        for label in ('single_source', 'conflicted', 'corrected', None):
            self.assertEqual(self.gate(label, {}), label)


class TheFixtureLayerSaysWhatKindOfReadItWas(unittest.TestCase):
    """The shape ys_day_fixtures writes is the shape the centre reads; nothing may drift between them."""

    def test_the_day_listing_record_is_a_listing_read(self):
        import datetime as dt
        import ys_day_fixtures as Y
        src = Y.fixture_source('https://www.ysscores.com/ar/match_date_to?December 9,2026',
                               dt.datetime(2026, 12, 9, 19, 0, tzinfo=dt.timezone.utc),
                               {'match_id': '5868088', 'champ_id': '1', 'comp': 'الدوري الإسباني'},
                               read_at='2026-12-07T11:47:15Z', zone='Asia/Riyadh')
        self.assertEqual(src['kind'], 'listing_read')
        self.assertEqual(src['value_utc'], '2026-12-09T19:00:00Z')
        rec = {'kickoff_utc': '2026-12-09T19:00:00Z', 'kickoff_sources': [src]}
        self.assertEqual(K.record_source(rec), K.KIND_LISTING_READ)
        self.assertEqual(K.source_kind_conflicts([rec]), [])

    def test_the_record_carries_what_the_page_printed_and_the_day_it_was_read_against(self):
        """Owner 2026-12-08 (parent 12:45): `value_utc` is this reader's arithmetic. Three rows were found with
        times one day, two days and seventy-five minutes off their own page, and the file could not say which read
        produced them or what it printed. The record now keeps the page's own text and the day the conversion was
        done against, so the next wrong time is a comparison instead of an investigation."""
        import datetime as dt
        import ys_day_fixtures as Y
        src = Y.fixture_source('https://www.ysscores.com/ar/match_date_to?December 10,2026',
                               dt.datetime(2026, 12, 10, 15, 0, tzinfo=dt.timezone.utc),
                               {'match_id': '5996776', 'champ_id': '1', 'comp': 'الدوري المصري',
                                'clock': ('07', '00', 'ص')},
                               dt.date(2026, 12, 10), read_at='2026-12-08T04:45:00Z')
        self.assertEqual(src['raw_clock'], '07:00 ص', 'the page printed this, not the converted instant')
        self.assertEqual(src['listing_day'], '2026-12-10')
        self.assertEqual(src['value_utc'], '2026-12-10T15:00:00Z')
        self.assertNotEqual(src['raw_clock'], src['value_utc'][11:16],
                            'a raw value equal to the converted one would be the arithmetic, not the source')
