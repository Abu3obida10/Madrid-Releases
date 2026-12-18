"""The sweeper that re-reads a finished fixture whose row carries no read stamp.

Owner 2026-12-15 (parent): measured on the served centre, 410 finished rows, 176 carrying `score_read_at_utc`, 234
with a score and no read stamp. 233 of the 234 carried `reads.score.read_at_utc` equal to their own `read_at_utc` to
the second, reader "unknown" - the row clock in a field named for a read, written by `published_state.shape_row`.

What these tests pin, in the owner's own conditions:
  * two slots a cycle, and a live or upcoming row is never one of them;
  * the number that moves is rows carrying `score_read_at_utc`, so the stamp lands on the centre row, not in a
    sidecar;
  * no stamp means no clock, so the unstamped sort by kickoff and the stamped by their read;
  * a `reads{}` entry is a read, never the moment the row was written.
"""
import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # workflow_steps
import published_state as P  # noqa: E402
import sweep_finished_scores as S  # noqa: E402

NOW = time.mktime(time.strptime('2026-12-15T12:00:00', '%Y-%m-%dT%H:%M:%S'))


def row(key, ko, status='finished', score=(2, 1), read_at=None, stamp=None):
    r = {'match_key': key, 'kickoff_utc': ko, 'status': status,
         'score_home': score[0] if score else None, 'score_away': score[1] if score else None}
    if read_at:
        r['read_at_utc'] = read_at
    if stamp:
        r['score_read_at_utc'] = stamp
    return r


def centre(*rows):
    return {'matches': list(rows)}


def ids_for(*keys):
    # the map inside data/fixture_365_ids.json: pick() takes the inner dict, main() unwraps .fixtures for it
    return {k: {'game_365_id': 'g-%s' % k} for k in keys}


class TheSweepTakesTheLastTwoSlots(unittest.TestCase):
    def test_a_live_or_upcoming_row_is_never_picked_and_is_reported(self):
        c = centre(row('live|1', '2026-12-15T11:30:00Z', status='live'),
                   row('ahead|2', '2026-12-15T18:00:00Z', status='not_started'),
                   row('done|3', '2026-12-02T10:00:00Z'))
        picked, refused, queue_len, _no_id, _resting = S.pick(c, ids_for('live|1', 'ahead|2', 'done|3'), 2, NOW)
        self.assertEqual(['done|3'], [k for _t, k, _g in picked],
                         'a live or upcoming fixture is a slot this lane may not take')
        self.assertEqual(2, refused, 'the rows it refused are counted, not silently dropped')
        self.assertEqual(1, queue_len)

    def test_two_slots_and_the_empty_one_is_reported(self):
        c = centre(*[row('done|%d' % i, '2026-12-0%dT10:00:00Z' % (i + 1)) for i in range(5)])
        picked, _r, queue_len, _no_id, _resting = S.pick(c, ids_for(*['done|%d' % i for i in range(5)]), 2, NOW)
        self.assertEqual(2, len(picked), 'two slots a cycle, never more')
        self.assertEqual(5, queue_len, 'the queue length is the whole backlog, not the slots')

        one = centre(row('done|1', '2026-12-02T10:00:00Z'))
        picked, _r, _q, _no_id, _resting = S.pick(one, ids_for('done|1'), 2, NOW)
        self.assertEqual(1, len(picked))
        self.assertEqual(1, 2 - len(picked), 'an empty slot is counted so a stalled lane is visible')

    def test_a_row_with_no_game_id_is_not_picked(self):
        c = centre(row('done|1', '2026-12-02T10:00:00Z'))
        picked, _r, _q, _no_id, _resting = S.pick(c, {}, 2, NOW)
        self.assertEqual([], picked, 'a row with nothing to read is not a read')

    def test_the_run_prints_the_slots_it_took(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        cpath, ipath = os.path.join(d, 'c.json'), os.path.join(d, 'i.json')
        json.dump(centre(row('done|1', '2026-12-02T10:00:00Z')), open(cpath, 'w'))
        json.dump({'fixtures': ids_for('done|1')}, open(ipath, 'w'))
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            S.main(['--slots', '2', '--dry-run', '--centre', cpath, '--ids', ipath])
        out = buf.getvalue()
        self.assertIn('slots taken: 1 of 2', out)
        self.assertIn('empty slots: 1', out)
        self.assertIn('live or upcoming rows refused: 0', out)
        self.assertIn('done|1', out)



class TheRecordIsWrittenAfterEveryRead(unittest.TestCase):
    """Owner 2026-12-15: "a sweeper that reads a row and throws the read away is worse than no sweeper, because the
    number says it worked and it did not". A run cancelled by the lane's concurrency keeps nothing written at the end
    of it, so the file is rewritten the moment each read lands."""

    def test_the_first_read_is_on_disk_before_the_second_one_starts(self):
        import contextlib
        import io
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        cpath, ipath = os.path.join(d, 'c.json'), os.path.join(d, 'i.json')
        opath = os.path.join(d, 'sweep.json')
        json.dump(centre(row('done|1', '2026-12-01T10:00:00Z'), row('done|2', '2026-12-02T10:00:00Z')),
                  open(cpath, 'w'))
        json.dump({'fixtures': ids_for('done|1', 'done|2')}, open(ipath, 'w'))

        seen = {}

        def fake_read(gid, timeout=25):
            seen.setdefault('calls', []).append(gid)
            if len(seen['calls']) == 2:
                # the second read starts here: the first one must already be in the record
                with open(opath, encoding='utf-8') as fh:
                    on_disk = json.load(fh)
                seen['mid_run'] = list(on_disk.get('reads') or {})
            return {'homeCompetitor': {'score': 2}, 'awayCompetitor': {'score': 1}}

        from unittest import mock
        buf = io.StringIO()
        with mock.patch.object(S, 'read_game', fake_read), contextlib.redirect_stdout(buf):
            S.main(['--slots', '2', '--centre', cpath, '--ids', ipath, '--out', opath, '--pause', '0'])
        self.assertEqual(['done|1'], seen.get('mid_run'),
                         'the record must be on disk before the next read starts')
        with open(opath, encoding='utf-8') as fh:
            final = json.load(fh)
        self.assertEqual({'done|1', 'done|2'}, set(final['reads']))
        self.assertEqual(2, final['counts']['taken'])
        self.assertEqual(0, final['counts']['empty_slots'])

    def test_a_failed_read_is_recorded_too(self):
        import contextlib
        import io
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        cpath, ipath = os.path.join(d, 'c.json'), os.path.join(d, 'i.json')
        opath = os.path.join(d, 'sweep.json')
        json.dump(centre(row('done|1', '2026-12-01T10:00:00Z')), open(cpath, 'w'))
        json.dump({'fixtures': ids_for('done|1')}, open(ipath, 'w'))

        def boom(gid, timeout=25):
            raise OSError('connection reset')

        from unittest import mock
        with mock.patch.object(S, 'read_game', boom), contextlib.redirect_stdout(io.StringIO()):
            S.main(['--slots', '2', '--centre', cpath, '--ids', ipath, '--out', opath, '--pause', '0'])
        with open(opath, encoding='utf-8') as fh:
            final = json.load(fh)
        self.assertEqual(0, final['counts']['taken'])
        self.assertEqual(1, final['counts']['failed'])
        self.assertEqual(1, final['counts']['empty_slots'])
        self.assertEqual('done|1', final['failed'][0]['match_key'],
                         'a read that failed is a record, not a silence')

class TheOrderIsKickoffForTheUnstampedAndReadForTheStamped(unittest.TestCase):
    def test_an_unstamped_row_comes_before_a_stamped_one(self):
        c = centre(row('stamped|old', '2026-11-20T10:00:00Z', stamp='2026-12-14T10:00:00Z'),
                   row('unstamped|new', '2026-12-10T10:00:00Z'))
        picked, _r, _q, _no_id, _resting = S.pick(c, ids_for('stamped|old', 'unstamped|new'), 1, NOW)
        self.assertEqual('unstamped|new', picked[0][1],
                         'a row with no clock is the worst state: it has no read to be ordered by')

    def test_unstamped_by_kickoff_then_stamped_by_read(self):
        c = centre(row('s1', '2026-11-01T10:00:00Z', stamp='2026-12-13T10:00:00Z'),
                   row('s2', '2026-11-02T10:00:00Z', stamp='2026-12-10T10:00:00Z'),
                   row('u1', '2026-12-05T10:00:00Z'),
                   row('u2', '2026-12-01T10:00:00Z'))
        picked, _r, _q, _no_id, _resting = S.pick(c, ids_for('s1', 's2', 'u1', 'u2'), 4, NOW)
        self.assertEqual(['u2', 'u1', 's2', 's1'], [k for _t, k, _g in picked])

    def test_a_row_read_a_moment_ago_rests_for_a_day(self):
        """2026-12-18 (parent 11:30 EET): one row was re-read eighteen times in 120 runs. A stamped row read inside
        24 hours is not due again - re-reading it spends a request and teaches nothing."""
        c = centre(row('just|read', '2026-12-15T10:00:00Z', stamp='2026-12-17T23:00:00Z'))
        picked, _r, _q, _no_id, resting = S.pick(c, ids_for('just|read'), 1, NOW)
        self.assertEqual([], picked)
        self.assertEqual(1, resting)

    def test_a_row_read_before_the_rest_window_is_due_again(self):
        # NOW is 2026-12-15T12:00, so this stamp is five days old - past the rest window
        c = centre(row('long|ago', '2026-12-10T10:00:00Z', stamp='2026-12-10T10:00:00Z'))
        picked, _r, _q, _no_id, _resting = S.pick(c, ids_for('long|ago'), 1, NOW)
        self.assertEqual(['long|ago'], [k for _t, k, _g in picked])

    def test_a_row_with_no_game_id_is_counted_not_silently_skipped(self):
        """The eleven rows with a score and no clock could not be swept at all: ten of them have no game id in
        data/fixture_365_ids.json, and this was a silent `continue`, so the queue looked healthy while the six slots
        went to rows that were already stamped."""
        c = centre(row('no|id', '2026-12-10T10:00:00Z'))
        picked, _r, _q, no_id, _resting = S.pick(c, {}, 1, NOW)
        self.assertEqual([], picked)
        self.assertEqual(1, no_id)


class TheStampLandsOnTheCentreRow(unittest.TestCase):
    """The owner's most important condition: if the lane reads and the measured number does not move, the lane works
    and the number lies. The only writer of `score_read_at_utc` is the centre's page applier, so the test drives it."""

    def setUp(self):
        import build_match_center as B
        self.B = B

    def test_a_page_that_agrees_stamps_the_row(self):
        rec = {'match_key': 'k', 'score_home': 2, 'score_away': 1}
        page = {'page_id': '4886735', 'source_url': 'https://webws.365scores.com/web/game/?gameId=4886735',
                'read_at_utc': '2026-12-15T12:03:00Z', 'score_home': 2, 'score_away': 1}
        self.assertTrue(self.B.name_the_page_a_lane_score_was_read_from(rec, page))
        self.assertEqual('2026-12-15T12:03:00Z', rec['score_read_at_utc'])
        self.assertIn('gameId=4886735', rec['score_read_url'])

    def test_a_page_that_disagrees_stamps_nothing(self):
        rec = {'match_key': 'k', 'score_home': 2, 'score_away': 1}
        page = {'page_id': '1', 'source_url': 'u', 'read_at_utc': '2026-12-15T12:03:00Z',
                'score_home': 3, 'score_away': 1}
        self.assertFalse(self.B.name_the_page_a_lane_score_was_read_from(rec, page))
        self.assertNotIn('score_read_at_utc', rec, 'a page that states another number proves nothing about this row')

    def test_the_sweep_record_is_read_as_a_page(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        p = os.path.join(d, 'sweep.json')
        json.dump({'reads': {'k': {'match_key': 'k', 'game_365_id': 'g1', 'score_home': 2, 'score_away': 1,
                                   'read_at_utc': '2026-12-15T12:03:00Z'}}}, open(p, 'w'))
        old = self.B.SCORE_SWEEP_READS
        self.B.SCORE_SWEEP_READS = p
        try:
            pages = self.B.load_score_sweep_pages()
        finally:
            self.B.SCORE_SWEEP_READS = old
        self.assertIn('k', pages)
        rec = {'match_key': 'k', 'score_home': 2, 'score_away': 1}
        self.assertTrue(self.B.name_the_page_a_lane_score_was_read_from(rec, pages['k']))
        self.assertEqual('2026-12-15T12:03:00Z', rec['score_read_at_utc'])


class AReadsEntryIsNotTheRowClock(unittest.TestCase):
    def test_shape_row_writes_no_read_from_the_row_clock(self):
        shaped = P.shape_row({'status': 'finished', 'read_at_utc': '2026-12-05T23:06:52Z',
                              'source_url': 'https://www.ysscores.com/ar/match/6054697/x'})
        self.assertEqual({}, shaped['reads'],
                         'the moment the row was written is not a read, and a field named for a read must not carry it')

    def test_shape_row_writes_the_read_when_a_read_is_known(self):
        shaped = P.shape_row({'status': 'finished', 'read_at_utc': '2026-12-05T23:06:52Z',
                              'score_read_at_utc': '2026-12-15T11:32:48Z',
                              'score_read_url': 'https://webws.365scores.com/web/game/?gameId=4886735'})
        self.assertEqual('2026-12-15T11:32:48Z', shaped['reads']['score']['read_at_utc'])
        self.assertIn('gameId=4886735', shaped['reads']['score']['url'])



class TheSweepIsTheLastReaderBeforeTheBuild(unittest.TestCase):
    """The owner's slot rule is about order, so it is checked in the lane and not only in the pick list: the sweep must
    run after every live and upcoming reader, and before the build that applies its record."""

    WF = os.path.join(ROOT, '.github', 'workflows', 'refresh-centre.yml')

    def _lines(self):
        import workflow_steps as W
        bodies = [s['run'] or '' for s in W.steps(self.WF)]
        return [ln for b in bodies for ln in W.command_lines(b)]

    def test_the_sweep_runs_after_the_readers_and_before_the_build(self):
        lines = self._lines()
        idx = next((i for i, ln in enumerate(lines) if 'sweep_finished_scores.py' in ln), None)
        self.assertIsNotNone(idx, 'no step runs the sweep at all')
        for reader in ('backfill_scores.py', 'backfill_venue_referee_365.py', 'read_row_pages.py'):
            self.assertTrue(any(reader in ln for ln in lines[:idx]),
                            '%s must finish before the sweep takes a slot' % reader)
        build = next((i for i, ln in enumerate(lines) if 'build_match_center.py' in ln), None)
        self.assertIsNotNone(build)
        self.assertLess(idx, build, 'the centre must apply the sweep record in the same run')

    def test_six_slots_and_the_record_pushed_per_read(self):
        lines = self._lines()
        run = next((ln for ln in lines if 'sweep_finished_scores.py' in ln), '')
        self.assertIn('--slots 6', run, 'six slots a cycle, the count the owner set')
        self.assertIn('--push', run,
                      'a run cancelled by the lane concurrency must keep the reads it already made')

if __name__ == '__main__':
    unittest.main()
