"""The coverage vocabulary is written twice, and the two lists must be the same list.

Parent 2026-12-11 06:48: "تيست بيتأكد إن HAS_FIELDS وfield_reads ليهم نفس المفاتيح بالظبط. التيست يمسك التفارق،
والشكل يفضل زى ما هو."

Why: commit 55557fcbb added `table_full` and `team_rating` to HAS_FIELDS and not to `field_reads`, so
`field_reads[fname]` raised KeyError on the first row that reached the coverage loop. The run looked green and the
served index went stale. The counts themselves are not changed here - `field_reads` keeps its shape, because that
shape is what becomes `coverage` and what the screen reads `hasFullCoverage` from.

The check reads the source rather than calling main(): `field_reads` is built inside main() and the point is to
catch the lists drifting apart in the code, at the moment a field is added to one of them.
"""
import ast
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = os.path.join(ROOT, 'scripts', 'build_match_details_feed.py')


def coverage_vocabulary():
    """(HAS_FIELDS, the keys field_reads can hold) read from the file as it is written."""
    with open(SOURCE, encoding='utf-8') as fh:
        tree = ast.parse(fh.read())

    has_fields = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id == 'HAS_FIELDS':
                    has_fields |= {e.value for e in node.value.elts if isinstance(e, ast.Constant)}

    reads = set()
    for node in ast.walk(tree):
        # field_reads = { ... }
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id == 'field_reads' and isinstance(node.value, ast.Dict):
                    reads |= {k.value for k in node.value.keys if isinstance(k, ast.Constant)}
        # field_reads.update({ ... })
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                and node.func.attr == 'update' and isinstance(node.func.value, ast.Name) \
                and node.func.value.id == 'field_reads':
            for a in node.args:
                if isinstance(a, ast.Dict):
                    reads |= {k.value for k in a.keys if isinstance(k, ast.Constant)}
        # field_reads['name'] = ...
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Subscript) and isinstance(t.value, ast.Name) \
                        and t.value.id == 'field_reads' and isinstance(t.slice, ast.Constant):
                    reads.add(t.slice.value)
    return has_fields, reads


class TheTwoListsAreOneList(unittest.TestCase):
    def test_every_coverage_field_is_a_field_this_build_reads(self):
        has_fields, reads = coverage_vocabulary()
        self.assertTrue(has_fields, 'HAS_FIELDS was not found in the source')
        self.assertTrue(reads, 'field_reads was not found in the source')
        self.assertEqual(sorted(has_fields - reads), [],
                         'HAS_FIELDS names fields field_reads never holds: the coverage loop will raise KeyError')
        self.assertEqual(sorted(reads - has_fields), [],
                         'field_reads holds fields HAS_FIELDS never judges: they are counted nowhere')
