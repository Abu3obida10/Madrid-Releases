"""health/news_status.json says what the ticker did, including when it failed.

Owner 2026-12-07: the scheduler stopped firing the ticker at 06:52Z and the only symptom was a news strip that quietly
aged. Nothing anywhere said "last success four hours ago". These tests pin the three outcomes that matter: a good run
moves last_success, a failed run keeps the previous last_success and carries the reason, and a run that dies before
reporting still writes a file naming the gap. They also pin the location, because a root *.json would be counted by
make_state.py and refused by file_manifest_guard.py unless the worker serves it.
"""
import datetime as dt
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import workflow_steps as W  # noqa: E402
SCRIPT = os.path.join(ROOT, "scripts", "write_news_status.py")


def run(report_doc, existing=None, tests_outcome=None, publish_outcome=None):
    """The writer, run in a scratch root, with the two step-only variables set only when a test asks for them.

    2026-12-11 (parent): the workflow step that runs this suite exports NEWS_TESTS_OUTCOME and NEWS_PUBLISH_OUTCOME,
    and this helper copied the whole environment - so inside that step two tests asserted `build_ok` and a fixed
    last_success while the writer correctly wrote `published` and stamped the publish. The suite went red on every
    push for four hours and the push was refused each time. A test pins the writer, not the surroundings it happens
    to run in: both variables are dropped here and set only by the test that is about them.
    """
    tmp = tempfile.mkdtemp()
    out = os.path.join(tmp, "health", "news_status.json")
    os.makedirs(os.path.dirname(out))
    if existing is not None:
        with open(out, "w", encoding="utf-8") as f:
            json.dump(existing, f)
    rp = os.path.join(tmp, "report.json")
    if report_doc is not None:
        with open(rp, "w", encoding="utf-8") as f:
            json.dump(report_doc, f)
    env = dict(os.environ, MR_ROOT=tmp, NEWS_RUN_REPORT=rp)
    env.pop('NEWS_TESTS_OUTCOME', None)
    env.pop('NEWS_PUBLISH_OUTCOME', None)
    if tests_outcome is not None:
        env['NEWS_TESTS_OUTCOME'] = tests_outcome
    if publish_outcome is not None:
        env['NEWS_PUBLISH_OUTCOME'] = publish_outcome
    r = subprocess.run([sys.executable, SCRIPT, "--write"], capture_output=True, text=True, env=env)
    doc = json.load(open(out, encoding="utf-8")) if os.path.exists(out) else None
    return r, doc


class NewsStatus(unittest.TestCase):
    def test_a_finished_run_over_failing_sources_is_not_a_healthy_status(self):
        # 2026-12-10 (parent): the file said `ok: true` with fifteen X profiles answering 403 in the same build.
        # `ok` means the build finished and keeps that meaning; the strip not being whole is its own flag, its own
        # count and a reason for every source that failed.
        r, doc = run({'attempt_utc': '2026-12-10T11:45:35Z', 'ok': True, 'items': 113,
                      'channels_failed': ['x:a', 'x:b'], 'feeds_failed': [],
                      'degraded': True, 'sources_failed': 2,
                      'failed_reasons': {'x:a': 'HTTPError: HTTP Error 403: Forbidden',
                                         'x:b': 'HTTPError: HTTP Error 403: Forbidden'}})
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        self.assertTrue(doc['ok'], 'the build did finish, and ok still answers that')
        self.assertTrue(doc['degraded'], 'a finished run over two dark sources is not a healthy status')
        self.assertEqual(doc['sources_failed'], 2)
        self.assertEqual(sorted(doc['failed_reasons']), ['x:a', 'x:b'])
        self.assertIn('403', doc['failed_reasons']['x:a'])

    def test_read_not_carried_and_failed_are_three_numbers_not_two(self):
        # 2026-12-11 (parent): `sources_failed: 16` held fifteen X profiles the build has decided it cannot read,
        # so the one warning that matters had sixteen known names in front of it. The three numbers travel apart,
        # and the flag names the counters that made it true.
        r, doc = run({'attempt_utc': '2026-12-11T00:06:13Z', 'ok': True, 'items': 93,
                      'sources_read': 21, 'sources_not_carried': 15, 'sources_failed': 0,
                      'not_carried_reasons': {'x': 'x.com refuses this runner'},
                      'degraded': True, 'degraded_reasons': {'stale': 2, 'channel_silent': 3},
                      'channels_failed': [], 'feeds_failed': [], 'failed_reasons': {}})
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        self.assertEqual(doc['sources_read'], 21)
        self.assertEqual(doc['sources_not_carried'], 15)
        self.assertEqual(doc['sources_failed'], 0)
        self.assertEqual(sorted(doc['not_carried_reasons']), ['x'])
        self.assertEqual(doc['degraded_reasons'], {'stale': 2, 'channel_silent': 3},
                         'the flag names what made it true, so a yellow status is readable without the block')

    def test_an_account_that_answered_with_nothing_is_named_and_not_counted_as_missing(self):
        # 2026-12-11: an X account that answered with zero posts is neither failed nor not carried, so without a
        # field of its own it exists only in the run log. A reader who finds it in neither list goes hunting a
        # network problem that is an account with nothing to say.
        r, doc = run({'attempt_utc': '2026-12-11T06:30:00Z', 'ok': True, 'items': 29,
                      'sources_read': 35, 'sources_not_carried': 1, 'sources_failed': 0,
                      'not_carried_reasons': {'x': 'x.com refuses this runner'},
                      'channels_read': 35, 'channels_failed': ['x:Saad_iQ7'],
                      'channels_empty': ['x:7ASRI_SPORTS'],
                      'feeds_failed': [], 'failed_reasons': {'x:Saad_iQ7': 'HTTP Error 403: Forbidden'}})
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        self.assertEqual(doc['channels_empty'], ['x:7ASRI_SPORTS'],
                         'the account answered, and the file says so by name')
        self.assertNotIn('x:7ASRI_SPORTS', doc['channels_failed'])
        self.assertEqual(doc['channels_failed'], ['x:Saad_iQ7'])

    def test_a_build_that_never_reported_is_not_degraded_by_default(self):
        # the failure path has no report to read, so the flag must not invent one: `ok` false is the verdict there
        r, doc = run(None)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        self.assertFalse(doc['ok'])
        self.assertFalse(doc['degraded'])
        self.assertEqual(doc['failed_reasons'], {})

    def test_the_window_the_build_used_travels_with_the_status(self):
        # 2026-12-10 (parent): the morning read needs the tier, not an impression. The build reports which rung of
        # the freshness ladder it served and the widest age it declared, and both land here.
        r, doc = run({'attempt_utc': '2026-12-10T03:00:00Z', 'ok': True, 'items': 12,
                      'window_used_minutes': 360, 'max_age_minutes': 360})
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        self.assertEqual(doc['window_used_minutes'], 360)
        self.assertEqual(doc['max_age_minutes'], 360)
        # a build that dies before reporting keeps the last pair instead of blanking it
        r2, doc2 = run(None, existing=doc)
        self.assertEqual(doc2['window_used_minutes'], 360)
        self.assertEqual(doc2['max_age_minutes'], 360)

    def test_a_good_run_moves_last_success(self):
        r, doc = run({"attempt_utc": "2026-12-07T09:15:00Z", "ok": True, "channels_read": 26,
                      "channels_failed": 0, "items": 40, "reason": ""})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(doc["ok"])
        self.assertEqual(doc["last_attempt_utc"], "2026-12-07T09:15:00Z")
        self.assertEqual(doc["last_success_utc"], doc["last_attempt_utc"])
        self.assertEqual((doc["channels_read"], doc["channels_failed"], doc["items"]), (26, 0, 40))

    def test_a_publish_is_named_as_the_publish_and_stamped_with_its_own_clock(self):
        # the second write, the one after the push: the writer says `published` and moves last_success to the moment
        # of the publish. The stamp is compared with this test's own clock, not with a date written by hand - a fixed
        # date in a test of "when did this happen" is a test that expires.
        started = dt.datetime.now(dt.timezone.utc)
        r, doc = run({"attempt_utc": "2026-12-07T09:15:00Z", "ok": True, "channels_read": 26,
                      "channels_failed": 0, "items": 40, "reason": ""}, publish_outcome='success')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(doc['ok'])
        self.assertEqual(doc['reason'], 'published')
        self.assertNotEqual(doc['last_success_utc'], '2026-12-07T09:15:00Z',
                            'a publish is stamped when it happened, not when the build started')
        stamp = dt.datetime.strptime(doc['last_success_utc'], '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc)
        self.assertLess(abs((stamp - started).total_seconds()), 120,
                        'the stamp is this write, not a leftover from another run')

    def test_a_failed_publish_is_not_a_success(self):
        previous = {"schema": "news-status/1", "last_attempt_utc": "2026-12-07T08:00:00Z",
                    "last_success_utc": "2026-12-07T06:52:41Z", "ok": True, "reason": "published"}
        r, doc = run({"attempt_utc": "2026-12-07T09:15:00Z", "ok": True, "items": 40}, existing=previous,
                     publish_outcome='failure')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(doc['ok'], 'a build that finished and never published is not a success')
        self.assertEqual(doc['reason'], 'publish_failed')
        self.assertEqual(doc['last_success_utc'], '2026-12-07T06:52:41Z')

    def test_a_failed_run_keeps_the_previous_success_and_names_the_reason(self):
        previous = {"schema": "news-status/1", "last_attempt_utc": "2026-12-07T08:00:00Z",
                    "last_success_utc": "2026-12-07T06:52:41Z", "ok": True,
                    "channels_read": 26, "channels_failed": 0, "items": 40, "reason": ""}
        r, doc = run({"attempt_utc": "2026-12-07T09:15:00Z", "ok": False, "reason": "3 of 26 channels failed",
                      "channels_read": 26, "channels_failed": 3, "items": 40}, existing=previous)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(doc["ok"])
        self.assertEqual(doc["last_attempt_utc"], "2026-12-07T09:15:00Z")
        self.assertEqual(doc["last_success_utc"], "2026-12-07T06:52:41Z", "a failed run must not claim a success")
        self.assertEqual(doc["reason"], "3 of 26 channels failed")
        self.assertEqual(doc["channels_failed"], 3)

    def test_a_build_that_dies_before_reporting_still_writes_a_file(self):
        r, doc = run(None, existing={"last_success_utc": "2026-12-07T06:52:41Z", "ok": True})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(doc["ok"])
        self.assertEqual(doc["last_success_utc"], "2026-12-07T06:52:41Z")
        # 2026-12-10: this used to read "did not report an outcome" for every failure, including the runs where the
        # build never started because the test step failed. The two are named apart now.
        self.assertEqual(doc["reason"], "build_started_no_outcome")
        self.assertIsNone(doc["items"])

    def test_a_run_whose_tests_failed_says_the_build_never_started(self):
        r, doc = run(None, existing={"last_success_utc": "2026-12-07T06:52:41Z", "ok": True},
                     tests_outcome="failure")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(doc["ok"])
        self.assertEqual(doc["reason"], "tests_failed_build_skipped")
        self.assertEqual(doc["last_success_utc"], "2026-12-07T06:52:41Z")

    def test_a_finished_build_says_build_ok(self):
        r, doc = run({"attempt_utc": "2026-12-07T09:15:00Z", "ok": True, "items": 40, "reason": ""})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(doc["ok"])
        self.assertEqual(doc["reason"], "build_ok")

    def test_the_three_states_are_three_different_sentences(self):
        words = {}
        words['ok'] = run({"attempt_utc": "2026-12-07T09:15:00Z", "ok": True})[1]["reason"]
        words['skipped'] = run(None, tests_outcome="failure")[1]["reason"]
        words['died'] = run(None)[1]["reason"]
        self.assertEqual(len(set(words.values())), 3, words)

    def test_it_lives_under_health_not_at_the_repo_root(self):
        src = open(SCRIPT, encoding="utf-8").read()
        self.assertIn("os.path.join(ROOT, 'health', 'news_status.json')", src,
                      "the writer has to write health/news_status.json, or make_state.py counts a root file")
        wf_path = os.path.join(ROOT, ".github", "workflows", "refresh-news-ticker.yml")
        with open(wf_path, encoding="utf-8") as fh:
            wf = fh.read()
        self.assertIn("health/news_status.json", wf)
        # 2026-12-08: this used to assert that a `- 'news_status.json'` line was absent from the workflow's paths
        # block. The workflow has had no paths block at all since 2026-12-07 17:07Z, so the assertion could never
        # fail and could never catch a root file coming back. This reads the commands that would name one.
        root_mentions = [ln for step in W.steps(wf_path) for ln in W.command_lines(step['run'] or '')
                         if re.search(r'(?<!health/)news_status\.json', ln)]
        self.assertEqual(root_mentions, [], 'a command names a root news_status.json: %r' % (root_mentions,))


if __name__ == "__main__":
    unittest.main()
