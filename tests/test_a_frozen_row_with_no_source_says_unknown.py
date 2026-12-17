#!/usr/bin/env python3
"""A fixture whose clock has passed and that nothing could read says unknown, not scheduled.

Owner 2026-12-17 (parent 20:08 Cairo): "«مش معروف» شاشة مقبولة، و«متأخرة» لماتش خلص من ساعتين كدبة... وده يتطبق على أي
صف مستقبلًا". The 22 rows measured at 20:00Z said `scheduled` days after their kickoff; 20 of them had no page URL
recorded anywhere, the listing for a past day answers 405 and the competition page 404, so the only honest value left
is unknown with the reason written on the row.
"""
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import live_job as L

NOW = dt.datetime(2026, 12, 17, 18, 0, tzinfo=dt.timezone.utc)


def row(kickoff, status='scheduled', read_at=None, key='2026-12-10|17:45|ys:10229|ys:10014'):
    return {'match_key': key, 'kickoff_utc': kickoff, 'status': status, 'read_at_utc': read_at,
            'minute': 45, 'minute_text': '45\''}


class NoReadSaysUnknown(unittest.TestCase):
    def test_a_row_nobody_read_after_its_kickoff_is_unknown_with_the_reason(self):
        r = row('2026-12-10T17:45:00Z')
        self.assertEqual(L.mark_a_frozen_row_unknown([r], NOW), 1)
        self.assertEqual(r['status'], 'unknown')
        self.assertEqual(r['status_before_unknown'], 'scheduled')
        self.assertTrue(r['status_note'].startswith('no_old_date_source:'), r['status_note'])
        self.assertIsNone(r['minute'])
        self.assertIsNone(r['minute_text'])

    def test_a_read_after_the_kickoff_that_is_itself_stale_is_unknown_too(self):
        r = row('2026-12-10T20:00:00Z', read_at='2026-12-10T20:34:06Z')
        self.assertEqual(L.mark_a_frozen_row_unknown([r], NOW), 1)
        self.assertEqual(r['status'], 'unknown')
        self.assertTrue(r['status_note'].startswith('stale_read:'), r['status_note'])

    def test_a_fixture_inside_the_window_is_left_alone(self):
        r = row('2026-12-17T17:30:00Z')
        self.assertEqual(L.mark_a_frozen_row_unknown([r], NOW), 0)
        self.assertEqual(r['status'], 'scheduled')

    def test_a_finished_row_is_left_alone(self):
        r = row('2026-12-10T17:45:00Z', status='finished')
        self.assertEqual(L.mark_a_frozen_row_unknown([r], NOW), 0)
        self.assertEqual(r['status'], 'finished')

    def test_a_postponed_row_is_left_alone(self):
        r = row('2026-12-10T17:45:00Z', status='postponed')
        self.assertEqual(L.mark_a_frozen_row_unknown([r], NOW), 0)
        self.assertEqual(r['status'], 'postponed')


class AnEarlierStartOnAStartedRowIsNotAMove(unittest.TestCase):
    def test_the_measured_row_keeps_its_key(self):
        # الهلال x أبها: read live at 17:31Z, the finished page printed start_utc 16:00Z, and re-keying it to 16:00
        # orphaned the row the centre joins on.
        r = {'match_key': '2026-12-17|17:30|ys:2529|ys:150414', 'kickoff_utc': '2026-12-17T17:30:00Z'}
        self.assertIsNone(L.kickoff_moved(r, '2026-12-17T16:00:00Z', NOW))

    def test_a_fixture_that_has_not_started_still_moves_earlier(self):
        r = {'match_key': '2026-12-18|17:30|ys:1|ys:2', 'kickoff_utc': '2026-12-18T17:30:00Z'}
        moved = L.kickoff_moved(r, '2026-12-18T15:00:00Z', NOW)
        self.assertIsNotNone(moved)
        self.assertAlmostEqual(moved[2], -2.5, places=1)


class TeamPageGivesTheRowsAPage(unittest.TestCase):
    HTML = ('<a href="https://www.ysscores.com/ar/match/6050104/Pakhtakor-vs-Tractor" '
            'home_name="باختاكور" away_name="تراكتور" '
            'home_link="https://www.ysscores.com/ar/team/102141/Pakhtakor" '
            'away_link="https://www.ysscores.com/ar/team/176352/Tractor">x</a>')

    def test_one_get_per_team_puts_its_match_links_in_both_maps(self):
        asked = []

        def fetch(url):
            asked.append(url)
            return self.HTML

        urls, pairs = {}, {}
        read = L.team_page_urls(fetch, ['102141', '102141'], urls, pairs)
        self.assertEqual(asked, ['https://www.ysscores.com/ar/team/102141'])
        self.assertEqual(urls.get('6050104'), 'https://www.ysscores.com/ar/match/6050104/Pakhtakor-vs-Tractor')
        self.assertEqual(pairs.get(('102141', '176352')), urls['6050104'])
        self.assertEqual(read, [('102141', 2)])

    def test_the_cap_is_the_cap(self):
        asked = []

        def fetch(url):
            asked.append(url)
            return self.HTML

        L.team_page_urls(fetch, [str(i) for i in range(50)], {}, {}, cap=3)
        self.assertEqual(len(asked), 3)

    def test_a_team_page_that_fails_is_reported_not_fatal(self):
        def fetch(url):
            raise L.Skip('404')

        read = L.team_page_urls(fetch, ['102141'], {}, {})
        self.assertIn('failed', read[0][1])


if __name__ == '__main__':
    unittest.main()
