#!/usr/bin/env python3
"""The goals-page writer: one read per fixture, the score gate, the block stop, and raw bytes kept.

. What each test is defending, in the owner's words:

  * "قراية واحدة لكل ماتش للأبد" - a fixture with a read is skipped, and --reread appends a second page entry instead of
    replacing the first.
  * "«عناصر مرفوضة» = parse_failed، وعمره ما يبقى صفر" - an item the parser did not understand never becomes a smaller
    number.
  * "بوابة النتيجة جوه الكاتب" - a page that disagrees with the fixture's own score is `unverified`, never `read`.
  * "قف على أول 403 أو 429" - a block stops the run; it is not retried.
  * "كل قراية تسجّل raw_html_path" - the bytes are on disk, so a parser bug costs a reparse and not a second read.
"""
import io
import json
import os
import shutil
import sys
import unittest
import urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'scripts'))

import goals_page_reads as gpr  # noqa: E402


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with io.open(path, 'w', encoding='utf-8') as fh:
        fh.write(text)
    return path


def filgoal_page(goals=2, extra=''):
    """The shape filgoal_events documents: one <li> per event, the type in the img alt, the side in the <p> class."""
    items = []
    for i in range(goals):
        items.append('<li><span class=""> %d </span><p class="r"><img alt="هدف"> '
                     '<a href="/players/1/x">p%d</a></p></li>' % (10 + i, i))
    return ('<ul class="match-events-container" data-match-id="374230"><li><h3>انتهت</h3></li>%s%s</ul>'
            % (''.join(items), extra))


def game365(goal_ids, stage_ids=None):
    events = []
    for i, gid in enumerate(goal_ids):
        stage = (stage_ids or {}).get(i, 7)
        events.append({'eventType': {'id': gid, 'name': 'x'}, 'stageId': stage, 'gameTime': 10 + i})
    return json.dumps({'game': {'id': 1, 'events': events}})


class GoalsPageReads(unittest.TestCase):
    """Each test is a method so the suite collects it: a test the loader cannot collect protects nothing."""

    def test_a_fixture_with_a_read_is_skipped(self):
        # 2026-12-12: a read is only a read when the parser that made it is the one running now. Measured on the
        # served reads: 131 pages carry no parser_version and 74 sit on v5, so 146 pages are answered by a parser
        # whose goal counts this build no longer trusts. They go back in the queue once, on purpose.
        doc = {'matches': {'k1': {'pages': [{'url': 'u', 'read_at_utc': '2026-12-09T23:00:00Z',
                                            'parser_version': gpr.PARSER_VERSION}]}}}
        assert gpr.already_read(doc, 'k1') is True
        assert gpr.already_read(doc, 'k2') is False

    def test_a_read_by_an_older_parser_is_not_a_read(self):
        doc = {'matches': {'k1': {'pages': [{'url': 'u', 'read_at_utc': '2026-12-09T23:00:00Z'}]},
                           'k2': {'pages': [{'url': 'u', 'read_at_utc': '2026-12-09T23:00:00Z',
                                             'parser_version': 'v5'}]}}}
        assert gpr.already_read(doc, 'k1') is False
        assert gpr.already_read(doc, 'k2') is False


    def test_an_unread_item_is_a_failure_not_a_smaller_number(monkeypatch=None):
        page = filgoal_page(2, extra='<li><span class=""> 44 </span><p class="r"><img alt="شيء جديد"> '
                                     '<a href="/players/9/y">z</a></p></li>')
        count, state, reason = gpr.judge('filgoal', page, 3)
        assert count is None, 'a page with an unread item must not report a count'
        assert state == 'parse_failed'
        assert reason.startswith('rejected_')


    def test_a_page_that_states_no_events_is_a_failure_not_a_zero(self):
        count, state, reason = gpr.judge('filgoal', '<html><body>nothing</body></html>', 5)
        assert count is None
        assert state == 'parse_failed'
        assert reason == 'no_events_block'


    def test_a_page_that_matches_the_score_is_a_read(self):
        count, state, reason = gpr.judge('filgoal', filgoal_page(3), 3)
        assert (count, state, reason) == (3, 'read', None)


    def test_a_page_that_disagrees_with_the_score_is_unverified_never_read(self):
        count, state, reason = gpr.judge('filgoal', filgoal_page(4), 5)
        assert (count, state) == (4, 'unverified')
        assert reason == 'page_goals_differ_from_fixture_score'


    def test_365_event_type_is_an_object_and_the_shootout_stage_is_not_a_goal(self):
        body = game365([1, 2, 1000, 1], stage_ids={3: 11})
        count, state, _ = gpr.judge('365scores', body, 1)
        assert count == 1, 'eventType.id == 1 is a goal; the shootout (stageId 11) is not'
        assert state == 'read'


    def test_365_without_an_events_list_is_a_failure(self):
        count, state, reason = gpr.judge('365scores', json.dumps({'game': {'id': 1}}), 2)
        assert (count, state, reason) == (None, 'parse_failed', 'no_events_list')


    def test_an_unknown_host_has_no_parser(self):
        count, state, reason = gpr.judge('a-host-nobody-read-yet', '<html/>', 2)
        assert (count, state, reason) == (None, 'parse_failed', 'no_parser')


    def test_a_block_stops_the_run_and_is_not_retried(self):
        import tempfile
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        targets = write(os.path.join(d, 't.json'), json.dumps([
            {'match_key': 'a', 'url': 'https://x/1', 'source': 'filgoal', 'expected_goals': 1},
            {'match_key': 'b', 'url': 'https://x/2', 'source': 'filgoal', 'expected_goals': 1},
        ]))
        out = os.path.join(d, 'state.json')
        calls = []

        def blocked(url, timeout=25):
            calls.append(url)
            raise urllib.error.HTTPError(url, 429, 'Too Many Requests', {}, None)

        original = gpr.fetch
        gpr.fetch = blocked
        try:
            code = gpr.main(['--targets', targets, '--out', out, '--gap', '0', '--raw-dir', os.path.join(d, 'raw')])
        finally:
            gpr.fetch = original
        assert code == 3, 'a 429 stops the run'
        assert calls == ['https://x/1'], 'the page that blocked is not fetched again'
        assert json.load(io.open(out, encoding='utf-8'))['matches'] == {}, 'a block records no read'


    def test_every_read_keeps_its_raw_bytes_and_reparse_uses_them(self):
        import tempfile
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        targets = write(os.path.join(d, 't.json'), json.dumps([
            {'match_key': 'a', 'url': 'https://x/1', 'source': 'filgoal', 'expected_goals': 2}]))
        out = os.path.join(d, 'state.json')
        raw = os.path.join(d, 'raw')
        original = gpr.fetch
        gpr.fetch = lambda url, timeout=25: (200, filgoal_page(2))
        try:
            assert gpr.main(['--targets', targets, '--out', out, '--gap', '0', '--raw-dir', raw]) == 0
        finally:
            gpr.fetch = original
        page = json.load(io.open(out, encoding='utf-8'))['matches']['a']['pages'][0]
        assert page['state'] == 'read' and page['goal_events'] == 2
        assert page['raw_html_path'] and os.path.exists(page['raw_html_path']), 'the bytes are on disk'

        # the parser was wrong: the same bytes say one goal. Reparse fixes the record with no network at all.
        write(page['raw_html_path'], filgoal_page(1))
        gpr.fetch = lambda url, timeout=25: (_ for _ in ()).throw(AssertionError('reparse must not fetch'))
        try:
            assert gpr.main(['--reparse', '--out', out]) == 0
        finally:
            gpr.fetch = original
        page = json.load(io.open(out, encoding='utf-8'))['matches']['a']['pages'][0]
        assert page['goal_events'] == 1 and page['goal_events_prev'] == 2
        assert page['state'] == 'unverified', 'one goal against a 2-goal fixture is not a read'


    def test_reread_appends_and_keeps_the_first_read(self):
        import tempfile
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        targets = write(os.path.join(d, 't.json'), json.dumps([
            {'match_key': 'a', 'url': 'https://x/1', 'source': 'filgoal', 'expected_goals': 2}]))
        out = os.path.join(d, 'state.json')
        write(out, json.dumps({'matches': {'a': {'pages': [
            {'url': 'https://x/1', 'read_at_utc': '2026-12-09T23:00:00Z', 'goal_events': 0, 'state': 'read'}]}}}))
        original = gpr.fetch
        gpr.fetch = lambda url, timeout=25: (200, filgoal_page(2))
        try:
            assert gpr.main(['--targets', targets, '--out', out, '--gap', '0',
                             '--raw-dir', os.path.join(d, 'raw'), '--reread']) == 0
        finally:
            gpr.fetch = original
        pages = json.load(io.open(out, encoding='utf-8'))['matches']['a']['pages']
        assert len(pages) == 2
        assert pages[0]['goal_events'] == 0 and pages[0]['read_at_utc'] == '2026-12-09T23:00:00Z'
        assert pages[1]['supersedes'] == '2026-12-09T23:00:00Z'
        assert pages[1]['state'] == 'read' and pages[1]['goal_events'] == 2


    def test_a_failure_is_recorded_as_an_attempt_and_never_as_a_page(self):
        """`tests/test_goals_absence_reasons.py` requires every page here to carry a url, a read time and an integer
        count. A failure that sat in `pages` would have had to fake a count to satisfy that, so failures live in
        `attempts`, which is also where a future reader can see that the fixture was tried and why it did not land."""
        import tempfile
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        targets = write(os.path.join(d, 't.json'), json.dumps([
            {'match_key': 'a', 'url': 'https://x/1', 'source': 'a-host-nobody-read-yet', 'expected_goals': 2}]))
        out = os.path.join(d, 'state.json')
        original = gpr.fetch
        gpr.fetch = lambda url, timeout=25: (200, '<html/>')
        try:
            assert gpr.main(['--targets', targets, '--out', out, '--gap', '0', '--raw-dir', os.path.join(d, 'raw')]) == 0
        finally:
            gpr.fetch = original
        row = json.load(io.open(out, encoding='utf-8'))['matches']['a']
        assert row['pages'] == [], 'a parse failure is not a read'
        assert row['attempts'][0]['state'] == 'parse_failed'
        assert row['attempts'][0]['reason'] == 'no_parser'
        assert gpr.already_read(json.load(io.open(out, encoding='utf-8')), 'a') is True, 'a block or failure is not retried'


if __name__ == '__main__':
    unittest.main()
