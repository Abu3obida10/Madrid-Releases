"""The attempt record is written beside the published file, not inside it.

Parent 2026-12-13: `write_attempt()` put a run log on the document about to be written, so every refusal rewrote the
served bytes of a file nobody had rebuilt - a content comparison called it changed, a Cloudflare cache key moved, and
a reader opening the file a week later found a run record inside the data. The record now goes to
`health/write_attempts/<name>.json`; the published file carries data only.

Measured when written: 13 call sites, 13 of them now name the path, 0 read the key from a published file (scripts/ 0,
workflows 0, tests 4 files that now read the sidecar).
"""
import ast
import atexit
import glob
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import write_attempt as wt  # noqa: E402

wt.ATTEMPT_DIR = tempfile.mkdtemp(prefix='gate_attempts_')
atexit.register(shutil.rmtree, wt.ATTEMPT_DIR, True)


def calls_without_a_path(path):
    """Every `write_attempt(...)` call in that file that does not name the file it is about."""
    with open(path, encoding='utf-8') as fh:
        tree = ast.parse(fh.read(), filename=path)
    out = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'write_attempt'):
            continue
        if not any(kw.arg == 'path' for kw in node.keywords):
            out.append(node.lineno)
    return out


class NoAttemptRecordGoesIntoAPublishedFile(unittest.TestCase):
    def test_every_call_names_the_file_it_is_about(self):
        offenders = []
        for path in sorted(glob.glob(os.path.join(ROOT, 'scripts', '*.py'))):
            if os.path.basename(path) == 'write_attempt.py':
                continue
            for line in calls_without_a_path(path):
                offenders.append('%s:%d' % (os.path.basename(path), line))
        self.assertEqual(offenders, [], 'these calls leave the record on the document instead of beside it: %s'
                                        % ', '.join(offenders))

    def test_a_named_path_leaves_the_document_as_data(self):
        doc = {'rows': [1, 2, 3]}
        wt.write_attempt(doc, 3, False, path=os.path.join(ROOT, 'match_center.json'))
        self.assertNotIn('write_attempt', doc)

    def test_the_record_is_found_beside_the_file(self):
        # the name of the file it is about, in the sidecar directory - never a path inside the published file
        self.assertTrue(wt.attempt_path('/repo/match_center.json').endswith('match_center.json'))
        self.assertEqual(os.path.dirname(wt.attempt_path('/repo/x.json')), wt.ATTEMPT_DIR)

    def test_the_check_goes_red_on_the_shape_it_exists_for(self):
        fixture = os.path.join(ROOT, 'tests', '.fixture_attempt_call.py')
        with open(fixture, 'w', encoding='utf-8') as fh:
            fh.write("write_attempt(doc, 1, False)\nwrite_attempt(doc, 1, False, path=P)\n")
        try:
            self.assertEqual([1], calls_without_a_path(fixture))
        finally:
            os.remove(fixture)


if __name__ == '__main__':
    unittest.main()
