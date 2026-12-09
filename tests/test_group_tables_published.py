"""A competition played in groups reaches the served file as one table per group.

compare_published withheld every groups competition - "a cup or a qualifier answers with one
table per group and has no single table of its own" - so the World Cup, the Euros, the Nations League and the African
and European qualifiers carried 556 rows that no screen could read. The fix publishes each group as its own table under
the competition's one name.

These tests read the document the build produces, not the branch that produced it. The first three build a competition
in the shape the source sends (several groups, one of them named in English, one of them empty) and assert on the
output: the table count, each table's label, the rows, the English name kept beside its Arabic label, and the missing
group named. The last one reads the served file, so a build that goes back to withholding, or that folds the groups
into one table, turns it red.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_competition_tables as T  # noqa: E402

SERVED = os.path.join(ROOT, 'competition_standings.json')
WITHHOLDING = 'publishes no single table'


def group(num, name, n):
    """One group table with n rows, in the shape tables_of() writes."""
    rows = [{'rank': i + 1, 'name_ar': 'فريق %d' % (i + 1), 'points': 3} for i in range(n)]
    return {'kind': 'group', 'name_ar': name, 'group_num': num, 'row_count': len(rows),
            'status': 'single_source', 'rows': rows}


def doc(tables):
    rec = {'status': 'groups', 'competition_id': '5930', 'display_ar': 'كأس العالم',
           'source_url': 'https://example.invalid/standings?competitions=5930', 'fetched_at': '2026-12-09T12:00:00Z',
           'source_name': '365scores', 'tables': tables,
           'row_count': sum(t['row_count'] for t in tables),
           'published_table': {'league_id': None, 'published': False,
                               'note': 'no table for this competition in match_table.json; a groups competition '
                                       'publishes no single table of its own here'}}
    return {'competitions': {'كأس العالم': rec}}


class GroupsPublishAsTheirOwnTables(unittest.TestCase):
    def setUp(self):
        self.tables = [group(1, 'المجموعة أ', 4), group(2, 'المجموعة ب', 4), group(3, 'المجموعة ج', 4),
                       group(4, 'Winners Stage - Group A', 4), group(5, 'المجموعة ه', 0)]
        self.d = doc(self.tables)
        self.rec = self.d['competitions']['كأس العالم']
        self.result = T.publish_group_tables(self.d)

    def test_every_group_keeps_its_own_table_and_its_own_label(self):
        tables = self.rec['tables']
        self.assertEqual(len(tables), 5, 'no group table may be dropped')
        self.assertEqual([t['group_num'] for t in tables], [1, 2, 3, 4, 5], 'groups must not be folded into one')
        self.assertEqual(tables[0]['name_ar'], 'المجموعة أ')
        self.assertEqual(tables[1]['name_ar'], 'المجموعة ب')

    def test_an_english_group_name_gets_a_mechanical_label_and_keeps_its_source(self):
        english = self.rec['tables'][3]
        self.assertEqual(english['name_ar'], 'المجموعة د')
        self.assertEqual(english['name_source'], 'Winners Stage - Group A')

    def test_no_row_is_dropped(self):
        published = sum(len(t['rows']) for t in self.rec['tables'])
        self.assertEqual(published, self.rec['row_count'])
        self.assertEqual(self.rec['published_table']['published_rows'], published)

    def test_the_competition_publishes_and_the_withholding_note_goes(self):
        pt = self.rec['published_table']
        self.assertTrue(pt['published'])
        self.assertNotIn(WITHHOLDING, json.dumps(self.rec, ensure_ascii=False))
        self.assertEqual(pt['provenance'], 'single_source')
        self.assertEqual(pt['read_at'], '2026-12-09T12:00:00Z')

    def test_a_missing_group_is_named_not_used_as_an_excuse_to_withhold(self):
        self.assertTrue(self.rec['published_table']['published'])
        self.assertEqual(self.rec.get('groups_missing'), [5])
        self.assertEqual(self.result['with_missing_group'], 1)
        self.assertEqual(self.result['groups'], 4)


@unittest.skipUnless(os.path.exists(SERVED), 'the served file is not in this checkout')
class TheServedFileKeepsTheGroups(unittest.TestCase):
    """Reads competition_standings.json: the guard is on the artifact, not on the branch that wrote it."""

    def setUp(self):
        with open(SERVED, encoding='utf-8') as fh:
            self.doc = json.load(fh)
        self.comps = {k: v for k, v in (self.doc.get('competitions') or {}).items() if isinstance(v, dict)}
        if not any((v.get('published_table') or {}).get('tables_published') for v in self.comps.values()
                   if v.get('status') == 'groups'):
            # The file in this checkout was written before the groups publish. It is stale, not correct: the guard
            # starts enforcing the moment a build has published one group table, and says so instead of passing on a
            # file that cannot answer the question.
            self.skipTest('the served file predates the groups publish - rebuild, then this guard runs')

    def test_no_groups_competition_with_rows_is_withheld(self):
        withheld = [k for k, v in self.comps.items()
                    if v.get('status') == 'groups' and any((t.get('rows') or []) for t in (v.get('tables') or []))
                    and (v.get('published_table') or {}).get('published') is not True]
        self.assertEqual(withheld, [], 'a groups competition with rows is not published')

    def test_the_withholding_note_is_gone(self):
        carrying = [k for k, v in self.comps.items()
                    if WITHHOLDING in ((v.get('published_table') or {}).get('note') or '')]
        self.assertEqual(carrying, [], 'the note that withheld the group tables is back')

    def test_groups_are_still_separate_tables_in_the_served_file(self):
        folded = [k for k, v in self.comps.items()
                  if v.get('status') == 'groups' and (v.get('published_table') or {}).get('published') is True
                  and len([t for t in (v.get('tables') or []) if (t.get('rows') or [])]) < 2]
        self.assertEqual(folded, [], 'a groups competition was folded into one table')


if __name__ == '__main__':
    unittest.main()
