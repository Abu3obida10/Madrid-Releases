"""A renamed team and a resolved diagnostic are declared from the read, not written by hand."""
import copy
import json
import unittest

import standings_corrections as S

COMP = 'الدوري الفرنسي'
SOURCE = ('https://webws.365scores.com/web/standings/?appTypeId=5&langId=27&timezoneName=Egypt'
          '&userCountryId=63&competitions=35')
OLD_AT, NEW_AT = '2026-12-17T10:45:24Z', '2026-12-18T08:35:13Z'


def doc(name, form=('L', 'D', 'L', 'W', 'W'), at=OLD_AT, status='verified', points=24):
    row = {'rank': 3, 'name_ar': name, 'played': 14, 'won': 7, 'drawn': 3, 'lost': 4,
           'goals_for': 21, 'goals_against': 13, 'points': points,
           'crest': 'https://imagecache.365scores.com/6075.png', 'crest_source': '365scores',
           'source_competitor_id': '6075', 'status': status, 'form': list(form),
           'form_source': '365scores', 'season': '2026/2027', 'read_at': at}
    return {'generated_utc': at, 'competitions': {COMP: {
        'competition_id': '35', 'canonical_id': 'c365:35', 'source_url': SOURCE, 'fetched_at': at,
        'published_table': {'published_from': 'source_response', 'source_url': SOURCE, 'read_at': at},
        'tables': [{'name_ar': None, 'rows': [row]}]}}}


class RenamedRows(unittest.TestCase):
    def test_a_spelling_change_that_keeps_the_id_and_the_values_is_one_renamed_declaration(self):
        records = S.renamed_rows(doc('باريس أف.سي.'), doc('باريس إف سي', at=NEW_AT, status='single_source'))
        self.assertEqual(1, len(records))
        record = records[0]
        self.assertEqual('renamed', record['kind'])
        self.assertEqual('6075', record['source_competitor_id'])
        self.assertEqual('باريس أف.سي.', record['old_name'])
        self.assertEqual('باريس إف سي', record['new_name'])
        self.assertEqual(SOURCE, record['source'])
        self.assertEqual(NEW_AT, record['read_at'])
        paths = {leaf['path'] for leaf in record['leaves']}
        self.assertIn('competitions/%s/tables/#0/rows/name_ar=باريس أف.سي./form/#0' % COMP, paths)
        moved = next(leaf for leaf in record['leaves'] if leaf['path'].endswith('/form/#0'))
        self.assertEqual('L', moved['old_value'])
        self.assertEqual('L', moved['new_value'])

    def test_a_changed_value_under_the_new_name_is_named_and_never_accounted(self):
        records = S.renamed_rows(doc('باريس أف.سي.'), doc('باريس إف سي', at=NEW_AT, points=27))
        self.assertEqual(1, len(records))
        refused = {leaf['path'] for leaf in records[0]['unaccounted']}
        self.assertIn('competitions/%s/tables/#0/rows/name_ar=باريس أف.سي./points' % COMP, refused)
        accounted = {leaf['path'] for leaf in records[0]['leaves']}
        self.assertFalse(refused & accounted)
        self.assertIn('competitions/%s/tables/#0/rows/name_ar=باريس أف.سي./form/#0' % COMP, accounted)

    def test_a_table_published_from_match_table_still_renames_on_a_fresh_source_read(self):
        before = doc('باريس أف.سي.')
        before['competitions'][COMP]['published_table'] = {'published_from': 'match_table.json',
                                                           'read_at': None, 'source_url': None,
                                                           'published': True, 'published_rows': 18}
        records = S.renamed_rows(before, doc('باريس إف سي', at=NEW_AT, status='single_source'))
        self.assertEqual(1, len(records))
        self.assertEqual('باريس إف سي', records[0]['new_name'])

    def test_a_read_that_is_not_newer_declares_nothing(self):
        self.assertEqual([], S.renamed_rows(doc('باريس أف.سي.'), doc('باريس إف سي', at=OLD_AT)))

    def test_a_different_competitor_id_under_the_new_name_is_not_a_rename(self):
        before, after = doc('باريس أف.سي.'), doc('باريس إف سي', at=NEW_AT)
        after['competitions'][COMP]['tables'][0]['rows'][0]['source_competitor_id'] = '9999'
        self.assertEqual([], S.renamed_rows(before, after))

    def test_every_leaf_the_guard_names_is_covered_by_the_declaration(self):
        import declared_drops
        before, after = doc('باريس أف.سي.'), doc('باريس إف سي', at=NEW_AT, status='single_source')
        records = S.renamed_rows(before, after)
        covered = {leaf['path'] for record in records for leaf in record['leaves']}
        lost = [path for path in declared_drops.leaves(before) if path not in declared_drops.leaves(after)]
        self.assertTrue(lost)
        self.assertEqual([], [path for path in lost if path not in covered])


if __name__ == '__main__':
    unittest.main()
