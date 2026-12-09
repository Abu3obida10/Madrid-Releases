"""A file whose bytes moved while its stamp stood still lies about its age.

Owner 2026-12-08 (parent): the check that caught the centre's frozen `updated_at` guarded one file, and the same
defect had already cost the gate eleven wrong conclusions tonight. The rule is now general:

    bytes changed since the previous run in history.json, and a write stamp the file still carries reads exactly
    what it read last run, is a failure. It names the file and both stamps.

Two things this file holds in place beyond that sentence:

    every served file is watched, not a list of names - the loop runs over the gate's results, so a file that
    starts carrying a stamp is watched the day it appears, and a stamp name the gate does not know is reported
    (stamp_unread) instead of being silently unwatched.

    a content date is not a write stamp. published_at on a news item and commentators_checked_at on the centre are
    allowed to stand still while other bytes move; watching them would fail every honest file.
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
from feed_gate import validate_feeds as V  # noqa: E402


def gate(tmp):
    health = os.path.join(tmp, 'health', 'health.json')
    rc = V.main(['--dir', tmp, '--health', health,
                 '--baseline', os.path.join(tmp, 'health', 'baseline.json'),
                 '--history', os.path.join(tmp, 'health', 'history.json'),
                 '--no-http', '--quiet'])
    with open(health, encoding='utf-8') as fh:
        return rc, json.load(fh)


def centre_row(**over):
    row = {'match_key': '2026-12-08|20:00|ys:8654|ys:8549', 'date': '2026-12-08',
           'kickoff_utc': '2026-12-07T18:00:00Z', 'competition_ar': 'الدوري المصري',
           'home_ar': 'الأهلي', 'away_ar': 'الزمالك', 'status': 'not_started'}
    row.update(over)
    return row


def centre(tmp, rows, stamp='2026-12-08T04:38:23Z'):
    with open(os.path.join(tmp, 'match_center.json'), 'w', encoding='utf-8') as fh:
        json.dump({'schema': 'match_center/1', 'updated_at': stamp, 'matches': rows}, fh, ensure_ascii=False)


def checks(health, name='match_center.json'):
    return {e['check']: e['count'] for e in health['files'][name]['errors']}


def result(name, stamps, canon='canon-b', sha='bbbbbbbbbbbb'):
    """The shape of one entry in the gate's results, for the rule itself."""
    return {'status': 'ok', 'sha256': sha, 'canon': canon, 'stamps': stamps,
            'stamp': next(iter(stamps.values())) if stamps else None,
            'stamp_field': next(iter(stamps)) if stamps else None, 'errors': [], 'warnings': []}


def previous(stamps=None, canon='canon-a', sha='aaaaaaaaaaaa', headline=None):
    out = {'sha': sha, 'canon': canon}
    if stamps is not None:
        out['stamps'] = stamps
    if headline is not None:
        out['stamp'] = headline
    return out


class AStampThatStoodStillWhileTheBytesMoved(unittest.TestCase):
    def test_a_frozen_stamp_is_named_with_both_values(self):
        found = V.stamp_frozen_findings(result('x.json', {'updated_at': '2026-12-08T04:38:23Z'}),
                                        previous({'updated_at': '2026-12-08T04:38:23Z'}))
        self.assertEqual(found, [('updated_at', '2026-12-08T04:38:23Z', '2026-12-08T04:38:23Z')])

    def test_a_stamp_that_moved_with_the_bytes_is_not_a_finding(self):
        self.assertEqual(V.stamp_frozen_findings(result('x.json', {'updated_at': '2026-12-08T04:49:29Z'}),
                                                 previous({'updated_at': '2026-12-08T04:38:23Z'})), [])

    def test_identical_bytes_are_not_a_content_change(self):
        # the loop skips on sha before it asks; the rule itself must agree, so that a future caller that forgets
        # the sha guard does not get a false failure out of it
        self.assertEqual(V.stamp_frozen_findings(result('x.json', {'updated_at': 'a'}, canon='same'),
                                                 previous({'updated_at': 'a'}, canon='same')), [])

    def test_whitespace_only_changes_are_not_a_content_change(self):
        self.assertEqual(V.stamp_frozen_findings(result('x.json', {'updated_at': 'a'}, canon='same'),
                                                 previous({'updated_at': 'a'}, canon='same', sha='ffff')), [])

    def test_a_stamp_the_previous_run_never_saw_cannot_be_frozen(self):
        # a file that starts carrying generated_utc today is watched from tomorrow, not failed today
        self.assertEqual(V.stamp_frozen_findings(result('x.json', {'generated_utc': 'now'}),
                                                 previous({}, headline=None)), [])

    def test_one_of_two_stamps_frozen_names_only_the_frozen_one(self):
        found = V.stamp_frozen_findings(
            result('live_ticks.json', {'updated_at': 'same', 'generated_utc': 'later'}),
            previous({'updated_at': 'same', 'generated_utc': 'earlier'}))
        self.assertEqual([f[0] for f in found], ['updated_at'])

    def test_a_history_written_before_every_stamp_was_recorded_still_witnesses_the_headline(self):
        found = V.stamp_frozen_findings(result('x.json', {'updated_at': 'same'}),
                                        previous(None, headline='same'))
        self.assertEqual([f[0] for f in found], ['updated_at'])

    def test_no_previous_digest_says_so_rather_than_passing(self):
        self.assertIsNone(V.stamp_frozen_findings(result('x.json', {'updated_at': 'same'}),
                                                  previous({'updated_at': 'same'}, canon=None)))

    def test_a_file_with_no_stamp_at_all_has_nothing_that_can_freeze(self):
        self.assertEqual(V.stamp_frozen_findings(result('x.json', {}), previous({})), [])


class EveryServedFileCarryingAStampIsWatched(unittest.TestCase):
    """The stamp names the served files carried at 06:54 EET on 2026-12-08, measured from the worker."""

    SERVED = {
        'match_center.json': {'updated_at': '2026-12-08T04:38:23Z'},
        'match_details/index.json': {'updated_at': '2026-12-08T04:49:29Z'},
        'competition_standings.json': {'updated_at': '2026-12-08T03:58:52Z'},
        'competition_scorers.json': {'updated_at': '2026-12-07T19:40:54Z'},
        'expected_lineups.json': {'generated_at': '2026-12-07T07:53:25.176593+00:00',
                                  'updated_at': '2026-12-07T20:41:12Z'},
        'live_ticks.json': {'generated_utc': '2026-12-07T23:13:46.630Z',
                            'last_poll_utc': '2026-12-07T23:13:45.528Z',
                            'updated_at': '2026-12-07T23:13:54Z'},
        'news.json': {'updated_at': '2026-12-08T04:54:16Z', 'refreshed_at': '2026-12-08T04:54:16Z'},
    }

    # Dates that describe the content, not the write. They are allowed to stand still while other bytes move.
    CONTENT_DATES = {'last_poll_utc', 'published_at', 'newest_item_at', 'commentators_checked_at',
                     'source_publication', 'centre_updated_at'}

    def test_every_stamp_a_served_file_carries_is_either_watched_or_named_as_a_content_date(self):
        for name, doc in self.SERVED.items():
            for field in doc:
                with self.subTest(file=name, field=field):
                    self.assertTrue(field in V.STAMP_KEYS or field in self.CONTENT_DATES,
                                    '%s carries %s and nothing decides whether it is a write stamp' % (name, field))

    def test_the_write_stamps_are_read(self):
        for name, doc in self.SERVED.items():
            with self.subTest(file=name):
                self.assertTrue(V.stamp_values(doc), name)

    def test_a_content_date_is_never_read_as_the_files_write_stamp(self):
        self.assertEqual(V.stamp_values({'commentators_checked_at': '2026-12-05T23:01:56Z'}), {})

    def test_each_of_the_named_files_fails_when_its_own_stamp_freezes(self):
        for name, doc in self.SERVED.items():
            with self.subTest(file=name):
                self.assertTrue(V.stamp_frozen_findings(result(name, doc), previous(doc)), name)


class ARevertIsNotAFreeze(unittest.TestCase):
    """A -> B -> A is a revert, not a frozen stamp.

    Owner 2026-12-08 (parent): the centre went 04:37 sha 185e5d32 (stamp 04:33:08Z), 04:40 sha c73d0fb7 (stamp
    04:38:23Z), 04:43 the same c73d0fb7, then 04:46 sha 294968ba with the stamp still 04:38:23Z - a commit reverted
    by another commit. Against one previous digest that reads exactly like a frozen stamp, and a check that cries
    wolf on every revert gets ignored on the day it is right.
    """

    def test_a_digest_that_has_been_seen_before_is_a_revert(self):
        before = {'sha': 's2', 'canon': 'cb', 'content': 'cB', 'contents': ['cA', 'cB'],
                  'stamps': {'updated_at': 'S'}}
        res = result('match_center.json', {'updated_at': 'S'}, canon='ca2', sha='s3')
        res['content'] = 'cA'
        self.assertEqual(V.stamp_frozen_findings(res, before), [])

    def test_bytes_nobody_has_seen_under_an_old_stamp_is_still_a_freeze(self):
        before = {'sha': 's2', 'canon': 'cb', 'content': 'cB', 'contents': ['cA', 'cB'],
                  'stamps': {'updated_at': 'S'}}
        res = result('match_center.json', {'updated_at': 'S'}, canon='cc', sha='s3')
        res['content'] = 'cC'
        self.assertEqual(V.stamp_frozen_findings(res, before), [('updated_at', 'S', 'S')])

    def test_the_digest_history_keeps_every_digest_once_and_caps_itself(self):
        self.assertEqual(V.digest_history({'contents': ['A', 'B']}, 'A'), ['A', 'B'])
        self.assertEqual(V.digest_history({'contents': ['A', 'B']}, 'C'), ['A', 'B', 'C'])
        long = ['d%d' % i for i in range(40)]
        self.assertEqual(len(V.digest_history({'contents': long}, 'new')), V.DIGEST_HISTORY)
        self.assertEqual(V.digest_history({'contents': long}, 'new')[-1], 'new')

    def test_the_content_digest_ignores_the_stamp(self):
        a = V.content_digest({'updated_at': '2026-12-08T04:33:08Z', 'matches': [1]})
        b = V.content_digest({'updated_at': '2026-12-08T04:38:23Z', 'matches': [1]})
        c = V.content_digest({'updated_at': '2026-12-08T04:38:23Z', 'matches': [2]})
        self.assertEqual(a, b)
        self.assertNotEqual(b, c)

    def test_a_history_without_digests_falls_back_to_the_previous_digest(self):
        # the older runs keep their witness: no digest list, but the previous canon is one
        self.assertEqual(V.digest_history({'content': 'A'}, 'B'), ['A', 'B'])
        before = {'sha': 's1', 'canon': 'ca', 'stamps': {'updated_at': 'S'}}
        res = result('x.json', {'updated_at': 'S'}, canon='ca', sha='s2')
        res['content'] = 'ca'
        self.assertEqual(V.stamp_frozen_findings(res, before), [])


class TheRevertThroughTheGate(unittest.TestCase):
    def test_a_to_b_to_a_does_not_report_a_frozen_stamp(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, 'health'))
            centre(tmp, [centre_row()], stamp='2026-12-08T04:33:08Z')
            gate(tmp)                                        # A
            centre(tmp, [centre_row(home_ar='الزمالك ب')], stamp='2026-12-08T04:38:23Z')
            _, second = gate(tmp)                            # B, stamp moved with the bytes
            self.assertNotIn('stamp_frozen', checks(second))
            centre(tmp, [centre_row()], stamp='2026-12-08T04:38:23Z')
            _, third = gate(tmp)                             # A again, stamp standing still: a revert
            self.assertNotIn('stamp_frozen', checks(third))

    def test_a_revert_then_genuinely_new_bytes_still_reports_the_freeze(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, 'health'))
            centre(tmp, [centre_row()], stamp='2026-12-08T04:33:08Z')
            gate(tmp)
            centre(tmp, [centre_row(home_ar='الزمالك ب')], stamp='2026-12-08T04:38:23Z')
            gate(tmp)
            centre(tmp, [centre_row()], stamp='2026-12-08T04:38:23Z')
            gate(tmp)                                        # revert, silent
            centre(tmp, [centre_row(home_ar='الأهلي ج')], stamp='2026-12-08T04:38:23Z')
            _, fourth = gate(tmp)                            # never seen before, stamp did not move
            self.assertEqual(checks(fourth).get('stamp_frozen'), 1)
            reason = [r for r in fourth['reasons'] if 'stamp_frozen' in r][0]
            self.assertIn('match_center.json', reason)
            self.assertIn('updated_at', reason)
            self.assertIn('2026-12-08T04:38:23Z', reason)

    def test_the_digest_history_lands_in_history_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, 'health'))
            centre(tmp, [centre_row()])
            gate(tmp)
            centre(tmp, [centre_row(home_ar='الزمالك ب')], stamp='2026-12-08T05:10:00Z')
            gate(tmp)
            with open(os.path.join(tmp, 'health', 'history.json'), encoding='utf-8') as fh:
                hist = json.load(fh)
            digests = hist['runs'][-1]['files']['match_center.json']['contents']
            self.assertEqual(len(digests), 2)
            self.assertNotEqual(digests[0], digests[1])


class ThroughTheGate(unittest.TestCase):
    def test_a_centre_whose_bytes_moved_under_a_frozen_stamp_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, 'health'))
            centre(tmp, [centre_row()])
            _, first = gate(tmp)
            self.assertNotIn('stamp_frozen', checks(first))
            # new content, same stamp: the rebuild forgot to say when it wrote
            centre(tmp, [centre_row(home_ar='الزمالك ب')])
            _, second = gate(tmp)
            self.assertEqual(checks(second).get('stamp_frozen'), 1)
            reason = [r for r in second['reasons'] if 'stamp_frozen' in r][0]
            self.assertIn('match_center.json', reason)
            self.assertIn('updated_at', reason)
            self.assertIn('2026-12-08T04:38:23Z', reason)

    def test_a_centre_whose_stamp_moved_with_its_bytes_is_not_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, 'health'))
            centre(tmp, [centre_row()])
            gate(tmp)
            centre(tmp, [centre_row(home_ar='الزمالك ب')], stamp='2026-12-08T05:10:00Z')
            _, second = gate(tmp)
            self.assertNotIn('stamp_frozen', checks(second))

    def test_an_unreadable_stamp_says_the_file_is_unwatched_rather_than_clean(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, 'health'))
            with open(os.path.join(tmp, 'match_center.json'), 'w', encoding='utf-8') as fh:
                json.dump({'schema': 'match_center/1', 'updated_at': None, 'matches': [centre_row()]},
                          fh, ensure_ascii=False)
            _, health = gate(tmp)
            warnings = {w['check'] for w in health['files']['match_center.json']['warnings']}
            self.assertIn('stamp_unread', warnings)


if __name__ == '__main__':
    unittest.main()


class APublishedFileTheGateNeverReads(unittest.TestCase):
    """Owner 2026-12-09 (parent): the frozen-stamp loop ran over `results`, and `results` is the twenty files the
    gate reads, while fifty-four published root files carried a write stamp. Thirty-nine of them were never
    compared. These are the two tests the parent asked for: a stamped file outside the reading list is watched, and
    a finding that fires is still in the record after the run that found it is gone."""

    def _extra(self, tmp, rows, stamp='2026-12-09T04:00:00Z'):
        with open(os.path.join(tmp, 'extra_feed.json'), 'w', encoding='utf-8') as fh:
            json.dump({'schema': 'extra/1', 'updated_at': stamp, 'rows': rows}, fh, ensure_ascii=False)

    def test_a_stamped_file_outside_the_reading_list_is_watched(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, 'health'))
            self._extra(tmp, [1])
            _, first = gate(tmp)
            self.assertIn('extra_feed.json', first['files'])       # in the scan, not in SPECS
            self.assertNotIn('stamp_frozen', checks(first, 'extra_feed.json'))
            self._extra(tmp, [1, 2])                               # content moved, stamp stood still
            _, second = gate(tmp)
            self.assertEqual(checks(second, 'extra_feed.json').get('stamp_frozen'), 1)
            reason = [r for r in second['reasons'] if 'stamp_frozen' in r][0]
            self.assertIn('extra_feed.json', reason)

    def test_the_finding_survives_the_run_after_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, 'health'))
            self._extra(tmp, [1])
            gate(tmp)
            self._extra(tmp, [1, 2])
            gate(tmp)                                              # the run that finds it
            _, third = gate(tmp)                                   # nothing moves after it
            self.assertNotIn('stamp_frozen', checks(third, 'extra_feed.json'))
            with open(os.path.join(tmp, 'health', 'history.json'), encoding='utf-8') as fh:
                hist = json.load(fh)
            found = [f for r in hist['runs'] for f in (r.get('findings') or [])
                     if f.get('file') == 'extra_feed.json' and f.get('check') == 'stamp_frozen']
            self.assertEqual(len(found), 1)                        # the record is the only place it survives
            self.assertEqual(found[0]['count'], 1)


class AReadClockIsNotAContentStamp(unittest.TestCase):
    """Owner 2026-12-09 (parent): `match_live.json` keeps `updated_at` for the content and `last_read_utc` for the
    read, on purpose (`live_from_lane.py:744`, and save_feed writes the body without the read fields). A commit that
    moves only the read clock is the stamp doing its job. A guard that fails it is shouting at the honest case."""

    def test_a_moved_read_clock_is_not_a_finding(self):
        before = previous({'updated_at': 'S'})
        before['substantive'] = 'data'
        res = result('match_live.json', {'updated_at': 'S'}, canon='other')
        res['substantive'] = 'data'                      # same data, only a read clock moved
        self.assertEqual(V.stamp_frozen_findings(res, before), [])

    def test_a_real_move_under_a_frozen_stamp_still_fires_with_read_fields_present(self):
        before = previous({'updated_at': 'S'})
        before['substantive'] = 'data-a'
        res = result('match_live.json', {'updated_at': 'S'}, canon='other')
        res['substantive'] = 'data-b'
        self.assertEqual([f[0] for f in V.stamp_frozen_findings(res, before)], ['updated_at'])

    def test_a_history_without_the_new_digest_still_uses_the_old_rule(self):
        # the run that lands this change has no `substantive` in the record before it; the old comparison decides,
        # and the next run has the witness
        before = previous({'updated_at': 'S'})
        res = result('match_live.json', {'updated_at': 'S'}, canon='other')
        self.assertEqual([f[0] for f in V.stamp_frozen_findings(res, before)], ['updated_at'])

    def test_the_read_fields_are_dropped_and_the_content_is_not(self):
        a = V.substantive_digest({'updated_at': 'a', 'last_read_utc': 'r1', 'rows': [1]})
        b = V.substantive_digest({'updated_at': 'b', 'last_read_utc': 'r2', 'rows': [1]})
        c = V.substantive_digest({'updated_at': 'a', 'last_read_utc': 'r1', 'rows': [1, 2]})
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)

    def test_through_the_gate_a_read_clock_move_is_silent_and_a_content_move_is_not(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, 'health'))

            def write(rows, read):
                with open(os.path.join(tmp, 'extra_feed.json'), 'w', encoding='utf-8') as fh:
                    json.dump({'updated_at': '2026-12-09T04:00:00Z', 'last_read_utc': read,
                               'rows': rows}, fh, ensure_ascii=False)

            write([1], '2026-12-09T04:00:00Z')
            gate(tmp)
            write([1], '2026-12-09T04:05:00Z')                 # only the read clock moved
            _, second = gate(tmp)
            self.assertNotIn('stamp_frozen', checks(second, 'extra_feed.json'))
            write([1, 2], '2026-12-09T04:05:00Z')              # the content moved under a standing stamp
            _, third = gate(tmp)
            self.assertEqual(checks(third, 'extra_feed.json').get('stamp_frozen'), 1)

    def test_a_read_clock_nested_in_the_rows_is_dropped_too(self):
        # match_live.json keeps one read time per row; a top-level-only strip would have failed every honest write
        a = V.substantive_digest({'updated_at': 'a', 'rows': [{'read_at_utc': 'r1', 'score': {'as_of': 't1', 'h': 1}}]})
        b = V.substantive_digest({'updated_at': 'a', 'rows': [{'read_at_utc': 'r2', 'score': {'as_of': 't2', 'h': 1}}]})
        c = V.substantive_digest({'updated_at': 'a', 'rows': [{'read_at_utc': 'r1', 'score': {'as_of': 't1', 'h': 2}}]})
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)


class AFindingsLogThatOutlivesTheRuns(unittest.TestCase):
    """Owner 2026-12-09 (parent): a finding has to last a week. The runs list keeps 50 runs and the gate runs every
    2.9 minutes, so a finding in it lasts 2.4 hours; a week of runs would be a 100 MB file. The log is one line per
    (file, check), so it can outlive the run that found it without growing with the cadence."""

    FROZEN = [{'check': 'stamp_frozen', 'count': 1, 'detail': 'd', 'sample': []}]

    def _health(self, at, errors_by_file):
        files = {}
        for name, errs in errors_by_file.items():
            files[name] = {'status': 'fail' if errs else 'ok', 'records': 1, 'complete': 1,
                           'complete_ratio': 1.0, 'sha256': 's', 'canon': 'c', 'content': 'x',
                           'stamps': {'updated_at': 'S'}, 'errors': errs, 'warnings': []}
        return {'generated_at': at, 'ok': False, 'commit': 'abc',
                'summary': {'errors': sum(len(e) for e in errors_by_file.values()), 'warnings': 0},
                'files': files}

    def test_a_finding_from_a_trimmed_run_is_still_in_the_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'history.json')
            V.write_history(path, self._health('2026-12-09T10:00:00Z', {'a.json': self.FROZEN}), keep=1)
            V.write_history(path, self._health('2026-12-09T10:05:00Z', {'a.json': []}), keep=1)
            doc = json.load(open(path, encoding='utf-8'))
            self.assertEqual(len(doc['runs']), 1)                      # the run that found it is gone
            self.assertNotIn('stamp_frozen', json.dumps(doc['runs']))  # and the finding went with it
            entry = [e for e in doc['findings_log'] if e['file'] == 'a.json'][0]
            self.assertEqual(entry['first_seen'], '2026-12-09T10:00:00Z')
            self.assertEqual(entry['check'], 'stamp_frozen')

    def test_a_finding_seen_again_moves_last_seen_and_keeps_first_seen(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'history.json')
            V.write_history(path, self._health('2026-12-09T10:00:00Z', {'a.json': self.FROZEN}), keep=1)
            V.write_history(path, self._health('2026-12-09T10:05:00Z', {'a.json': self.FROZEN}), keep=1)
            entry = [e for e in json.load(open(path, encoding='utf-8'))['findings_log'] if e['file'] == 'a.json'][0]
            self.assertEqual(entry['first_seen'], '2026-12-09T10:00:00Z')
            self.assertEqual(entry['last_seen'], '2026-12-09T10:05:00Z')
            self.assertEqual(entry['runs'], 2)

    def test_a_finding_older_than_the_window_is_dropped(self):
        log = [{'file': 'old.json', 'check': 'stamp_frozen', 'first_seen': '2026-12-01T00:00:00Z',
                'last_seen': '2026-12-01T00:00:00Z', 'runs': 1}]
        self.assertEqual(V.trim_findings(log, '2026-12-09T12:00:00Z'), [])


    def test_a_finding_the_run_no_longer_reports_is_closed_and_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'history.json')
            V.write_history(path, self._health('2026-12-09T10:00:00Z', {'a.json': self.FROZEN}), keep=1)
            V.write_history(path, self._health('2026-12-09T10:05:00Z', {'a.json': []}), keep=1)
            log = json.load(open(path, encoding='utf-8'))['findings_log']
            self.assertEqual(len(log), 1)                       # closed, not deleted
            self.assertEqual(log[0]['resolved_at'], '2026-12-09T10:05:00Z')
            self.assertEqual(log[0]['last_seen'], '2026-12-09T10:00:00Z')

    def test_a_finding_that_comes_back_opens_a_new_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'history.json')
            V.write_history(path, self._health('2026-12-09T10:00:00Z', {'a.json': self.FROZEN}), keep=1)
            V.write_history(path, self._health('2026-12-09T10:05:00Z', {'a.json': []}), keep=1)
            V.write_history(path, self._health('2026-12-09T10:10:00Z', {'a.json': self.FROZEN}), keep=1)
            log = json.load(open(path, encoding='utf-8'))['findings_log']
            self.assertEqual(len(log), 2)                       # the closed one and the new one
            closed = [e for e in log if e.get('resolved_at')]
            open_ = [e for e in log if not e.get('resolved_at')]
            self.assertEqual(len(closed), 1)
            self.assertEqual(len(open_), 1)
            self.assertEqual(closed[0]['first_seen'], '2026-12-09T10:00:00Z')
            self.assertEqual(open_[0]['first_seen'], '2026-12-09T10:10:00Z')


class AWriterlessFileIsNotADefect(unittest.TestCase):
    """Owner 2026-12-09 (parent): five of the seven published files with a frozen stamp have no writer in this repo
    at all - they are edited by a patch or by hand - and one more is written by a script that always stamps. Calling
    all of them `stamp_frozen` is a guard that is red for ever, and a guard that is red for ever is ignored on the
    day it is right. `stamp_ownerless` says the same fact without claiming a defect in code."""

    def _write(self, tmp, name, rows, stamp='2026-12-09T04:00:00Z'):
        # The container has to be the one that file declares. team_country.json and ys_365_crosswalk.json joined the
        # reading list on 2026-12-09 (owner, 17:14) with `teams` and `pairs`; a fixture that writes `rows` into them
        # now fails the shape check, the file stops being compared, and the test would pass on the wrong reason.
        key = (V.SPECS.get(name) or {}).get('records') or 'rows'
        with open(os.path.join(tmp, name), 'w', encoding='utf-8') as fh:
            json.dump({'updated_at': stamp, key: rows}, fh, ensure_ascii=False)

    def _warns(self, health, name):
        return {w['check'] for w in health['files'][name]['warnings']}

    def test_a_file_with_no_writer_reports_ownerless_and_not_frozen(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, 'health'))
            self._write(tmp, 'team_country.json', [{'a': 1}])
            gate(tmp)
            self._write(tmp, 'team_country.json', [{'a': 1}, {'a': 2}])
            _, second = gate(tmp)
            self.assertIn('stamp_ownerless', self._warns(second, 'team_country.json'))
            self.assertNotIn('stamp_frozen', checks(second, 'team_country.json'))

    def test_a_file_whose_writer_always_stamps_reports_ownerless(self):
        # ys_365_crosswalk.json's builder writes generated_at on every build, so a frozen stamp there is a write
        # that did not go through the builder - a patch applied by hand, as on 2026-12-08
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, 'health'))
            self._write(tmp, 'ys_365_crosswalk.json', [{'a': 1}])
            gate(tmp)
            self._write(tmp, 'ys_365_crosswalk.json', [{'a': 1}, {'a': 2}])
            _, second = gate(tmp)
            self.assertIn('stamp_ownerless', self._warns(second, 'ys_365_crosswalk.json'))
            self.assertNotIn('stamp_frozen', checks(second, 'ys_365_crosswalk.json'))

    def test_the_seven_measured_files_split_one_defect_to_six_ownerless(self):
        # measured on the published tree at 2026-12-09: seven files had a frozen stamp, one of them written by a
        # script that does not move the stamp and six by no writer at all (or by a writer that always stamps)
        expected = {
            'channels_frequencies.json': 'frozen',
            'match_stats.json': 'ownerless',
            'competition_ids_canonical_map.json': 'ownerless',
            'competition_country.json': 'ownerless',
            'team_country.json': 'ownerless',
            'ys_lineups_history.json': 'ownerless',
            'ys_365_crosswalk.json': 'ownerless',
        }
        for name, kind in expected.items():
            with self.subTest(file=name):
                self.assertEqual(V.stamp_finding_kind(name), kind)
        self.assertEqual(sum(1 for k in expected.values() if k == 'frozen'), 1)
        self.assertEqual(sum(1 for k in expected.values() if k == 'ownerless'), 6)

    def test_an_unlisted_file_keeps_the_defect_verdict(self):
        self.assertEqual(V.stamp_finding_kind('match_center.json'), 'frozen')
        self.assertEqual(V.stamp_finding_kind('extra_feed.json'), 'frozen')

    def test_the_writer_map_only_names_scripts_that_exist_and_still_write_their_file(self):
        for name, spec in V.STAMP_WRITERS.items():
            with self.subTest(file=name):
                self.assertEqual(V.stamp_writer_for(name), (spec['script'], bool(spec['moves_stamp'])))
                path = os.path.join(ROOT, spec['script'])
                self.assertTrue(os.path.exists(path), path)
                self.assertIn(name, open(path, encoding='utf-8').read())

    def test_a_rotted_map_entry_falls_back_to_the_defect_verdict(self):
        # a root with no scripts at all: the map cannot be believed. The file is still not in STAMP_OWNERLESS, so it
        # keeps the defect verdict - an excuse has to be earned by a measurement, never by a broken map.
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(V.stamp_writer_for('channels_frequencies.json', root=tmp), (None, None))
            self.assertNotIn('channels_frequencies.json', V.STAMP_OWNERLESS)

    def test_no_writer_appears_for_a_file_listed_as_ownerless(self):
        """The list of writerless files is a measurement, not a preference: if a writer appears, this fails.

        A name that gains a writer belongs in STAMP_WRITERS with the verdict its writer earns. Leaving it in
        STAMP_OWNERLESS would excuse a real defect for ever, which is the failure this class exists to avoid.
        """
        import re
        scripts = os.path.join(ROOT, 'scripts')
        for name in sorted(V.STAMP_OWNERLESS):
            with self.subTest(file=name):
                writers = []
                for fn in sorted(os.listdir(scripts)):
                    if not fn.endswith('.py'):
                        continue
                    path = os.path.join(scripts, fn)
                    lines = open(path, encoding='utf-8', errors='ignore').read().splitlines()
                    for i, line in enumerate(lines):
                        # only the shapes where the file name itself is the write target: a path built from it and
                        # handed to save_feed or open(...,'w'). A canary for the common shape, not a proof - the
                        # list itself is the measurement, and this test is what makes someone look again.
                        if name in line and ('save_feed(' in line or re.search(r"open\([^)]*['\"]w", line)):
                            writers.append('%s:%d' % (path, i + 1))
                            break
                self.assertEqual(writers, [], 'a writer appeared for %s: %s' % (name, writers))

