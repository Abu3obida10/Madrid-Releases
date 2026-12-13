"""The reader scan must see a path held in a constant, not only a literal inside the call.

Owner 2026-12-13 (parent 03:47Z). `check_every_written_file_has_a_reader.py` reported
`predicted_lineups_history.json` as published with no reader. It has one:
`scripts/merge_predicted_lineups.py` holds `HISTORY = os.path.join(ROOT, 'predicted_lineups_history.json')` and
reads it through `add_argument('--history', default=HISTORY)`. The scan only followed a `default=` that was a
string constant, so a default held in a name was invisible - and the deletion the guard justified broke
`refresh-lineups` for five races.

These cases are the shapes a path takes in this tree. Each one is a path the scan has to resolve, because a guard
that cannot see a reader is a guard that deletes the thing the reader reads.
"""
import ast
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import check_every_written_file_has_a_reader as guard  # noqa: E402


def scan_source(text, name='x.py'):
    path = os.path.join(ROOT, 'tests', '_scan_fixture_' + name)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)
    try:
        return guard.scan(path)
    finally:
        os.remove(path)


class ComputedPaths(unittest.TestCase):
    def test_a_constant_used_as_an_argument_default_is_a_reader(self):
        """The HISTORY shape: the constant, then add_argument(default=NAME)."""
        writes, reads = scan_source(
            "import argparse, json, os\n"
            "ROOT = '/r'\n"
            "HISTORY = os.path.join(ROOT, 'history.json')\n"
            "def main():\n"
            "    ap = argparse.ArgumentParser()\n"
            "    ap.add_argument('--history', default=HISTORY)\n"
            "    a = ap.parse_args()\n"
            "    with open(a.history, encoding='utf-8') as fh:\n"
            "        return json.load(fh)\n")
        self.assertIn('history.json', reads)

    def test_a_path_built_with_the_division_operator_is_a_reader(self):
        """`Path(ROOT) / 'x.json'`, which the tree uses and the scan could not see."""
        writes, reads = scan_source(
            "from pathlib import Path\n"
            "ROOT = Path('/r')\n"
            "P = ROOT / 'slashed.json'\n"
            "def main():\n"
            "    return P.read_text(encoding='utf-8')\n")
        self.assertIn('slashed.json', reads)

    def test_an_f_string_name_is_a_reader(self):
        writes, reads = scan_source(
            "import json\n"
            "def main(n):\n"
            "    return json.load(open(f'{n}.json', encoding='utf-8'))\n")
        self.assertIn('.json', reads)

    def test_the_tree_itself_sees_the_reader_of_the_history_file(self):
        """The case that failed: the file the guard called an orphan."""
        writes, reads = guard.scan(os.path.join(ROOT, 'scripts', 'merge_predicted_lineups.py'))
        self.assertIn('predicted_lineups_history.json', reads,
                      'merge_predicted_lineups.py reads the history file through --history default=HISTORY')


if __name__ == '__main__':
    unittest.main()
