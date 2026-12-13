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

DECLARED = """name: x
# manual-only: superseded by refresh-channels-30.yml
on:
  workflow_dispatch:
jobs: {}
"""

DECLARED_BLANK = """name: x
# manual-only:
on:
  workflow_dispatch:
jobs: {}
"""

DECLARED_WITH_CRON = """name: x
# manual-only: superseded by another lane
on:
  schedule:
    - cron: '*/30 * * * *'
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

    def test_declared_manual_only_is_read_with_its_reason(self):
        parsed = G.parse_workflow(DECLARED)
        self.assertEqual('superseded by refresh-channels-30.yml', parsed['manual_only'])
        self.assertFalse(parsed['manual_only_blank'])

    def test_a_sentence_that_mentions_manual_only_is_not_a_declaration(self):
        # refresh-favorites.yml says "since 2026-12-06: it is manual-only, and its own header says ..." about another
        # workflow. A marker is anchored at the start of the comment, so a sentence describing a lane is not one.
        parsed = G.parse_workflow(PROSE.replace('# Why a workflow', '# since 2026-12-06: it is manual-only, and its own header\n# Why a workflow'))
        self.assertIsNone(parsed['manual_only'])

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


    def test_declared_lane_is_reported_and_not_failed(self):
        state, problems = G.classify(G.parse_workflow(DECLARED), 33, hours_ago(72), NOW)
        self.assertEqual([], problems)
        self.assertEqual('declared', state)

    def test_declared_lane_that_never_ran_is_still_not_a_failure(self):
        state, problems = G.classify(G.parse_workflow(DECLARED), 0, None, NOW)
        self.assertEqual([], problems)
        self.assertEqual('declared', state)

    def test_marker_with_no_reason_fails(self):
        # an exception with no reason is the defect this file is about wearing the fix's clothes
        state, problems = G.classify(G.parse_workflow(DECLARED_BLANK), 33, hours_ago(72), NOW)
        self.assertTrue(problems)
        self.assertEqual('declared', state)

    def test_declared_lane_that_still_has_a_live_cron_fails(self):
        state, problems = G.classify(G.parse_workflow(DECLARED_WITH_CRON), 33, hours_ago(1), NOW)
        self.assertTrue(problems)


class RepoTests(unittest.TestCase):
    def test_the_news_lane_is_gone_and_stays_gone(self):
        """The lane this file was written for is deleted, and a file that comes back is the defect again.

        This test used to pin `refresh-live-news.yml` at a live three-hourly cron. Owner 2026-12-13: the app does not
        read the file it wrote. `NewsRepository.kt` sets `LIVE_URLS = FeedUrls.rootBook("news.json")`; the only mention
        of `live_news` left in the whole app tree is a stale doc comment twelve lines above it, describing a route the
        code stopped using. The file had not been written since 2026-12-12T10:04:24Z either. So the lane, its builder,
        its test and the file went, and this pins the absence: a lane that reappears has to come back with a reader.
        """
        for rel in ('.github/workflows/refresh-live-news.yml', 'scripts/build_live_news.py', 'live_news.json'):
            self.assertFalse(os.path.exists(os.path.join(ROOT, rel)),
                             '%s is back; the app reads news.json, not live_news.json' % rel)

    def test_the_lanes_that_are_off_declare_it(self):
        # owner 2026-12-11: a lane switched off with nobody saying so is a failure; a lane switched off in writing is
        # a decision. These are the five that are off, and each one's own file says why.
        for name in ('source-probe.yml', 'refresh-channels.yml', 'refresh-channels-live.yml',
                     'refresh-player-stats.yml', 'served-vs-committed.yml'):
            path = os.path.join(ROOT, '.github', 'workflows', name)
            with open(path, encoding='utf-8') as fh:
                parsed = G.parse_workflow(fh.read())
            self.assertTrue(parsed['manual_only'], '%s carries no manual-only reason' % name)

    def test_every_workflow_file_parses(self):
        directory = os.path.join(ROOT, '.github', 'workflows')
        for name in sorted(os.listdir(directory)):
            if not name.endswith(('.yml', '.yaml')):
                continue
            with open(os.path.join(directory, name), encoding='utf-8') as fh:
                parsed = G.parse_workflow(fh.read())
            for value in parsed['live_crons'] + parsed['paused_crons']:
                self.assertTrue(G.looks_like_cron(value), '%s: %r is not a cron' % (name, value))



class ALaneLongerThanItsOwnCadence(unittest.TestCase):
    """Owner 2026-12-11 (parent): a workflow whose duration is longer than its period cancels itself.

    That is a defect in the lane, not a delay in it, and no counter that only asks "did this run recently" can see it.
    Measured on refresh-channels-30 at 12:47Z: 26 minutes a run against a 20 minute cadence, which is why four of its
    last six runs are `cancelled` while the lane looks alive.
    """

    def _run(self, created, minutes, status='completed'):
        a = dt.datetime(2026, 12, 11, 12, 0, tzinfo=dt.timezone.utc) + dt.timedelta(minutes=created)
        return {'created_at': a.strftime('%Y-%m-%dT%H:%M:%SZ'),
                'updated_at': (a + dt.timedelta(minutes=minutes)).strftime('%Y-%m-%dT%H:%M:%SZ'),
                'status': status}

    def test_a_lane_that_takes_26_minutes_on_a_20_minute_cadence_is_named(self):
        runs = [self._run(i * 20, 26) for i in range(5)]
        took, cadence = G.duration_vs_cadence(runs)
        self.assertEqual((took, cadence), (26.0, 20.0))

    def test_a_lane_that_fits_its_cadence_is_not_named(self):
        runs = [self._run(i * 30, 5) for i in range(5)]
        took, cadence = G.duration_vs_cadence(runs)
        self.assertLess(took, cadence)

    def test_too_few_runs_is_no_answer_rather_than_a_guess(self):
        self.assertEqual(G.duration_vs_cadence([self._run(0, 26)]), (None, None))

    def test_the_problem_reaches_the_row_and_the_counter(self):
        files = {'slow.yml': 'on:\n  workflow_dispatch:\n'}
        history = {'slow.yml': (5, dt.datetime(2026, 12, 11, 13, 20, tzinfo=dt.timezone.utc),
                                [self._run(i * 20, 26) for i in range(5)])}
        rows = G.audit(files, history, dt.datetime(2026, 12, 11, 13, 30, tzinfo=dt.timezone.utc))
        self.assertTrue(any('cancels itself' in p for p in rows[0]['problems']), rows[0]['problems'])
        self.assertIn('1 workflow(s) take longer', G.render(rows, dt.datetime(2026, 12, 11, 13, 30,
                                                                            tzinfo=dt.timezone.utc)))


if __name__ == '__main__':
    unittest.main()
