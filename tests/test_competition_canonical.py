"""Every competition string resolves to one id, and the variants collapse into it.

Owner 2026-12-07. The scope filter keys on a competition. If a spelling the data uses resolves to nothing, the filter
looks like it works and shows the owner nothing, which is the worst outcome available: silent, and it reads as "there
are no matches".
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_competition_canonical as B  # noqa: E402


class Canonical(unittest.TestCase):
    def setUp(self):
        self.doc = B.build()
        self.by_string = {}
        for e in self.doc['competitions']:
            for s in [e['name_ar']] + e['aliases']:
                self.by_string.setdefault(s, []).append(e['id'])

    def test_every_string_in_the_centre_resolves_to_exactly_one_id(self):
        strings = sorted({m['competition_ar'] for m in json.load(open(os.path.join(ROOT, 'match_center.json')))['matches']})
        missing = [s for s in strings if s not in self.by_string]
        self.assertEqual(missing, [])
        for s, ids in self.by_string.items():
            self.assertEqual(len(set(ids)), 1, s)

    def test_ids_are_unique(self):
        ids = [e['id'] for e in self.doc['competitions']]
        self.assertEqual(len(ids), len(set(ids)))

    def test_the_recorded_variants_collapse(self):
        for a, b in (('الدوري البرتغالي الممتاز', 'الدوري البرتغالي'),
                     # owner 2026-12-07: the competition is served under the Arabic name it is known by, and every
                     # spelling it was served under before is an alias of it, so all three collapse to one entry
                     ('CAF Confederation Cup', 'كأس الكونفدرالية الإفريقية'),
                     ('كأس الكونفدرالية', 'كأس الكونفدرالية الإفريقية'),
                     ('كأس الكونفيدرالية', 'كأس الكونفدرالية الإفريقية'),
                     ('كأس العالم تحت 17 سنة', 'كأس العالم تحت 17'),
                     ('دوري الدرجة الأولى الإنجليزي', 'تشامبيونز شيب'),
                     ('الدوري الأمريكي', 'الدوري الأمريكي لكرة القدم')):
            self.assertEqual(self.by_string[a], self.by_string[b], (a, b))

    def test_a_name_only_id_is_declared_rather_than_passed_off_as_external(self):
        name_only = {u['string'] for u in self.doc['unresolved']}
        for e in self.doc['competitions']:
            if e['name_ar'] in name_only:
                self.assertTrue(e['id'].startswith('name:'))
                self.assertIn('no standings table', e['identity_source'])
            else:
                self.assertTrue(e['id'].startswith('c365:'), e['name_ar'])

    def test_the_committed_file_is_current(self):
        # a new competition_ar in the centre that the committed file does not know is a scope miss waiting to happen
        path = os.path.join(ROOT, 'data', 'competition_canonical.json')
        if not os.path.exists(path):
            self.skipTest('not built yet')
        self.assertEqual(json.load(open(path)), json.loads(json.dumps(B.build())))

    def test_a_hand_set_identity_source_survives_a_rebuild(self):
        """A rebuild - including the one the tables workflow does after a lost race - must not erase a checked value."""
        path = os.path.join(ROOT, 'data', 'competition_canonical.json')
        committed = json.load(open(path, encoding='utf-8'))
        built = {e['id']: e for e in B.build()['competitions']}
        hand = [e for e in committed['competitions']
                if (e.get('identity_source') or '').startswith('365scores id verified by hand')]
        self.assertTrue(hand, 'the hand-verified entries disappeared from the committed file')
        lost = [(e['id'], built.get(e['id'], {}).get('identity_source')) for e in hand
                if built.get(e['id'], {}).get('identity_source') != e['identity_source']]
        self.assertEqual(lost, [])

    def test_it_is_deterministic(self):
        self.assertEqual(json.dumps(B.build(), sort_keys=True), json.dumps(self.doc, sort_keys=True))

    def test_a_renamed_competition_collapses_to_one_entry(self):
        """Owner 2026-12-07 (parent): the alias list exists so a second spelling resolves to the first entry. A
        matcher that never consults it makes the alias decorative, and a renamed competition appears twice - once
        under each spelling - which nobody notices until someone counts."""
        aliases = B.known_aliases()
        self.assertEqual(aliases.get('CAF Confederation Cup'), 'كأس الكونفدرالية الإفريقية')
        self.assertEqual(aliases.get('كأس الكونفدرالية'), 'كأس الكونفدرالية الإفريقية')
        self.assertEqual(aliases.get('كأس الكونفدرالية الإفريقية'), 'كأس الكونفدرالية الإفريقية')
        names = {e['name_ar'] for e in self.doc['competitions']}
        twice = sorted(n for n in names if aliases.get(n, n) != n)
        self.assertEqual(twice, [], 'a competition is served under a name another entry already lists as an alias: %r'
                         % twice)


if __name__ == '__main__':
    unittest.main()
