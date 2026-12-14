"""A lane that puts the served file back must not move the log beside it.

Parent 2026-12-12: kickoff-reread wrote a channel_merge_log.json entry for a match_channels.json write it then put
back, and the lane carried `--allow channel_merge_log.json` to quiet the assert instead of the writer. These tests pin
both halves of the fix: save_feed(note_move=False) leaves the log alone, the default still records the move so the
flag is load-bearing rather than a silent no-op, and the workflow no longer carries the exception.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import feed_stamp  # noqa: E402

SCOPE = {'merged': False, 'by': 'kickoff_reread_worker'}
WORKFLOW = os.path.join(ROOT, '.github', 'workflows', 'kickoff-reread.yml')


class DiscardedWrite(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.log_path = os.path.join(self.dir, 'channel_merge_log.json')
        self.mc = os.path.join(self.dir, 'match_channels.json')
        self.log = os.path.join(self.dir, 'channel_merge_log.json')
        with open(self.mc, 'w', encoding='utf-8') as f:
            json.dump({'matches': [], 'updated_at': '2026-12-12T00:00:00Z'}, f)
        with open(self.log, 'w', encoding='utf-8') as f:
            json.dump({'schema': 1, 'describes_sha256': '0' * 64, 'run_at': '2026-12-12T00:00:00Z'}, f)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _save(self, **kw):
        feed_stamp.save_feed(self.mc, {'matches': [], 'note': 'a read landed'}, scope=SCOPE, **kw)
        with open(self.log, encoding='utf-8') as f:
            return f.read()

    def test_the_default_still_records_the_move(self):
        """The flag has to do something, or the lane's fix is invisible and this test proves nothing."""
        log = json.loads(self._save())
        self.assertEqual((log.get('file_moved') or {}).get('by'), 'kickoff_reread_worker')

    def test_a_write_the_lane_puts_back_leaves_the_log_alone(self):
        with open(self.log, encoding='utf-8') as f:
            before = f.read()
        after = self._save(note_move=False)
        self.assertEqual(before, after, 'the log moved for a write this lane throws away')

    def test_the_served_file_still_moves(self):
        """note_move is about the log, not about the write: the lane still records its read on the row."""
        with open(self.mc, encoding='utf-8') as f:
            before = json.load(f).get('updated_at')
        self._save(note_move=False)
        with open(self.mc, encoding='utf-8') as f:
            self.assertNotEqual(before, json.load(f).get('updated_at'))


class TheLaneSaysSoOnce(DiscardedWrite):
    def test_the_environment_covers_every_writer_in_the_lane(self):
        """One export, not one argument per writer: the seventh writer is the one nobody remembers."""
        with open(self.log_path, encoding='utf-8') as f:
            before = f.read()
        os.environ['MADRID_SERVED_FILE_IS_DISCARDED'] = '1'
        try:
            with open(self.mc, 'w', encoding='utf-8') as f:
                json.dump({'matches': [], 'note': 'another read'}, f)
            feed_stamp.save_feed(self.mc, {'matches': [], 'note': 'a second read'}, scope=SCOPE)
        finally:
            os.environ.pop('MADRID_SERVED_FILE_IS_DISCARDED', None)
        with open(self.log_path, encoding='utf-8') as f:
            self.assertEqual(before, f.read(), 'the log moved for a lane that puts the served file back')

    def test_an_explicit_argument_still_wins(self):
        os.environ['MADRID_SERVED_FILE_IS_DISCARDED'] = '1'
        try:
            self._save(note_move=True)
        finally:
            os.environ.pop('MADRID_SERVED_FILE_IS_DISCARDED', None)
        with open(self.log, encoding='utf-8') as f:
            self.assertEqual((json.load(f).get('file_moved') or {}).get('by'), 'kickoff_reread_worker')


class TheWorkflowCarriesNoException(unittest.TestCase):
    def test_no_allow_and_no_putting_the_log_back(self):
        with open(WORKFLOW, encoding='utf-8') as f:
            text = f.read()
        self.assertNotIn('--allow channel_merge_log.json', text)
        self.assertNotIn('git checkout -- channel_merge_log.json', text)


if __name__ == '__main__':
    unittest.main()
