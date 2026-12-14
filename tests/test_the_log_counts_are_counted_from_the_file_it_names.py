"""The merge log's platform counts are counted from the file the log names, in the step that writes it.

Pipeline parent 2026-12-11: "channel_merge_log.json الـcounts بتاعته ٣٢٩/٣١٤/١٥، والملف المخدم ٣٣٠/٣١٥/١٥. العدّادات
أقدم من الكتابة اللي كتبت الملف — يعني السجل بيوصف الملف اللي قبله ... العدّادات تتحسب وقت الكتابة، من الملف اللي
بيتكتب، مش من قراية سابقة."

What is pinned here: `note_move()` - the call `feed_stamp.save_feed()` makes in the step that moves the file -
recounts the three numbers from the bytes just written; `stamp()` counts the file rather than trusting the numbers it
was handed; the verdict says out loud when a log's counts and the file disagree; and there is one counting rule, not
two copies that a different lane's write cannot update.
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
import channel_merge  # noqa: E402
import merge_log_identity as M  # noqa: E402


def channels_doc(platforms=('Starz Play', 'Shasha', None)):
    rows = []
    for i, p in enumerate(platforms):
        b = {'channel': 'ch%d' % i, 'channel_id': 'ch%d' % i}
        if p:
            b['platform'] = p
        rows.append({'match_key': '2026-12-12|12:30|ys:%d|ys:%d' % (i, i + 1), 'broadcasts': [b]})
    return {'updated_at': '2026-12-11T00:12:59Z', 'matches': rows}


class CountsComeFromTheFile(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.channels = os.path.join(self.dir, 'match_channels.json')
        self.log_path = os.path.join(self.dir, 'channel_merge_log.json')
        with io.open(self.channels, 'w', encoding='utf-8') as f:
            json.dump(channels_doc(), f, ensure_ascii=False, indent=1)
        self.log = {'schema': 'channel-merge/1', 'run_at': '2026-12-10T21:26:51Z',
                    'counts': {'merged_rows': 296, 'disputed_rows': 11, 'changes': 0,
                               'platform_entries': 329, 'platform_value': 314, 'platform_null': 15},
                    'describes_sha256': 'a-version-this-file-is-not'}
        with io.open(self.log_path, 'w', encoding='utf-8') as f:
            json.dump(self.log, f, ensure_ascii=False, indent=1)

    def _sha(self):
        with io.open(self.channels, 'rb') as f:
            return hashlib.sha256(f.read()).hexdigest()

    def test_a_move_recounts_from_the_file_it_just_wrote(self):
        log = M.note_move(self.log_path, self.channels, by='channel_write_test', at='2026-12-11T00:12:59Z')
        self.assertEqual((log['counts']['platform_entries'], log['counts']['platform_value'],
                          log['counts']['platform_null']), (3, 2, 1))
        self.assertEqual(log['counts_from']['sha256'], self._sha())

    def test_the_move_keeps_the_process_numbers_the_file_cannot_answer(self):
        log = M.note_move(self.log_path, self.channels, by='channel_write_test', at='2026-12-11T00:12:59Z')
        self.assertEqual(log['counts']['merged_rows'], 296)
        self.assertEqual(log['counts']['disputed_rows'], 11)

    def test_a_stamp_counts_the_file_not_the_numbers_it_was_handed(self):
        log = dict(self.log)
        M.stamp(log, self.channels, at='2026-12-11T00:12:59Z')
        self.assertEqual((log['counts']['platform_entries'], log['counts']['platform_value'],
                          log['counts']['platform_null']), (3, 2, 1))
        self.assertEqual(log['counts_from']['sha256'], self._sha())

    def test_the_verdict_names_a_count_that_disagrees_with_the_file(self):
        log = M.stamp(dict(self.log), self.channels, at='2026-12-11T00:12:59Z')
        log['counts'].update({'platform_entries': 329, 'platform_value': 314, 'platform_null': 15})
        state, line = M.verdict(log, self.channels)
        self.assertEqual(state, 'current')
        self.assertIn('say 329/314/15', line)
        self.assertIn('holds 3/2/1', line)

    def test_the_verdict_says_when_the_counts_match(self):
        log = M.stamp(dict(self.log), self.channels, at='2026-12-11T00:12:59Z')
        state, line = M.verdict(log, self.channels)
        self.assertEqual(state, 'current')
        self.assertIn('platform counts match it: 3/2/1', line)

    def test_one_rule_counts_for_both_writers(self):
        self.assertIs(channel_merge.platform_counts, M.platform_counts)


if __name__ == '__main__':
    unittest.main()
