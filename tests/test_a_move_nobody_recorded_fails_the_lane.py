"""The lane fails when the served bytes were written by a step that recorded nothing.

Pipeline parent 2026-12-11: the served match_channels.json moved to `updated_at 2026-12-11T05:23:07Z` and the log
still said `run_at 2026-12-11T05:18:48Z`. That write WAS recorded - `file_moved.by = merge_channel_fill`, the served
sha, and `counts_from.at` the same second - so the ledger was doing its job. What was missing was a step that fails
when it is not: `--report` printed the line and exited 0 either way.

`stale` is not a defect: nineteen writers move this file and one runs the merge, so the log is expected to describe an
older version after any of them. The defect is a served file whose bytes no step owned. `--check-recorded` fails on
exactly that and passes on a declared move. `--check` keeps its stricter meaning for a human asking the question.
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


class TheLaneFailsOnAnUnownedWrite(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.mc = os.path.join(self.dir, 'match_channels.json')
        self.log = os.path.join(self.dir, 'channel_merge_log.json')
        write(self.mc, channels('2026-12-11T05:18:48Z'))
        log = {'schema': 'channel-merge/1', 'run_at': '2026-12-11T05:18:48Z'}
        mli.stamp(log, self.mc)
        write(self.log, log)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def gate(self):
        return mli.main(['merge_log_identity.py', '--check-recorded', '--log', self.log, '--channels', self.mc])

    def move(self, by='merge_channel_fill'):
        doc = load(self.mc)
        doc['matches'][0]['commentator_ar'] = 'نور الدين آيت علي'
        feed_stamp.save_feed(self.mc, doc, scope={'merged': False, 'by': by})

    def test_the_log_that_describes_the_served_file_passes(self):
        self.assertEqual(self.gate(), 0)

    def test_a_declared_move_passes_and_names_the_writer(self):
        # this is the 05:23:07Z case: the file moved and the step that moved it said so in the same operation
        self.move()
        self.assertEqual(self.gate(), 0)
        ok, line = mli.recording_gap(load(self.log), self.mc)
        self.assertTrue(ok)
        self.assertIn('merge_channel_fill', line)
        # and the stricter question still answers 1, which is why the lane does not ask it
        self.assertEqual(mli.main(['merge_log_identity.py', '--check', '--log', self.log,
                                   '--channels', self.mc]), 1)

    def test_a_move_nobody_recorded_fails(self):
        doc = load(self.mc)
        doc['matches'].append({'match_key': 'k9', 'broadcasts': []})
        write(self.mc, doc)  # a writer that went around save_feed entirely
        self.assertEqual(self.gate(), 1)
        ok, line = mli.recording_gap(load(self.log), self.mc)
        self.assertFalse(ok)
        self.assertIn('no writer recorded the move', line)

    def test_a_record_that_names_a_version_which_is_not_served_fails(self):
        # the move was recorded, then the file moved again by a step that recorded nothing
        self.move(by='refresh_channels')
        doc = load(self.mc)
        doc['matches'].append({'match_key': 'k8', 'broadcasts': []})
        write(self.mc, doc)
        self.assertEqual(self.gate(), 1)
        ok, line = mli.recording_gap(load(self.log), self.mc)
        self.assertFalse(ok)
        self.assertIn('recorded nothing', line)

    def test_a_log_that_never_named_the_file_it_measured_fails(self):
        write(self.log, {'schema': 'channel-merge/1', 'run_at': '2026-12-11T05:18:48Z'})
        self.assertEqual(self.gate(), 1)
        self.assertFalse(mli.recording_gap(load(self.log), self.mc)[0])


if __name__ == '__main__':
    unittest.main()
