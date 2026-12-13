"""A file the table calls no-reader must really be named nowhere that could read it.

Owner 2026-12-13 (parent): the audit reported six served files as "zero reader + zero writer" and the number was
wrong for five of them. The reader search had looked for `open`/`load` beside the file name and missed three shapes
a reader takes in this tree:

  * a fetch of the raw GitHub URL (scripts/build_match_events.py holds ys_names.json as a URL string),
  * a gate that opens the file through a spec table (scripts/feed_gate/validate_feeds.py SPECS),
  * a name held in a tuple the script walks (scripts/audit_unkeyed.py DEFAULT_FILES).

The table in scripts/served_readers_evidence.json is written by a person, and a person can miss a reader the same
way. So the claim "nothing reads it" is checked here against the tree: if the name appears anywhere that is not a
known record-only list, the entry is wrong and this fails with the file and line, instead of a decision to unpublish
resting on a grep that only looked in one direction.

A mention is not automatically a read, so the record-only places are named, one by one, with why:
  scripts/served_readers_evidence.json        the table itself
  scripts/archived_files.py                   the record of files with no writer
  scripts/published_family_baseline.json      a list of files expected to exist
  scripts/orphans_baseline.json               a list of files expected to exist
  manifest.json / state.json                  the published index and the freshness report
  scripts/make_state.py                       only for a name inside its SKIP set, which is read to be excluded
                                              from state.json - any other mention there is a row count, and a row
                                              count opens the file
"""
import json
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVIDENCE = os.path.join('scripts', 'served_readers_evidence.json')

# (relative path, why a mention there is a record and not a read)
RECORD_ONLY = {
    os.path.join('scripts', 'served_readers_evidence.json'): 'the table itself',
    os.path.join('scripts', 'archived_files.py'): 'the record of files with no writer',
    os.path.join('scripts', 'published_family_baseline.json'): 'a list of files expected to exist',
    os.path.join('scripts', 'orphans_baseline.json'): 'a list of files expected to exist',
    'manifest.json': 'the published index',
    'state.json': 'the freshness report',
    # this checker names the files it checks, in the two cases that replay a miss
    os.path.join('tests', 'test_a_no_reader_file_is_not_mentioned_in_the_tree.py'): 'the checker itself',
}
MAKE_STATE = os.path.join('scripts', 'make_state.py')
SCAN_DIRS = ('scripts', '.github', 'tests')
APP_READERS = os.path.join('data', 'app_readers.json')


def tree_files():
    for d in SCAN_DIRS:
        base = os.path.join(ROOT, d)
        for dirpath, _dirnames, names in os.walk(base):
            if '__pycache__' in dirpath:
                continue
            for n in sorted(names):
                if n.endswith(('.py', '.yml', '.yaml', '.json')):
                    yield os.path.relpath(os.path.join(dirpath, n), ROOT)


def skip_set():
    """The names make_state.py excludes from state.json, read out of the module rather than copied here."""
    try:
        with open(os.path.join(ROOT, MAKE_STATE), encoding='utf-8') as fh:
            text = fh.read()
    except OSError:
        return set()
    m = re.search(r'^SKIP\s*=\s*\{(.*?)^\}', text, re.S | re.M)
    return set(re.findall(r'"([^"]+\.json)"', m.group(1))) if m else set()


def mentions(name, rel):
    """[(line number, the line)] for every line of rel that carries the name."""
    try:
        with open(os.path.join(ROOT, rel), encoding='utf-8', errors='replace') as fh:
            lines = fh.read().splitlines()
    except OSError:
        return []
    return [(i + 1, ln.strip()) for i, ln in enumerate(lines) if name in ln]


def app_reader_keys():
    """The files the launcher reads, by top-level key. `_not_in_the_tree_checked` is a list of files it does NOT
    mention, so an entry there is the opposite of a reader and is not counted."""
    try:
        with open(os.path.join(ROOT, APP_READERS), encoding='utf-8') as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return set()
    return set(k for k in doc if not k.startswith('_'))


def problems_for(files, skip=None, readers_of_the_app=None):
    """Every claim of "nothing reads it" that the tree contradicts, as readable lines."""
    skip = skip_set() if skip is None else skip
    app = app_reader_keys() if readers_of_the_app is None else readers_of_the_app
    out = []
    for name in sorted(files):
        rec = files[name] or {}
        if rec.get('readers'):
            continue
        if name in app:
            out.append('%s: the table says nothing reads it, data/app_readers.json lists it as read by the launcher'
                       % name)
        for rel in tree_files():
            if rel in RECORD_ONLY:
                continue
            if rel == MAKE_STATE and name in skip:
                continue
            for line_no, line in mentions(name, rel):
                out.append('%s: the table says nothing reads it, %s:%d names it: %s'
                           % (name, rel, line_no, line[:160]))
    return out


def stale_reader_paths(files):
    """A reader recorded at a path that is no longer in the tree is a record that has rotted."""
    out = []
    for name in sorted(files):
        for r in (files[name] or {}).get('readers') or ():
            path = r.get('path') or ''
            if not path.endswith('.py'):
                continue
            if not os.path.isfile(os.path.join(ROOT, path)):
                out.append('%s: reader recorded at %s, which is not in the tree' % (name, path))
    return out


def load_files():
    with open(os.path.join(ROOT, EVIDENCE), encoding='utf-8') as fh:
        return (json.load(fh).get('files') or {})


class AClaimOfNoReaderIsCheckedAgainstTheTree(unittest.TestCase):
    def test_no_entry_claims_no_reader_while_the_tree_names_it(self):
        problems = problems_for(load_files())
        self.assertEqual(problems, [], '\n'.join(problems))

    def test_a_reader_path_recorded_in_the_table_exists(self):
        problems = stale_reader_paths(load_files())
        self.assertEqual(problems, [], '\n'.join(problems))

    def test_the_check_bites_on_the_shape_that_was_missed(self):
        """The 2026-12-13 miss, replayed: a URL fetch and a spec table are reads, and both are caught."""
        problems = problems_for({'ys_names.json': {'readers': []}})
        self.assertTrue(any('build_match_events.py' in p for p in problems), problems)
        problems = problems_for({'schedule_merge_dec4_7.json': {'readers': []}})
        self.assertTrue(any('validate_feeds.py' in p for p in problems), problems)

    def test_a_record_only_list_is_not_a_reader(self):
        """pair_overlay_v6_state.json is named in two baseline lists and in make_state's SKIP; that is not a read."""
        problems = problems_for({'pair_overlay_v6_state.json': {'readers': []}})
        self.assertEqual(problems, [], '\n'.join(problems))


if __name__ == '__main__':
    unittest.main()
