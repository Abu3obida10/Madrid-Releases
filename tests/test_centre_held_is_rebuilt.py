"""held[] is a record this build writes, not a list it inherits.

Owner 2026-12-09 (parent): "سجل مشتق يتولّد، مايتورّثش". The list used to start from the previous file's held[], so
it carried eleven keys whose rows no longer exist in the file at all, and it read zero whenever the previous doc came
from the worker's route, which carries no held key. A record that disappears when the source changes is not a record,
and its zero reads as "nothing held" when it means "no record" - the same shape as reading a stale file as a fresh one.

So every entry names a row this build saw: either the row is in matches[] with its reason written on it, or the entry
carries the whole row and that row's key has no kickoff time (the one shape still held out of matches[]). And because
the record is rebuilt, a build whose only change is the record still has to write the file, or the stale record
survives every quiet run.
"""
import json
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOC = json.load(open(os.path.join(ROOT, 'match_center.json'), encoding='utf-8'))
ROWS = DOC.get('matches') or []
HELD = DOC.get('held') or []
TIME = re.compile(r'^\d{1,2}:\d{2}$')
SOURCE = open(os.path.join(ROOT, 'scripts', 'build_match_center.py'), encoding='utf-8').read()


def key_time(row):
    parts = str(row.get('match_key') or '').split('|')
    return parts[1].strip() if len(parts) >= 2 else ''


class HeldIsRebuilt(unittest.TestCase):
    def test_every_entry_names_a_row_this_build_saw(self):
        keys = {r.get('match_key') for r in ROWS}
        orphans = []
        for entry in HELD:
            if entry.get('match_key') in keys:
                continue
            row = entry.get('row') or {}
            if row and not TIME.match(key_time(row)):
                continue
            orphans.append(entry.get('match_key'))
        self.assertEqual([], orphans, 'held entries whose row is not in this build: %r' % (orphans,))

    def test_the_record_is_not_seeded_from_the_previous_file(self):
        self.assertNotIn("held = [dict(h) for h in", SOURCE)

    def test_a_change_in_the_record_alone_still_writes_the_file(self):
        start = SOURCE.index('if before == after')
        self.assertIn('held', SOURCE[start:start + 400])


if __name__ == '__main__':
    unittest.main()
