"""An old file is not a dead producer.

Owner 2026-12-08 (parent): "it should only speak when there is positive evidence the producer should have written
and did not - a run that happened and produced nothing, a row that says live, a lane that fired and failed. A file
that is simply old, with no evidence anything should have changed it, says nothing."

A content stamp is not a heartbeat. The centre's `updated_at` only moves when its bytes change, so a quiet night
leaves a correct file that looks hours old. The old check warned on age alone, which on a quiet night is simply
wrong, and a warning that is wrong every quiet night is a warning nobody reads. That is worse than no warning,
because it looks like coverage.

The evidence this gate can actually see is in the file: a row that says a fixture is in play, and the producer's own
poll clock when it declares one and does not declare itself paused. Both are named in the message. What it cannot
see - a lane that fired and failed - is said out loud rather than guessed at.
"""
import datetime as dt
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
from feed_gate import validate_feeds as V  # noqa: E402

NOW = dt.datetime(2026, 12, 8, 5, 0, 0, tzinfo=dt.timezone.utc)
ALLOWANCE = 120
SPEC = {'in_play': ('LIVE', 'HT')}


def evidence(doc, rows=(), spec=SPEC, allowance=ALLOWANCE, now=NOW):
    return V.stale_evidence(doc, list(rows), spec, now, allowance)


class TheEvidenceThatAProducerShouldHaveWritten(unittest.TestCase):
    def test_an_old_file_with_nothing_to_say_about_itself_says_nothing(self):
        self.assertIsNone(evidence({'updated_at': '2026-12-08T01:00:00Z'}))

    def test_a_row_in_play_is_evidence_and_is_named(self):
        rows = [('2026-12-08|20:00|ys:1|ys:2', {'status': 'LIVE'}),
                ('2026-12-08|21:00|ys:3|ys:4', {'status': 'HT'}),
                ('2026-12-07|18:00|ys:5|ys:6', {'status': 'FT'})]
        why = evidence({'updated_at': '2026-12-08T01:00:00Z'}, rows)
        self.assertIn('2 row(s) say a fixture is in play', why)
        self.assertIn('2026-12-08|20:00|ys:1|ys:2', why)

    def test_a_finished_row_is_not_evidence(self):
        rows = [('k', {'status': 'FT'})]
        self.assertIsNone(evidence({'updated_at': '2026-12-08T01:00:00Z'}, rows))

    def test_its_own_poll_clock_that_stopped_is_evidence(self):
        why = evidence({'updated_at': '2026-12-08T01:00:00Z', 'paused': False,
                        'last_poll_utc': '2026-12-08T01:30:00Z'})
        self.assertIn('last_poll_utc', why)
        self.assertIn('2026-12-08T01:30:00Z', why)

    def test_a_paused_producer_is_not_a_dead_one(self):
        self.assertIsNone(evidence({'updated_at': '2026-12-08T01:00:00Z', 'paused': True,
                                    'last_poll_utc': '2026-12-08T01:30:00Z'}))

    def test_a_poll_clock_that_is_inside_the_allowance_is_not_evidence(self):
        self.assertIsNone(evidence({'updated_at': '2026-12-08T01:00:00Z',
                                    'last_poll_utc': '2026-12-08T04:30:00Z'}))

    def test_evidence_is_a_warning_and_never_blocks_the_publish(self):
        self.assertFalse(V.is_blocking('stale'))


def gate(tmp):
    health = os.path.join(tmp, 'health', 'health.json')
    V.main(['--dir', tmp, '--health', health,
            '--baseline', os.path.join(tmp, 'health', 'baseline.json'),
            '--history', os.path.join(tmp, 'health', 'history.json'), '--no-http', '--quiet'])
    with open(health, encoding='utf-8') as fh:
        return json.load(fh)


def warnings_of(health, name):
    return {w['check']: w for w in health['files'][name]['warnings']}


class ThroughTheGate(unittest.TestCase):
    def test_a_quiet_centre_is_old_and_says_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, 'health'))
            with open(os.path.join(tmp, 'match_center.json'), 'w', encoding='utf-8') as fh:
                json.dump({'schema': 'match_center/1', 'updated_at': '2026-12-07T20:00:00Z', 'matches': [
                    {'match_key': '2026-12-08|20:00|ys:8654|ys:8549', 'date': '2026-12-08',
                     'kickoff_utc': '2026-12-09T18:00:00Z', 'competition_ar': 'الدوري المصري',
                     'home_ar': 'الأهلي', 'away_ar': 'الزمالك', 'status': 'not_started'}]},
                    fh, ensure_ascii=False)
            health = gate(tmp)
            got = warnings_of(health, 'match_center.json')
            self.assertNotIn('stale', got)
            self.assertIn('age_minutes', health['files']['match_center.json'])
            self.assertIn('age_unproven', health['files']['match_center.json'])

    def test_a_live_ticks_file_with_a_row_in_play_and_an_old_stamp_warns_with_its_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, 'health'))
            with open(os.path.join(tmp, 'live_ticks.json'), 'w', encoding='utf-8') as fh:
                json.dump({'schema': 'live_ticks/1', 'updated_at': '2026-12-08T01:00:00Z',
                           'matches': [{'match_key': '2026-12-08|20:00|ys:1|ys:2', 'status': 'LIVE',
                                        'home_goals': 1, 'away_goals': 0, 'minute': 55}]},
                          fh, ensure_ascii=False)
            health = gate(tmp)
            got = warnings_of(health, 'live_ticks.json')
            self.assertIn('stale', got)
            self.assertIn('in play', got['stale']['detail'])
            self.assertIn('2026-12-08|20:00|ys:1|ys:2', got['stale']['detail'])

    def test_a_paused_live_ticks_file_that_is_old_does_not_warn(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, 'health'))
            with open(os.path.join(tmp, 'live_ticks.json'), 'w', encoding='utf-8') as fh:
                json.dump({'schema': 'live_ticks/1', 'updated_at': '2026-12-08T01:00:00Z', 'paused': True,
                           'last_poll_utc': '2026-12-08T01:00:00Z',
                           'matches': [{'match_key': '2026-12-08|20:00|ys:1|ys:2', 'status': 'FT',
                                        'home_goals': 1, 'away_goals': 0}]},
                          fh, ensure_ascii=False)
            health = gate(tmp)
            self.assertNotIn('stale', warnings_of(health, 'live_ticks.json'))


if __name__ == '__main__':
    unittest.main()
