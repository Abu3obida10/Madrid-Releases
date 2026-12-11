#!/usr/bin/env python3
"""One aggregator's weekly table, read as one source and never as a verdict.

elgoal publishes a per-day table with a channel and a commentator for each
fixture. It is a single source, so it may fill a pre-match value only where the row has none and only with its own
name on the row. These tests hold what the page makes easy to get wrong: the archive of past weeks sits under the
same table shapes, the page prints «لم يُعلن بعد» where it has no name, and its team names are not ours.
"""
import datetime as dt
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'scripts'))

import elgoal_weekly as eg  # noqa: E402

NOW = dt.datetime(2026, 12, 9, 22, 0, tzinfo=dt.timezone.utc)

TODAY = """## جدول معلقين مباريات اليوم والقنوات الناقلة

الخميس 10 ديسمبر 2026 — آخر تحديث 00:20

| المباراة | القاهرة | مكة | القناة | المعلق | الملعب | الحالة |
| --- | --- | --- | --- | --- | --- | --- |
| الدوري الأوروبي | | | | | | |
| ميلان × سندرلاند | 10:00 م ص | 11:00 م ص | بي إن سبورت 1 | حفيظ دراجي | — | — |
| آرارات أرمينيا × نيميجن | 7:45 م ص | 8:45 م ص | beIN Xtra 3 | لم يُعلن بعد | — | — |

### الجمعة 11 ديسمبر

| البطولة | المباراة | القاهرة | مكة | القناة | المعلق |
| --- | --- | --- | --- | --- | --- |
| دوري روشن السعودي | القادسية × الفتح | 1:40 م | 2:40 م | يُعلن قريباً | يُعلن قبل المباراة بيوم |

### الأحد 27 سبتمبر

| اليوم | المباراة | مكة | القناة | المعلق |
| --- | --- | --- | --- | --- |
| الأحد 27 سبتمبر | | | | |
| الدوري الإسباني | خيتافي × ملقا | 3:00 م | بي إن سبورت 9 | منتصر الأزهري |
"""


def centre(key, home, away, kickoff):
    return {'match_key': key, 'home_ar': home, 'away_ar': away, 'kickoff_utc': kickoff}


class ThePageIsDatedByItsOwnHeaders(unittest.TestCase):
    def setUp(self):
        self.rows = eg.parse_page(TODAY, now=NOW)

    def test_each_row_carries_the_date_of_the_section_it_sat_under(self):
        dated = sorted(r['date'] for r in self.rows)
        self.assertEqual(dated, [(2026, 9, 27), (2026, 12, 10), (2026, 12, 10), (2026, 12, 11)])

    def test_the_cairo_column_is_read_not_the_makkah_one(self):
        times = sorted(r['cairo_time'] for r in self.rows)
        self.assertEqual(times, ['13:40', '15:00', '19:45', '22:00'])

    def test_a_competition_section_row_names_the_competition_below_it(self):
        today = [r for r in self.rows if r['date'] == (2026, 12, 10)]
        self.assertTrue(today)
        for row in today:
            self.assertEqual(row['competition_ar'], 'الدوري الأوروبي')
        tomorrow = [r for r in self.rows if r['date'] == (2026, 12, 11)]
        self.assertEqual(tomorrow[0]['competition_ar'], 'دوري روشن السعودي')


class ThePagesWayOfSayingNothingIsNotAName(unittest.TestCase):
    def test_every_refusal_the_page_prints_is_refused(self):
        for word in ('لم يُعلن بعد', 'لم يعلن بعد', 'يُعلن قريباً', 'يعلن قريباً',
                     'يُعلن قبل المباراة بيوم', '—', '', '  '):
            self.assertIsNone(eg.stated(word), word)

    def test_a_real_name_survives(self):
        self.assertEqual(eg.stated('حفيظ دراجي'), 'حفيظ دراجي')

    def test_a_refused_commentator_is_not_written_on_the_row(self):
        rec = centre('k1', 'آرارات أرمينيا', 'نيميجن', '2026-12-10T17:45:00Z')
        snap = {'read_at_utc': '2026-12-09T22:16:00Z', 'rows': eg.parse_page(TODAY, now=NOW)}
        eg.apply([rec], snap)
        self.assertIsNone(rec.get('commentator_ar'))
        self.assertEqual(rec.get('channel_ar'), 'beIN Xtra 3')


class TheArchiveCannotLandOnALiveFixture(unittest.TestCase):
    def test_a_september_row_never_matches_a_december_fixture(self):
        rec = centre('k1', 'خيتافي', 'مالقا', '2026-12-10T13:00:00Z')
        snap = {'read_at_utc': '2026-12-09T22:16:00Z', 'rows': eg.parse_page(TODAY, now=NOW)}
        n = eg.apply([rec], snap)
        self.assertEqual(n['commentator_filled'], 0)
        self.assertIsNone(rec.get('commentator_ar'))


class MatchingIsOnNamesAndTime(unittest.TestCase):
    def test_a_sponsor_prefix_on_one_side_still_matches_when_the_time_anchors_it(self):
        rec = centre('k1', 'ليون', 'سان جيلواز', '2026-12-10T20:00:00Z')
        page = [{'date': '2026-12-10', 'cairo_time': '22:00', 'home_ar': 'أولمبيك ليون',
                 'away_ar': 'أونيون سانت جيلواز', 'channel_ar': 'بي إن سبورت 5',
                 'commentator_ar': 'سمير اليعقوبي'}]
        self.assertEqual(list(eg.match([rec], page)), ['k1'])

    def test_two_clubs_in_one_city_are_not_swapped(self):
        rec = centre('k1', 'مانشستر سيتي', 'تشيلسي', '2026-12-12T17:30:00Z')
        page = [{'date': '2026-12-12', 'cairo_time': '19:30', 'home_ar': 'مانشستر يونايتد',
                 'away_ar': 'تشيلسي', 'channel_ar': 'x', 'commentator_ar': 'y'}]
        self.assertEqual(eg.match([rec], page), {})

    def test_a_different_opponent_at_the_same_time_is_not_matched(self):
        rec = centre('k1', 'بنفيكا', 'أوفي كريت', '2026-12-10T20:00:00Z')
        page = [{'date': '2026-12-10', 'cairo_time': '22:00', 'home_ar': 'بنفيكا',
                 'away_ar': 'اوميلوس فيلاثلون هراكليوس', 'channel_ar': 'x', 'commentator_ar': 'y'}]
        self.assertEqual(eg.match([rec], page), {})

    def test_a_page_row_that_fits_two_fixtures_is_dropped(self):
        rows = [centre('k1', 'ميلان', 'سندرلاند', '2026-12-10T20:00:00Z'),
                centre('k2', 'ميلان', 'سندرلاند', '2026-12-10T20:00:00Z')]
        page = [{'date': '2026-12-10', 'cairo_time': '22:00', 'home_ar': 'ميلان', 'away_ar': 'سندرلاند',
                 'channel_ar': 'بي إن سبورت 1', 'commentator_ar': 'حفيظ دراجي'}]
        self.assertEqual(eg.match(rows, page), {})

    def test_a_time_that_disagrees_is_not_matched(self):
        rec = centre('k1', 'ميلان', 'سندرلاند', '2026-12-10T18:00:00Z')
        page = [{'date': '2026-12-10', 'cairo_time': '22:00', 'home_ar': 'ميلان', 'away_ar': 'سندرلاند',
                 'channel_ar': 'x', 'commentator_ar': 'y'}]
        self.assertEqual(eg.match([rec], page), {})


class ItFillsOnlyWhatIsEmptyAndNamesItself(unittest.TestCase):
    def setUp(self):
        self.snap = {'read_at_utc': '2026-12-09T22:16:00Z', 'source_url': 'https://elgoal.net/x',
                     'rows': eg.parse_page(TODAY, now=NOW)}

    def test_an_empty_commentator_is_filled_with_the_source_and_the_read_time(self):
        rec = centre('k1', 'ميلان', 'سندرلاند', '2026-12-10T20:00:00Z')
        n = eg.apply([rec], self.snap)
        self.assertEqual(n['commentator_filled'], 1)
        self.assertEqual(rec['commentator_ar'], 'حفيظ دراجي')
        self.assertEqual(rec['commentator_provenance']['source'], 'elgoal_weekly')
        self.assertEqual(rec['commentator_provenance']['read_at_utc'], '2026-12-09T22:16:00Z')

    def test_a_commentator_from_the_window_read_is_never_replaced(self):
        rec = centre('k1', 'ميلان', 'سندرلاند', '2026-12-10T20:00:00Z')
        rec['commentator_ar'] = 'اسم آخر'
        rec['commentator_provenance'] = {'source': 'match_channels'}
        n = eg.apply([rec], self.snap)
        self.assertEqual(n['commentator_filled'], 0)
        self.assertEqual(rec['commentator_ar'], 'اسم آخر')
        self.assertEqual(rec['commentator_provenance']['source'], 'match_channels')

    def test_a_carried_forward_provenance_is_lifted_to_the_table_that_stated_the_value(self):
        rec = centre('k1', 'ميلان', 'سندرلاند', '2026-12-10T20:00:00Z')
        rec['commentator_ar'] = 'حفيظ دراجي'
        rec['commentator_provenance'] = {'source': 'carried_forward'}
        eg.apply([rec], self.snap)
        self.assertEqual(rec['commentator_provenance']['source'], 'elgoal_weekly')

    def test_a_channel_is_filled_and_the_gap_state_cleared(self):
        rec = centre('k1', 'ميلان', 'سندرلاند', '2026-12-10T20:00:00Z')
        rec['channel_state'] = 'not_published_yet'
        eg.apply([rec], self.snap, resolve=lambda n: n)
        self.assertEqual(rec['channel_ar'], 'بي إن سبورت 1')
        self.assertNotIn('channel_state', rec)

    def test_an_absent_snapshot_changes_nothing(self):
        rec = centre('k1', 'ميلان', 'سندرلاند', '2026-12-10T20:00:00Z')
        self.assertEqual(eg.apply([rec], {})['commentator_filled'], 0)
        self.assertIsNone(rec.get('commentator_ar'))


class TheCommittedSnapshot(unittest.TestCase):
    def test_every_row_is_dated_and_no_refusal_is_stored_as_a_name(self):
        snap = eg.load()
        self.assertTrue(snap.get('rows'))
        self.assertTrue(snap.get('read_at_utc'))
        for row in snap['rows']:
            self.assertRegex(row['date'], r'^2026-\d\d-\d\d$')
            for field in ('channel_ar', 'commentator_ar'):
                value = row.get(field) or ''
                self.assertFalse(value.strip() and eg.is_refusal(value), (row, field))


if __name__ == '__main__':
    unittest.main()


class ThePageIsHtml(unittest.TestCase):
    """2026-12-12: the page serves html and this reader was written against a markdown dump of it, so the fetch
    reached the page (200, 281,740 bytes, eleven tables) and parsed zero rows - which read as a week without
    football. The html path runs first, the markdown path stays for the dumps the older tests use, and a table with
    no date above it yields nothing rather than a row nobody can place on a fixture."""

    PAGE = ('<table><tr><th>المباراة</th><th>القاهرة</th><th>القناة</th><th>المعلق</th></tr>'
            '<tr><td>ليفربول × ليدز</td><td>5:00 م</td><td>بي إن سبورت 1</td><td>عصام الشوالي</td></tr></table>'
            '<h2>الأحد 13 ديسمبر</h2>'
            '<table><tr><th>البطولة</th><th>المباراة</th><th>القاهرة</th><th>القناة</th><th>المعلق</th></tr>'
            '<tr><td>الدوري الإنجليزي</td><td>فولهام × برينتفورد</td><td>3:00 م</td>'
            '<td>بي إن سبورت 4</td><td>حفيظ دراجي</td></tr></table>')

    def test_a_dated_table_gives_a_row_and_an_undated_one_gives_none(self):
        rows = eg.parse_page(self.PAGE, now=dt.datetime(2026, 12, 11, tzinfo=dt.timezone.utc))
        self.assertEqual(1, len(rows))
        self.assertEqual((2026, 12, 13), rows[0]['date'])
        self.assertEqual(('فولهام', 'برينتفورد'), (rows[0]['home_ar'], rows[0]['away_ar']))
        self.assertEqual('حفيظ دراجي', rows[0]['commentator_ar'])
        self.assertEqual(1, eg.rows_from_html.undated)

    def test_a_page_with_no_table_falls_through_to_the_markdown_reader(self):
        md = ('## الخميس 10 ديسمبر 2026\n'
              '| المباراة | القناة | المعلق | القاهرة |\n| --- | --- | --- | --- |\n'
              '| ميلان × سندرلاند | بي إن سبورت 1 | حفيظ دراجي | 10:00 م |\n')
        rows = eg.parse_page(md, now=dt.datetime(2026, 12, 9, tzinfo=dt.timezone.utc))
        self.assertEqual(1, len(rows))
        self.assertEqual('حفيظ دراجي', rows[0]['commentator_ar'])
