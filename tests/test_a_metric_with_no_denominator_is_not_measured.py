"""A metric with no denominator is not measured, and that is not the same as unchanged.

The regression comparison printed `status_stale 0.0% -> 0.0%` and counted it as a regression. The fallback behind that
line borrowed the FILE's record count as the metric's denominator, which `_measured`'s own docstring says never to do,
so three metrics that measured nothing were counted as three regressions: `status_stale` and `score_read_before_end`
had no denominator in the baseline, and `finished_without_clock` had none on either side. The list read 14 where 11
were measured, and a reader who counts it cannot tell the eleven defects from the three holes.

So the comparison stops at the denominator: unknown on either side means `metric_not_measured`, printed with the metric
name and the rows it does know, and it does not enter the regression list. A metric nobody measured is not a metric
that held.

Measured on the served tree: regressions 14 -> 11, and nine metrics named as not measured - two in match_center.json
and seven in live_ticks.json, whose counters carry no denominator at all.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for p in (os.path.join(ROOT, 'scripts'), os.path.join(ROOT, 'scripts', 'feed_gate')):
    if p not in sys.path:
        sys.path.insert(0, p)

try:
    from feed_gate import validate_feeds as V
except ImportError:                                                       # the gate is importable flat too
    import validate_feeds as V                                            # noqa: E402

ROWS = 338


def res_with(metric):
    return {"records": ROWS, "content_records": ROWS, "complete_ratio": 0.9,
            "metrics": {"the_metric": metric}, "fields": {}, "sets": {"rows": []}}


def base_with(metric):
    return {"coverage_rows": ROWS, "complete_ratio": 0.9, "metrics": {"the_metric": metric},
            "fields": {}, "sets": {"rows": []}}


def compare(base_metric, now_metric):
    out = V.check_regression(res_with(now_metric), base_with(base_metric), 0.03, 0.05, 5)
    return ([r["check"] for r in out["regressions"]], [r["check"] for r in out["reports"]])


class NoDenominatorIsNotZero(unittest.TestCase):

    def test_a_baseline_with_no_denominator_is_not_measured(self):
        regressions, reports = compare({"ratio": 0.0}, {"ratio": 0.0, "total": ROWS, "count": 0})
        self.assertEqual([], regressions)
        self.assertEqual(['metric_not_measured'], reports)

    def test_no_denominator_on_either_side_is_not_measured(self):
        regressions, reports = compare({"ratio": 0.0}, {"ratio": 0.0})
        self.assertEqual([], regressions)
        self.assertEqual(['metric_not_measured'], reports)

    def test_the_notice_names_the_metric_and_says_not_measured(self):
        out = V.check_regression(res_with({"ratio": 0.0, "total": ROWS, "count": 0}),
                                 base_with({"ratio": 0.0}), 0.03, 0.05, 5)
        detail = [r for r in out["reports"] if r["check"] == "metric_not_measured"][0]["detail"]
        self.assertIn("the_metric", detail)
        self.assertIn("not measured", detail)

    def test_a_metric_that_held_with_both_denominators_is_silent(self):
        regressions, reports = compare({"ratio": 0.0, "total": ROWS, "count": 0},
                                       {"ratio": 0.0, "total": ROWS, "count": 0})
        self.assertEqual([], regressions)
        self.assertNotIn('metric_not_measured', reports)

    def test_a_metric_that_really_fell_still_fails(self):
        # 20 records carried the defect in the baseline, 30 do now: measured on both sides, and it is a loss.
        regressions, reports = compare({"ratio": 0.0592, "total": ROWS, "count": 20},
                                       {"ratio": 0.0888, "total": ROWS, "count": 30})
        self.assertEqual(['metric_worse'], regressions)
        self.assertNotIn('metric_not_measured', reports)

    def test_not_measured_is_not_a_blocking_check(self):
        self.assertFalse(V.is_blocking('metric_not_measured'))
        self.assertIn('metric_not_measured', V.REPORTING_CHECKS)


if __name__ == '__main__':
    unittest.main()
