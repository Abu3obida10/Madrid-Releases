"""A 365scores id may never be used as a ys id.

Owner 2026-12-07: the append path wrote seen_by '365:<id>' into ys_match_id. Eight of the nine ids on
appended rows return 404 on ysscores and one redirects to a Belgian match, so a URL built from that field
would have fetched another match's page. The field is now null on those rows and the id lives in
source_match_id. This test is what stops it coming back: it fails if the append row starts carrying a ys id
again, and it fails if a reader ever reaches for source_match_id to build a URL.
"""
import ast
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WRITER = os.path.join(ROOT, 'scripts', 'live_from_lane.py')
READERS = [os.path.join(ROOT, 'scripts', 'build_match_scorers.py'),
           os.path.join(ROOT, 'scripts', 'build_crests.py')]


def appended_row():
    """The dict literal live_from_lane.py appends, as a {key: value-or-None} map."""
    tree = ast.parse(open(WRITER, encoding='utf-8').read())
    for node in ast.walk(tree):
        if not isinstance(node, ast.Dict):
            continue
        keys = [k.value for k in node.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)]
        if 'state' in keys and any(
                isinstance(v, ast.Constant) and v.value == 'appended_by_mirror' for v in node.values):
            return {k.value: (v.value if isinstance(v, ast.Constant) else '<expr>')
                    for k, v in zip(node.keys, node.values)
                    if isinstance(k, ast.Constant) and isinstance(k.value, str)}
    return None


class SourceMatchId(unittest.TestCase):
    def test_the_appended_row_carries_no_ys_match_id(self):
        row = appended_row()
        self.assertIsNotNone(row, 'the appended_by_mirror row literal was not found in live_from_lane.py')
        self.assertIn('ys_match_id', row)
        self.assertIsNone(row['ys_match_id'],
                          'an appended row carries a ys_match_id again: its id came from a 365scores source, '
                          'and eight of nine of those 404 on ysscores while one redirects to another match')

    def test_the_appended_row_keeps_the_id_it_does_know(self):
        row = appended_row()
        self.assertIn('source_match_id', row)
        self.assertIn('source_match_id_source', row)

    def test_no_reader_builds_a_url_from_source_match_id(self):
        for path in READERS:
            with open(path, encoding='utf-8') as fh:
                src = fh.read()
            self.assertNotIn('source_match_id', src,
                             '%s reads source_match_id: that value is a 365scores id and may never be turned into '
                             'a ysscores URL' % os.path.basename(path))


if __name__ == '__main__':
    unittest.main()
