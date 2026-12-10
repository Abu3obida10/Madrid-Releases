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
the file has to equal what scripts/build_competition_ids_map.py builds from the same three
inputs - so a hand edit fails here instead of drifting again.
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
        self.assertEqual(counts['with_table'], sum(1 for e in self.doc['competitions'] if e['has_table']))
        by_kind = {}
        for entry in self.doc['competitions']:
            by_kind[entry['kind']] = by_kind.get(entry['kind'], 0) + 1
        self.assertEqual(counts['by_kind'], by_kind)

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


if __name__ == '__main__':
    unittest.main()
