"""A page that said "no referee" is read once more when its kickoff is two to six hours away.

Owner 2026-12-13 (parent): the only re-read a page got was on its own two-day stamp, and the one rule that read it
again did so after kickoff - too late, because a referee is announced before the match. Of the seven fixtures inside
the 72-hour window with no referee that day, five had had their page read and the page named nobody, with reads three
to thirty-seven hours old.
"""
import datetime as dt
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import read_ys_match_pages as r  # noqa: E402

NOW = dt.datetime(2026, 12, 13, 12, 0, 0)


def row(**kw):
    rec = {'match_key': 'k', 'kickoff_utc': '2026-12-13T16:00:00Z', 'followed': True,
           'referee_source_absent': 'page_has_no_referee',
           'source_url': 'https://www.ysscores.com/ar/match/777/x'}
    rec.update(kw)
    return rec


class RereadTest(unittest.TestCase):
    def test_a_fixture_four_hours_out_is_due(self):
        got = r.referee_rereads({'777': {'read_at_utc': '2026-12-13T09:00:00Z'}}, [row()], NOW)
        self.assertEqual(list(got), ['777'])

    def test_a_fixture_ten_hours_out_is_not_due(self):
        got = r.referee_rereads({'777': {}}, [row(kickoff_utc='2026-12-13T22:00:00Z',
                                                 source_url='https://www.ysscores.com/ar/match/777/x')], NOW)
        self.assertEqual(got, {})

    def test_a_fixture_one_hour_out_is_not_due(self):
        got = r.referee_rereads({'777': {}}, [row(kickoff_utc='2026-12-13T13:00:00Z',
                                                 source_url='https://www.ysscores.com/ar/match/777/x')], NOW)
        self.assertEqual(got, {})

    def test_a_row_that_has_a_referee_is_not_due(self):
        got = r.referee_rereads({'777': {}}, [row(referee_ar='أحمد علي')], NOW)
        self.assertEqual(got, {})

    def test_a_page_already_reread_in_the_window_is_not_asked_again(self):
        got = r.referee_rereads({'777': {'referee_reread_before_kickoff': '2026-12-13T11:00:00Z'}}, [row()], NOW)
        self.assertEqual(got, {})

    def test_a_row_with_no_url_is_found_by_the_fixture_the_page_was_read_for(self):
        got = r.referee_rereads({'555': {'for_match_key': 'k'}}, [row(source_url=None)], NOW)
        self.assertEqual(list(got), ['555'])

    def test_a_page_that_never_answered_no_referee_is_not_due(self):
        got = r.referee_rereads({'777': {}}, [row(referee_source_absent='no_page_read')], NOW)
        self.assertEqual(got, {})


if __name__ == '__main__':
    unittest.main()
