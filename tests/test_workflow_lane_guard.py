"""What workflow_lane_guard.py must say about a lane, and the shape it was written for.

The defect: `live_news.json` had not been written since 2026-12-06T15:47:41Z while the workflow that writes it sat
in the repo with a build step, a push step and `total_count: 0`, because its `schedule:` block was commented out.
Nothing in the repo asked whether a lane had ever fired. These tests pin the two halves of that: a commented cron is
not a live one, and a lane that promises a clock and never fires is a failure while a lane paused after it worked is
a decision this guard reports and does not overrule.
"""
import datetime as dt
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import workflow_lane_guard as G

NOW = dt.datetime(2026, 12, 11, 9, 0, tzinfo=dt.timezone.utc)


def hours_ago(hours):
    return NOW - dt.timedelta(hours=hours)


SCHEDULED = """name: x
on:
  schedule:
    - cron: '*/30 * * * *'
  workflow_dispatch:
jobs: {}
"""

COMMENTED = """name: x
# 2026-12-06: PAUSED. To bring it back, restore the cron line below.
on:
  # the schedule was commented out, so the workflow's total run count was 0
  #    - cron: '*/30 * * * *'
  workflow_dispatch:
jobs: {}
"""

PUSH_ONLY = """name: x
on:
  push:
    branches: [main]
  workflow_dispatch:
jobs: {}
"""

DISPATCH_ONLY = """name: x
# Manual only, and it stays manual.
on:
  workflow_dispatch:
jobs: {}
"""

PROSE = """name: x
# Why a workflow and not a sandbox cron: the stats lane died with the 2026-12-05 outage.
on:
  workflow_dispatch:
jobs: {}
"""


class ParseTests(unittest.TestCase):
    def test_commented_cron_is_counted_as_withdrawn_not_live(self):
        parsed = G.parse_workflow(COMMENTED)
        self.assertEqual([], parsed['live_crons'])
        self.assertEqual(['*/30 * * * *'], parsed['paused_crons'])
        self.assertIn('workflow_dispatch', parsed['triggers'])

    def test_a_sentence_about_a_cron_is_not_a_paused_cron(self):
        # the first version matched the word "cron:" anywhere in a comment and reported refresh-player-stats as
        # paused for a reason it never had. A cron value is five or six fields of digits, stars and steps.
        parsed = G.parse_workflow(PROSE)
        self.assertEqual([], parsed['paused_crons'])
        self.assertEqual([], parsed['live_crons'])

    def test_live_cron_is_read_from_the_real_line(self):
        self.assertEqual(['*/30 * * * *'], G.parse_workflow(SCHEDULED)['live_crons'])


class ClassifyTests(unittest.TestCase):
    def test_scheduled_lane_that_never_ran_fails(self):
        state, problems = G.classify(G.parse_workflow(SCHEDULED), 0, None, NOW)
        self.assertEqual('silent', state)
        self.assertTrue(problems)

    def test_paused_lane_that_never_ran_fails(self):
        # this is exactly refresh-live-news on 2026-12-11: a cron withdrawn before the lane ever worked
        state, problems = G.classify(G.parse_workflow(COMMENTED), 0, None, NOW)
        self.assertEqual('silent', state)
        self.assertTrue(problems)

    def test_paused_lane_that_worked_is_reported_not_failed(self):
        state, problems = G.classify(G.parse_workflow(COMMENTED), 33, hours_ago(72), NOW)
        self.assertEqual([], problems)
        self.assertEqual('paused-idle', state)

    def test_scheduled_lane_with_no_run_in_a_day_fails(self):
        state, problems = G.classify(G.parse_workflow(SCHEDULED), 500, hours_ago(30), NOW)
        self.assertEqual('stale', state)
        self.assertTrue(problems)

    def test_scheduled_lane_that_ran_today_passes(self):
        state, problems = G.classify(G.parse_workflow(SCHEDULED), 500, hours_ago(2), NOW)
        self.assertEqual([], problems)
        self.assertEqual('running', state)

    def test_push_only_lane_is_not_judged_by_the_clock(self):
        # a push lane runs when code changes; two quiet days say nothing about it, and a guard that fails it would
        # fire every weekend and be switched off within a week.
        state, problems = G.classify(G.parse_workflow(PUSH_ONLY), 12, hours_ago(40), NOW)
        self.assertEqual([], problems)
        self.assertEqual('event-idle', state)

    def test_push_only_lane_that_never_ran_fails(self):
        state, problems = G.classify(G.parse_workflow(PUSH_ONLY), 0, None, NOW)
        self.assertEqual('silent', state)
        self.assertTrue(problems)

    def test_dispatch_only_lane_that_never_ran_is_not_a_failure(self):
        state, problems = G.classify(G.parse_workflow(DISPATCH_ONLY), 0, None, NOW)
        self.assertEqual([], problems)
        self.assertEqual('never', state)

    def test_lane_dispatched_by_another_workflow_is_reported_by_recency(self):
        state, problems = G.classify(G.parse_workflow(DISPATCH_ONLY), 241, hours_ago(1), NOW)
        self.assertEqual([], problems)
        self.assertEqual('called', state)


class RepoTests(unittest.TestCase):
    def test_the_news_lane_has_a_live_cron(self):
        path = os.path.join(ROOT, '.github', 'workflows', 'refresh-live-news.yml')
        with open(path, encoding='utf-8') as fh:
            parsed = G.parse_workflow(fh.read())
        self.assertEqual(['*/30 * * * *'], parsed['live_crons'])
        self.assertEqual([], parsed['paused_crons'])

    def test_every_workflow_file_parses(self):
        directory = os.path.join(ROOT, '.github', 'workflows')
        for name in sorted(os.listdir(directory)):
            if not name.endswith(('.yml', '.yaml')):
                continue
            with open(os.path.join(directory, name), encoding='utf-8') as fh:
                parsed = G.parse_workflow(fh.read())
            for value in parsed['live_crons'] + parsed['paused_crons']:
                self.assertTrue(G.looks_like_cron(value), '%s: %r is not a cron' % (name, value))


if __name__ == '__main__':
    unittest.main()
