#!/usr/bin/env python3
"""health/news_status.json: the file the diagnostics screen reads, so a silent scheduler names itself.

Owner 2026-12-07: refresh-news-ticker stopped firing at 06:52Z and the only symptom was a news strip that quietly aged.
Nothing said "last success four hours ago". This writes news_status.json on every run, including a failed one, from an
always() step: last_attempt_utc, last_success_utc, ok, channels_read, channels_failed, items. A failed build keeps the
previous last_success_utc, which is the whole point - the gap is the evidence.

It reads the run report build_news_ticker.py writes on every outcome, so a build that dies before reporting is recorded
as a failed attempt with no counts rather than as no run at all.

It is written twice: once before the push, which answers for the build, and once after it, which answers for the
strip. The second write is the one the screen needs, because a build that finished and never published is not a
success. NEWS_PUBLISH_OUTCOME carries the push step's outcome into it: success writes `published` and moves
last_success_utc to the publish, failure writes `publish_failed` with ok false and leaves last_success_utc where it
was. A build that did not finish keeps its own sentence; a push outcome cannot overrule it.

Usage: write_news_status.py [--write] [--report PATH]
"""
import datetime as dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import feed_stamp  # noqa: E402

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'health', 'news_status.json')
DEFAULT_REPORT = os.environ.get('NEWS_RUN_REPORT') or '/tmp/news_run_report.json'


def status_reason(ok, report, tests_outcome):
    """The one sentence the diagnostics screen shows, and it has to name the state that actually happened.

    2026-12-10: every failure was written as "the build did not report an outcome", including the runs where the
    build never started because the test step above it failed. Two faults, two owners, one sentence: a frozen strip
    sat for 40 minutes while the reader looked at the build and the cause was a test. The test step's outcome is the
    only thing that can tell the two apart, so the workflow passes it in and the file names one of three states:
      build_ok                    the build ran and finished
      tests_failed_build_skipped  the test step failed, so the build step never ran (no report exists)
      build_started_no_outcome    the build ran and died before it could report anything (no report exists)
    A build that did report its own failure keeps its own sentence: that is the most specific one there is.
    """
    if ok:
        return 'build_ok'
    if report is None:
        return 'tests_failed_build_skipped' if (tests_outcome or '') == 'failure' else 'build_started_no_outcome'
    return report.get('reason') or 'build_started_no_outcome'


def main(argv):
    write = '--write' in argv
    report_path = DEFAULT_REPORT
    for i, a in enumerate(argv):
        if a == '--report' and i + 1 < len(argv):
            report_path = argv[i + 1]
    now = dt.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')
    previous = {}
    if os.path.exists(OUT):
        try:
            previous = json.load(open(OUT, encoding='utf-8'))
        except ValueError:
            previous = {}
    try:
        report = json.load(open(report_path, encoding='utf-8'))
        if not isinstance(report, dict):
            report = None
    except (IOError, OSError, ValueError):
        report = None
    # 2026-12-10: every failure used to be written with one sentence, "the build did not report an outcome",
    # including the runs where the build never started because the test step above it failed. Two different
    # faults with two different owners shared one sentence, so a reader was sent to the build while the tests
    # were the cause - 40 minutes of a frozen strip were spent on it. The test step's own outcome is the only
    # thing that can tell the two apart, so the workflow passes it in.
    tests_outcome = (os.environ.get('NEWS_TESTS_OUTCOME') or '').strip()
    had_report = report is not None
    report = report or {}
    ok = bool(report.get('ok'))
    reason = status_reason(ok, report if had_report else None, tests_outcome)
    # a success is stamped with the build's own attempt time, not with the moment this step ran: the file must say
    # when the data was built, and the two are only seconds apart until a slow step makes them minutes apart
    last_success = (report.get('attempt_utc') or now) if ok else (previous.get('last_success_utc') or None)
    # 2026-12-11 (parent): this file said `ok: true`, `reason: build_ok`, `last_success_utc 23:45:55Z` while the
    # strip had not published since 23:28:47Z. It is written before the push, so it could not know. The step after
    # the push writes it again with the push's own outcome:
    #   success  the strip is on main: ok true, reason `published`, last_success_utc is the publish itself
    #   failure  the build finished and nothing was published: ok false, reason `publish_failed`, last_success kept
    # A build that did not finish keeps its own sentence; the push outcome does not overrule it.
    publish_outcome = (os.environ.get('NEWS_PUBLISH_OUTCOME') or '').strip()
    if ok and publish_outcome == 'success':
        reason = 'published'
        last_success = now
    elif ok and publish_outcome == 'failure':
        ok, reason, last_success = False, 'publish_failed', previous.get('last_success_utc') or None
    doc = {
        'schema': 'news-status/1',
        'note': ('Written on every ticker run including a failed one. The diagnostics screen reads this, not news.json: '
                 'a scheduler that stops firing shows up as an old last_success_utc instead of an empty strip with no '
                 'explanation.'),
        'last_attempt_utc': report.get('attempt_utc') or now,
        'last_success_utc': last_success,
        'ok': ok,
        'reason': reason,
        'channels_read': report.get('channels_read'),
        'channels_failed': report.get('channels_failed'),
        # a channel that answered and carried nothing: not failed, and not a source we decided not to carry. Its
        # name is written here so the screen can say the account answered and had nothing to say, instead of
        # leaving a reader to hunt a network problem that is an empty account.
        'channels_empty': report.get('channels_empty') or [],
        # owner 2026-12-07 (parent): the ticker reads a second layer of outlet RSS desks, and a diagnostics
        # screen that only counts channels would report a healthy feed while every desk was down.
        'feeds_read': report.get('feeds_read'),
        'feeds_failed': report.get('feeds_failed'),
        'items': report.get('items'),
        # The run finished and the strip is not whole: `ok` answers "did the build complete", and a file that read
        # green over fifteen sources that answered nothing answered a question nobody asked. These three are the
        # second answer - the flag, the count, and the reason for every source that failed, so the screen never has
        # to guess which desk is dark. A build that reports none of them keeps `degraded` false and the count null.
        'degraded': bool(report.get('degraded')),
        'sources_failed': report.get('sources_failed'),
        'failed_reasons': report.get('failed_reasons') or {},
        # A source we decided we cannot read from here is not a failure. The screen shows three numbers - read,
        # not carried, failed - because one number made of two of them is the reason a warning nobody could act on
        # stayed yellow for a month: measured 2026-12-11, sources_failed 16 with fifteen of them the X family.
        'sources_read': report.get('sources_read'),
        'sources_not_carried': report.get('sources_not_carried'),
        'not_carried_reasons': report.get('not_carried_reasons') or {},
        # which counters make the flag true, by name: `degraded: true` alone sends the reader to the whole block
        'degraded_reasons': report.get('degraded_reasons') or {},
        # the freshness tier the build served and the widest age it declared. The ladder widens the window on a thin
        # night, and a status file that cannot say which tier ran leaves the morning read guessing whether the strip
        # was thin or the window was wide. A build that reports neither keeps the last pair it had.
        'window_used_minutes': (report.get('window_used_minutes')
                                if report.get('window_used_minutes') is not None
                                else previous.get('window_used_minutes')),
        'max_age_minutes': (report.get('max_age_minutes')
                            if report.get('max_age_minutes') is not None
                            else previous.get('max_age_minutes')),
        # the picture pass travels with the status, because a per-build counter nobody writes down is a number
        # that cannot be added up: attempted pictures, lineups produced, Latin names mapped, Arabic reads the map
        # recognised.
        'graphic': report.get('graphic'),
    }
    if write:
        d = os.path.dirname(OUT)
        if d and not os.path.isdir(d):
            os.makedirs(d)
        changed, stamp = feed_stamp.save_feed(OUT, doc)
        print('health/news_status.json written: ok=%s last_success=%s (%s)'
              % (ok, doc['last_success_utc'], 'changed' if changed else 'unchanged'))
    else:
        print(json.dumps(doc, ensure_ascii=False, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
