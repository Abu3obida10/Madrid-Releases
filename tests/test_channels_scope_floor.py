"""The channels file's scope: its rows, its keys, and what is on the rows that stayed.

Pipeline parent 2026-12-10: the 11:07:42Z rebuild narrowed match_channels.json from 1064 rows to 699 and the gate
reported nothing. The narrowing was a decision - the 367 keys it dropped are all outside match_center.json's scope -
but nothing in the tree said so and nothing would have told it from an accident. These are the three floors that
would have: the in-scope row count, the keys against the centre's keys, and the coverage on the rows that stayed.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (os.path.join(ROOT, 'scripts'), os.path.join(ROOT, 'scripts', 'feed_gate')):
    if p not in sys.path:
        sys.path.insert(0, p)

try:
    from feed_gate import validate_feeds as V
except ImportError:                                                       # the gate is importable flat too
    import validate_feeds as V                                            # noqa: E402


BASE = {"schema": "channels-scope/1", "rows": 699, "rows_before": 697,
        "coverage": {"commentator_ar": 270, "source_url": 0},
        "reason": "697 -> 699 rows inside the centre's scope after the narrowing"}


class ScopeFloor(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False)
        json.dump(BASE, self.tmp)
        self.tmp.close()
        os.environ[V.CHANNELS_SCOPE_BASELINE_ENV] = self.tmp.name
        self.centre = {'k%d' % n: {} for n in range(699)}

    def tearDown(self):
        os.environ.pop(V.CHANNELS_SCOPE_BASELINE_ENV, None)
        os.unlink(self.tmp.name)

    def run_check(self, rows, centre=None, file_name='match_channels.json', baseline=None):
        if baseline is not None:
            with open(self.tmp.name, 'w') as fh:
                json.dump(baseline, fh)
        res = {'status': 'ok', 'records': 0, 'complete': 0, 'partial': 0, 'empty': 0,
               'fields': {}, 'metrics': {}, 'errors': [], 'warnings': []}
        ctx = {'file_name': file_name, 'centre_by_key': self.centre if centre is None else centre}
        V.check_channels_scope(res, rows, ctx)
        return res, [e['check'] for e in res['errors']]

    def rows(self, n=699, names=270, links=0):
        out = []
        for i in range(n):
            r = {'match_key': 'k%d' % i}
            if i < names:
                r['commentator_ar'] = 'اسم %d' % i
            if i < links:
                r['source_url'] = 'https://example.invalid/%d' % i
            out.append(('k%d' % i, r))
        return out

    def test_a_clean_file_passes(self):
        res, checks = self.run_check(self.rows())
        self.assertEqual([], checks)
        self.assertEqual([], res['warnings'])

    def test_a_key_the_centre_does_not_carry_is_channel_only(self):
        # The surplus is structural - rows outside the 34 competitions and rows for days the centre has not built -
        # so it is named and counted and does not block. It is still an error entry: a warning lives in this file's
        # `warnings` list, which no report reads.
        rows = self.rows() + [('k-outside', {'match_key': 'k-outside'})]
        res, checks = self.run_check(rows)
        self.assertEqual(['channels_key_outside_the_centre'], checks)
        self.assertFalse(V.error_blocks(res['errors'][0]))

    def test_a_key_the_centre_carries_and_the_file_does_not_is_the_defect(self):
        _res, checks = self.run_check(self.rows(n=698))
        self.assertEqual(['centre_key_missing_from_channels'], checks)

    def test_ten_percent_fewer_rows_fails(self):
        # Two findings, and both are true: the rows dropped, and the centre still publishes keys the file lost.
        _res, checks = self.run_check(self.rows(n=629))
        self.assertEqual(['centre_key_missing_from_channels', 'channels_scope_row_drop'], sorted(checks))

    def test_three_percent_fewer_rows_passes(self):
        # The centre shrinks with the file here: this test is about the row count, and a key the centre still
        # publishes would be the other question.
        centre = {'k%d' % n: {} for n in range(678)}
        _res, checks = self.run_check(self.rows(n=678), centre=centre)
        self.assertEqual([], checks)

    def test_sixty_names_lost_on_the_rows_that_stayed_fails(self):
        # the rows are all still here; the content is not - this is the loss a row count cannot see
        _res, checks = self.run_check(self.rows(names=210))
        self.assertEqual(['channels_scope_coverage_drop'], checks)

    def test_a_moved_floor_must_say_both_numbers(self):
        base = dict(BASE, rows=650, rows_before=697, reason='the scope narrowed a little')
        _res, checks = self.run_check(self.rows(n=650, names=270), baseline=base)
        self.assertIn('channels_scope_baseline_without_reason', checks)

    def test_a_moved_floor_with_both_numbers_is_accepted(self):
        base = dict(BASE, rows=650, rows_before=697, reason='697 -> 650 because twelve days left the window')
        centre = {'k%d' % n: {} for n in range(650)}
        _res, checks = self.run_check(self.rows(n=650), centre=centre, baseline=base)
        self.assertEqual([], checks)

    def test_no_baseline_is_a_failure_not_a_pass(self):
        os.unlink(self.tmp.name)
        res, checks = self.run_check(self.rows())
        self.assertEqual(['channels_scope_no_baseline'], checks)
        self.tmp = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False)
        self.tmp.close()

    def test_a_row_keyed_by_its_index_is_not_drift(self):
        # the live gate hands some files (key, row) where the key is the row's index and the match_key is on the
        # row. The check's first live run read the index and called all 699 rows drift; this holds the fix.
        rows = [(n, {'match_key': 'k%d' % n, 'commentator_ar': 'اسم'}) for n in range(699)]
        _res, checks = self.run_check(rows)
        self.assertEqual([], checks)

    def test_the_two_delivery_shapes_give_the_same_verdict(self):
        # The gate hands some files (match_key, row) and others (index, row). A check that answers differently
        # depending on which shape it was handed is not a check, it is an assumption about the caller - and this one
        # made exactly that mistake on its first live run, reporting all 699 rows as drift. Same file, both shapes,
        # same verdict, on a clean file and on each of the three failures.
        scenarios = {
            'clean': dict(n=699, names=270),
            'fewer rows': dict(n=629, names=270),
            'names gone': dict(n=699, names=210),
        }
        for label, spec in scenarios.items():
            by_key = self.rows(**spec)
            by_index = [(n, dict(r, match_key=r['match_key'])) for n, (_k, r) in enumerate(by_key)]
            self.assertEqual(by_index and [r.get('match_key') for _n, r in by_index],
                             [k for k, _r in by_key], 'the fixture shapes disagree before the check runs')
            _r1, by_key_checks = self.run_check(by_key)
            _r2, by_index_checks = self.run_check(by_index)
            self.assertEqual(sorted(by_key_checks), sorted(by_index_checks),
                             '%s: keyed rows said %s, indexed rows said %s'
                             % (label, by_key_checks, by_index_checks))

    def test_another_file_is_left_alone(self):
        _res, checks = self.run_check(self.rows(n=1), file_name='match_stats.json')
        self.assertEqual([], checks)


if __name__ == '__main__':
    unittest.main()
