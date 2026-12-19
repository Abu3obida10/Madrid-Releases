"""The line is measured from each file's own writes, and a cadence that slowed is red by itself.

Owner 2026-12-18 (parent 11:14 Cairo): one fixed threshold is wrong. `match_live.json` is written every few minutes,
so ten minutes marks a normal state red and twenty would go green the day the cadence changes. The line is
`min(60, max(10, 2.5 x cadence))`, the cadence is the median gap between the file's own last writes in `origin/main`,
and the cap and the slowdown rule are what stop it from becoming a way to excuse a stale file.

Measured on the real writes of `match_live.json` (11:12:07, 11:01:24, 10:55:38, 10:45:55, 10:40:36, 10:31:32,
10:30:35, 10:23:39): gaps 10.7, 5.8, 9.7, 5.3, 9.1, 1.0, 6.9 -> median 6.9 -> line 13.8 -> the 10.7-minute gap that
was red under the fixed ten is green under its own line.
"""
import datetime as dt
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SPEC = importlib.util.spec_from_file_location(
    'guard_served_file',
    os.path.join(HERE, '..', 'scripts', 'guard_the_served_file_is_the_one_in_the_repo.py'))
G = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(G)


def commits_at(stamps):
    return [{'commit': {'committer': {'date': s}}} for s in stamps]


class TheLineFollowsTheCadence(unittest.TestCase):
    def test_the_line_is_two_and_a_half_cadences_and_never_below_ten(self):
        self.assertEqual(G.line_for(6.9)[0], 17.2, '2.5 x 6.9 = 17.25, rounded to one decimal')
        self.assertEqual(G.line_for(18.1)[0], 45.2, 'news.json at 18.1 minutes: a missed cycle is 36.2, inside the line')
        self.assertEqual(G.line_for(2.0)[0], 10, 'a fast file is held to the floor, not to four minutes')
        self.assertEqual(G.line_for(None)[0], 10)

    def test_the_line_never_passes_sixty(self):
        self.assertEqual(G.line_for(600.0)[0], 60, 'a file written every ten hours does not get a 20-hour line')

    def test_a_fast_file_is_not_red_on_its_normal_gap(self):
        times = ['2026-12-18T11:12:07Z', '2026-12-18T11:01:24Z', '2026-12-18T10:55:38Z',
                 '2026-12-18T10:45:55Z', '2026-12-18T10:40:36Z', '2026-12-18T10:31:32Z',
                 '2026-12-18T10:30:35Z', '2026-12-18T10:23:39Z']
        r = G.measure_one('match_live.json', {'generated_utc': '2026-12-18T11:11:57Z'},
                          {'generated_utc': '2026-12-18T11:01:18Z'}, commits_at(times),
                          now=dt.datetime(2026, 12, 18, 11, 14, tzinfo=dt.timezone.utc))
        self.assertEqual(r['cadence_minutes'], 6.9)
        self.assertEqual(r['line_minutes'], 17.2)
        self.assertEqual(r['verdict'], 'green', '10.7 minutes is inside this file\'s own line')

    def test_the_reason_counts_the_writes_missed_instead_of_calling_every_late_file_stopped(self):
        # Owner 2026-12-18 (parent 15:18 Cairo): news.json at 50.1 minutes on an 18.1-minute cadence was reported as
        # "the lane that writes it has stopped" - one and a half writes, and the word was doing more than the number.
        def row_at(age, cadence=18.1):
            base = dt.datetime(2026, 12, 18, 12, 0, tzinfo=dt.timezone.utc)
            times = [(base - dt.timedelta(minutes=cadence * i)).strftime('%Y-%m-%dT%H:%M:%SZ')
                     for i in range(6)]
            now = dt.datetime(2026, 12, 18, 13, 0, tzinfo=dt.timezone.utc)
            stamp = (now - dt.timedelta(minutes=age)).strftime('%Y-%m-%dT%H:%M:%SZ')
            return G.measure_one('news.json', {'generated_utc': stamp}, {'generated_utc': stamp},
                                 commits_at(times), now=now)

        one_and_a_half = row_at(50.1)
        self.assertEqual(one_and_a_half['verdict'], 'red', 'past its own line is still red')
        self.assertEqual(one_and_a_half['writes_missed'], 2.8)
        self.assertIn('2.8 writes missed', one_and_a_half['reason'])
        self.assertNotIn('has stopped', one_and_a_half['reason'])

        stopped = row_at(150.0)
        self.assertIn('has stopped', stopped['reason'])
        self.assertIn('writes missed', stopped['reason'])

    def test_a_line_that_was_never_measured_is_not_a_red_line(self):
        # Owner 2026-12-18 (parent 16:17 Cairo): «`not_measured` مش أحمر، ومش أخضر — حالة تالتة.» At 14:16Z the
        # commits API answered 0/60, every cadence came back empty, the line fell to the ten-minute floor, and three
        # files that were fine went red. A guard that manufactures a red teaches people to skip the red.
        now = dt.datetime(2026, 12, 18, 14, 16, tzinfo=dt.timezone.utc)
        served = {'generated_utc': '2026-12-18T13:51:00Z'}      # 25 minutes old
        row = G.measure_one('news.json', served, served, None, now=now)
        self.assertEqual(row['verdict'], 'not_measured', 'no cadence and no memory of one is not evidence of lateness')
        self.assertIn('its line is unknown', row['reason'])

    def test_past_the_cap_is_red_without_any_cadence(self):
        now = dt.datetime(2026, 12, 18, 14, 16, tzinfo=dt.timezone.utc)
        served = {'generated_utc': '2026-12-18T12:59:00Z'}      # 77 minutes old
        row = G.measure_one('news.json', served, served, None, now=now)
        self.assertEqual(row['verdict'], 'red', 'the sixty-minute cap needs no cadence')
        self.assertIn('no cadence can excuse', row['reason'])

    def test_the_last_measured_cadence_is_used_when_the_writes_cannot_be_read(self):
        now = dt.datetime(2026, 12, 18, 14, 16, tzinfo=dt.timezone.utc)
        served = {'generated_utc': '2026-12-18T13:25:00Z'}      # 51 minutes old, line 45.2 at cadence 18.1
        row = G.measure_one('news.json', served, served, None, now=now, cadence_fallback=18.1)
        self.assertEqual(row['cadence_minutes'], 18.1)
        self.assertEqual(row['line_minutes'], 45.2)
        self.assertEqual(row['verdict'], 'red')
        self.assertIn('an earlier run', row['cadence_source'])
        self.assertIn('writes missed', row['reason'], 'the reason still counts the writes, from the remembered cadence')

    def test_a_cached_raw_copy_does_not_make_the_served_file_red(self):
        # Owner 2026-12-18 (parent 15:22 Cairo): raw served match_events.json at 13:17:12Z while the blob at main
        # and the worker both carried 13:20:45Z. The blob wins, and the row says it was read from the blob.
        cached = {'raw_stamp': '2026-12-18T13:17:12Z', 'worker_stamp': '2026-12-18T13:20:45Z',
                  'diff_minutes': 3.6, 'line_minutes': 45.2, 'verdict': 'red'}
        blob = {'raw_stamp': '2026-12-18T13:20:45Z', 'worker_stamp': '2026-12-18T13:20:45Z',
                'diff_minutes': 0.0, 'line_minutes': 45.2, 'verdict': 'green'}
        row, note = G.prefer_the_blob(cached, blob)
        self.assertEqual(row['verdict'], 'green', 'the blob at main is the repo')
        self.assertEqual(row['diff_minutes'], 0.0)
        self.assertEqual(row['raw_stamp_cached'], '2026-12-18T13:17:12Z', 'the cached stamp is kept as evidence')
        self.assertIn('cached copy', note)
        # and a real lag is still red: when the blob agrees with raw, the served copy is the one behind
        behind = dict(cached)
        same = dict(cached, diff_minutes=3.6)
        row2, note2 = G.prefer_the_blob(behind, same)
        self.assertEqual(row2['verdict'], 'red')
        self.assertIn('agree', note2)
        # a blob that could not be read leaves the raw row alone rather than clearing the red
        row3, note3 = G.prefer_the_blob(cached, None)
        self.assertEqual(row3['verdict'], 'red')
        self.assertIn('could not be read', note3)

    def test_a_delay_past_its_own_line_is_red(self):
        times = ['2026-12-18T11:12:07Z', '2026-12-18T11:01:24Z', '2026-12-18T10:55:38Z',
                 '2026-12-18T10:45:55Z', '2026-12-18T10:40:36Z', '2026-12-18T10:31:32Z',
                 '2026-12-18T10:30:35Z', '2026-12-18T10:23:39Z']
        r = G.measure_one('match_live.json', {'generated_utc': '2026-12-18T11:11:57Z'},
                          {'generated_utc': '2026-12-18T10:50:00Z'}, commits_at(times),
                          now=dt.datetime(2026, 12, 18, 11, 14, tzinfo=dt.timezone.utc))
        self.assertEqual(r['verdict'], 'red')
        self.assertGreater(r['diff_minutes'], r['line_minutes'])

    def test_a_slow_file_is_still_red_at_the_cap(self):
        # written every 6 hours: line is 60, not 720
        times = ['2026-12-18T06:00:00Z', '2026-12-18T00:00:00Z', '2026-12-17T18:00:00Z', '2026-12-17T12:00:00Z']
        r = G.measure_one('slow.json', {'generated_utc': '2026-12-18T07:00:00Z'},
                          {'generated_utc': '2026-12-17T20:00:00Z'}, commits_at(times),
                          now=dt.datetime(2026, 12, 18, 11, 0, tzinfo=dt.timezone.utc))
        self.assertEqual(r['line_minutes'], 60)
        self.assertEqual(r['verdict'], 'red')

    def test_a_cadence_that_slowed_twice_is_red_even_when_the_stamps_agree(self):
        # older gaps ~5 minutes, newer gaps ~40: the file stopped being written as often
        times = ['2026-12-18T11:00:00Z', '2026-12-18T10:20:00Z', '2026-12-18T09:40:00Z', '2026-12-18T09:00:00Z',
                 '2026-12-18T08:55:00Z', '2026-12-18T08:50:00Z', '2026-12-18T08:45:00Z', '2026-12-18T08:40:00Z']
        r = G.measure_one('x.json', {'generated_utc': '2026-12-18T11:00:00Z'},
                          {'generated_utc': '2026-12-18T11:00:00Z'}, commits_at(times),
                          now=dt.datetime(2026, 12, 18, 11, 5, tzinfo=dt.timezone.utc), slowed_before=True)
        self.assertTrue(r['cadence_slowed'])
        self.assertEqual(r['verdict'], 'red', 'the slowing is the defect, even with the two stamps equal')


class TheLiveFilesAreJudgedOnLoad(unittest.TestCase):
    def _times(self, gaps):
        # build write instants from a list of gaps in minutes, newest first
        t = dt.datetime(2026, 12, 18, 11, 0, tzinfo=dt.timezone.utc)
        out = [t]
        for g in gaps:
            t = t - dt.timedelta(minutes=g)
            out.append(t)
        return commits_at([x.strftime('%Y-%m-%dT%H:%M:%SZ') for x in out])

    def test_a_live_file_that_slowed_while_live_is_red_at_once(self):
        # older gaps 4 min, newer gaps 12 min, and there are live rows
        times = self._times([12, 12, 12, 12, 4, 4, 4, 4])
        r = G.measure_one('match_live.json', {'generated_utc': '2026-12-18T11:00:00Z'},
                          {'generated_utc': '2026-12-18T11:00:00Z', 'live_count': 3}, times,
                          now=dt.datetime(2026, 12, 18, 11, 5, tzinfo=dt.timezone.utc))
        self.assertTrue(r['cadence_slowed'])
        self.assertEqual(r['verdict'], 'red')
        self.assertIn('at once', r['slowdown_check'])

    def test_a_quiet_live_file_is_not_checked_for_slowdown(self):
        times = self._times([12, 12, 12, 12, 4, 4, 4, 4])
        r = G.measure_one('match_live.json', {'generated_utc': '2026-12-18T11:00:00Z'},
                          {'generated_utc': '2026-12-18T11:00:00Z', 'live_count': 0}, times,
                          now=dt.datetime(2026, 12, 18, 11, 5, tzinfo=dt.timezone.utc))
        self.assertEqual(r['verdict'], 'green', 'no match, no rows, and quiet is not a defect')
        self.assertIn('not run', r['slowdown_check'])


class ASlowdownNeedsTwoCycles(unittest.TestCase):
    def _times(self, gaps):
        t = dt.datetime(2026, 12, 18, 11, 0, tzinfo=dt.timezone.utc)
        out = [t]
        for g in gaps:
            t = t - dt.timedelta(minutes=g)
            out.append(t)
        return commits_at([x.strftime('%Y-%m-%dT%H:%M:%SZ') for x in out])

    def test_one_slow_cycle_is_reported_but_not_red(self):
        r = G.measure_one('competition_scorers.json', {'generated_utc': '2026-12-18T11:00:00Z'},
                          {'generated_utc': '2026-12-18T11:00:00Z'}, self._times([14, 14, 14, 14, 6, 6, 6, 6]),
                          now=dt.datetime(2026, 12, 18, 11, 5, tzinfo=dt.timezone.utc))
        self.assertEqual(r['verdict'], 'green')
        self.assertEqual(r['slowdown_check'], 'slowdown: one cycle')

    def test_the_second_slow_cycle_is_red(self):
        r = G.measure_one('competition_scorers.json', {'generated_utc': '2026-12-18T11:00:00Z'},
                          {'generated_utc': '2026-12-18T11:00:00Z'}, self._times([14, 14, 14, 14, 6, 6, 6, 6]),
                          now=dt.datetime(2026, 12, 18, 11, 5, tzinfo=dt.timezone.utc), slowed_before=True)
        self.assertEqual(r['verdict'], 'red')
        self.assertIn('two cycles', r['slowdown_check'])


class AFileOlderThanItsOwnLineIsRed(unittest.TestCase):
    def test_a_stopped_lane_is_not_green_because_the_two_stamps_agree(self):
        # match_channels measured 11:14Z: age 100.3 minutes, line 60, diff 0.0 - and it was green
        times = commits_at(['2026-12-18T09:34:30Z', '2026-12-18T08:43:00Z', '2026-12-18T07:50:00Z',
                            '2026-12-18T07:00:00Z'])
        r = G.measure_one('match_channels.json', {'generated_utc': '2026-12-18T09:34:30Z'},
                          {'generated_utc': '2026-12-18T09:34:30Z'}, times,
                          now=dt.datetime(2026, 12, 18, 11, 14, tzinfo=dt.timezone.utc))
        self.assertEqual(r['line_minutes'], 60)
        self.assertGreater(r['age_minutes'], r['line_minutes'])
        self.assertEqual(r['verdict'], 'red', 'an old file is a stopped lane, whatever the two stamps say')


class TheOtherRulesHold(unittest.TestCase):
    def test_a_missing_stamp_is_not_measured(self):
        r = G.measure_one('x', {'rows': []}, {'rows': []})
        self.assertEqual(r['verdict'], 'not_measured')
        self.assertIsNone(r['diff_minutes'])

    def test_a_failed_read_exits_two(self):
        self.assertEqual(G.main(['--files', 'nope.json', '--json']), 2)

    def test_the_verdict_is_the_worst_row(self):
        self.assertEqual(G.verdict_of([{'verdict': 'green'}, {'verdict': 'red'}]), 'red')
        self.assertEqual(G.verdict_of([{'verdict': 'green'}, {'verdict': 'not_measured'}]), 'not_measured')
        self.assertEqual(G.verdict_of([{'verdict': 'green'}]), 'green')


if __name__ == '__main__':
    unittest.main()


class ALineSitsAboveTheLanesOwnSkip(unittest.TestCase):
    """A lane that refuses to build a file younger than 40 minutes cannot be judged on a 26.8 minute line.

    Owner 2026-12-19 (parent 17:42 EET): refresh-competition-tables run #3864 committed competition_scorers.json 16
    minutes earlier and skipped the build by design (`skip=1`, the file was younger than 2400 seconds). The auditor
    then called the same file red at 30.9 minutes against a cadence of 10.7 - two guards, two answers, one file. The
    line for a file whose lane skips itself is the skip ceiling plus a margin, not 2.5 x a cadence the lane is
    designed not to have.
    """

    def test_the_line_for_a_file_its_lane_skips_is_above_the_skip(self):
        import guard_the_served_file_is_the_one_in_the_repo as G
        line, basis = G.line_for(10.7, name='competition_scorers.json')
        self.assertGreaterEqual(line, 40, 'a line under the skip ceiling measures a cadence the lane cannot have')
        self.assertLessEqual(line, G.MAX_LINE_MINUTES)
        self.assertEqual(line, 55)
        self.assertIn('skip', basis)

    def test_an_ordinary_file_keeps_its_measured_line(self):
        import guard_the_served_file_is_the_one_in_the_repo as G
        line, _ = G.line_for(10.7, name='match_center.json')
        self.assertEqual(line, 26.8)

    def test_the_cap_still_holds(self):
        import guard_the_served_file_is_the_one_in_the_repo as G
        line, _ = G.line_for(90, name='competition_scorers.json')
        self.assertEqual(line, G.MAX_LINE_MINUTES)


class TheLiveCountReadsADictToo(unittest.TestCase):
    """live_ticks.json keeps its rows in a dict, and the count was read as if they were a list.

    Owner 2026-12-19 (parent 18:43 EET): the guard reports live_count 0 on a file with 23 rows in play, because
    iterating `matches` (a dict) yields its keys and every key is a string, not a row. With live_count 0 the guard
    takes the quiet branch, so the rule that is red at once for a live file never applied to the file it was written
    for.
    """

    def test_dict_rows_are_counted(self):
        import guard_the_served_file_is_the_one_in_the_repo as G
        doc = {'matches': {'a': {'status': 'LIVE'}, 'b': {'status': 'FT'}, 'c': {'status': 'live'}}}
        self.assertEqual(G.live_count_of('live_ticks.json', doc), 2)

    def test_list_rows_are_still_counted(self):
        import guard_the_served_file_is_the_one_in_the_repo as G
        doc = {'rows': [{'status': 'live'}, {'status': 'finished'}]}
        self.assertEqual(G.live_count_of('match_live.json', doc), 1)

    def test_a_file_that_states_its_own_count_is_believed(self):
        import guard_the_served_file_is_the_one_in_the_repo as G
        self.assertEqual(G.live_count_of('live_ticks.json', {'live_count': 7, 'matches': {}}), 7)
