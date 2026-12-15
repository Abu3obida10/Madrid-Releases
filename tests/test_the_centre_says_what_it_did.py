#!/usr/bin/env python3
"""The build's own account of what it did, judged against the file and against the live route.

Owner 2026-12-15 (parent 23:27 Cairo): the centre lane reported success for three hours while match_center.json
stood at 18:28:40Z, and the only trace was a red step at the end of the run with no reason in it. The reason is a
shape: a build that exits 0 and writes nothing is indistinguishable, in every counter this repo has, from a build
that had nothing to write.

scripts/the_centre_says_what_it_did.py holds the rule; these are its cases. The one that matters is the incident
itself - a build claiming `no_content_change` while the live route carries matches in play that the file still
calls not_started, and rows the file calls live that the live route has finished.
"""
import datetime as dt
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

_spec = importlib.util.spec_from_file_location(
    'says_what_it_did', os.path.join(ROOT, 'scripts', 'the_centre_says_what_it_did.py'))
G = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(G)

NOW = dt.datetime(2026, 12, 15, 21, 30, tzinfo=dt.timezone.utc)


def centre(rows, updated_at='2026-12-15T18:28:40Z'):
    return {'updated_at': updated_at, 'generated_utc': updated_at, 'matches': rows}


def record(outcome, at='2026-12-15T21:25:09Z', marker=None, changed=None, note=None):
    return {'at': at, 'outcome': outcome, 'marker': marker, 'changed': changed, 'note': note}


def live(key, status, read='2026-12-15T21:25:00Z'):
    return {'match_key': key, 'status': status, 'score': {'as_of': read}}


class TheBuildSaysWhatItDid(unittest.TestCase):
    def test_no_record_is_a_failure(self):
        ok, why = G.judge(None, centre([]), [], now=NOW)
        self.assertFalse(ok)
        self.assertIn('no outcome record', ' '.join(why))

    def test_a_stale_record_is_a_failure(self):
        ok, why = G.judge(record('wrote', at='2026-12-15T19:00:00Z', marker='2026-12-15T19:00:00Z',
                                 changed=True), centre([], updated_at='2026-12-15T19:00:00Z'), [], now=NOW)
        self.assertFalse(ok)
        self.assertIn('min old', ' '.join(why))

    def test_wrote_and_the_file_carries_that_marker_passes(self):
        ok, why = G.judge(record('wrote', marker='2026-12-15T21:25:09Z', changed=True),
                          centre([], updated_at='2026-12-15T21:25:09Z'), [], now=NOW)
        self.assertTrue(ok, why)

    def test_wrote_but_the_file_carries_another_marker_fails(self):
        ok, why = G.judge(record('wrote', marker='2026-12-15T21:25:09Z', changed=True),
                          centre([], updated_at='2026-12-15T18:28:40Z'), [], now=NOW)
        self.assertFalse(ok)
        self.assertIn('the file carries', ' '.join(why))

    def test_wrote_with_nothing_changed_fails(self):
        ok, why = G.judge(record('wrote', marker='2026-12-15T18:28:40Z', changed=False),
                          centre([], updated_at='2026-12-15T18:28:40Z'), [], now=NOW)
        self.assertFalse(ok)
        self.assertIn('nothing changed', ' '.join(why))

    def test_no_content_change_with_every_live_match_live_passes(self):
        rows = [{'match_key': 'k1', 'status': 'live'}]
        ok, why = G.judge(record('no_content_change'), centre(rows), [live('k1', 'live')], now=NOW)
        self.assertTrue(ok, why)

    def test_the_incident_fails_on_a_live_match_the_file_calls_not_started(self):
        rows = [{'match_key': 'k1', 'status': 'not_started'}]
        ok, why = G.judge(record('no_content_change'), centre(rows), [live('k1', 'live')], now=NOW)
        self.assertFalse(ok)
        self.assertIn('k1', ' '.join(why))

    def test_the_incident_fails_on_a_row_still_live_after_the_live_route_finished_it(self):
        rows = [{'match_key': 'k1', 'status': 'live'}]
        ok, why = G.judge(record('no_content_change'), centre(rows), [live('k1', 'finished')], now=NOW)
        self.assertFalse(ok)
        self.assertIn('still calls it live', ' '.join(why))

    def test_a_live_route_row_read_an_hour_ago_is_not_evidence(self):
        rows = [{'match_key': 'k1', 'status': 'not_started'}]
        ok, why = G.judge(record('no_content_change'), centre(rows),
                          [live('k1', 'live', read='2026-12-15T20:00:00Z')], now=NOW)
        self.assertTrue(ok, why)

    def test_a_refusal_fails_and_names_its_note(self):
        ok, why = G.judge(record('refused_older_read', note='three rows would publish an older read'),
                          centre([]), [], now=NOW)
        self.assertFalse(ok)
        self.assertIn('three rows would publish an older read', ' '.join(why))

    def test_an_unknown_outcome_fails_rather_than_passing_quietly(self):
        ok, why = G.judge(record('something_new'), centre([]), [], now=NOW)
        self.assertFalse(ok)
        self.assertIn('not one this guard knows', ' '.join(why))


if __name__ == '__main__':
    unittest.main()
