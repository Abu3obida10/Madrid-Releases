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


def gate(tmp):
    """Run the gate the way CI does, limited to the details index, and return the exit code and health."""
    health = os.path.join(tmp, 'health', 'health.json')
    rc = V.main(['--dir', tmp, '--health', health, '--baseline', os.path.join(tmp, 'health', 'baseline.json'),
                 '--history', os.path.join(tmp, 'health', 'history.json'), '--only', 'match_details/index.json',
                 '--quiet'])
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
            rc, health = gate(tmp)
            self.assertEqual(rc, 1)
            self.assertFalse(health['ok'])
            self.assertEqual(health['match_details_baseline']['result'], 'fail')
            self.assertEqual(baselines(tmp), ['match_details_baseline_2026-12-07.json'])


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
            # This run used --only, so it checked part of the tree and may not become the reference.
            self.assertTrue(any('not written' in x for x in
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


class APassingRunWritesTheBytesThatPassedAndPrunes(unittest.TestCase):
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
            line = V.write_match_details_baseline(tmp, NOW, block)
            self.assertIn('written', line)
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
            rc, _health = gate(tmp)
            self.assertEqual(rc, 1)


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
            self.assertIn('written', V.write_match_details_baseline(tmp, NOW, block))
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
            self.assertEqual(V.write_match_details_baseline(tmp, NOW, block), '')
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
            rc, _health = gate(tmp)
            self.assertEqual(rc, 1)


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
            line = V.write_match_details_baseline(tmp, NOW, block)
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
            self.assertIn('written', V.write_match_details_baseline(tmp, NOW, block))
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
            self.assertIn('written', V.write_match_details_baseline(tmp, NOW, block))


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


if __name__ == '__main__':
    unittest.main()
