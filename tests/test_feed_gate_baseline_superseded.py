"""A baseline that replaces another one keeps what it replaced.

Owner 2026-12-08 (parent): the baseline was overwritten in place, so the file said 51.4% and nothing said it
used to say 100%. A reader a month later would have to reconstruct the reason. The replaced baseline's date
and the numbers that moved are now written into the new file, beside the new numbers, and the note repeats
the same sentence.

Owner 2026-12-08 (parent): --force-baseline is for a baseline taken from a file that was not fresh - the file
was wrong. It is not for a build that produced bad numbers - there the code is wrong, and forcing would move
the reference onto the defect. The flag's help and the comment beside it say so, and the note records which
case it was.
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
sys.path.insert(0, HERE)
from feed_gate import validate_feeds as V  # noqa: E402
from test_feed_gate_blocking_split import centre, centre_row, gate  # noqa: E402

OLD_TS = '2026-12-07T17:48:29Z'


def _baseline_path(tmp):
    return os.path.join(tmp, 'health', 'baseline.json')


def _read(tmp):
    with open(_baseline_path(tmp), encoding='utf-8') as f:
        return json.load(f)


def _write(tmp, doc):
    os.makedirs(os.path.dirname(_baseline_path(tmp)), exist_ok=True)
    with open(_baseline_path(tmp), 'w', encoding='utf-8') as f:
        json.dump(doc, f)


class WhatTheReplacedBaselineSaid(unittest.TestCase):
    def test_the_first_baseline_supersedes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            centre(tmp, [centre_row(status='FT', kickoff_utc='2026-12-07T18:00:00Z')])
            gate(tmp, only='match_center.json', extra=['--update-baseline', '--force-baseline'])
            base = _read(tmp)
            self.assertNotIn('superseded_baseline', base)
            self.assertNotIn('supersedes', base['note'])

    def test_a_forced_rebaseline_keeps_the_date_and_the_numbers_it_replaced(self):
        with tempfile.TemporaryDirectory() as tmp:
            centre(tmp, [centre_row(status='FT', kickoff_utc='2026-12-07T18:00:00Z')])
            gate(tmp, only='match_center.json', extra=['--update-baseline', '--force-baseline'])
            base = _read(tmp)
            fresh = dict(base['files']['match_center.json'])
            old = dict(base)
            old['accepted_at'] = OLD_TS
            old['files'] = {'match_center.json': dict(fresh, coverage_rows=99, complete_ratio=1.0,
                                                      baseline_from_ts='2026-12-07T01:00:00Z')}
            _write(tmp, old)

            gate(tmp, only='match_center.json', extra=['--update-baseline', '--force-baseline'])
            new = _read(tmp)

            sup = new['superseded_baseline']
            self.assertEqual(sup['accepted_at'], OLD_TS)
            kept = sup['files']['match_center.json']
            self.assertEqual(kept['coverage_rows'], 99)
            self.assertEqual(kept['complete_ratio'], 1.0)
            self.assertEqual(kept['baseline_from_ts'], '2026-12-07T01:00:00Z')
            self.assertIn('supersedes the baseline accepted at %s' % OLD_TS, new['note'])
            self.assertIn('coverage rows 99 -> %s' % fresh['coverage_rows'], new['note'])
            self.assertIn('100.0% ->', new['note'])
            # the new numbers are the reference, and the old ones are not read back as it
            self.assertEqual(new['files']['match_center.json']['coverage_rows'], fresh['coverage_rows'])
            self.assertEqual(new['accepted_at'], json.loads(json.dumps(new))['accepted_at'])

    def test_a_rebaseline_that_moved_nothing_says_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            centre(tmp, [centre_row(status='FT', kickoff_utc='2026-12-07T18:00:00Z')])
            gate(tmp, only='match_center.json', extra=['--update-baseline', '--force-baseline'])
            first = _read(tmp)
            gate(tmp, only='match_center.json', extra=['--update-baseline', '--force-baseline'])
            second = _read(tmp)
            self.assertEqual(first['files']['match_center.json']['coverage_rows'],
                             second['files']['match_center.json']['coverage_rows'])
            self.assertNotIn('superseded_baseline', second)

    def test_a_truncated_old_baseline_does_not_stop_the_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            centre(tmp, [centre_row(status='FT', kickoff_utc='2026-12-07T18:00:00Z')])
            os.makedirs(os.path.dirname(_baseline_path(tmp)), exist_ok=True)
            with open(_baseline_path(tmp), 'w', encoding='utf-8') as f:
                f.write('{"schema": 1, "files": {"match_center.json": {"records": 9')
            rc, health = gate(tmp, only='match_center.json',
                              extra=['--update-baseline', '--force-baseline'])
            base = _read(tmp)
            self.assertIn('match_center.json', base['files'])
            self.assertNotIn('superseded_baseline', base)

    def test_the_flag_says_which_case_it_is_for(self):
        # the rule lives beside the flag, so the next person to reach for it reads the boundary there
        text = open(os.path.join(ROOT, 'scripts', 'feed_gate', 'validate_feeds.py'), encoding='utf-8').read()
        self.assertTrue('file that was not fresh (the file was wrong)' in text,
                        'the help does not say the stale-file case')
        self.assertTrue('Not for a build that produced bad numbers' in text,
                        'the help does not say the bad-build case is out')
        self.assertTrue('there the CODE is wrong' in text,
                        'the comment does not say which side is wrong')


class TheHelpersOnTheirOwn(unittest.TestCase):
    def test_nothing_old_means_nothing_to_record(self):
        self.assertIsNone(V.superseded_of(None, {'a.json': {'records': 1}}))
        self.assertIsNone(V.superseded_of({}, {'a.json': {'records': 1}}))

    def test_a_file_that_only_moved_content_records_says_so(self):
        sup = {'accepted_at': OLD_TS,
               'files': {'a.json': {'records': 85, 'content_records': 54, 'complete_ratio': 1.0}}}
        text = V.superseded_note(sup, {'a.json': {'records': 85, 'content_records': 60, 'complete_ratio': 1.0}})
        self.assertIn('a.json content_records 54 -> 60 (coverage rows and complete unchanged)', text)
        self.assertNotIn('records 85 -> 85', text)

    def test_a_file_that_left_the_baseline_is_named(self):
        sup = V.superseded_of({'accepted_at': OLD_TS, 'files': {'gone.json': {'records': 5}}},
                              {'kept.json': {'records': 1}})
        self.assertEqual(sup['files_dropped'], ['gone.json'])
        self.assertEqual(sup['accepted_at'], OLD_TS)


if __name__ == '__main__':
    unittest.main()
