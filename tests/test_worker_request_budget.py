#!/usr/bin/env python3
"""The guards lane is split by cost: worker reads on a 30-minute cron, repo reads on a code push.

Owner 2026-12-09 (parent): "أي حارس جديد بيقرا الوركر لازم يقول كام طلب بيعمل في وصفه، وأي حارس فوق ٢٠ طلب ممنوع
على push." And: "الحراس اللي بتقرا الوركر تخرج من on: push وتتحول كرون كل ساعة ... الريبو مجاني، الوركر هو الغالي."
And, the number that settled it: "madrid-live-bot بيكوميت ~٦٦ مرة في الساعة (كل ~٥٥ ثانية) — وكل كوميت بيشغّل الحراس."

This is that rule as a test, not a note about it:
  * every guard that names the worker is declared here with a request budget,
  * none of them runs in the push lane (.github/workflows/guards.yml), and all of them run in the worker lane,
  * one worker-lane run and one day of it stay under written ceilings,
  * the push lane ignores every path a bot lane writes, so a data commit does not wake it,
  * no other workflow asks the worker the same question on its own schedule.

Why it exists: on 2026-12-09 the push lane cost ~270 worker requests a push and main takes a push every three
minutes - the Actions API counts 279 push runs of guards.yml in the 24 hours to 06:24Z - so ~23,200 of the worker's
25,680 requests that morning were the gate measuring the thing it guards. The free plan's 100,000 a day was gone by
the afternoon and the feed route answered 429. The lane was spending the budget it existed to protect.
"""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOWS = os.path.join(ROOT, '.github', 'workflows')
PUSH_LANE = os.path.join(WORKFLOWS, 'guards.yml')
WORKER_LANE = os.path.join(WORKFLOWS, 'guards-worker.yml')
FULL_SWEEP = os.path.join(WORKFLOWS, 'served-vs-committed-full.yml')

# A run of the worker lane, and a day of it (48 runs at */30). The lane cost ~270 requests every three minutes on the
# push lane; these are what it may grow back to without anyone noticing.
# 2026-12-17 (parent): three guards that name the worker were running on every push with no budget line, so the
# number below was measured without them. Declared (11 + 2 + 1 requests), one run is 141 and a day of 48 is 6,768 -
# over both ceilings as they stood. The ceilings move to 145 and 7,000 because the guards were ALREADY spending those
# requests, on a lane that runs ~279 times a day instead of 48: 14 requests x 279 is ~3,900 a day in the push lane
# against 14 x 48 = 672 here. The raise is written down with its measurement rather than absorbed silently.
RUN_CEILING = 145
DAY_CEILING = 7000

# Top-level paths that are code: a change here is what the push lane is for.
CODE_TOP = {'.github', 'scripts', 'tests', 'worker', 'tools'}


def listed(path):
    """The guard scripts a lane's GUARDS: | block runs, one per line."""
    raw = open(path, encoding='utf-8').read()
    block = raw.split('GUARDS: |', 1)[1].split('SKIP: |', 1)[0]
    out = []
    for line in block.splitlines():
        line = line.split('#', 1)[0].strip()
        if line.startswith('scripts/'):
            out.append(os.path.basename(line.split()[0]))
    return out


def push_sample():
    """PUSH_SAMPLE as the guard itself defines it, so this budget follows the code instead of drifting from it."""
    raw = open(os.path.join(ROOT, 'scripts', 'check_served_matches_committed.py'), encoding='utf-8').read()
    return int(re.search(r'^PUSH_SAMPLE = (\d+)', raw, re.M).group(1))


def worker_budget():
    """guard script -> (requests per run, why that many). The number is what the script spends with a healthy worker,
    not a worst case: a manifest hash that matches is proof and costs nothing."""
    return {
        'check_served_matches_committed.py': (
            1 + push_sample(),
            'one /v1/files manifest request plus PUSH_SAMPLE nested paths; a path whose manifest hash matches is '
            'proof and is never fetched'),
        'publish_integrity.py': (
            1, 'one /v1/files request: a repo-served file is read from the checkout in front of us, a KV-served file '
               'is read only when its published sha256 differs from the one recorded last run'),
        'check_served.py': (
            21, 'the FEEDS list plus one absent path; owner 2026-12-09 kept this one as it is'),
        'file_manifest_guard.py': (1, 'one /v1/files request'),
        'served_refs_guard.py': (1, 'one /v1/files request'),
        # 2026-12-12 (parent): both read the worker and neither said what it cost, so the lane that spends the budget
        # could not price them. Counted from the code, not estimated: freshness_gate reads six urls of which five are
        # raw.githubusercontent and one is /live_ticks.json; feed_freshness_guard reads one file at its default target.
        'freshness_gate.py': (1, 'one /live_ticks.json read; the other five registry urls are raw.githubusercontent '
                                 'and cost the worker nothing'),
        'feed_freshness_guard.py': (1, 'one /v1/file/match_details/index.json read at the default --target; '
                                       '--target all would be two, and the lanes run the default'),
        # 2026-12-17 (parent): three guards named the worker and ran on every push without a budget line, so the lane
        # that spends the budget could not price them. Counted from the code, not estimated.
        'guard_read_at.py': (11, 'one request per name in PUBLISHED: 13 names, minus match_satellite_verified.json '
                                 '(built from other files, never fetched) and live_ticks.json (generated per request, '
                                 'no file on disk)'),
        'check_a_live_row_shows_the_tick.py': (2, '/match_center.json and /live_ticks.json'),
        'check_a_live_row_is_read_within_120s.py': (1, 'one /live_ticks.json read at the default target; --ticks '
                                                       'reads a local file and costs nothing'),
    }


def glob_to_re(pattern):
    """GitHub's filter-pattern globs, near enough for the patterns this repo uses."""
    out = pattern.replace('**/', '\x00').replace('**', '\x01')
    out = re.escape(out).replace(re.escape('\x00'), '(?:[^/]+/)*').replace(re.escape('\x01'), '.*')
    return re.compile('^' + out.replace(r'\*', '[^/]*').replace(r'\?', '.') + '$')


def push_paths():
    """The push trigger's allowlist: the only paths a push to main can start this lane from.

    Owner 2026-12-17 (parent): the trigger was a `paths-ignore` denylist, and the lane still took 100 runs in 20.1
    hours - every one of them a push to main that carried worker/ or scripts/, because the deploy loop commits the
    worker payload by design. The decision is now an allowlist of the two paths that can change a guard themselves;
    this reads it, so the two tests below judge the trigger that is actually in the file.
    """
    raw = open(PUSH_LANE, encoding='utf-8').read()
    block = raw.split('\n    paths:', 1)[1].split('\n  schedule:', 1)[0]
    return [m.group(1) for m in re.finditer(r"^\s*-\s*'([^']+)'", block, re.M)]


class TheLanesAreSplitByCost(unittest.TestCase):
    def test_every_guard_that_reads_the_worker_is_declared(self):
        budget = worker_budget()
        undeclared = []
        for name in listed(PUSH_LANE) + listed(WORKER_LANE):
            path = os.path.join(ROOT, 'scripts', name)
            if not os.path.exists(path):
                continue
            if 'workers.dev' in open(path, encoding='utf-8').read() and name not in budget:
                undeclared.append(name)
        self.assertEqual(undeclared, [],
                         'a guard reads the worker and does not say what it costs: %s' % ', '.join(undeclared))

    def test_no_worker_reading_guard_runs_on_a_push(self):
        on_push = [n for n in listed(PUSH_LANE) if n in worker_budget()]
        self.assertEqual(on_push, [],
                         'these read the worker and run on every push to main: %s' % ', '.join(on_push))

    def test_the_worker_lane_runs_every_worker_reading_guard(self):
        hourly = listed(WORKER_LANE)
        missing = [n for n in worker_budget() if n not in hourly]
        self.assertEqual(missing, [], 'declared as worker-reading but not run by the worker lane: %s'
                         % ', '.join(missing))

    def test_one_worker_lane_run_stays_under_the_ceiling(self):
        total = sum(n for name, (n, _why) in worker_budget().items() if name in listed(WORKER_LANE))
        self.assertLessEqual(total, RUN_CEILING, 'one run of the worker lane now costs %d worker requests' % total)

    def test_a_day_of_the_worker_lane_stays_under_the_ceiling(self):
        per_run = sum(n for name, (n, _why) in worker_budget().items() if name in listed(WORKER_LANE))
        runs = 48  # */30
        self.assertLessEqual(per_run * runs, DAY_CEILING,
                             'the worker lane now costs %d requests a day' % (per_run * runs))

    def test_the_worker_lane_is_an_hourly_cron_not_a_push(self):
        """The worker lane runs hourly; the thirty-minute cron is the push lane's, and it is guards.yml's.

        Parent 2026-12-16 14:19 (Cairo): this test asked for "cron: '*/30 * * * *'" in guards-worker.yml, and
        `git log -S"cron: '*/30 * * * *'" -- .github/workflows/guards-worker.yml` returns nothing: the file has
        never carried it. It was created hourly in b23d5a739, and its own header says "hourly, not on every push"
        - the split exists to keep the worker-reading guards off a main that takes a push every three minutes.
        The owner's thirty-minute decision (guards.yml:50) is about the push lane, which carries the net under the
        lane pushes. So the file is the deliberate artifact and the assertion was stale; it now holds hourly, and
        the two things it is actually for - a cron rather than a push, and no push trigger - are unchanged.
        """
        raw = open(WORKER_LANE, encoding='utf-8').read()
        self.assertIn("cron: '0 * * * *'", raw)
        self.assertNotIn("cron: '*/30 * * * *'", raw)
        self.assertNotIn('\n  push:', raw)

    def test_the_expensive_guard_has_exactly_one_cron_lane(self):
        """served-vs-committed.yml used to run it hourly as well; two lanes on the 101-request guard is the duplicate
        the split was meant to remove. The one-request guards are left alone where a publish lane calls them as a
        precondition of its own run - that is one request, and it is counted in the budget above."""
        allowed = {os.path.basename(WORKER_LANE), os.path.basename(FULL_SWEEP)}
        extra = []
        for name in sorted(os.listdir(WORKFLOWS)):
            if not name.endswith('.yml') or name in allowed:
                continue
            raw = open(os.path.join(WORKFLOWS, name), encoding='utf-8').read()
            if 'cron:' in raw and 'check_served_matches_committed.py' in raw:
                extra.append(name)
        self.assertEqual(extra, [], 'these run the 101-request guard on their own cron as well: %s'
                         % ', '.join(extra))

    def test_the_daily_sweep_is_what_carries_the_full_rotation(self):
        raw = open(FULL_SWEEP, encoding='utf-8').read()
        self.assertIn('check_served_matches_committed.py --full', raw)

    def test_the_push_lane_does_not_run_on_a_path_a_bot_lane_writes(self):
        """A new top-level data directory cannot put the push lane back on every bot commit."""
        patterns = [glob_to_re(p) for p in push_paths()]
        self.assertTrue(patterns, 'the push lane has no path allowlist: every bot commit wakes it')
        uncovered = []
        for name in sorted(os.listdir(ROOT)):
            path = os.path.join(ROOT, name)
            if name.startswith('.') and name != '.github':
                continue
            if name in CODE_TOP:
                continue
            if os.path.isdir(path):
                probe = name + '/x.json'
            elif name.endswith('.py') or name in ('.gitignore',):
                continue
            else:
                probe = name
            if any(p.match(probe) for p in patterns):
                uncovered.append(name)
        self.assertEqual(uncovered, [], 'a bot lane writes these and a push carrying them still runs the lane: %s'
                         % ', '.join(uncovered))

    def test_the_push_lane_runs_on_the_two_paths_that_change_a_guard(self):
        """scripts/ and the workflows, and nothing else.

        Owner 2026-12-17 (parent): "الحراس يشتغلوا على main + PRs بس" - a push to main only when it can change a
        guard. `worker/madrid-live.deployed` used to be in this assertion as code; it is out by the same decision,
        because the deploy loop writes that file every cycle and a worker change is covered by the three-hour
        schedule instead. `tests/` is out too: the guards run the published files, not the suite.
        """
        patterns = [glob_to_re(p) for p in push_paths()]
        for probe in ('scripts/feed_gate/validate_feeds.py', '.github/workflows/guards.yml',
                      'scripts/build_match_center.py'):
            self.assertTrue(any(p.match(probe) for p in patterns),
                            '%s can change a guard and the push lane does not run on it' % probe)
        for probe in ('worker/madrid-live.deployed', 'tests/test_worker_request_budget.py', 'match_center.json'):
            self.assertFalse(any(p.match(probe) for p in patterns),
                             '%s is not a guard path and the push lane runs on it' % probe)


if __name__ == '__main__':
    unittest.main()
