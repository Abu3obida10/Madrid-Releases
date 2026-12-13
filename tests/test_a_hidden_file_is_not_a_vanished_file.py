"""A file the worker hides on purpose is not a file that vanished.

Owner 2026-12-13 (parent 20:42Z): `publish_integrity.py` only overwrites its reference when it finds no problem in
the files. Two files the worker hides by decision (`__LV_HIDDEN`) sat in the old reference as served, so every run
counted two disappearances, refused to write, and the reference went 85 hours stale - a checker with no opinion
about today that can never get one. The exemption list already existed for exactly this (`combined_match_table.json`);
the two names were simply not in it.

This test is the drift guard: the worker's hide list and this repo's exemption list are two spellings of one
decision, and a name hidden in one and not the other turns the suite red instead of turning the checker permanently
red in production.
"""
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKER = os.path.join(ROOT, 'worker', 'madrid-live.deployed')
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import publish_integrity  # noqa: E402
from archived_files import ARCHIVED  # noqa: E402


def hidden_names():
    src = open(WORKER, encoding='utf8', newline='').read()
    m = re.search(r'const __LV_HIDDEN = new Set\(\[([^\]]*)\]\)', src)
    if not m:
        return None
    return set(re.findall(r'"([^"]+)"', m.group(1)))


class AHiddenFileIsNotAVanishedFile(unittest.TestCase):
    def test_the_worker_hides_names_this_checker_knows_about(self):
        names = hidden_names()
        self.assertIsNotNone(names, 'the worker carries no __LV_HIDDEN set to compare against')
        missing = sorted(n for n in names if n not in publish_integrity.REMOVED_FROM_SERVING)
        self.assertEqual([], missing, 'hidden by the worker and not in REMOVED_FROM_SERVING: %s' % missing)

    def test_every_hidden_name_that_is_still_in_the_tree_has_a_recorded_reason(self):
        # ARCHIVED is the table of files kept in the tree with no writer a workflow runs; a hidden file that has been
        # deleted has no row there, and its reason lives in scripts/served_readers_evidence.json instead.
        for name in hidden_names():
            if os.path.exists(os.path.join(ROOT, name)):
                self.assertIn(name, ARCHIVED, '%s is hidden, still in the tree, and carries no recorded reason' % name)

    def test_every_hidden_name_has_evidence(self):
        import json
        ev = json.load(open(os.path.join(ROOT, 'scripts', 'served_readers_evidence.json'), encoding='utf8'))
        for name in hidden_names():
            # 2026-12-13 (parent 20:53Z): the entry is required only while the file is in the tree. Both hidden
            # names were deleted (ys_cards.json in 206df83, live_news.json with its lane), and a reader-evidence
            # entry for a file that is not there is a claim nobody can check - the same defect as a row count for
            # a missing file. The worker still hides the name, so the name stays in __LV_HIDDEN; what leaves is
            # the record that says who reads it.
            if not os.path.exists(os.path.join(ROOT, name)):
                continue
            self.assertIn(name, ev['files'], '%s is hidden and no reader evidence is recorded for it' % name)
            self.assertFalse(ev['files'][name].get('app_reads'), '%s is hidden and recorded as read by the app' % name)

    def test_a_file_taken_out_of_serving_is_not_counted_as_gone(self):
        # the rule the loop applies: `if name not in now and name not in REMOVED_FROM_SERVING`
        prev = {'ys_cards.json': {}, 'live_news.json': {}, 'match_center.json': {}}
        now = {'match_center.json': {}}
        gone = [n for n in prev if n not in now and n not in publish_integrity.REMOVED_FROM_SERVING]
        self.assertEqual([], gone)


if __name__ == '__main__':
    unittest.main()
