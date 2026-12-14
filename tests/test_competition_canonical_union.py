"""The registry is a union, and it does not move when the centre's window moves.

the 34-competition filter landed and match_center went from 48 competition strings to 24,
and this build replaced data/competition_canonical.json with those 24 - 71 entries became 24 in one rebuild. The ids
in that file are what the published match keys point at, so an id that disappears, or moves, breaks every key that
names it. The build is a union now (the committed registry, plus the competitions the centre serves) and an entry
leaves only through data/competition_canonical_retired.json, which has to say why.

The tests run the real build against a centre that serves one competition, because the bug only appears when the
centre serves less than the file holds. And they hold the other half of the decision: which competitions the centre
serves is a measurement, not a decision, so it is reported by the run and not written into the file. Measured on
2026-12-10 between 8d0db62 and ec677ed, two minutes apart, three competitions entered the centre's window - a flag
for that in a committed registry would be stale within the hour, and the file would fail its own currency test on a
clock nobody controls.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_competition_canonical as B  # noqa: E402

COMMITTED = os.path.join(ROOT, 'data', 'competition_canonical.json')
RETIRED_FILE = os.path.join(ROOT, 'data', 'competition_canonical_retired.json')
SERVED_NAME = 'الدوري الإسباني'


def by_id(entries):
    return {e['id']: e for e in entries}


class Union(unittest.TestCase):
    """The real build, run against a centre that serves one competition and nothing else."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='canon-union-')
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self._saved = (B.CENTER, B.RETIRED)
        self.centre = os.path.join(self.tmp, 'match_center.json')
        with open(self.centre, 'w', encoding='utf-8') as fh:
            json.dump({'matches': [{'competition_ar': SERVED_NAME},
                                   {'competition_ar': SERVED_NAME}]}, fh, ensure_ascii=False)
        self.retired = os.path.join(self.tmp, 'retired.json')
        self.set_retired([])
        B.CENTER, B.RETIRED = self.centre, self.retired
        self.doc = B.build()
        self.built = by_id(self.doc['competitions'])
        self.committed = by_id(json.load(open(COMMITTED, encoding='utf-8'))['competitions'])

    def tearDown(self):
        B.CENTER, B.RETIRED = self._saved
        shutil.rmtree(self.tmp, ignore_errors=True)

    def set_retired(self, records):
        with open(self.retired, 'w', encoding='utf-8') as fh:
            json.dump({'schema': 'competition-canonical-retired/1', 'retired': records}, fh, ensure_ascii=False)

    def test_a_centre_that_serves_one_competition_does_not_empty_the_registry(self):
        self.assertEqual(sorted(self.built), sorted(self.committed))
        self.assertEqual(len(self.doc['competitions']), len(self.committed))

    def test_the_registry_does_not_move_at_all_when_the_centre_shrinks_to_one_competition(self):
        """The whole file, not just its size: the build is a fixed point when the centre stops carrying fixtures."""
        self.assertEqual(self.doc, json.load(open(COMMITTED, encoding='utf-8')))

    def test_the_entry_the_centre_dropped_keeps_its_id_and_its_sentence(self):
        for cid, was in self.committed.items():
            now = self.built[cid]
            for field in ('name_ar', 'aliases', 'c365_id', 'identity_source', 'alias_note'):
                self.assertEqual(now.get(field), was.get(field), '%s: %s' % (cid, field))

    def test_the_run_report_names_what_the_centre_serves_and_what_it_does_not(self):
        report = B.centre_report(self.doc)
        self.assertEqual(report['strings'], 1)
        self.assertEqual(report['served_by_centre'], 1)
        self.assertEqual(report['kept_without_matches'], len(self.doc['competitions']) - 1)
        self.assertEqual(report['served'], [self.built_id(SERVED_NAME)])
        self.assertNotIn(self.built_id(SERVED_NAME), report['kept'])

    def built_id(self, name):
        hit = [e['id'] for e in self.doc['competitions'] if e['name_ar'] == name]
        self.assertEqual(len(hit), 1, name)
        return hit[0]

    def test_the_file_does_not_record_which_competitions_the_centre_serves(self):
        """A measurement with an hours-long life does not belong in a committed decision record.

        Measured 2026-12-10: c365:23, c365:6164 and the friendly matches all entered the centre's window between
        8d0db62 and ec677ed, two minutes apart. A `served_by_centre` field here would have flipped three rows in
        that time and made the file's currency test fail without anyone changing a decision. The run answers it
        instead, so this test fails if the field comes back.
        """
        for e in self.doc['competitions']:
            self.assertNotIn('served_by_centre', e, e['name_ar'])
        for key in ('served_by_centre', 'kept_without_matches', 'strings'):
            self.assertNotIn(key, self.doc['counts'],
                             'counts.%s is a fact about the centre at one moment, not about the registry' % key)

    def test_the_counts_are_the_entries(self):
        counts = self.doc['counts']
        self.assertEqual(counts['competitions'], len(self.doc['competitions']))
        self.assertEqual(counts['spellings'], sum(1 + len(e['aliases']) for e in self.doc['competitions']))
        self.assertEqual(counts['with_c365_id'], sum(1 for e in self.doc['competitions'] if e.get('c365_id')))
        self.assertEqual(counts['name_only'], len(self.doc['unresolved']))
        self.assertEqual(counts['pinned'], sum(1 for e in self.doc['competitions'] if e.get('pinned')))
        self.assertEqual(counts['retired'], len(self.doc['retired']))
        self.assertGreater(counts['competitions'], 24,
                           'the file is not larger than the filtered centre any more, so this test cannot see the '
                           'bug it exists for')

    def test_the_hand_set_identities_are_all_still_here(self):
        """the twelve values set by hand are not removed and not renamed.

        The twelve are named here as the ids main measured on 2026-12-10 - the entries a plain regeneration would
        have dropped, because the filtered centre carries no fixture for any of them. The file holds sixteen
        hand-verified entries in all; the other four are still served, so they were never at risk, and they are
        checked with the rest below.
        """
        at_risk = ['c365:549', 'c365:5479', 'c365:153', 'c365:5481', 'c365:158', 'c365:560',
                   'c365:8400', 'c365:6994', 'c365:119', 'c365:414', 'c365:640', 'c365:115']
        hand = {cid: e for cid, e in self.committed.items()
                if (e.get('identity_source') or '').startswith('365scores id verified by hand')}
        self.assertEqual(sorted(at_risk), sorted(set(at_risk) & set(hand)),
                         'a hand-verified id main named is missing from the committed file')
        for cid in at_risk:
            self.assertIn(cid, self.built)
        for cid, was in hand.items():
            self.assertIn(cid, self.built)
            self.assertEqual(self.built[cid]['identity_source'], was['identity_source'])
            self.assertEqual(self.built[cid]['name_ar'], was['name_ar'])

    def test_a_retirement_is_the_only_way_an_entry_leaves_and_it_says_why(self):
        victim = self.doc['competitions'][0]
        self.set_retired([{'id': victim['id'], 'name_ar': victim['name_ar'],
                           'reason': 'test: a decision, not a side effect', 'at': '2026-12-10'}])
        after = B.build()
        self.assertNotIn(victim['id'], by_id(after['competitions']))
        self.assertEqual(len(after['competitions']), len(self.doc['competitions']) - 1)
        self.assertEqual([(r['id'], r['state']) for r in after['retired']],
                         [(victim['id'], 'removed')])
        self.assertEqual(after['retired'][0]['reason'], 'test: a decision, not a side effect')
        self.assertEqual(after['retired'][0]['at'], '2026-12-10')
        self.assertEqual(after['counts']['retired'], 1)

    def test_a_retirement_without_a_reason_or_a_date_is_refused(self):
        victim = self.doc['competitions'][0]
        for record in ({'id': victim['id'], 'name_ar': victim['name_ar'], 'at': '2026-12-10'},
                       {'id': victim['id'], 'name_ar': victim['name_ar'], 'reason': 'because'}):
            self.set_retired([record])
            with self.assertRaises(ValueError):
                B.build()

    def test_a_retirement_the_centre_still_serves_is_refused(self):
        served = self.built_id(SERVED_NAME)
        self.set_retired([{'id': served, 'name_ar': SERVED_NAME,
                           'reason': 'test: the centre still serves it', 'at': '2026-12-10'}])
        with self.assertRaises(ValueError):
            B.build()


class TheCommittedFile(unittest.TestCase):
    def test_the_retired_file_only_records_decisions_that_hold(self):
        doc = json.load(open(RETIRED_FILE, encoding='utf-8'))
        live = {e['id'] for e in json.load(open(COMMITTED, encoding='utf-8'))['competitions']}
        for r in doc.get('retired') or []:
            self.assertTrue(str(r.get('reason') or '').strip(), r)
            self.assertTrue(str(r.get('at') or '').strip(), r)
            self.assertNotIn(r.get('id'), live, 'a retired id is back in the canonical file: %s' % r.get('id'))

    def test_the_schema_and_the_note_document_the_union_and_the_retirement(self):
        doc = json.load(open(COMMITTED, encoding='utf-8'))
        self.assertEqual(doc['schema'], 'competition-canonical/2')
        for word in ('union', 'retired', 'centre_report', 'counts.spellings'):
            self.assertIn(word, doc['note'])
        self.assertIn('retired', doc['counts'])
        self.assertIn('retired', doc)

    def test_the_counts_say_what_the_file_answers_to(self):
        """counts.competitions is the ids, counts.spellings is every name and alias, counts.retired is the
        removals - the three numbers cannot be confused for one another, and none of them is the centre's size."""
        doc = json.load(open(COMMITTED, encoding='utf-8'))
        counts = doc['counts']
        self.assertEqual(counts['competitions'], len(doc['competitions']))
        self.assertEqual(counts['spellings'], sum(1 + len(e['aliases']) for e in doc['competitions']))
        self.assertGreater(counts['spellings'], counts['competitions'])
        self.assertEqual(counts['retired'], len(doc['retired']))


if __name__ == '__main__':
    unittest.main()
