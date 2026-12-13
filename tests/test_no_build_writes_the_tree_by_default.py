"""A build's output flag does not default to a path inside the repository.

Parent 2026-12-13: three scripts were found writing into the tree when the caller named nothing -
`build_match_events.py` (match_cards.json in the repo root), `build_match_sat_verified.py` (channel_alias_ar.json)
and the `--out` defaults of three more builders. A default in the repo means every caller who does not pass the flag
dirties the tree, and the run that wrote where it was not asked looks exactly like a run that published.

The rule this pins: an OUTPUT flag defaults to a scratch path; the lane that publishes names the path it publishes.
An INPUT flag may default to the repo - that is where the data is - so only output flags are judged here.

Measured when written: 4 output flags with a repo default in 4 files, and 0 after the change; the 6 input defaults
(`--centre`, `--crosswalk`, `--root`, `--filgoal-pages`) stay as they are.
"""
import ast
import glob
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, 'scripts')

OUTPUT_FLAGS = ('--out', '--cards-out', '--out-file', '--output')


def repo_path_defaults(path):
    """(line, flag, default) for every OUTPUT flag in that file whose default points inside the repo."""
    with open(path, encoding='utf-8') as fh:
        tree = ast.parse(fh.read(), filename=path)
    consts = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            consts[node.targets[0].id] = ast.unparse(node.value)
    found = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == 'add_argument'):
            continue
        flags = [a.value for a in node.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
        if not any(f in OUTPUT_FLAGS for f in flags):
            continue
        for kw in node.keywords:
            if kw.arg != 'default':
                continue
            expr = ast.unparse(kw.value)
            inside = 'ROOT' in expr or '__file__' in expr or 'HERE' in expr or (
                expr.strip() in consts and ('ROOT' in consts[expr.strip()] or '__file__' in consts[expr.strip()]))
            if inside:
                found.append((node.lineno, flags[0], expr))
    return found


class NoOutputFlagDefaultsIntoTheRepository(unittest.TestCase):
    def test_no_build_script_writes_into_the_tree_when_nobody_names_a_path(self):
        offenders = []
        for path in sorted(glob.glob(os.path.join(SCRIPTS, 'build_*.py'))):
            for line, flag, expr in repo_path_defaults(path):
                offenders.append('%s:%d %s defaults to %s' % (os.path.basename(path), line, flag, expr))
        self.assertEqual(offenders, [], 'these output flags write into the repository when the caller names '
                                        'nothing: %s' % '; '.join(offenders))

    def test_the_four_that_were_found_default_to_a_scratch_path(self):
        for name, flag in (('build_match_events.py', '--cards-out'), ('build_expected_lineups.py', '--out'),
                           ('build_team_archive.py', '--out'), ('build_team_results_365.py', '--out')):
            with open(os.path.join(SCRIPTS, name), encoding='utf-8') as fh:
                source = fh.read()
            self.assertIn("add_argument('%s', default=os.path.join(tempfile.gettempdir()" % flag, source, name)

    def test_an_input_flag_may_still_default_to_the_repository(self):
        # the rule is about outputs: a builder that reads the centre from the repo is reading where the data is
        with open(os.path.join(SCRIPTS, 'build_expected_lineups.py'), encoding='utf-8') as fh:
            source = fh.read()
        self.assertIn("add_argument('--centre', default=os.path.join(ROOT, 'match_center.json')", source)

    def test_the_check_goes_red_on_the_shape_it_exists_for(self):
        # the control: the matcher must fire on a repo default, or the clean result above means nothing
        sample = os.path.join(SCRIPTS, 'build_team_archive.py')
        found = repo_path_defaults(sample)
        self.assertEqual([], found)
        fixture = os.path.join(ROOT, 'tests', '.fixture_output_flag.py')
        with open(fixture, 'w', encoding='utf-8') as fh:
            fh.write("import os\nROOT = '/repo'\n"
                     "ap.add_argument('--out', default=os.path.join(ROOT, 'x.json'))\n")
        try:
            self.assertEqual([(3, '--out', "os.path.join(ROOT, 'x.json')")], repo_path_defaults(fixture))
        finally:
            os.remove(fixture)


if __name__ == '__main__':
    unittest.main()
