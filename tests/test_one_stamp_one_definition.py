#!/usr/bin/env python3
"""One definition of a write stamp, and every reader imports it.

A stamp is a field that moves on every write. A module that keeps its own copy of the list decides for itself which
fields count, and two copies that disagree are enough for "did this file change" to have two answers.

2026-12-10: seven copies existed and they disagreed about `generated_at` - a mirror in one, a stamp in four. The
audit asked the one that called it a mirror, saw a stamp standing still, and passed a file whose body had moved.
There is one list now, in scripts/stamp_fields.py, and the readers bind it from there with an import.

The scan is by shape, not by name: a module-level tuple of string field names whose every member names an instant
is a stamp definition, whatever the variable is called. A list that mixes instants with fields that are not times
is a "not content" list, not a stamp list, and is left alone. The baseline records how many each file holds today and can
only shrink; a file outside it that holds one fails the run.
"""
import ast
import json
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BASELINE = os.path.join(ROOT, 'scripts', 'stamp_definition_baseline.json')
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import stamp_fields  # noqa: E402

DIRS = ('scripts', 'tests', '.github')
CANON = 'stamp_fields'

# The vocabulary comes from the one definition, so a field added there is covered without touching this file; the
# suffix rule catches a list of instants written under names the definition does not know yet.
VOCAB = frozenset(stamp_fields.REPORTED_TIME_FIELDS)
INSTANT = re.compile(r'_(at|utc|sha|ms)$')
FIELD = re.compile(r'^[a-z][a-z0-9_]*$')

# Each reader, and the name it binds from the one module. A reader that assigns its own tuple to one of these names
# is the defect, and it is caught here rather than by reading the diff.
READERS = (
    ('scripts/feed_stamp.py', 'WRITE_STAMPS', 'WRITE_STAMPS'),
    ('scripts/guard_regressions.py', 'STAMP_FIELDS', 'STAMP_FIELDS'),
    ('scripts/check_served_matches_committed.py', 'STAMP_FIELDS', 'STAMP_FIELDS'),
    ('scripts/make_state.py', 'STAMPS', 'REPORTED_TIME_FIELDS'),
    ('scripts/live_from_lane.py', 'LANE_MARKER_FIELDS', 'BODY_IGNORED_FIELDS'),
    ('scripts/lane_guard.py', 'READ_STAMPS', 'SOURCE_READ_FIELDS'),
    ('stamp_published.py', 'WRITE_STAMPS', 'WRITE_STAMPS'),
)


def is_stamp_list(values):
    """A tuple of field names that is nothing but instants.

    Every member names a time, in the one definition's vocabulary or by the suffix rule. The rule used to fire when
    ANY member named an instant, and that caught a second kind of list by mistake: the "not content" lists that say
    which fields are bookkeeping rather than data - `NESTED_NOT_A_VALUE`, `BUILD_METADATA`, `declared_drops.NOT_DATA`
    and the feed's `DATA_AS_OF_KEYS` - each name one or two instants among fields that are not times at all. A list
    of that shape is not a copy of the stamp vocabulary and importing it from `stamp_fields` would either strip
    `as_of` and `checked_at_utc` from a body comparison or drop them from the age a document reports, which changes
    what gets written. Measured on the tree at 96c3e148: sixteen lists match the old rule and only four of them are
    made entirely of time fields.
    """
    if len(values) < 2 or not all(FIELD.match(v) for v in values):
        return False
    return all(v in VOCAB or INSTANT.search(v) for v in values)


def assignments(source):
    """(name, line) for every module-level assignment of a stamp list in this source."""
    out = []
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign):
            names = [t.id for t in node.targets if isinstance(t, ast.Name)]
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names = [node.target.id]
        else:
            continue
        value = node.value
        if not isinstance(value, (ast.Tuple, ast.List)) or not value.elts:
            continue
        if not all(isinstance(e, ast.Constant) and isinstance(e.value, str) for e in value.elts):
            continue
        if is_stamp_list([e.value for e in value.elts]):
            out.extend((n, node.lineno) for n in names)
    return out


def imports_of(source, module):
    """Names this source binds from `module`."""
    out = {}
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ImportFrom) and node.module == module:
            for a in node.names:
                out[a.asname or a.name] = a.name
    return out


# 2026-12-11 (parent): two lists on this tree are tuples of instants and are not stamp vocabularies. Exempting them
# by name here, with the reason, is the difference between a baseline a reader can act on and a number they have to
# guess at - the baseline used to hold both and said only "1", so the next person could not tell a real second
# definition from a list that answers a different question.
NOT_A_STAMP_DEFINITION = {
    ('scripts/live_lane_guard.py', 'REPORTED_ONLY'):
        'the fields inside live_ticks.json that describe the lane, printed for a human and used for nothing; '
        'the stamp vocabulary answers "did the body change", this answers "what did the lane say about itself"',
    # 2026-12-18 (parent 09:10 Cairo): three more lists that answer a different question and are not copies of the
    # definition. Each names instants, which is why the shape scan finds it, and importing STAMP_FIELDS into any of
    # them would answer a different question with the same list.
    ('scripts/build_match_center.py', 'STATUS_AGE_FIELDS'):
        'the three read clocks a row can say its status came from - the question is which read a row is describing, '
        'not when the file was written; the definition answers the second question only',
    ('scripts/merge_predicted_lineups.py', 'NEVER_FROM_A_PREDICTION'):
        'the fields that belong to a sheet a source stated and may never be taken from a prediction - they are '
        'instants because a sheet states when it was first seen, and the list is about provenance, not about writes',
    ('tests/test_the_registry_is_written_through_save_feed.py', 'STAMP_NAMES'):
        'the names a test looks for in the registry writer to prove the writer stamps the file it writes; it is the '
        'expectation of one test, not a definition any reader imports',
    ('scripts/check_served_matches_committed.py', 'WINDOW_FIELDS'):
        'the two fields that declare the period a document covers; window_of/window_mismatch compare the served '
        'and committed windows, which is a claim about which days the file describes, not when it was written',
}


def scan(root=ROOT):
    """{relative path: how many stamp lists the file holds}, not counting the named non-stamp lists."""
    files = []
    for d in DIRS:
        for dirpath, _dirnames, names in os.walk(os.path.join(root, d)):
            files.extend(os.path.join(dirpath, n) for n in names if n.endswith('.py'))
    files.extend(os.path.join(root, n) for n in os.listdir(root) if n.endswith('.py'))
    out = {}
    for path in files:
        try:
            with open(path, encoding='utf-8') as fh:
                found = assignments(fh.read())
        except (SyntaxError, UnicodeDecodeError):
            continue
        rel = os.path.relpath(path, root)
        found = [(n, line) for n, line in found if (rel, n) not in NOT_A_STAMP_DEFINITION]
        if found:
            out[rel] = len(found)
    return out


class OneDefinition(unittest.TestCase):
    def setUp(self):
        with open(BASELINE, encoding='utf-8') as fh:
            self.baseline = json.load(fh)

    def test_no_file_holds_more_stamp_lists_than_the_baseline_records(self):
        now = scan()
        grown = {p: (self.baseline.get(p, 0), n) for p, n in now.items() if n > self.baseline.get(p, 0)}
        self.assertEqual(grown, {}, 'a module kept its own list of stamp fields; import it from %s instead:\n%s'
                         % (CANON, '\n'.join('%s: %d -> %d' % (p, a, b) for p, (a, b) in sorted(grown.items()))))

    def test_every_exemption_names_a_list_that_is_still_there(self):
        """An exemption that outlived its list would silently cover the next list written under that name."""
        for (path, name), reason in NOT_A_STAMP_DEFINITION.items():
            with open(os.path.join(ROOT, path), encoding='utf-8') as fh:
                found = [n for n, _ in assignments(fh.read())]
            self.assertIn(name, found, '%s no longer holds %s; take the exemption out' % (path, name))
            self.assertTrue(reason.strip(), 'the exemption for %s in %s carries no reason' % (name, path))

    def test_the_baseline_holds_only_the_definition(self):
        """The one entry the baseline may still carry, named, so the number is readable rather than remembered."""
        self.assertEqual(sorted(self.baseline), ['scripts/stamp_fields.py'],
                         'the baseline holds %s; a module outside the definition that still holds a stamp list is a '
                         'second definition, and one inside it is the definition itself'
                         % json.dumps(self.baseline, sort_keys=True))

    def test_a_file_that_holds_none_leaves_the_baseline(self):
        now = scan()
        stale = sorted(p for p in self.baseline if p not in now)
        self.assertEqual(stale, [], 'these files hold no stamp list now; take them out of the baseline: %s'
                         % ', '.join(stale))

    def test_every_reader_binds_its_list_from_the_one_module(self):
        for path, local, canon in READERS:
            with open(os.path.join(ROOT, path), encoding='utf-8') as fh:
                source = fh.read()
            bound = imports_of(source, CANON)
            self.assertEqual(bound.get(local), canon, '%s binds %s from %s, not %s'
                             % (path, local, bound.get(local), canon))
            own = [line for n, line in assignments(source) if n == local]
            self.assertEqual(own, [], '%s assigns its own %s at line %s' % (path, local, own))

    def test_the_scan_catches_a_list_and_not_an_import(self):
        self.assertTrue(assignments('STAMP_FIELDS = ("updated", "updated_at")\n'))
        self.assertTrue(assignments('X = ["read_at_utc", "changed_at_utc"]\n'))
        self.assertTrue(assignments('TS = ("written_at", "stamped_at")\n'))
        self.assertFalse(assignments('from stamp_fields import STAMP_FIELDS\n'))
        self.assertFalse(assignments('STAMP_FIELDS = WRITE_STAMPS\n'))
        self.assertFalse(assignments('COLLECTIONS = ("matches", "items", "rows")\n'))


if __name__ == '__main__':
    unittest.main()
