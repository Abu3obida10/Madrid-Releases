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


class TheQueueSaysWhatItWasBuiltFrom(unittest.TestCase):
    """Owner 2026-12-15: the queue carried its own `generated_at` and nothing about the file it was derived from, so a
    list rebuilt this second from a thirteen-hour-old feed read as a fresh list - the same lie as a serve clock standing
    in for a read clock."""

    def test_the_queue_records_the_feed_it_was_built_from(self):
        f = feed(row("2026-12-17|15:00|ys:1|ys:2", "2026-12-17T15:00:00Z"))
        f["generated_utc"] = "2026-12-15T12:39:33Z"
        doc = Q.build(f, NOW)
        self.assertEqual({"file": "match_channels.json", "generated_utc": "2026-12-15T12:39:33Z"},
                         doc["built_from"])

    def test_a_feed_with_no_stamp_is_null_not_this_run(self):
        f = feed(row("2026-12-17|15:00|ys:1|ys:2", "2026-12-17T15:00:00Z"))
        f.pop("generated_utc", None)
        doc = Q.build(f, NOW)
        self.assertIsNone(doc["built_from"]["generated_utc"],
                          "a queue must not stamp its own clock on a feed that carries none")


class TheQueueIsPublishedWithoutTheChannelsGates(unittest.TestCase):
    """Owner 2026-12-15 (parent): the rebuild lived inside refresh-channels-30.yml, whose step 8 commits it - and step 8
    is skipped because step 7 "Channel id gate" fails. Measured 12:48Z: the queue was 13.3 h old while the feed it is
    derived from was 0.2 h old. A list that is rebuilt and dropped every run is not a list."""

    WF = os.path.join(ROOT, '.github', 'workflows', 'kickoff-queue.yml')

    def test_the_standalone_lane_rebuilds_and_commits_the_queue(self):
        self.assertTrue(os.path.exists(self.WF), 'no lane publishes the queue on its own')
        bodies = [s['run'] or '' for s in W.steps(self.WF)]
        commands = [ln for b in bodies for ln in W.command_lines(b)]
        self.assertTrue(any('kickoff_reread_queue.py --write' in ln for ln in commands),
                        'the lane never rebuilds the queue')
        self.assertTrue(any(ln.strip().startswith('git add') and 'data/kickoff_reread_queue.json' in ln
                            for ln in commands),
                        'the lane rebuilds the queue but never stages that one file')
        self.assertTrue(any('git push' in ln for ln in commands), 'the lane never pushes')

    def test_the_lane_owns_one_file_and_depends_on_no_other_job(self):
        text = open(self.WF, encoding='utf-8').read()
        self.assertNotIn('needs:', text, 'a dependency is what froze the queue in the first place')
        self.assertEqual(1, text.count('\njobs:'), 'one job')
        self.assertNotIn('match_channels.json --write', text, 'this lane must not rewrite the feed it reads')

    def test_the_lane_runs_at_least_hourly(self):
        text = open(self.WF, encoding='utf-8').read()
        cron = next((ln.split("'")[1] for ln in text.splitlines() if 'cron:' in ln), None)
        self.assertIsNotNone(cron, 'no schedule')
        minute, hour = cron.split()[:2]
        self.assertNotEqual('*', minute, 'a bare * minute field fires every minute')
        self.assertEqual('*', hour, 'the queue must be rebuilt at least once an hour')
