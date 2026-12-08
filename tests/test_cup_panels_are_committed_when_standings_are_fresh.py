"""A cup-panel file built on a run whose standings were fresh must still be committed.

2026-12-08: the cup step ran (it has its own six-hour guard) and wrote cup_panels_rendered.json at 09:44Z, but the
commit step carried the standings guard's `skip != 1` condition and was skipped, so the file was thrown away with the
checkout and the worker kept answering 404 for it.
"""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(ROOT, '.github', 'workflows', 'refresh-competition-tables.yml')


def block(text, name):
    lines = text.splitlines()
    start = [i for i, ln in enumerate(lines) if ln.strip() == '- name: ' + name]
    assert len(start) == 1, name
    out = []
    for ln in lines[start[0] + 1:]:
        if ln.startswith('      - name:'):
            break
        out.append(ln)
    return '\n'.join(out)


class CupFileIsCommitted(unittest.TestCase):
    def setUp(self):
        self.text = open(PATH, encoding='utf-8').read()
        self.cup = block(self.text, 'Cup panels, six-hourly and never fatal')
        self.commit = block(self.text, 'State, check, commit, push')

    def test_the_cup_step_says_when_it_wrote_its_file(self):
        self.assertIn('id: cup', self.cup)
        self.assertLess(self.cup.index('build_cup_panels.py --write'), self.cup.index('built=1'))
        self.assertIn('GITHUB_OUTPUT', self.cup)

    def test_the_commit_step_runs_when_either_the_standings_or_the_cup_file_was_built(self):
        cond = re.search(r'^\s+if: (.*)$', self.commit, re.M).group(1)
        self.assertIn("steps.fresh.outputs.skip != '1'", cond)
        self.assertIn("steps.cup.outputs.built == '1'", cond)
        self.assertIn('||', cond)

    def test_the_standings_guard_tests_and_builds_still_skip_on_a_fresh_run(self):
        for name in ('Guard tests', 'Build the player name map', 'Build the two competition files'):
            self.assertIn("steps.fresh.outputs.skip != '1'", block(self.text, name))
            self.assertNotIn('steps.cup', block(self.text, name))


if __name__ == '__main__':
    unittest.main()
