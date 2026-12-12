"""§4.2: one meaning, one spelling. `single_source`, and no builder may write the hyphenated variant again.

Measured 2026-12-11: `match_channels.json` carried `single-source` on 797 rows and `single_source` on 721 in the same
file; `match_stats.json` carried `single-source` on 4,372 stat rows. The app compares neither (checked in the app
tree at `build-240 = 6a0f793`: the two Kotlin occurrences are comments), so the spelling is ours to fix - and the way
a second spelling comes back is a literal in a builder, which is what this test refuses.
"""
import glob
import os
import re
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')

# The one place the hyphenated word may appear: the centre's translation table, which maps a legacy spelling onto
# the one word. It is a reader of the old value, not a writer of it.
ALLOWED = {('build_match_center.py', 'KICKOFF_LABELS')}


class OneSpelling(unittest.TestCase):
    @staticmethod
    def _docstring_lines(text):
        """The lines a docstring occupies: a comment is not a writer, and neither is a docstring."""
        import ast
        lines = set()
        try:
            tree = ast.parse(text)
        except SyntaxError:
            return lines
        for node in ast.walk(tree):
            if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                body = getattr(node, 'body', None) or []
                if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) \
                        and isinstance(body[0].value.value, str):
                    first = body[0].lineno
                    last = getattr(body[0].value, 'end_lineno', first)
                    lines.update(range(first, last + 1))
        return lines

    def test_no_builder_writes_the_hyphenated_spelling(self):
        offenders = []
        for path in sorted(glob.glob(os.path.join(ROOT, 'scripts', '*.py'))):
            name = os.path.basename(path)
            with open(path, encoding='utf-8') as fh:
                text = fh.read()
            skip = self._docstring_lines(text)
            for number, line in enumerate(text.splitlines(), 1):
                if "'single-source'" not in line and '"single-source"' not in line:
                    continue
                if number in skip or line.strip().startswith('#'):
                    continue
                if any(name == f and marker in line for f, marker in ALLOWED):
                    continue
                offenders.append('%s:%d %s' % (name, number, line.strip()[:90]))
        self.assertEqual(offenders, [], 'a builder still writes the hyphenated spelling:\n' + '\n'.join(offenders))

    def test_the_canonical_word_is_the_dictionary_word(self):
        import sys
        sys.path.insert(0, os.path.join(ROOT, 'scripts'))
        import published_state as P
        self.assertIn('single_source', P.PROVENANCE)
        self.assertNotIn('single-source', P.PROVENANCE)


if __name__ == '__main__':
    unittest.main()
