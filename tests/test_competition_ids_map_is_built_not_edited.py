"""The map the consumers read is an output, not a hand-kept file.

2026-12-10: competition_ids_canonical_map.json had no writer. Six scripts read it
(build_competition_tables, build_competition_standings_dedup, fixture_match, make_state,
name_spelling_guard, feed_gate/validate_feeds) and nothing regenerated it, so it stood 21
competitions behind data/competition_canonical.json while looking current: the friendlies
bucket carried the spellings of 12 real competitions, and 21 registry competitions that have
match rows had no entry at all. No comparison existed between the two files, so nothing said
the map was stale.

These tests are that comparison. A competition the registry carries has to have an entry, a
spelling has to answer to one key, the friendlies entry has to hold friendlies labels only, and
the file has to equal what scripts/build_competition_ids_map.py builds from the same registry
and followed list - so a hand edit fails here instead of drifting again.

2026-12-11: the equality used to compare four counters as well (`matches`, `table_rows`,
`has_table`, `status`), read from match_channels.json and competition_standings_dedup.json.
Both are rewritten by their own lanes every cycle, so the test was red after every channels
cycle and green again after the next rebuild - a guard that flips on a timer is a counter, not
a guard, and it teaches people to ignore the guard beside it. The counters are gone from the
map (no consumer read them) and this file now guards what it was written to guard: the map is
not hand-edited, and no entry carries a number another lane owns.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_competition_ids_map as B  # noqa: E402

MAP_PATH = os.path.join(ROOT, 'competition_ids_canonical_map.json')


def committed():
    return B.load(MAP_PATH)


def by_spelling(doc):
    out = {}
    for entry in doc['competitions']:
        for spelling in entry['spellings']:
            out.setdefault(spelling, []).append(entry['stable_key'])
    return out


class MapFollowsTheRegistry(unittest.TestCase):
    def setUp(self):
        self.doc = committed()
        self.registry = B.load(B.REGISTRY, 'competitions')
        self.keys = {e['stable_key']: e for e in self.doc['competitions']}

    def test_every_registry_competition_has_an_entry(self):
        missing = [r['id'] for r in self.registry if r['id'] not in self.keys]
        self.assertEqual(missing, [], 'registry competitions with no entry in the map: %s' % missing)

    def test_the_registry_name_and_aliases_are_the_entries_spellings(self):
        for record in self.registry:
            entry = self.keys[record['id']]
            self.assertEqual(entry['name_ar'], record['name_ar'])
            self.assertEqual(entry['spellings'][0], record['name_ar'])
            for alias in record.get('aliases') or []:
                self.assertIn(alias, entry['spellings'])

    def test_no_spelling_answers_to_two_keys(self):
        shared = {s: ks for s, ks in by_spelling(self.doc).items() if len(ks) > 1}
        self.assertEqual(shared, {}, 'spellings claimed by more than one entry: %s' % shared)

    def test_the_friendlies_entry_holds_friendlies_labels_only(self):
        owner = by_spelling(self.doc)
        friendlies = owner.get(B.FRIENDLIES) or []
        self.assertEqual(len(friendlies), 1, 'the friendlies label answers to %s' % friendlies)
        entry = self.keys[friendlies[0]]
        self.assertEqual(entry['kind'], 'friendlies')
        for spelling in entry['spellings']:
            self.assertIn('ودي', spelling + ' ', 'a real competition is listed under the friendlies entry: %r' % spelling)

    def test_the_four_competitions_resolve_to_their_own_records(self):
        owner = by_spelling(self.doc)
        expected = {
            'الدوري التركي الممتاز': 'c365:78',
            'الدوري المغربي': 'c365:557',
            'الدوري البولندي الممتاز': 'c365:153',
            'دوري أبطال الخليج': 'c365:8400',
        }
        for spelling, key in expected.items():
            self.assertEqual(owner.get(spelling), [key], '%s answers to %s' % (spelling, owner.get(spelling)))

    def test_the_file_equals_what_the_builder_produces(self):
        built = B.build()
        built.pop('generated_at')
        seen = dict(self.doc)
        seen.pop('generated_at', None)
        self.assertEqual(seen, built, 'competition_ids_canonical_map.json is not what the builder writes')

    def test_counts_agree_with_the_entries(self):
        counts = self.doc['counts']
        self.assertEqual(counts['competitions'], len(self.doc['competitions']))
        by_kind = {}
        for entry in self.doc['competitions']:
            by_kind[entry['kind']] = by_kind.get(entry['kind'], 0) + 1
        self.assertEqual(counts['by_kind'], by_kind)

    def test_an_entry_carries_no_counter_from_another_lane(self):
        """A number another lane rewrites every cycle makes this file flap, not catch anything."""
        borrowed = {'matches', 'table_rows', 'has_table', 'status'}
        for entry in self.doc['competitions']:
            self.assertEqual(borrowed & set(entry), set(),
                             'entry %s carries a counter read from a per-cycle file' % entry['stable_key'])
        self.assertNotIn('with_table', self.doc['counts'])
        self.assertNotIn('without_table', self.doc['counts'])

    def test_an_entry_is_registry_backed_or_declared(self):
        declared = ({'name:' + n for n, _ in B.TABLE_ONLY} | {'name:' + n for n, _ in B.NAME_ONLY}
                    | {'name:' + n for n, _ in B.UNOWNED} | {'name:' + B.FRIENDLIES})
        for entry in self.doc['competitions']:
            if entry['stable_key'].startswith('c365:') or entry['stable_key'].startswith('name:'):
                pass
            if entry['kind'] == 'registry':
                self.assertTrue(entry['stable_key'].startswith(('c365:', 'name:')))
            else:
                self.assertIn(entry['stable_key'], declared, 'undeclared entry %s' % entry['stable_key'])


class ASpellingInTheRegistryKeepsItsId(unittest.TestCase):
    """2026-12-10: two spellings the map carried had no registry record naming them.

    `تشامبيون شيب` was one letter from the source spelling the registry holds, and `دوري ORA` was the
    spelling the followed list carries while the registry held only `الدوري المصري`. Both now sit in the
    registry's aliases, so the map reports them as registry spellings instead of carried ones. The alias
    moves where the record lives, not what the spelling resolves to: the same id, the same key.
    """

    def setUp(self):
        self.doc = committed()
        self.source = {s: e['spelling_source'][s] for e in self.doc['competitions'] for s in e['spellings']}

    def test_the_registry_names_both_spellings_as_aliases(self):
        registry = {r['id']: r for r in B.load(B.REGISTRY, 'competitions')}
        self.assertIn('تشامبيون شيب', registry['c365:1']['aliases'])
        self.assertIn('دوري ORA', registry['c365:552']['aliases'])

    def test_the_two_spellings_now_come_from_the_registry(self):
        for spelling in ('تشامبيون شيب', 'دوري ORA'):
            self.assertEqual(self.source.get(spelling), 'registry', spelling)

    def test_no_spelling_is_carried_without_a_registry_alias(self):
        # 2026-12-12: الدوري الأرجنتيني الممتاز was the last spelling the map carried with no registry record naming
        # it. 365 answers id 72 with that name in its own competition record and standings response, so it is now an
        # alias of c365:72 like the two above, and nothing is carried any more. The spelling still resolves to the
        # same id - test_each_spelling_resolves_to_the_id_it_resolved_to_before holds that.
        carried = sorted(s for s, src in self.source.items() if src == 'carried')
        self.assertEqual(carried, [])
        self.assertEqual(self.source.get('الدوري الأرجنتيني الممتاز'), 'registry')

    def test_each_spelling_resolves_to_the_id_it_resolved_to_before(self):
        owner = by_spelling(self.doc)
        self.assertEqual(owner['تشامبيون شيب'], ['c365:1'])
        self.assertEqual(owner['دوري ORA'], ['c365:552'])
        self.assertEqual(owner['الدوري الأرجنتيني الممتاز'], ['c365:72'])


class TwoNamesOneCompetition(unittest.TestCase):
    """2026-12-10: كأس عاصمة مصر sat in the map with no owner while كأس الرابطة المصرية held id 7808.

    365 answers 7808 as كأس الرابطة المصرية, and all eleven كأس عاصمة مصر fixtures in
    data/filgoal_match_pages.json carry the same kickoff minute in that competition's game list. Both names are
    on the followed list, so the second one is an alias of the record that already carried the id - not a second
    entry, and not a kept-only name.
    """

    def setUp(self):
        self.doc = committed()

    def test_both_names_resolve_to_the_one_id(self):
        owner = by_spelling(self.doc)
        self.assertEqual(owner['كأس عاصمة مصر'], ['c365:7808'])
        self.assertEqual(owner['كأس الرابطة المصرية'], ['c365:7808'])

    def test_no_entry_is_left_without_a_registry_owner(self):
        self.assertEqual([e['stable_key'] for e in self.doc['competitions'] if e['kind'] == 'unowned'], [])


if __name__ == '__main__':
    unittest.main()
