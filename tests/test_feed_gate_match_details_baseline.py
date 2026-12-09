"""The details index is compared against the last known good snapshot, row by row, and the fixture is named.

Owner 2026-12-07: a counter said "venue_missing: 3" and nobody could tell whether that was three fixtures on a
screen tonight or three that finished last week. The gate now compares the served index with
`data/match_details_baseline_*.json` and reports the fixture, the field it lost and the window it sits in. A drop
on a live fixture fails the run; the same drop on a finished one only warns. A baseline is written only by a run in
which every check passed, and never by a run that reports a vanished entry.

Schema and the first baseline belong to the match-details lane; the spec is docs/feed-gate.md.
"""
import datetime as dt
import hashlib
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
from feed_gate import validate_feeds as V  # noqa: E402

NOW = V.now_utc()
TODAY = NOW.astimezone(dt.timezone.utc).date()


def iso(when):
    return when.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def cairo(when):
    from zoneinfo import ZoneInfo
    return when.astimezone(ZoneInfo('Africa/Cairo')).strftime('%Y-%m-%dT%H:%M')


def served_row(kickoff, **over):
    row = {'competition_ar': 'الدوري المصري', 'home_ar': 'الأهلي', 'away_ar': 'الزمالك',
           'kickoff_utc': iso(kickoff), 'status': 'not_started',
           'has': {f: True for f in V.MD_FIELDS}, 'absent': {},
           'file': 'match_details/a.json', 'probed': True, 'conflicts': 0}
    row.update(over)
    return row


def baseline_row(kickoff, **over):
    """A baseline row built the way the gate builds one, then changed to the state before the drop."""
    row = V.md_row_snapshot(served_row(kickoff))
    row.update(over)
    return row


def write_baseline(tmp, rows, name, schema=None, index_sha='0' * 64):
    data = os.path.join(tmp, 'data')
    os.makedirs(data, exist_ok=True)
    doc = {'schema': schema or V.MD_BASELINE_SCHEMA, 'taken_at_utc': '2026-12-07T00:00:00Z',
           'source_url': V.MD_SOURCE_URL, 'index_sha256': index_sha, 'index_bytes': 1,
           'index_updated_at': '2026-12-06T20:00:00Z', 'counts': {'venue': len(rows)},
           'entries': len(rows), 'rows': rows}
    with open(os.path.join(data, name), 'w', encoding='utf-8') as fh:
        json.dump(doc, fh, ensure_ascii=False)


def build(tmp, matches, baseline_rows=None, baseline_name='match_details_baseline_2026-12-07.json',
          schema=None):
    os.makedirs(os.path.join(tmp, 'match_details'), exist_ok=True)
    doc = {'schema': 'match_details/1', 'updated_at': iso(NOW), 'counts': {'venue': len(matches)},
           'matches': matches}
    index = os.path.join(tmp, 'match_details', 'index.json')
    with open(index, 'w', encoding='utf-8') as fh:
        json.dump(doc, fh, ensure_ascii=False)
    if baseline_rows is not None:
        write_baseline(tmp, baseline_rows, baseline_name, schema=schema)
    return index


def gate(tmp, *extra):
    """Run the gate the way CI does, limited to the details index, and return the exit code and health."""
    health = os.path.join(tmp, 'health', 'health.json')
    rc = V.main(['--dir', tmp, '--health', health, '--baseline', os.path.join(tmp, 'health', 'baseline.json'),
                 '--history', os.path.join(tmp, 'health', 'history.json'), '--only', 'match_details/index.json',
                 '--quiet'] + list(extra))
    with open(health, encoding='utf-8') as fh:
        return rc, json.load(fh)


def baselines(tmp):
    return sorted(os.listdir(os.path.join(tmp, 'data')))


class ALiveFixtureLosingAFieldFails(unittest.TestCase):
    def test_the_fixture_is_named_and_the_run_goes_red(self):
        with tempfile.TemporaryDirectory() as tmp:
            key = '2026-12-08|20:00|ys:8654|ys:8549'
            kickoff = NOW + dt.timedelta(hours=2)
            build(tmp, {key: served_row(kickoff, stopped={'fields': ['venue.capacity']})},
                  {key: baseline_row(kickoff)})
            block, lines = V.compare_match_details(tmp, NOW)
            self.assertEqual(block['result'], 'fail')
            self.assertEqual([e['window'] for e in block['down']['venue.capacity']], ['live'])
            self.assertEqual(block['down']['venue.capacity'][0]['fixture'], 'الأهلي x الزمالك')
            self.assertEqual(block['down']['venue.capacity'][0]['kickoff_cairo'], cairo(kickoff))
            self.assertTrue(any('الأهلي x الزمالك lost venue.capacity' in x for x in lines), lines)
            # A null reason is not an explanation, and the line says so rather than letting it read as one.
            self.assertTrue(any('no reason recorded' in x for x in lines), lines)
            self.assertFalse(V.md_should_write(True, block))
            # Owner 2026-12-08 (parent): a field leaving a fixture in the live window reports; it does not stop the
            # publish, because the row still renders either way. It carries its own check name so a wake can watch
            # for exactly it. If a live drop should halt a publish after all, this assertion and the blocking set
            # in validate_feeds.py are the two places to change.
            rc, health = gate(tmp)
            self.assertEqual(rc, 0)
            self.assertTrue(health['ok'])
            live = [r for r in health['reason_fields'] if r['check'] == 'live_fixture_field_dropped']
            self.assertEqual(len(live), 1)
            self.assertEqual(live[0]['count'], 1)
            self.assertFalse(live[0]['blocking'])
            self.assertIn('الأهلي x الزمالك', live[0]['detail'])
            self.assertEqual(health['match_details_baseline']['result'], 'fail')
            self.assertEqual(baselines(tmp), ['match_details_baseline_2026-12-07.json'])


class AStopWithTheValueStillStandingIsNotALoss(unittest.TestCase):
    """Owner 2026-12-09 (parent): 32 of 32 reported drops had their value standing in the published file.

    The build declined to restate the field this cycle and recorded that in `stopped`; the last published version
    stands. That is the stop mechanism working, and a report that calls it a loss teaches everyone to ignore the
    report. It counts as a loss only when the value is not in the file, and the stops get their own counter.
    """

    def _row_with_standing_value(self, tmp, stopped_field='venue.capacity', doc=None):
        key = '2026-12-08|20:00|ys:8654|ys:8549'
        kickoff = NOW + dt.timedelta(hours=2)
        build(tmp, {key: served_row(kickoff, stopped={'fields': [stopped_field]})},
              {key: baseline_row(kickoff)})
        if doc is not None:
            with open(os.path.join(tmp, 'match_details', 'a.json'), 'w', encoding='utf-8') as fh:
                json.dump(doc, fh, ensure_ascii=False)
        return key, kickoff

    def test_a_standing_value_is_not_a_drop(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._row_with_standing_value(tmp, doc={'venue': {'capacity': 5000}})
            block, lines = V.compare_match_details(tmp, NOW)
            self.assertNotIn('venue.capacity', block['down'])
            self.assertEqual([e['window'] for e in block['rewrite_skipped']['venue.capacity']], ['live'])
            self.assertFalse(any('lost venue.capacity' in x for x in lines), lines)
            rc, health = gate(tmp)
            self.assertEqual(rc, 0)
            self.assertFalse([r for r in health['reason_fields'] if r['check'] == 'live_fixture_field_dropped'])
            skipped = [r for r in health['reason_fields'] if r['check'] == 'field_rewrite_skipped']
            self.assertEqual(len(skipped), 1)
            self.assertEqual(skipped[0]['count'], 1)
            self.assertFalse(skipped[0]['blocking'])
            self.assertIn('published value stands', skipped[0]['detail'])

    def test_a_null_value_is_a_drop(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._row_with_standing_value(tmp, doc={'venue': {'capacity': None}})
            block, _lines = V.compare_match_details(tmp, NOW)
            self.assertEqual([e['window'] for e in block['down']['venue.capacity']], ['live'])
            self.assertNotIn('venue.capacity', block['rewrite_skipped'])

    def test_a_missing_file_is_a_drop(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._row_with_standing_value(tmp, doc=None)
            block, _lines = V.compare_match_details(tmp, NOW)
            self.assertEqual([e['window'] for e in block['down']['venue.capacity']], ['live'])


class TheSameDropOnAFinishedFixtureOnlyWarns(unittest.TestCase):
    def test_it_is_named_and_the_run_stays_green(self):
        with tempfile.TemporaryDirectory() as tmp:
            key = '2026-12-02|20:00|ys:8654|ys:8549'
            kickoff = NOW - dt.timedelta(days=5)
            old = 'match_details_baseline_%s.json' % (TODAY - dt.timedelta(days=1)).isoformat()
            build(tmp, {key: served_row(kickoff, stopped={'fields': ['venue.capacity']}, status='finished')},
                  {key: baseline_row(kickoff)}, baseline_name=old)
            block, lines = V.compare_match_details(tmp, NOW)
            self.assertEqual(block['result'], 'warn')
            self.assertEqual([e['window'] for e in block['down']['venue.capacity']], ['finished'])
            self.assertTrue(any('window finished' in x for x in lines), lines)
            self.assertTrue(V.md_should_write(True, block))
            rc, health = gate(tmp)
            self.assertEqual(rc, 0)
            self.assertTrue(health['ok'])
            # Owner 2026-12-08 (parent): the gate no longer writes the reference at all, on any run. The line
            # says which pinned file this run read, so a run that did not compare cannot read like one that did.
            self.assertTrue(any('pinned at' in x and 'never writes it' in x for x in
                                [r['detail'] for r in health['reports']]), health['reports'])
            self.assertEqual(baselines(tmp), [old])


class AVanishedEntryIsADropAndBlocksTheWrite(unittest.TestCase):
    def test_it_is_reported_by_key_and_the_write_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            keep = '2026-12-08|20:00|ys:8654|ys:8549'
            gone = '2026-12-09|18:00|ys:1|ys:2'
            kickoff = NOW + dt.timedelta(hours=2)
            build(tmp, {keep: served_row(kickoff)},
                  {keep: baseline_row(kickoff), gone: baseline_row(kickoff)})
            block, lines = V.compare_match_details(tmp, NOW)
            self.assertEqual(block['missing_entries'], [{'key': gone, 'window': 'unknown'}])
            self.assertEqual(block['result'], 'warn')
            self.assertTrue(any(gone in x for x in lines), lines)
            # The window of a vanished entry cannot be recovered, so it cannot be called live; but a
            # baseline written over it would make the loss permanent, so the write is refused anyway.
            self.assertFalse(V.md_should_write(True, block))
            self.assertFalse(V.md_should_write(False, block))
            rc, health = gate(tmp)
            self.assertEqual(rc, 0)
            self.assertEqual(health['match_details_baseline']['missing_entries'][0]['key'], gone)
            self.assertEqual(baselines(tmp), ['match_details_baseline_2026-12-07.json'])


class APinnedMoveWritesTheBytesThatPassedAndPrunes(unittest.TestCase):
    def test_the_new_file_carries_the_served_sha_and_the_old_one_is_deleted(self):
        with tempfile.TemporaryDirectory() as tmp:
            key = '2026-12-08|20:00|ys:8654|ys:8549'
            kickoff = NOW + dt.timedelta(hours=2)
            stopped = {'fields': ['venue.capacity'], 'reason': 'the last published version stands',
                       'reasons': {'venue.capacity': None}}
            index = build(tmp, {key: served_row(kickoff, stopped=stopped)},
                          {key: baseline_row(kickoff, stopped=stopped)},
                          baseline_name='match_details_baseline_%s.json'
                          % (TODAY - dt.timedelta(days=3)).isoformat())
            write_baseline(tmp, {key: baseline_row(kickoff)},
                           'match_details_baseline_%s.json' % (TODAY - dt.timedelta(days=20)).isoformat())
            with open(index, 'rb') as fh:
                served_sha = hashlib.sha256(fh.read()).hexdigest()
            block, _lines = V.compare_match_details(tmp, NOW)
            self.assertEqual(block['result'], 'pass')
            self.assertTrue(V.md_should_write(True, block))
            # Owner 2026-12-08 (parent): this is now the deliberate act, not something a green run does on its
            # way to being green. It refuses without a written reason, and the reason lands inside the file.
            self.assertIn('NOT written', V.write_match_details_baseline(tmp, NOW, block))
            self.assertFalse(os.path.exists(os.path.join(tmp, 'data', 'match_details_baseline_%s.json'
                                                         % TODAY.isoformat())))
            line = V.write_match_details_baseline(tmp, NOW, block, 'the details lane re-read the venue block')
            self.assertIn('pinned', line)
            self.assertIn('reason: the details lane re-read the venue block', line)
            names = baselines(tmp)
            self.assertIn('match_details_baseline_%s.json' % TODAY.isoformat(), names)
            self.assertIn('match_details_baseline_%s.json' % (TODAY - dt.timedelta(days=3)).isoformat(), names)
            self.assertNotIn('match_details_baseline_%s.json' % (TODAY - dt.timedelta(days=20)).isoformat(),
                             names)
            with open(os.path.join(tmp, 'data', 'match_details_baseline_%s.json' % TODAY.isoformat()),
                      encoding='utf-8') as fh:
                written = json.load(fh)
            self.assertEqual(written['index_sha256'], served_sha)
            self.assertEqual(written['entries'], 1)
            self.assertEqual(written['schema'], V.MD_BASELINE_SCHEMA)
            self.assertEqual(written['reason'], 'the details lane re-read the venue block')
            self.assertEqual(written['rows'][key]['probed'], True)
            self.assertEqual(written['rows'][key]['conflicts'], 0)
            # copied verbatim, not flattened, and a row that records nothing says null rather than false
            self.assertEqual(written['rows'][key]['stopped'], stopped)
            self.assertIsNone(written['rows'][key]['key_mismatch'])
            # the written file is itself readable as a baseline: a second run against it finds nothing
            again, _ = V.compare_match_details(tmp, NOW)
            self.assertEqual(again['result'], 'pass')
            self.assertEqual(again['down'], {})


class AFixtureThatStopsBeingReadIsADrop(unittest.TestCase):
    def test_probed_true_to_false_fails_on_a_live_fixture(self):
        with tempfile.TemporaryDirectory() as tmp:
            key = '2026-12-08|23:00|ys:8654|ys:8549'
            kickoff = NOW + dt.timedelta(hours=3)
            build(tmp, {key: served_row(kickoff, probed=False)},
                  {key: baseline_row(kickoff, probed=True)})
            block, lines = V.compare_match_details(tmp, NOW)
            self.assertEqual(block['result'], 'fail')
            self.assertEqual([e['window'] for e in block['down']['probed']], ['live'])
            self.assertEqual(block['not_probed'], {'count': 1, 'keys': [key]})
            self.assertTrue(any('lost probed' in x for x in lines), lines)
            self.assertFalse(V.md_should_write(True, block))
            # Owner 2026-12-08 (parent): a field leaving a fixture in the live window reports; it does not stop the
            # publish, because the row still renders either way. It carries its own check name so a wake can watch
            # for exactly it. If a live drop should halt a publish after all, this assertion and the blocking set
            # in validate_feeds.py are the two places to change.
            rc, health = gate(tmp)
            self.assertEqual(rc, 0)
            self.assertTrue(any(r['check'] == 'live_fixture_field_dropped' for r in health['reason_fields']))


class AConflictIncreaseDoesNotFail(unittest.TestCase):
    def test_it_is_reported_and_the_write_is_allowed(self):
        with tempfile.TemporaryDirectory() as tmp:
            key = '2026-12-08|20:00|ys:8654|ys:8549'
            kickoff = NOW + dt.timedelta(hours=2)
            old = 'match_details_baseline_%s.json' % (TODAY - dt.timedelta(days=1)).isoformat()
            build(tmp, {key: served_row(kickoff, conflicts=2)},
                  {key: baseline_row(kickoff, conflicts=0)}, baseline_name=old)
            block, lines = V.compare_match_details(tmp, NOW)
            self.assertEqual(block['result'], 'pass')
            self.assertEqual(block['conflicts_up'],
                             [{'key': key, 'fixture': 'الأهلي x الزمالك', 'from': 0, 'to': 2}])
            self.assertTrue(any('conflicts up on 1 row' in x for x in lines), lines)
            self.assertTrue(V.md_should_write(True, block))
            # a conflict count going up is reported, not a drop, so it does not stop a deliberate pin
            self.assertIn('pinned', V.write_match_details_baseline(tmp, NOW, block, 'conflicts counted for the first time'))
            self.assertIn('match_details_baseline_%s.json' % TODAY.isoformat(), baselines(tmp))
            with open(os.path.join(tmp, 'data', 'match_details_baseline_%s.json' % TODAY.isoformat()),
                      encoding='utf-8') as fh:
                written = json.load(fh)
            self.assertEqual(written['rows'][key]['conflicts'], 2)


class NoBaselineMeansNoComparisonAndNoWrite(unittest.TestCase):
    def test_it_says_so_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            build(tmp, {'2026-12-08|20:00|ys:8654|ys:8549': served_row(NOW + dt.timedelta(hours=2))})
            block, lines = V.compare_match_details(tmp, NOW)
            self.assertEqual(block['result'], 'skip')
            self.assertEqual(lines, ['match_details baseline: none found, comparison skipped'])
            self.assertFalse(V.md_should_write(True, block))
            # the reason is asked for first: an operator who tries to pin without saying why should hear about
            # that, not about the absence of a file to replace
            self.assertIn('NOT written', V.write_match_details_baseline(tmp, NOW, block))
            self.assertEqual(V.write_match_details_baseline(tmp, NOW, block, 'first pin'), '')
            rc, health = gate(tmp)
            self.assertEqual(rc, 0)
            self.assertEqual(health['match_details_baseline']['result'], 'skip')
            self.assertEqual(os.path.isdir(os.path.join(tmp, 'data')), False)


class AnUnknownSchemaIsNotGuessed(unittest.TestCase):
    def test_a_fourth_schema_skips_the_comparison(self):
        with tempfile.TemporaryDirectory() as tmp:
            key = '2026-12-08|20:00|ys:8654|ys:8549'
            kickoff = NOW + dt.timedelta(hours=2)
            build(tmp, {key: served_row(kickoff, stopped={'fields': ['venue.capacity']})},
                  {key: baseline_row(kickoff)}, schema='match_details_baseline/4')
            block, lines = V.compare_match_details(tmp, NOW)
            self.assertEqual(block['result'], 'skip')
            self.assertTrue(any('match_details_baseline/4' in x for x in lines), lines)


class TheWriteIsRefusedForAnIncompleteRun(unittest.TestCase):
    def test_a_run_that_checked_part_of_the_tree_cannot_become_the_reference(self):
        with tempfile.TemporaryDirectory() as tmp:
            key = '2026-12-08|20:00|ys:8654|ys:8549'
            kickoff = NOW + dt.timedelta(hours=2)
            build(tmp, {key: served_row(kickoff)}, {key: baseline_row(kickoff)})
            block, _lines = V.compare_match_details(tmp, NOW)
            self.assertEqual(block['result'], 'pass')
            self.assertFalse(V.md_should_write(True, block, 'checked part of the tree'))
            self.assertFalse(V.md_should_write(False, block))
            self.assertTrue(V.md_should_write(True, block))


class AForeignKeyOnALiveRowFails(unittest.TestCase):
    def test_key_mismatch_growing_is_a_drop_on_a_live_fixture(self):
        with tempfile.TemporaryDirectory() as tmp:
            key = '2026-12-08|20:00|ys:8654|ys:8549'
            kickoff = NOW + dt.timedelta(hours=2)
            foreign = '2026-12-02|20:15|ys:10261|ys:10260'
            build(tmp, {key: served_row(kickoff, key_mismatch=[foreign])},
                  {key: baseline_row(kickoff, key_mismatch=[])})
            block, lines = V.compare_match_details(tmp, NOW)
            self.assertEqual(block['result'], 'fail')
            self.assertEqual([e['window'] for e in block['down']['key_mismatch']], ['live'])
            self.assertEqual(block['key_mismatch'][0]['keys'], [foreign])
            self.assertTrue(any("another fixture's page" in x for x in lines), lines)
            self.assertFalse(V.md_should_write(True, block))
            # Owner 2026-12-08 (parent): a field leaving a fixture in the live window reports; it does not stop the
            # publish, because the row still renders either way. It carries its own check name so a wake can watch
            # for exactly it. If a live drop should halt a publish after all, this assertion and the blocking set
            # in validate_feeds.py are the two places to change.
            rc, health = gate(tmp)
            self.assertEqual(rc, 0)
            self.assertTrue(any(r['check'] == 'live_fixture_field_dropped' for r in health['reason_fields']))


class ANullKeyMismatchIsNotAPass(unittest.TestCase):
    def test_it_is_reported_as_now_recorded_and_is_not_a_drop(self):
        with tempfile.TemporaryDirectory() as tmp:
            key = '2026-12-08|20:00|ys:8654|ys:8549'
            kickoff = NOW + dt.timedelta(hours=2)
            foreign = '2026-12-02|20:15|ys:10261|ys:10260'
            build(tmp, {key: served_row(kickoff, key_mismatch=[foreign])},
                  {key: baseline_row(kickoff, key_mismatch=None)})
            block, lines = V.compare_match_details(tmp, NOW)
            # null means the baseline never recorded the field: that is unknown, not clean, and not a drop
            self.assertEqual(block['result'], 'pass')
            self.assertEqual(block['down'], {})
            self.assertEqual(block['key_mismatch'][0]['keys'], [foreign])
            self.assertTrue(block['key_mismatch'][0]['recorded'])
            self.assertTrue(any('now records key_mismatch' in x for x in lines), lines)
            self.assertTrue(V.md_should_write(True, block))


class AnUnchangedIndexIsNotRewritten(unittest.TestCase):
    """A baseline that already describes these bytes is left alone: the question it answers is unchanged.

    taken_at_utc is when the snapshot was taken, not when it was last verified, so a rewrite whose only
    difference is that field would put a commit in the history saying something happened when nothing did.
    """

    def test_the_file_is_untouched_and_the_skip_is_said_out_loud(self):
        with tempfile.TemporaryDirectory() as tmp:
            key = '2026-12-08|20:00|ys:8654|ys:8549'
            kickoff = NOW + dt.timedelta(hours=2)
            index = build(tmp, {key: served_row(kickoff)})
            with open(index, 'rb') as fh:
                served_sha = hashlib.sha256(fh.read()).hexdigest()
            write_baseline(tmp, {key: baseline_row(kickoff)}, 'match_details_baseline_2026-12-07.json',
                           index_sha=served_sha)
            path = os.path.join(tmp, 'data', 'match_details_baseline_2026-12-07.json')
            with open(path, 'rb') as fh:
                before = hashlib.sha256(fh.read()).hexdigest()
            block, _lines = V.compare_match_details(tmp, NOW)
            self.assertTrue(V.md_should_write(True, block))
            line = V.write_match_details_baseline(tmp, NOW, block, 'pinning the same bytes again')
            self.assertIn('unchanged, not rewritten', line)
            self.assertIn(served_sha[:12], line)
            with open(path, 'rb') as fh:
                self.assertEqual(hashlib.sha256(fh.read()).hexdigest(), before)
            self.assertEqual(baselines(tmp), ['match_details_baseline_2026-12-07.json'])


class AMissingShaIsWrittenRatherThanAssumed(unittest.TestCase):
    def test_a_baseline_with_no_index_sha_is_rewritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            key = '2026-12-08|20:00|ys:8654|ys:8549'
            kickoff = NOW + dt.timedelta(hours=2)
            index = build(tmp, {key: served_row(kickoff)})
            with open(index, 'rb') as fh:
                served_sha = hashlib.sha256(fh.read()).hexdigest()
            write_baseline(tmp, {key: baseline_row(kickoff)}, 'match_details_baseline_2026-12-07.json',
                           index_sha=None)
            block, _lines = V.compare_match_details(tmp, NOW)
            self.assertIn('pinned', V.write_match_details_baseline(tmp, NOW, block, 'a sha-less baseline cannot be trusted'))
            with open(os.path.join(tmp, 'data', 'match_details_baseline_%s.json' % TODAY.isoformat()),
                      encoding='utf-8') as fh:
                self.assertEqual(json.load(fh)['index_sha256'], served_sha)

    def test_a_baseline_that_cannot_be_read_is_rewritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            key = '2026-12-08|20:00|ys:8654|ys:8549'
            kickoff = NOW + dt.timedelta(hours=2)
            build(tmp, {key: served_row(kickoff)}, {key: baseline_row(kickoff)})
            block, _lines = V.compare_match_details(tmp, NOW)
            # the file was readable when it was compared and is not now: cannot prove, so write
            with open(os.path.join(tmp, 'data', 'match_details_baseline_2026-12-07.json'), 'w',
                      encoding='utf-8') as fh:
                fh.write('{not json')
            self.assertIn('pinned', V.write_match_details_baseline(tmp, NOW, block, 'the pinned file does not parse'))


class TheReportLinePrintsUtc(unittest.TestCase):
    """A bare number under the label "kickoff" reads as whatever clock the reader assumes.

    The baseline row is keyed and filed in UTC (2026-12-07|12:15|... and match_details/2026_12_07_12_15_...json).
    The human line printed the Cairo value under that bare label, and a reader took it for the stored kickoff,
    concluded the baseline was written in Cairo time and was about to re-baseline a healthy file. The line now
    prints UTC - the same clock as the key, the file name and match_live - and the Cairo value stays in the
    structured entry under its own name.
    """

    def test_the_kickoff_in_the_line_is_utc(self):
        with tempfile.TemporaryDirectory() as tmp:
            key = '2026-12-08|20:00|ys:8654|ys:8549'
            kickoff = NOW + dt.timedelta(hours=2)
            build(tmp, {key: served_row(kickoff, stopped={'fields': ['venue.capacity']})},
                  {key: baseline_row(kickoff)})
            block, lines = V.compare_match_details(tmp, NOW)
            said = [x for x in lines if 'kickoff' in x]
            self.assertTrue(said, lines)
            utc = kickoff.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%MZ')
            for line in said:
                stamp = line.split('kickoff ', 1)[1].split(',', 1)[0].strip()
                self.assertTrue(stamp.endswith('Z'), line)
                self.assertEqual(stamp, utc, line)
            item = block['down']['venue.capacity'][0]
            self.assertEqual(item['kickoff_utc'], utc)
            self.assertEqual(item['kickoff_cairo'], cairo(kickoff))

    def test_a_key_mismatch_line_is_utc_too(self):
        with tempfile.TemporaryDirectory() as tmp:
            key = '2026-12-08|20:00|ys:8654|ys:8549'
            kickoff = NOW + dt.timedelta(hours=2)
            build(tmp, {key: served_row(kickoff, key_mismatch=['home_ar'])},
                  {key: baseline_row(kickoff, key_mismatch=[])})
            block, lines = V.compare_match_details(tmp, NOW)
            said = [x for x in lines if 'key_mismatch' in x and 'kickoff' in x]
            self.assertTrue(said, lines)
            utc = kickoff.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%MZ')
            for line in said:
                stamp = line.split('kickoff ', 1)[1].split(',', 1)[0].strip()
                self.assertEqual(stamp, utc, line)


class ADropNeedsAStateAndAReason(unittest.TestCase):
    """A drop is explained by what happened AND why - not by matching one token in an allowlist.

    The gate used to accept a single state, `not_played`, so a correction the details lane had already written
    out in words could never pass: the row said the venue came from another match's page, cited the id, and the
    gate still called it unexplained, and would have gone on doing so for every new kind of correction until
    someone edited the gate. The state is now a denylist (probed_empty, not_probed, no_source are not
    corrections) and the written reason is mandatory, so a new legitimate state needs no gate edit and an
    invented one buys nothing.
    """

    WRONG_PAGE = ['2026-12-07|16:00|ys:101919|ys:101904', '2026-12-07|16:00|ys:102111|ys:8577',
                  '2026-12-07|15:00|ys:101918|ys:101917', '2026-12-07|15:00|ys:102112|ys:8578',
                  '2026-12-07|13:00|ys:101920|ys:101921']

    def run_fields(self, rows):
        res = {'errors': [], 'warnings': [], 'reports': [], 'metrics': {}, 'sets': {}}
        V.check_dropped_fields(res, rows, {})
        return res

    def test_the_five_wrong_page_rows_pass_with_the_cited_id(self):
        rows = [(key, {'dropped': ['venue'],
                       'absent': {'venue': 'source_wrong_match'},
                       'stopped': {'fields': ['venue'],
                                   'reasons': {'venue': 'the venue on this page belongs to match ys:9000%d, '
                                                        'not this fixture, so it is not published' % i}}})
                for i, key in enumerate(self.WRONG_PAGE)]
        res = self.run_fields(rows)
        self.assertEqual(res['errors'], [], res['errors'])
        detail = ' '.join(r['detail'] for r in res['reports'] if r['check'] == 'field_dropped_explained')
        self.assertIn('source_wrong_match 5', detail)
        self.assertIn('ys:9000', detail)
        self.assertEqual(len(res['sets']['dropped_explained']), 5)
        self.assertEqual(res['sets']['dropped'], [])

    def test_probed_empty_still_fails(self):
        res = self.run_fields([('k1', {'dropped': ['venue'],
                                       'absent': {'venue': 'probed_empty'},
                                       'stopped': {'fields': ['venue'],
                                                   'reasons': {'venue': 'a page was read and did not carry it'}}})])
        self.assertEqual([e['check'] for e in res['errors']], ['field_dropped'])
        self.assertIn('probed_empty', res['errors'][0]['detail'])

    def test_a_new_state_with_no_reason_still_fails(self):
        res = self.run_fields([('k2', {'dropped': ['venue'], 'absent': {'venue': 'page_moved_somewhere'}})])
        self.assertEqual([e['check'] for e in res['errors']], ['field_dropped'])
        self.assertIn('no written reason', res['errors'][0]['detail'])

    def test_not_played_with_no_reason_now_fails(self):
        # The behaviour change: this is the one state the gate used to accept on its own.
        res = self.run_fields([('k3', {'dropped': ['goals'], 'absent': {'goals': 'not_played'}})])
        self.assertEqual([e['check'] for e in res['errors']], ['field_dropped'])
        self.assertIn('not_played', res['errors'][0]['detail'])

    def test_not_played_with_a_reason_passes(self):
        res = self.run_fields([('k4', {'dropped': ['goals'], 'absent': {'goals': 'not_played'},
                                       'stopped': {'fields': ['goals'],
                                                   'reasons': {'goals': 'the fixture was abandoned before '
                                                                        'a goal was scored'}}})])
        self.assertEqual(res['errors'], [])
        self.assertIn('not_played 1', res['reports'][0]['detail'])

    def test_the_error_names_which_field_each_loss_was(self):
        # Eight unexplained losses are not one number: a score that left a goal list and a venue that never
        # arrived have different causes and different owners, so the line states each field's own share.
        rows = [('a%d' % i, {'dropped': ['goal_list_score'], 'absent': {'goal_list_score': 'probed_empty'}})
                for i in range(4)]
        rows += [('b%d' % i, {'dropped': ['venue'], 'absent': {'venue': 'probed_empty'}}) for i in range(3)]
        rows += [('c0', {'dropped': ['referee'], 'absent': {'referee': 'probed_empty'}})]
        res = self.run_fields(rows)
        self.assertEqual([e['check'] for e in res['errors']], ['field_dropped'])
        err = res['errors'][0]
        self.assertEqual(err['count'], 8)
        self.assertIn('by field', err['detail'])
        self.assertIn('goal_list_score 4', err['detail'])
        self.assertIn('venue 3', err['detail'])
        self.assertIn('referee 1', err['detail'])
        self.assertLess(err['detail'].index('goal_list_score 4'), err['detail'].index('venue 3'))

    def test_a_reason_written_as_a_sentence_is_filed_under_a_stable_label(self):
        # The goal-list rows write the whole reason into absent. Filing the group under that sentence printed it
        # as a heading and then repeated it as the reason, so a sentence state is filed as reason_in_absent.
        rows = [('g%d' % i, {'dropped': ['goals'],
                             'absent': {'goals': 'the goal list read for this fixture says 3-%d and the score '
                                                 'says %d-1, so the list is not published and the score stands'
                                                 % (i, i + 2)}}) for i in range(3)]
        res = self.run_fields(rows)
        self.assertEqual(res['errors'], [])
        detail = [r['detail'] for r in res['reports'] if r['check'] == 'field_dropped_explained'][0]
        self.assertIn('reason_in_absent 3 (', detail)
        # the sentence is the reason, printed once per example, and never used as the group heading
        self.assertEqual(detail.count('the goal list read for this fixture says'), 2)
        self.assertEqual(detail.split('reason_in_absent')[0].count('the goal list'), 0)

    def test_a_refusal_because_the_sources_disagree_is_counted_apart(self):
        # The goal-list case: the row writes the reason as a sentence in absent, and it is not a lost value.
        goal = 'the goal list read for this fixture says 1-0 and the score says 2-0, so the list is not published'
        res = self.run_fields([('k5', {'dropped': ['goals'], 'absent': {'goals': goal}})])
        self.assertEqual(res['errors'], [])
        self.assertIn('field_dropped_explained', [r['check'] for r in res['reports']])
        # and a row that lost the same field with no account at all is a loss, counted on its own
        res2 = self.run_fields([('k6', {'dropped': ['goals'], 'absent': {}})])
        self.assertEqual([e['check'] for e in res2['errors']], ['field_dropped'])
        self.assertIn('no state recorded', res2['errors'][0]['detail'])


class TheBaselineIsPinned(unittest.TestCase):
    """A baseline the measured thing can rewrite is not a baseline.

    Owner 2026-12-08 (parent): the gate used to write a fresh reference on its way to green and the workflow
    committed it, so every green run ratified whatever state it found and the trend line reset each time. The
    reference is committed and immutable now. The gate reads it and never writes it; moving it is a deliberate act
    that carries a written reason and names the rows it covers, and it lands as its own commit.
    """

    def test_the_ordinary_run_writes_nothing_and_says_which_file_it_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            key = '2026-12-08|20:00|ys:8654|ys:8549'
            kickoff = NOW + dt.timedelta(hours=2)
            build(tmp, {key: served_row(kickoff)}, {key: baseline_row(kickoff)})
            before = baselines(tmp)
            rc, health = gate(tmp)
            self.assertEqual(rc, 0)
            self.assertEqual(baselines(tmp), before)
            self.assertTrue(any('pinned at' in r['detail'] and 'never writes it' in r['detail']
                                for r in health['reports']), health['reports'])

    def test_pinning_without_a_reason_is_refused_before_anything_is_written(self):
        with tempfile.TemporaryDirectory() as tmp:
            key = '2026-12-08|20:00|ys:8654|ys:8549'
            kickoff = NOW + dt.timedelta(hours=2)
            build(tmp, {key: served_row(kickoff)}, {key: baseline_row(kickoff)})
            before = baselines(tmp)
            # called directly: the refusal happens before the run, so there is no health.json to read afterwards,
            # which is the point - nothing is written and no verdict is published
            rc = V.main(['--dir', tmp, '--health', os.path.join(tmp, 'health', 'health.json'),
                         '--baseline', os.path.join(tmp, 'health', 'baseline.json'),
                         '--history', os.path.join(tmp, 'health', 'history.json'),
                         '--only', 'match_details/index.json', '--quiet', '--pin-baseline'])
            self.assertEqual(rc, 2)
            self.assertEqual(baselines(tmp), before)
            self.assertFalse(os.path.exists(os.path.join(tmp, 'health', 'health.json')))

    def test_a_pinned_file_with_no_written_reason_says_so(self):
        with tempfile.TemporaryDirectory() as tmp:
            key = '2026-12-08|20:00|ys:8654|ys:8549'
            kickoff = NOW + dt.timedelta(hours=2)
            build(tmp, {key: served_row(kickoff)}, {key: baseline_row(kickoff)})
            _rc, health = gate(tmp)
            checks = [w['check'] for w in health['files']['match_details/index.json']['warnings']]
            self.assertIn('baseline_without_reason', checks)

    def test_a_pinned_file_edited_in_the_working_tree_says_so(self):
        block = {'baseline': 'data/match_details_baseline_2026-12-07.json'}
        self.assertEqual(V.baseline_dirty_warning(block, None), None)          # not a repo: cannot tell
        self.assertEqual(V.baseline_dirty_warning(block, []), None)            # clean tree
        self.assertEqual(V.baseline_dirty_warning({}, ['data/x.json']), None)  # nothing pinned
        hit = V.baseline_dirty_warning(block, ['data/match_details_baseline_2026-12-07.json'])
        self.assertEqual(hit[0], 'baseline_not_committed')
        self.assertIn('nobody committed', hit[1])


class TheIndexMustNotBeOlderThanTheCentre(unittest.TestCase):
    """A health check on an artefact nothing is producing is a check that stays green about the wrong thing.

    Owner 2026-12-08 (parent): the details build stopped at 03:40Z because a guard ahead of it failed on two files
    the worker does not serve, and the gate went on reporting about the index for hours - 58 minutes behind the
    centre it is built from, and growing. So the index's own stamp is compared with the centre's.
    """

    def _tree(self, tmp, index_stamp, centre_stamp=None):
        os.makedirs(os.path.join(tmp, 'match_details'), exist_ok=True)
        # one row, not an empty index: an empty records collection is itself blocking (empty_records), and this
        # test is about the stamp, so the tree has to be one that would otherwise pass
        doc = {'schema': 'match_details/1', 'counts': {},
               'matches': {'2026-12-08|20:00|ys:8654|ys:8549': {
                   'kickoff_utc': '2026-12-08T18:00:00Z', 'home_ar': 'الأهلي', 'away_ar': 'الزمالك',
                   'has': {}, 'absent': {}, 'probed': True}}}
        if index_stamp:
            doc['updated_at'] = index_stamp
        with open(os.path.join(tmp, 'match_details', 'index.json'), 'w', encoding='utf-8') as fh:
            json.dump(doc, fh)
        if centre_stamp is not None:
            with open(os.path.join(tmp, 'match_center.json'), 'w', encoding='utf-8') as fh:
                json.dump({'updated_at': centre_stamp, 'matches': []}, fh)

    def _checks(self, health):
        return {e['check']: e['count'] for e in health['files']['match_details/index.json']['errors']}

    def test_an_index_behind_the_centre_is_named_with_both_stamps(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._tree(tmp, '2026-12-08T03:40:24Z', '2026-12-08T04:38:23Z')
            rc, health = gate(tmp)
            self.assertEqual(self._checks(health).get('details_index_behind_centre'), 1)
            detail = [e['detail'] for e in health['files']['match_details/index.json']['errors']
                      if e['check'] == 'details_index_behind_centre'][0]
            self.assertIn('58 minutes behind', detail)
            self.assertIn('2026-12-08T03:40:24Z', detail)
            # reporting, not blocking: the file parses and the app can draw it, it is just out of date
            self.assertNotIn('details_index_behind_centre', V.BLOCKING_CHECKS)
            self.assertEqual(rc, 0)
            self.assertTrue(health['ok'])

    def test_an_index_inside_the_allowance_is_quiet(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._tree(tmp, '2026-12-08T04:00:00Z', '2026-12-08T04:10:00Z')
            _rc, health = gate(tmp)
            self.assertNotIn('details_index_behind_centre', self._checks(health))

    def test_a_stamp_that_cannot_be_read_is_not_read_as_fresh_or_stale(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._tree(tmp, None, '2026-12-08T04:38:23Z')
            _rc, health = gate(tmp)
            self.assertNotIn('details_index_behind_centre', self._checks(health))

    def test_the_gap_is_measured_against_the_centre_in_the_same_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._tree(tmp, '2026-12-08T03:40:24Z', '2026-12-08T04:38:23Z')
            minutes, centre, index = V.index_lag(tmp)
            self.assertEqual(round(minutes), 58)
            self.assertEqual(centre, '2026-12-08T04:38:23Z')
            self.assertEqual(index, '2026-12-08T03:40:24Z')


if __name__ == '__main__':
    unittest.main()
