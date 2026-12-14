"""A fixture eighteen days out is read again before it is two days out.

Owner 2026-12-07: four round-13 fixtures sat at exactly 15:00Z for eighteen days because nothing re-read a time
that far out. The queue decides which fixtures are overdue and by when; it never writes a time.
"""
import datetime as dt
import os
import shutil
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import workflow_steps as W  # noqa: E402
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import kickoff_reread_queue as Q  # noqa: E402

NOW = dt.datetime(2026, 12, 7, 10, 0, tzinfo=dt.timezone.utc)


def row(key, ko, state="single_source", count=1, source="one listing"):
    return {"match_key": key, "date": ko[:10], "kickoff_utc": ko, "home_name_ar": "أ", "away_name_ar": "ب",
            "competition": "دوري", "kickoff_state": state, "kickoff_source_count": count,
            "kickoff_source": source}


def feed(*rows):
    return {"matches": list(rows)}


class Queue(unittest.TestCase):
    def test_a_corroborated_row_is_not_queued(self):
        f = feed(row("2026-12-20|15:00|ys:1|ys:2", "2026-12-20T15:00:00Z", "corroborated", 2))
        self.assertEqual(Q.build(f, NOW)["counts"]["rows"], 0)

    def test_a_single_source_row_is_queued_with_its_deadline(self):
        f = feed(row("2026-12-17|15:00|ys:1|ys:2", "2026-12-17T15:00:00Z"))
        doc = Q.build(f, NOW)
        self.assertEqual(doc["counts"]["rows"], 1)
        r = doc["rows"][0]
        self.assertEqual(r["read_by_utc"], "2026-12-15T15:00:00Z")
        self.assertEqual(r["why"], "1 source on the time")

    def test_a_time_with_no_source_is_queued(self):
        f = feed(row("2026-12-17|15:00|ys:1|ys:2", "2026-12-17T15:00:00Z", None, 0, None))
        doc = Q.build(f, NOW)
        self.assertEqual(doc["counts"]["rows"], 1)
        self.assertEqual(doc["rows"][0]["why"], "no source recorded for the time")

    def test_the_window_edges(self):
        """Pipeline parent 2026-12-10 (0227): the row inside 48h is queued now, marked published - read, not applied.
        Before this it was dropped here, so a match kicking off today was never read at all."""
        f = feed(row("2026-12-08|15:00|ys:1|ys:2", "2026-12-08T15:00:00Z"),      # 1 day out: inside the window
                 row("2026-12-09|15:00|ys:3|ys:4", "2026-12-09T15:00:00Z"),      # 2 days out: the floor
                 row("2026-12-25|09:00|ys:5|ys:6", "2026-12-25T09:00:00Z"),      # inside the 18-day ceiling
                 row("2026-12-26|15:00|ys:7|ys:8", "2026-12-26T15:00:00Z"),      # 19 days out: too far
                 row("2026-12-06|15:00|ys:9|ys:10", "2026-12-06T15:00:00Z"))     # already kicked off
        rows = {r["match_key"]: r for r in Q.build(f, NOW)["rows"]}
        self.assertEqual(rows["2026-12-08|15:00|ys:1|ys:2"]["window"], "published")
        self.assertEqual(rows["2026-12-09|15:00|ys:3|ys:4"]["window"], "ahead")
        self.assertIn("2026-12-25|09:00|ys:5|ys:6", rows)
        self.assertNotIn("2026-12-26|15:00|ys:7|ys:8", rows)
        self.assertNotIn("2026-12-06|15:00|ys:9|ys:10", rows, "a fixture that has kicked off has no page to read")

    def test_the_soonest_deadline_comes_first(self):
        f = feed(row("2026-12-20|15:00|ys:9|ys:9", "2026-12-20T15:00:00Z"),
                 row("2026-12-11|15:00|ys:1|ys:2", "2026-12-11T15:00:00Z"),
                 row("2026-12-11|18:00|ys:3|ys:4", "2026-12-11T18:00:00Z"))
        got = [(r["read_by_utc"], r["match_key"]) for r in Q.build(f, NOW)["rows"]]
        self.assertEqual(got, sorted(got))

    def test_a_row_with_a_state_but_one_source_is_still_queued(self):
        f = feed(row("2026-12-17|15:00|ys:1|ys:2", "2026-12-17T15:00:00Z", "corroborated", 1))
        self.assertEqual(Q.build(f, NOW)["counts"]["rows"], 1)


if __name__ == "__main__":
    unittest.main()


class TheLaneRunsIt(unittest.TestCase):
    """A queue nobody rebuilds is a file that describes a tree that no longer exists.

    Owner 2026-12-07: the queue was written and never called, so it would have described the fixtures as they were the
    day it was written. It runs in the channels lane, which owns match_channels.json, and its output is committed with
    the file it was derived from - on the first pass and on the rebuild after a lost push race.
    """

    def test_the_channels_lane_rebuilds_and_stages_the_queue(self):
        wf = os.path.join(ROOT, '.github', 'workflows', 'refresh-channels-live.yml')
        bodies = [s['run'] or '' for s in W.steps(wf)]
        commands = [ln for b in bodies for ln in W.command_lines(b)]
        self.assertTrue([1 for ln in commands if 'kickoff_reread_queue.py --write' in ln],
                        'no step runs the queue builder at all')
        self.assertTrue([1 for ln in commands if 'data/kickoff_reread_queue.json' in ln],
                        'the queue is rebuilt but never staged, so it never reaches the repo')
        # the rebuild loop after a lost push race must regenerate it too, not carry a stale copy across the checkout.
        # The old test split the whole file on the loop header, so any later line in the file satisfied it; this reads
        # the one step that has the loop and looks only inside it.
        body = next(b for b in bodies if 'for i in' in b and 'kickoff_reread_queue.py' in b)
        lines = W.command_lines(body)
        loop = next(i for i, ln in enumerate(lines) if ln.strip().startswith('for i in'))
        inside = lines[loop:]
        self.assertTrue(any('kickoff_reread_queue.py --write' in ln for ln in inside),
                        'the retry loop never rebuilds the queue')
        self.assertTrue(any('data/kickoff_reread_queue.json' in ln for ln in inside),
                        'the retry loop never stages the queue')


class TheQueueSaysWhetherARowWasRead(unittest.TestCase):
    """Owner 2026-12-12 (parent): the queue carried the deadline a row had to be read by and never whether it was
    read, so "no read was recorded" and "no read happened" looked the same - and they did, for two days, while 29
    rows sat past their deadline. `read_by_utc` is the deadline, not a reading."""

    def test_the_deadline_is_not_a_reading(self):
        rows = [{'match_key': 'k1', 'read_by_utc': '2026-12-10T15:00:00Z', 'read_at': None}]
        Q._join_reads(rows, path='/nonexistent/worker.json')
        self.assertIsNone(rows[0]['read_at'])

    def test_a_row_the_worker_read_carries_the_moment_and_the_outcome(self):
        import json, tempfile
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        p = os.path.join(d, 'w.json')
        json.dump({'reads': {'k1': {'at': '2026-12-12T14:00:40Z', 'by': 'ys_day',
                                    'outcome': 'corrected', 'why': 'replaced_by_newer_read'}}},
                  open(p, 'w'))
        rows = [{'match_key': 'k1', 'read_at': None, 'read_by': None, 'outcome': None, 'read_why': None},
                {'match_key': 'k2', 'read_at': None, 'read_by': None, 'outcome': None, 'read_why': None}]
        self.assertEqual(1, Q._join_reads(rows, path=p))
        self.assertEqual('2026-12-12T14:00:40Z', rows[0]['read_at'])
        self.assertEqual('ys_day', rows[0]['read_by'])
        self.assertEqual('corrected', rows[0]['outcome'])
        self.assertEqual('replaced_by_newer_read', rows[0]['read_why'])
        self.assertIsNone(rows[1]['read_at'])
