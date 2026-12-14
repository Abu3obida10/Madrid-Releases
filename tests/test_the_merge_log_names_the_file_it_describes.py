"""The merge log names the match_channels.json it measured, and says when the served file has moved past it.

Parent 2026-12-11: channel_merge_log.json said `run_at 2026-12-10T21:26:51Z` while the served match_channels.json
carried `updated_at 2026-12-10T23:00:44Z`, and the platform counts matched only by luck. match_channels.json has
nineteen writers and one of them runs the merge, so the log has to carry the identity of the file it measured, and a
writer that moves the file has to record the move in the same step. These tests pin both halves: what the merge
stamps, and what a move records.
"""
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import feed_stamp  # noqa: E402
import merge_log_identity as mli  # noqa: E402


def write(path, doc):
    """The same bytes feed_stamp.save_feed writes, so a write that changes nothing really changes nothing."""
    with io.open(path, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
        f.write('\n')


def load(path):
    with io.open(path, encoding='utf-8') as f:
        return json.load(f)


def sha(path):
    with io.open(path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


def channels(updated_at, rows=2):
    return {'schema': 'match-channels/1', 'updated_at': updated_at, 'updated': updated_at,
            'matches': [{'match_key': 'k%d' % i, 'broadcasts': []} for i in range(rows)]}


class TheLogNamesTheFileItMeasured(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.mc = os.path.join(self.dir, 'match_channels.json')
        self.log = os.path.join(self.dir, 'channel_merge_log.json')
        write(self.mc, channels('2026-12-10T21:26:51Z'))
        write(self.log, {'schema': 'channel-merge/1', 'run_at': '2026-12-10T21:26:51Z',
                         'counts': {'platform_entries': 329, 'platform_value': 314, 'platform_null': 15}})

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_the_merge_stamps_the_identity_of_the_file_it_measured(self):
        log = load(self.log)
        mli.stamp(log, self.mc)
        self.assertEqual(log['describes_updated_at'], '2026-12-10T21:26:51Z')
        self.assertEqual(log['describes_sha256'], sha(self.mc))
        self.assertEqual(log['describes_matches'], 2)
        state, line = mli.verdict(log, self.mc)
        self.assertEqual(state, 'current')
        self.assertIn('describes the served file', line)

    def test_a_log_that_never_said_which_file_it_measured_is_not_read_as_current(self):
        log = load(self.log)
        state, line = mli.verdict(log, self.mc)
        self.assertEqual(state, 'unstated')
        self.assertIn('does not say which match_channels.json it measured', line)
        # and the check refuses it: silence is the defect this removes, not a pass
        self.assertEqual(mli.main(['merge_log_identity.py', '--check', '--log', self.log,
                                   '--channels', self.mc]), 1)

    def test_a_writer_that_moves_the_file_records_the_move_in_the_same_step(self):
        log = load(self.log)
        mli.stamp(log, self.mc)
        write(self.log, log)
        measured = log['describes_sha256']
        # another lane rewrites the served file: a commentator refresh, through the one function every writer uses
        doc = load(self.mc)
        doc['matches'][0]['commentator_ar'] = 'حازم عبدالسلام'
        feed_stamp.save_feed(self.mc, doc, scope={'merged': False, 'by': 'refresh_channels'})
        after = load(self.log)
        self.assertEqual(after['describes_sha256'], measured)  # the counts still name the version they measured
        self.assertEqual(after['file_moved']['by'], 'refresh_channels')
        self.assertEqual(after['file_moved']['served_sha256'], sha(self.mc))
        state, line = mli.verdict(after, self.mc)
        self.assertEqual(state, 'stale')
        self.assertIn(measured[:12], line)
        self.assertIn(sha(self.mc)[:12], line)
        self.assertIn('refresh_channels', line)

    def test_the_merge_run_stamps_what_it_wrote_and_the_move_stops_being_a_warning(self):
        log = load(self.log)
        mli.stamp(log, self.mc)
        write(self.log, log)
        doc = load(self.mc)
        doc['matches'].append({'match_key': 'k9', 'broadcasts': []})
        feed_stamp.save_feed(self.mc, doc, scope={'merged': True, 'by': 'refresh_channels'})
        self.assertIn('file_moved', load(self.log))
        mli.stamp(log, self.mc)  # the merge writes the file and stamps it in the same step
        write(self.log, log)
        after = load(self.log)
        self.assertNotIn('file_moved', after)
        self.assertEqual(after['describes_sha256'], sha(self.mc))
        self.assertEqual(after['describes_matches'], 3)
        self.assertEqual(mli.verdict(after, self.mc)[0], 'current')

    def test_a_write_that_changes_nothing_is_not_a_move(self):
        log = load(self.log)
        mli.stamp(log, self.mc)
        write(self.log, log)
        doc = load(self.mc)
        feed_stamp.save_feed(self.mc, doc, scope={'merged': False, 'by': 'refresh_channels'})
        self.assertNotIn('file_moved', load(self.log))
        self.assertEqual(mli.verdict(load(self.log), self.mc)[0], 'current')

    def test_a_move_never_invents_a_log_that_was_not_there(self):
        os.unlink(self.log)
        doc = load(self.mc)
        doc['matches'][0]['commentator_ar'] = 'إبراهيم الهشال'
        feed_stamp.save_feed(self.mc, doc, scope={'merged': False, 'by': 'refresh_channels'})
        self.assertFalse(os.path.exists(self.log))

    def test_the_check_names_the_file_it_measured_when_the_served_file_moved(self):
        log = load(self.log)
        mli.stamp(log, self.mc)
        write(self.log, log)
        doc = load(self.mc)
        doc['matches'].append({'match_key': 'k7', 'broadcasts': []})
        write(self.mc, doc)  # a writer that did not go through save_feed at all
        state, line = mli.verdict(load(self.log), self.mc)
        self.assertEqual(state, 'stale')
        self.assertIn('a writer that did not say', line)
        self.assertEqual(mli.main(['merge_log_identity.py', '--check', '--log', self.log,
                                   '--channels', self.mc]), 1)

    def test_a_withdrawn_move_does_not_make_a_current_log_look_stale(self):
        # stamp_only_files.py drops a stamp-only write with `git checkout --`, so a move can be recorded and then
        # withdrawn. The bytes that are served are the ones the log measured, so the log is current - the leftover
        # record is history, not a warning.
        log = load(self.log)
        mli.stamp(log, self.mc)
        log['file_moved'] = {'by': 'refresh_channels', 'at': '2026-12-10T22:00:00Z',
                             'served_updated_at': '2026-12-10T22:00:00Z', 'served_sha256': 'f' * 64}
        write(self.log, log)
        self.assertEqual(mli.verdict(load(self.log), self.mc)[0], 'current')

    def test_a_version_no_step_recorded_is_not_attributed_to_the_last_writer(self):
        # the recorded move names a version that is not the served one: the file moved again after that record, so
        # the served bytes were written by a step that recorded nothing. Naming the earlier writer would be a guess.
        log = load(self.log)
        mli.stamp(log, self.mc)
        log['file_moved'] = {'by': 'refresh_channels', 'at': '2026-12-10T22:00:00Z',
                             'served_updated_at': '2026-12-10T22:00:00Z', 'served_sha256': 'f' * 64}
        write(self.log, log)
        doc = load(self.mc)
        doc['matches'].append({'match_key': 'k8', 'broadcasts': []})
        write(self.mc, doc)
        state, line = mli.verdict(load(self.log), self.mc)
        self.assertEqual(state, 'stale')
        self.assertIn('recorded nothing', line)
        self.assertNotIn('moved by refresh_channels', line)

    def test_a_run_that_refused_says_so_instead_of_looking_like_it_never_ran(self):
        # the parent asked how a reader tells "has not run yet" from "ran and failed". Both leave a log with no
        # identity; only the attempt record separates them, and the line says which one it is.
        log = load(self.log)  # a log from before the fields existed: run_at, no attempt, no identity
        self.assertEqual(mli.verdict(log, self.mc)[0], 'unstated')
        mli.note_attempt(self.log, 'refused', 'platform: a value would go empty on 3 row(s)',
                         at='2026-12-10T23:20:00Z')
        state, line = mli.verdict(load(self.log), self.mc)
        self.assertEqual(state, 'unfinished')
        self.assertIn('2026-12-10T23:20:00Z', line)
        self.assertIn('refused', line)
        self.assertIn('a value would go empty on 3 row(s)', line)
        self.assertIn('never recorded which match_channels.json it measured', line)

    def test_a_refused_run_after_a_good_measurement_still_names_the_file_it_measured(self):
        log = load(self.log)
        mli.stamp(log, self.mc, at='2026-12-10T23:00:00Z')
        write(self.log, log)
        mli.note_attempt(self.log, 'refused', 'platform: a value would go empty', at='2026-12-10T23:30:00Z')
        state, line = mli.verdict(load(self.log), self.mc)
        self.assertEqual(state, 'current')  # the served file is still the one the log measured
        self.assertIn('did not finish', line)
        self.assertIn('2026-12-10T23:30:00Z', line)
        self.assertIn('sha %s' % sha(self.mc)[:12], line)

    def test_report_never_stops_a_lane_and_check_answers_with_an_exit_code(self):
        # a lane that publishes channels must not be held by a stale log; a human asking the question gets 1.
        log = load(self.log)
        write(self.log, log)  # unstated
        args = ['merge_log_identity.py', '--log', self.log, '--channels', self.mc]
        self.assertEqual(mli.main(args + ['--report']), 0)
        self.assertEqual(mli.main(args), 0)
        self.assertEqual(mli.main(args + ['--check']), 1)
        mli.stamp(load(self.log), self.mc)
        stamped = load(self.log)
        mli.stamp(stamped, self.mc)
        write(self.log, stamped)
        self.assertEqual(mli.main(args + ['--check']), 0)


if __name__ == '__main__':
    unittest.main()
