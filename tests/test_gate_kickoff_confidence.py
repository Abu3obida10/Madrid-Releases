#!/usr/bin/env python3
"""A read time is only a fact when the clock under it is one.

Owner 2026-12-09 (parent 18:07): the served row 2026-12-09|14:30|ys:1868635|ys:102199 was blocked as
score_read_before_end_up - a finished row whose score was read at minute 86. Its kickoff came from a listing read
(raw clock "06:30 ص" in clock_zone America/Los_Angeles) and the fixture's own page says 13:30Z, an hour earlier,
which puts that read 145 minutes after kickoff and 25 minutes after the page's own endDate. The score was right; the
clock under it was wrong. So the block now needs a kickoff the feed can defend (its own page, or two sources that
agree), and the rest report under kickoff_unverified - "I do not know" is not "in violation".

The same decision covers the empty row: a row with no status and no reason states nothing, so the gate now counts
and names those rows (row_without_status_or_note) instead of letting them pass. The reason itself is already written
by resolve_status on every statusless row (measured: 8 of 8 at 16:01Z, 7 of 7 at 16:10Z), so this patch adds the
counter, not a second writer.
"""
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts', 'feed_gate'))
import validate_feeds as V  # noqa: E402

NOW = dt.datetime(2026, 12, 9, 16, 30, tzinfo=dt.timezone.utc)


def row(**kw):
    r = {'match_key': '2026-12-09|14:30|ys:1868635|ys:102199', 'status': 'finished',
         'score_home': 1, 'score_away': 2, 'score_read_before_end': True, 'score_read_minutes': 86,
         'goals_state': 'recorded', 'kickoff_utc': '2026-12-09T14:30:00Z',
         'kickoff_source_kind': 'own_read', 'kickoff_source_agreement': 'single_source',
         'home_ar': 'الصباح', 'away_ar': 'الأهلي طرابلس', 'channel_ar': None, 'status_note': None}
    r.update(kw)
    return r


def res():
    return {'errors': [], 'warnings': [], 'metrics': {}, 'sets': {}}


def checks(out, name):
    return [e for e in out['errors'] if e['check'] == name]


class AReadTimeNeedsAClock(unittest.TestCase):
    def test_the_match_page_blocks(self):
        out = res()
        V.check_score_read(out, [(row()['match_key'], row())], {'now': NOW})
        self.assertEqual(len(checks(out, 'score_read_before_end_up')), 1)
        self.assertEqual(checks(out, 'score_read_before_end_up')[0]['count'], 1)

    def test_two_agreeing_sources_block(self):
        out = res()
        V.check_score_read(out, [('k', row(kickoff_source_kind='listing_read',
                                          kickoff_source_agreement='corroborated'))], {'now': NOW})
        self.assertEqual(len(checks(out, 'score_read_before_end_up')), 1)

    def test_a_listing_read_reports_and_does_not_block(self):
        out = res()
        V.check_score_read(out, [('k', row(kickoff_source_kind='listing_read',
                                          kickoff_source_agreement='single_source'))], {'now': NOW})
        self.assertEqual(checks(out, 'score_read_before_end_up'), [])
        self.assertEqual(len(checks(out, 'kickoff_unverified')), 1)
        self.assertEqual(checks(out, 'kickoff_unverified')[0]['count'], 1)
        self.assertIs(checks(out, 'kickoff_unverified')[0].get('blocking'), False)

    def test_the_report_names_the_row_and_the_kind_it_could_not_defend(self):
        # A count says something needs a look; the key says where. The parent asked for a named report, not a number.
        out = res()
        V.check_score_read(out, [('2026-12-09|14:30|ys:1868635|ys:102199',
                                  row(kickoff_source_kind='listing_read',
                                      kickoff_source_agreement='single_source'))], {'now': NOW})
        detail = checks(out, 'kickoff_unverified')[0]['detail']
        self.assertIn('2026-12-09|14:30|ys:1868635|ys:102199', detail)
        self.assertIn('listing_read', detail)

    def test_a_verified_row_and_an_unverified_row_do_not_add_up_to_a_block(self):
        out = res()
        V.check_score_read(out, [('a', row()), ('b', row(kickoff_source_kind='canon_fallback'))], {'now': NOW})
        self.assertEqual(checks(out, 'score_read_before_end_up')[0]['count'], 1)
        self.assertEqual(checks(out, 'kickoff_unverified')[0]['count'], 1)


class AnEmptyRowIsCounted(unittest.TestCase):
    def _center(self, rows):
        out = res()
        V.check_match_center(out, [(r['match_key'], r) for r in rows],
                             {'now': NOW, 'channels': [{}]})
        return out

    def test_a_row_with_no_status_and_no_reason_is_named(self):
        out = self._center([row(status=None, score_read_before_end=None, status_note=None)])
        entry = checks(out, 'row_without_status_or_note')[0]
        self.assertEqual(entry['count'], 1)
        # Counted and named: the reason carries the row's own key, not just a total.
        self.assertIn(row()['match_key'], entry['detail'])

    def test_a_row_that_names_its_unresolved_reason_is_not_counted(self):
        # The served file already writes this reason on every statusless row (resolve_status), so a row that has it
        # is not a defect and must not be counted as one.
        out = self._center([row(status=None, score_read_before_end=None, status_note=None,
                                status_unresolved='kickoff passed more than three hours ago and no result was read')])
        self.assertEqual(checks(out, 'row_without_status_or_note'), [])

    def test_a_row_that_names_its_reason_is_not_counted(self):
        out = self._center([row(status=None, score_read_before_end=None, status_note='لسه ما اتقراش')])
        self.assertEqual(checks(out, 'row_without_status_or_note'), [])

    def test_a_row_with_a_status_is_not_counted(self):
        out = self._center([row(status='finished')])
        self.assertEqual(checks(out, 'row_without_status_or_note'), [])


if __name__ == '__main__':
    unittest.main()
