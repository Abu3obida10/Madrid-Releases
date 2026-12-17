#!/usr/bin/env python3
"""A file a build writes and the lane does not commit is a file nobody will ever see.

The centre lane committed a hand-written list of paths. `health/placeholder_refusals.json` was written by the build
on every run and left in the checkout, and the commit went through and the run went green - so the record existed on
no branch at all and nothing said so. The list is now whole directories for the two directories the builders write
into, and this test asks the question that would have caught it: is every path a builder writes covered by what the
lane commits?
"""
import importlib.util
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

WORKFLOW = os.path.join(ROOT, '.github', 'workflows', 'refresh-centre.yml')
# the files the centre job writes outside the two wholesale directories. A root file has no directory to be added
# with, so it has to be named, and naming it is the one thing this test cannot infer.
ROOT_FILES_THE_JOB_WRITES = ('match_center.json', 'state.json', 'sources.json')


def workflow_text():
    with open(WORKFLOW, encoding='utf-8') as fh:
        return fh.read()


def commit_set(text):
    """(names, directories) the workflow's git add lines commit."""
    names, dirs = set(), set()
    for line in text.splitlines():
        line = line.strip()
        if 'git add' not in line:
            continue
        tokens = line.split('git add', 1)[1].split()
        wholesale = any(t.startswith('-A') for t in tokens)
        for token in tokens:
            token = token.strip(';').strip('"').strip("'")
            if not token or token.startswith('-') or token in ('&&', '||', 'then', 'fi'):
                continue
            if token.startswith('$'):
                continue
            if wholesale and os.path.isdir(os.path.join(ROOT, token)):
                dirs.add(token.rstrip('/'))
            else:
                names.add(token)
    return names, dirs


def covered(path, names, dirs):
    if path in names:
        return True
    return any(path == d or path.startswith(d + '/') for d in dirs)


class TheLaneCommitsWhatTheBuildWrites(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.names, cls.dirs = commit_set(workflow_text())
        spec = importlib.util.spec_from_file_location('bmc_for_commit_guard',
                                                      os.path.join(ROOT, 'scripts', 'build_match_center.py'))
        cls.bmc = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.bmc)

    def rel(self, path):
        return os.path.relpath(path, ROOT).replace(os.sep, '/')

    def test_every_file_the_centre_build_writes_is_committed(self):
        self.assertTrue(self.bmc.WRITES, 'the build declares no writes, so this guard would pass on nothing')
        for path in self.bmc.WRITES:
            self.assertTrue(covered(self.rel(path), self.names, self.dirs),
                            '%s is written by the build and not committed by the lane' % self.rel(path))

    def test_the_two_directories_the_builders_write_into_are_added_whole(self):
        for d in ('health', 'data'):
            self.assertIn(d, self.dirs, '%s is added file by file, so a new file there is lost' % d)

    def test_a_file_named_inside_a_wholesale_directory_is_not_the_only_coverage(self):
        # 2026-12-17 21:59 EET (parent): this asserted that NO file inside health/ or data/ may be named at all.
        # The workflow adds both directories whole (`git add -A -- health data`), and it also names two files for
        # their own commits - data/derived_stale_rows.json (the guard's record) and health/lineups_dispatch.json -
        # because each has to land on main before anything resets the tree. Naming a file that the wholesale add
        # already covers loses nothing; what would lose something is a named file in a directory that is NOT added
        # whole, because then a rename of that file drops it silently. That is what this checks now.
        named_inside = sorted(n for n in self.names if n.startswith(('health/', 'data/')))
        orphans = [n for n in named_inside if not any(n == d or n.startswith(d + '/') for d in self.dirs)]
        self.assertEqual(orphans, [],
                         'a file named by hand inside a directory the lane does not add whole is lost when its '
                         'name changes')

    def test_a_new_file_under_either_directory_is_covered_without_touching_the_workflow(self):
        for path in ('health/anything_new.json', 'data/anything_new.json'):
            self.assertTrue(covered(path, self.names, self.dirs), path)

    def test_the_root_files_the_job_writes_are_named(self):
        for path in ROOT_FILES_THE_JOB_WRITES:
            self.assertTrue(covered(path, self.names, self.dirs), path)

    def test_a_file_the_lane_does_not_commit_is_reported_by_name(self):
        self.assertFalse(covered('pipeline/a_new_input.json', self.names, self.dirs))
