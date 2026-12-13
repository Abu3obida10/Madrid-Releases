"""One competition is one table, whatever the source calls it, and the merge says what it did.

Owner 2026-12-13 (parent 04:35): the published file carried `دوري أبطال أفريقيا` (league 955497) and `دوري أبطال إفريقيا`
(league 955498) - the same 66 rows, the same clubs, both from source competition 624 - so the tables screen showed one
competition twice. The owner's rule: the rows move under the unified name, no row is deleted, and the merge is recorded.

Deleting the rows would have been the wrong fix: the source answers with either spelling, so the duplicate comes back
the next time it answers with the other one. The key is what changes, and this test holds both halves of that:

  * two spellings of one name that carry the same clubs become one table, with `competition_merged` naming the pair,
    the league ids and the row count, and with the row count unchanged;
  * two spellings that carry different clubs are not merged - that is a question about which competition is which, and
    guessing it puts one competition's table on another's screen - so both stay and the refusal is recorded;
  * and the published file itself is walked, so the rule cannot come back under a third spelling (a hamza, a yaa, an
    article, a space).
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import ar_text as ar  # noqa: E402
import build_match_table as B  # noqa: E402


def table(league_id, name, clubs):
    return {'league_id': league_id, 'league_name_ar': name, 'rows': [{'name_ar': c} for c in clubs]}


class TwoSpellingsOfOneCompetitionAreOneTable(unittest.TestCase):
    def test_the_same_clubs_under_two_spellings_become_one_table_and_the_merge_is_recorded(self):
        doc = {'tables': [table('955497', 'دوري أبطال أفريقيا', ['الترجي', 'الزمالك', 'نهضة بركان']),
                          table('955498', 'دوري أبطال إفريقيا', ['الترجي', 'الزمالك', 'نهضة بركان'])]}
        before = json.loads(json.dumps(doc))
        self.assertEqual(B.merge_same_competition_tables(doc, before, verbose=False), 1)
        self.assertEqual([t['league_id'] for t in doc['tables']], ['955497'])
        record = doc['competition_merged'][0]
        self.assertEqual((record['from'], record['to']), ('دوري أبطال إفريقيا', 'دوري أبطال أفريقيا'))
        self.assertEqual((record['league_id_from'], record['league_id_to']), ('955498', '955497'))
        self.assertEqual(record['rows'], 3)
        # no row was deleted: the kept table still carries every club the duplicate carried
        self.assertEqual(len(doc['tables'][0]['rows']), 3)
        # and the duplicate is out of both sides of the loss comparison, so the guard does not read this as a loss
        self.assertEqual([t['league_id'] for t in before['tables']], ['955497'])

    def test_two_spellings_that_carry_different_clubs_are_refused_not_merged(self):
        doc = {'tables': [table('1', 'دوري أبطال أفريقيا', ['الترجي']),
                          table('2', 'دوري أبطال إفريقيا', ['الأهلي', 'صن داونز'])]}
        self.assertEqual(B.merge_same_competition_tables(doc, None, verbose=False), 0)
        self.assertEqual([t['league_id'] for t in doc['tables']], ['1', '2'])
        self.assertNotIn('competition_merged', doc)
        refused = doc['competition_merge_refused'][0]
        # the larger table is the one proposed as the keeper, so the refusal names the smaller one as the one that
        # would have moved into it - the pair of counts is what a person reads to decide which competition is which
        self.assertEqual({refused['rows_from'], refused['rows_to']}, {1, 2})
        self.assertIn('needs a person', refused['reason'])

    def test_the_kept_table_is_the_one_the_map_resolved_not_whichever_came_first(self):
        doc = {'tables': [table('955498', 'دوري أبطال إفريقيا', ['الترجي']),
                          table('955497', 'دوري أبطال أفريقيا', ['الترجي'])]}
        B.merge_same_competition_tables(doc, None, verbose=False)
        self.assertEqual([t['league_id'] for t in doc['tables']], ['955497'])

    def test_a_file_with_no_duplicate_records_nothing(self):
        doc = {'tables': [table('1', 'الدوري الإسباني', ['ريال مدريد']),
                          table('2', 'الدوري الإيطالي', ['يوفنتوس'])]}
        self.assertEqual(B.merge_same_competition_tables(doc, None, verbose=False), 0)
        self.assertNotIn('competition_merged', doc)
        self.assertNotIn('competition_merge_refused', doc)


class ThePublishedFileHasNoCompetitionTwice(unittest.TestCase):
    def test_no_two_published_tables_fold_to_one_name(self):
        path = os.path.join(ROOT, 'match_table.json')
        if not os.path.exists(path):
            self.skipTest('no published match_table.json in this tree')
        with open(path, encoding='utf-8') as fh:
            doc = json.load(fh)
        seen, clashes = {}, []
        for t in doc.get('tables') or []:
            name = (t.get('league_name_ar') or '').strip()
            if not name:
                continue
            key = ar.key(name)
            if key in seen and seen[key] != name:
                clashes.append('%s and %s are one name after the fold' % (seen[key], name))
            seen.setdefault(key, name)
        # the scan line: a green on an empty set would say nothing
        print('tables walked: %d, distinct competition names: %d' % (len(doc.get('tables') or []), len(seen)))
        self.assertGreaterEqual(len(seen), 20, 'the file carries almost no competitions, so this walk decided nothing')
        self.assertFalse(clashes, 'one competition published twice:\n  %s' % '\n  '.join(clashes))


class TheNamePairIsRecordedWhereTheStandingsBuildReadsIt(unittest.TestCase):
    def test_the_alias_file_holds_the_africa_pair_with_who_confirmed_it(self):
        path = os.path.join(ROOT, 'data', 'competition_name_aliases.json')
        with open(path, encoding='utf-8') as fh:
            entries = json.load(fh).get('entries') or []
        pairs = {(e.get('source_name'), e.get('our_name')) for e in entries if isinstance(e, dict)}
        self.assertIn(('دوري أبطال إفريقيا', 'دوري أبطال أفريقيا'), pairs)
        for e in entries:
            if (e.get('source_name'), e.get('our_name')) in pairs:
                self.assertTrue(e.get('why'), 'an alias with no reason is a guess: %r' % (e,))
                self.assertTrue(e.get('confirmed_by'), 'an alias with nobody behind it: %r' % (e,))


if __name__ == '__main__':
    unittest.main()
