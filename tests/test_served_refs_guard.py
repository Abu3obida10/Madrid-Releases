#!/usr/bin/env python3
"""served_refs_guard must fail when an index names a file the worker does not serve.

The point of the guard is that it can fail on a real gap. A guard that only passes because a list was edited is
the thing this replaces, so the test builds the smallest possible case: one index, one servable name, one name
that is not served, and asserts the guard reports the second and exits non-zero under --strict.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts import served_refs_guard as guard


class ServedRefsGuardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        with open(os.path.join(self.root, 'index.json'), 'w', encoding='utf-8') as fh:
            json.dump({'files': ['present.json', 'absent.json']}, fh)
        with open(os.path.join(self.root, 'present.json'), 'w', encoding='utf-8') as fh:
            json.dump({'rows': []}, fh)
        self._orig = guard.served_names
        guard.served_names = lambda base: {'present.json', 'index.json'}

    def tearDown(self):
        guard.served_names = self._orig
        self.tmp.cleanup()

    def _run(self, *argv):
        old = sys.argv
        # a baseline of its own: the repo's baseline lists real known gaps, and a test must not depend on it
        sys.argv = (['served_refs_guard.py', '--root', self.root,
                     '--baseline', os.path.join(self.root, 'baseline.txt')] + list(argv))
        try:
            return guard.main()
        finally:
            sys.argv = old

    def test_missing_reference_is_reported_and_strict_fails(self):
        self.assertEqual(self._run('--strict'), 1)

    def test_non_strict_reports_without_failing(self):
        self.assertEqual(self._run(), 0)

    def test_a_listed_gap_passes_and_a_stale_line_fails(self):
        base = os.path.join(self.root, 'baseline.txt')
        with open(base, 'w', encoding='utf-8') as fh:
            fh.write('# a comment line\nabsent.json\n')
        self.assertEqual(self._run('--baseline', base), 0)
        with open(base, 'w', encoding='utf-8') as fh:
            fh.write('absent.json\nsomething_that_is_served_now.json\n')
        self.assertEqual(self._run('--baseline', base), 1)

    def test_a_new_gap_fails_once_a_baseline_exists(self):
        base = os.path.join(self.root, 'baseline.txt')
        with open(base, 'w', encoding='utf-8') as fh:
            fh.write('# nothing known\n')
        self.assertEqual(self._run('--baseline', base), 1)

    def test_everything_served_passes_strict(self):
        os.remove(os.path.join(self.root, 'index.json'))
        with open(os.path.join(self.root, 'index.json'), 'w', encoding='utf-8') as fh:
            json.dump({'files': ['present.json']}, fh)
        self.assertEqual(self._run('--strict'), 0)

    def test_a_sources_map_is_provenance_not_a_reference(self):
        # Owner 2026-12-08 (parent): data/club_name_aliases.json and data/match_venue_ref.json are named inside
        # `sources` by two served files. Both are build inputs read from disk, and data/ is not a route, so the two
        # names were reported as gaps that no route should ever close.
        path = os.path.join(self.root, 'with_sources.json')
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump({'matches': [{'lineup': 'present.json'}],
                       'sources': {'data/build_input.json': 'ok 12 rows'}}, fh)
        self.assertEqual(guard.references(path), {'present.json'})

    def test_a_per_row_provenance_object_is_not_a_reference(self):
        # the measured shape in match_center.json: matches[].referee_ar_provenance.source_label names a build input
        path = os.path.join(self.root, 'with_provenance.json')
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump({'matches': [{'lineup': 'present.json',
                                    'referee_ar_provenance': {'source_label': 'data/build_input.json'}}]}, fh)
        self.assertEqual(guard.references(path), {'present.json'})

    def test_a_file_whose_only_gap_is_provenance_passes_strict(self):
        os.remove(os.path.join(self.root, 'index.json'))
        with open(os.path.join(self.root, 'index.json'), 'w', encoding='utf-8') as fh:
            json.dump({'files': ['present.json'], 'sources': {'data/not_a_route.json': 'ok'}}, fh)
        self.assertEqual(self._run('--strict'), 0)


if __name__ == '__main__':
    unittest.main()
