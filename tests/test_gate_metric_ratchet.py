"""A defect counter's target is zero, and the number the baseline accepts only ever falls.

Owner 2026-12-09 (parent, 16:01): "الأساس ينزل تلقائيًا لما رقم عيب يتحسن، وما يطلعش أبدًا من غيري." A baseline frozen at
the number a defect had the day it was written cannot catch a return to that number: 10 falls to 2, nobody moves the
reference, 2 climbs back to 10 and every run is green. The comparison the gate already had works on the count of fine
records with a tolerance of one, so it cannot see that; these ask the defect counters directly.

The other half is the sentence the gate printed about a metric with no baseline entry: it promised that "a green run
re-baselines", and nothing re-baselines on green. The baseline moves only when someone dispatches the gate with
`rebaseline: true`, so the date in the message is read from the baseline file itself.
"""
import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'feed_gate'))
import validate_feeds as V  # noqa: E402


# 2026-12-17 (parent 16:41 EET): this was one 2026-12-08 stamp written out four times. The test writes a baseline
# and reads the same value back, so the day carries no meaning - it only has to be a stamp in the shape the guard
# writes. It is the moment of the run now, so the file is not a fixture that describes last week.
ACCEPTED_AT = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def result(metrics, records=10):
    return {"status": "ok", "records": records, "complete": records, "complete_ratio": 1.0,
            "partial": 0, "empty": 0, "errors": [], "warnings": [],
            "metrics": {m: {"count": c, "ratio": c / float(records or 1), "detail": "d", "rows": []}
                        for m, c in metrics.items()},
            "sets": {}}


def baseline(metrics, records=10):
    return {"records": records, "complete_ratio": 1.0,
            "metrics": {m: {"count": c, "ratio": c / float(records or 1)} for m, c in metrics.items()},
            "sets": {}}


def verdict(now_metrics, base_metrics, records=10):
    return V.check_regression(result(now_metrics, records), baseline(base_metrics, records), 0.0, 0.0, 0)


class TheRatchet(unittest.TestCase):

    def test_a_defect_that_falls_lowers_the_accepted_number(self):
        v = verdict({"stale_flag_lies": 2}, {"stale_flag_lies": 10})
        self.assertEqual(v["ratchet"], {"stale_flag_lies": 2})
        self.assertEqual([r["check"] for r in v["regressions"]], [])
        self.assertIn("metric_ratcheted", [r["check"] for r in v["reports"]])

    def test_a_defect_that_rises_above_the_accepted_number_fails(self):
        v = verdict({"stale_flag_lies": 12}, {"stale_flag_lies": 10})
        self.assertEqual(v["ratchet"], {})
        above = [r for r in v["regressions"] if r["check"] == "metric_above_target"]
        self.assertEqual(len(above), 1)
        self.assertIn("10 -> 12", above[0]["detail"])

    def test_a_defect_that_holds_does_neither(self):
        v = verdict({"stale_flag_lies": 10}, {"stale_flag_lies": 10})
        self.assertEqual(v["ratchet"], {})
        self.assertEqual([r for r in v["regressions"] if r["check"] == "metric_above_target"], [])

    def test_the_rise_is_caught_even_when_the_fine_count_tolerance_would_hide_it(self):
        # one record more, one defect more: the fine count is unchanged, which the tolerance reads as noise
        v = verdict({"finished_but_not_over": 3}, {"finished_but_not_over": 2}, records=11)
        self.assertEqual([r["check"] for r in v["regressions"]], ["metric_above_target"])

    def test_a_metric_that_is_not_a_defect_counter_is_left_to_the_old_comparison(self):
        v = verdict({"venue_subfield_missing": 0}, {"venue_subfield_missing": 273})
        self.assertEqual(v["ratchet"], {})
        self.assertEqual([r for r in v["regressions"] if r["check"] == "metric_above_target"], [])

    def test_every_counter_named_a_defect_is_asked(self):
        for m in sorted(V.DEFECT_METRICS):
            v = verdict({m: 1}, {m: 0})
            self.assertEqual([r["check"] for r in v["regressions"]], ["metric_above_target"], m)


class TheDateInTheMessage(unittest.TestCase):

    def test_the_accepted_date_is_read_from_the_baseline_file(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        path = os.path.join(root, 'baseline.json')
        with open(path, 'w', encoding='utf8') as fh:
            json.dump({"schema": 1, "accepted_at": ACCEPTED_AT, "files": {}}, fh)
        before = V.BASELINE_PATH
        try:
            V.BASELINE_PATH = path
            self.assertEqual(V.baseline_accepted_at(), ACCEPTED_AT)
        finally:
            V.BASELINE_PATH = before

    def test_a_baseline_that_is_not_there_says_unknown_and_invents_nothing(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        before = V.BASELINE_PATH
        try:
            V.BASELINE_PATH = os.path.join(root, 'absent.json')
            self.assertEqual(V.baseline_accepted_at(), "unknown")
        finally:
            V.BASELINE_PATH = before


class TheStaleCounterSaysWhenItWasNotComputed(unittest.TestCase):

    SPEC = {"stale_field": "stale", "not_finished_texts": ("suspended",), "finished_status": "FT",
            "disputed_score_values": ("disputed",)}

    def _run(self, rows):
        res = {"metrics": {}, "errors": [], "warnings": [], "reports": []}
        V.check_stale_flag_honesty(res, rows, self.SPEC, {})
        return res

    def test_the_not_computed_counter_is_gone_and_the_honesty_counter_stays(self):
        """Owner 2026-12-09 (parent, 17:04): removed after the number was measured, not after it was argued about.

        On the served live_ticks.json it read 217 of 217 rows, ratio 1.0, because the worker that is actually
        deployed writes no `stale_reason` at all: the counter was measuring the absence of a field, not staleness,
        and a counter that reads 100% on every row cannot fall. `stale_flag_lies` is the counter that asks the claim
        itself and it stays.
        """
        rows = [("k1", {"status": "FT", "status_text": "Ended", "stale": False}),
                ("k2", {"status": "FT", "status_text": "Suspended", "stale": False})]
        res = self._run(rows)
        self.assertNotIn("stale_not_computed", res["metrics"])
        self.assertEqual(res["metrics"]["stale_flag_lies"]["count"], 1)


class TheRatchetWrite(unittest.TestCase):
    """The write path, not the verdict.

    Owner 2026-12-09 (parent, 17:00): a code path that only runs on a rare branch needs a test that drives the
    branch itself. `check_regression` was covered; nothing called the code that moves the number into the baseline,
    so a NameError in it survived until a defect counter actually fell on the runner, took the gate down for
    fifteen runs and froze the published verdict at 14:11:27Z.
    """

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.path = os.path.join(self.dir, "baseline.json")
        self.doc = {"accepted_at": ACCEPTED_AT, "accepted_commit": "ccd658c526",
                    "files": {"match_scorers.json": {"metrics": {
                        "final_score_missing": {"count": 30, "ratio": 0.0761},
                        "scorers_awaiting_parse": {"count": 8, "ratio": 0.0203}}}}}
        with open(self.path, "w", encoding="utf-8") as fh:
            json.dump(self.doc, fh)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_the_moved_number_and_the_stamp_land_in_the_file(self):
        moved = V.apply_ratchet(self.doc, "match_scorers.json", {"final_score_missing": 1}, self.path)
        self.assertEqual(moved, ["final_score_missing"])
        on_disk = json.load(open(self.path))
        self.assertEqual(on_disk["files"]["match_scorers.json"]["metrics"]["final_score_missing"]["count"], 1)
        self.assertRegex(on_disk["ratcheted_at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertEqual(on_disk["accepted_at"], ACCEPTED_AT)
        self.assertEqual(on_disk["accepted_commit"], "ccd658c526")

    def test_the_stamp_is_the_clock_and_not_the_health_document(self):
        import datetime as dt
        before = dt.datetime.now(dt.timezone.utc).replace(microsecond=0) - dt.timedelta(seconds=2)
        V.apply_ratchet(self.doc, "match_scorers.json", {"final_score_missing": 1}, self.path)
        stamp = dt.datetime.strptime(json.load(open(self.path))["ratcheted_at"],
                                     "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
        self.assertGreaterEqual(stamp, before)
        self.assertLessEqual(stamp, before + dt.timedelta(seconds=120))

    def test_a_higher_number_is_ignored_and_nothing_is_written(self):
        mtime = os.path.getmtime(self.path)
        moved = V.apply_ratchet(self.doc, "match_scorers.json", {"final_score_missing": 40}, self.path)
        self.assertEqual(moved, [])
        self.assertEqual(os.path.getmtime(self.path), mtime)
        self.assertNotIn("ratcheted_at", json.load(open(self.path)))

    def test_a_counter_the_baseline_does_not_carry_moves_nothing(self):
        moved = V.apply_ratchet(self.doc, "match_scorers.json", {"venue_subfield_missing": 0}, self.path)
        self.assertEqual(moved, [])
        self.assertNotIn("ratcheted_at", json.load(open(self.path)))


if __name__ == '__main__':
    unittest.main()


class TheBaselineSaysWhatIsATarget(unittest.TestCase):

    def test_a_zero_target_counter_carries_its_target_and_a_normal_one_does_not(self):
        files = {"live_ticks.json": {"metrics": {"stale_flag_lies": {"count": 10},
                                                 "in_play_rows": {"count": 3}}},
                 "match_details/index.json": {"metrics": {"venue_subfield_missing": {"count": 273}}},
                 "match_scorers.json": {"metrics": {"final_score_missing_before_kickoff": {"count": 28},
                                                    "final_score_missing": {"count": 1}}}}
        marked = V.mark_targets(files)
        self.assertEqual(marked, ["final_score_missing", "stale_flag_lies", "venue_subfield_missing"])
        self.assertEqual(files["live_ticks.json"]["metrics"]["stale_flag_lies"]["target"], 0)
        self.assertNotIn("target", files["live_ticks.json"]["metrics"]["in_play_rows"])
        # a counter that cannot be zero while fixtures are ahead is not a defect target
        self.assertNotIn("target", files["match_scorers.json"]["metrics"]["final_score_missing_before_kickoff"])
        # the defect sibling is in DEFECT_METRICS, so it is marked by the same call
        self.assertEqual(files["match_scorers.json"]["metrics"]["final_score_missing"]["target"], 0)

    def test_the_count_is_left_alone_so_the_ratchet_still_reads_it(self):
        files = {"f.json": {"metrics": {"stale_flag_lies": {"count": 10}}}}
        V.mark_targets(files)
        self.assertEqual(files["f.json"]["metrics"]["stale_flag_lies"]["count"], 10)
