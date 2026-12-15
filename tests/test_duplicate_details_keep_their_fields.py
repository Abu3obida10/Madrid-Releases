"""One fixture, two documents: the served value wins, the missing field is carried, and then one document is left.

2026-12-13 (parent): "حقل موجود في المخدوم = متلمسهوش... حقل فاضي في المخدوم وموجود في الأورفان = املا من
الأورفان... حقل فاضي في الاتنين = يفضل فاضي ومتخترعش. وبعد الملي، امسح الأورفان." These cases are the rule.
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts'))

import resolve_duplicate_details as D  # noqa: E402
# 2026-12-15 (parent 20:01 Cairo): the quarantine moved outside the tracked tree. The test reads the writer's
# own destination instead of a literal, so it follows the decision rather than pinning a path that changed.
ARCHIVE = D.ARCHIVE


def served_doc(**extra):
    body = {'schema': 'match-details/2', 'match_key': '2026-12-10|14:45|ys:1|ys:2',
            'kickoff_utc': '2026-12-10T14:45:00Z', 'competition_ar': 'الدوري المصري',
            'home_ar': 'الأهلي', 'away_ar': 'الزمالك', 'written_at': '2026-12-13T13:08:31Z',
            'venue': {'name_latin': 'Cairo Stadium', 'city': None}}
    body.update(extra)
    return body


def orphan_doc(**extra):
    body = {'schema': 'match-details/2', 'match_key': '2026-12-10|05:45|ys:1|ys:2',
            'kickoff_utc': '2026-12-10T05:45:00Z', 'competition_ar': 'الدوري المصري',
            'home_ar': 'الأهلي', 'away_ar': 'الزمالك', 'written_at': '2026-12-10T16:25:48Z',
            'venue': {'name_latin': 'Cairo International Stadium', 'city': 'Cairo'}}
    body.update(extra)
    return body


class WhatIsCarried(unittest.TestCase):
    def test_a_field_the_served_document_is_missing_is_carried_and_named(self):
        doc, records, _dropped = D.merge(served_doc(), orphan_doc(), 'old.json')
        self.assertEqual(doc['venue']['city'], 'Cairo')
        self.assertEqual([r['field'] for r in records], ['venue.city'])
        self.assertEqual(records[0]['file'], 'old.json')
        self.assertEqual(records[0]['written_at'], '2026-12-10T16:25:48Z')

    def test_a_served_value_is_never_overwritten(self):
        doc, records, _dropped = D.merge(served_doc(), orphan_doc(), 'old.json')
        self.assertEqual(doc['venue']['name_latin'], 'Cairo Stadium')
        self.assertNotIn('venue.name_latin', [r['field'] for r in records])

    def test_a_field_empty_in_both_stays_empty(self):
        served = served_doc(referee={'name_latin': None})
        orphan = orphan_doc(referee={'name_latin': None})
        doc, records, _dropped = D.merge(served, orphan, 'old.json')
        self.assertIsNone(doc['referee']['name_latin'])
        self.assertNotIn('referee.name_latin', [r['field'] for r in records])

    def test_an_absence_is_dropped_when_the_block_now_has_a_value(self):
        served = served_doc(venue={'name_latin': 'Cairo Stadium', 'city': None},
                            absent={'venue': 'probed_empty', 'stats': 'no source'})
        doc, _records, dropped = D.merge(served, orphan_doc(), 'old.json')
        self.assertEqual(dropped, ['venue'])
        self.assertNotIn('venue', doc['absent'])
        self.assertEqual(doc['absent']['stats'], 'no source')


    def test_a_kickoff_the_centre_withdrew_is_not_carried_back(self):
        served = served_doc(kickoff_utc=None)
        served['match_key'] = '2027-01-10|NA|ys:1|ys:2'
        doc, records, _dropped = D.merge(served, orphan_doc(), 'old.json')
        self.assertIsNone(doc['kickoff_utc'])
        self.assertEqual(doc['match_key'], '2027-01-10|NA|ys:1|ys:2')
        self.assertNotIn('kickoff_utc', [r['field'] for r in records])
        self.assertNotIn('data_as_of', [r['field'] for r in records])


class TheFileIsResolvedInTheTree(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        os.makedirs(os.path.join(self.root, 'match_details'))
        with open(os.path.join(self.root, 'match_center.json'), 'w', encoding='utf-8') as fh:
            json.dump({'matches': [{'match_key': '2026-12-10|14:45|ys:1|ys:2', 'kickoff_utc': '2026-12-10T14:45:00Z',
                                    'competition_ar': 'الدوري المصري', 'home_ar': 'الأهلي', 'away_ar': 'الزمالك'}]},
                      fh, ensure_ascii=False)
        for name, body in (('2026_12_10_14_45_ys_1_ys_2.json', served_doc()),
                           ('2026_12_10_05_45_ys_1_ys_2.json', orphan_doc())):
            with open(os.path.join(self.root, 'match_details', name), 'w', encoding='utf-8') as fh:
                json.dump(body, fh, ensure_ascii=False, indent=1)

    def tearDown(self):
        self.tmp.cleanup()

    def test_the_orphan_is_archived_and_the_served_document_keeps_its_value(self):
        self.assertEqual(D.main(['--root', self.root, '--write']), 0)
        names = sorted(os.listdir(os.path.join(self.root, 'match_details')))
        self.assertEqual(names, ['2026_12_10_14_45_ys_1_ys_2.json'])
        with open(os.path.join(self.root, 'match_details', names[0]), encoding='utf-8') as fh:
            doc = json.load(fh)
        self.assertEqual(doc['venue']['name_latin'], 'Cairo Stadium')
        self.assertEqual(doc['venue']['city'], 'Cairo')
        self.assertEqual(doc['from_orphan'][0]['file'], '2026_12_10_05_45_ys_1_ys_2.json')
        self.assertEqual(sorted(os.listdir(os.path.join(self.root, ARCHIVE))),
                         ['2026_12_10_05_45_ys_1_ys_2.json'])

    def test_a_dry_run_archives_nothing(self):
        D.main(['--root', self.root])
        self.assertEqual(len(os.listdir(os.path.join(self.root, 'match_details'))), 2)
        self.assertFalse(os.path.exists(os.path.join(self.root, ARCHIVE)))

    def test_the_archived_file_is_not_counted_as_an_orphan(self):
        import orphan_details_guard as G
        self.assertEqual(G.count(self.root)['orphan'], 1)
        D.main(['--root', self.root, '--write'])
        counts = G.count(self.root)
        self.assertEqual((counts['orphan'], counts['archived']), (0, 1))

    def test_a_second_run_over_the_same_file_does_not_grow_the_archive(self):
        D.main(['--root', self.root, '--write'])
        with open(os.path.join(self.root, ARCHIVE, '2026_12_10_05_45_ys_1_ys_2.json'),
                  encoding='utf-8') as fh:
            first = json.load(fh)
        # the same document lands in match_details/ again (a rebuild under the old key) and is resolved again
        with open(os.path.join(self.root, 'match_details', '2026_12_10_05_45_ys_1_ys_2.json'), 'w',
                  encoding='utf-8') as fh:
            json.dump(first, fh, ensure_ascii=False, indent=1)
        self.assertEqual(D.main(['--root', self.root, '--write']), 0)
        self.assertEqual(sorted(os.listdir(os.path.join(self.root, ARCHIVE))),
                         ['2026_12_10_05_45_ys_1_ys_2.json'])

    def test_a_newer_document_never_replaces_what_is_already_archived(self):
        D.main(['--root', self.root, '--write'])
        newer = orphan_doc(written_at='2026-12-12T09:00:00Z', venue={'city': 'Giza'})
        with open(os.path.join(self.root, 'match_details', '2026_12_10_05_45_ys_1_ys_2.json'), 'w',
                  encoding='utf-8') as fh:
            json.dump(newer, fh, ensure_ascii=False, indent=1)
        D.main(['--root', self.root, '--write'])
        archived = sorted(os.listdir(os.path.join(self.root, ARCHIVE)))
        self.assertEqual(len(archived), 2)
        with open(os.path.join(self.root, ARCHIVE, '2026_12_10_05_45_ys_1_ys_2.json'),
                  encoding='utf-8') as fh:
            self.assertEqual(json.load(fh)['written_at'], '2026-12-10T16:25:48Z')

    def test_the_archived_file_comes_back_when_the_centre_keys_the_fixture_again(self):
        import rekey_orphan_match_details as R
        D.main(['--root', self.root, '--write'])
        self.assertFalse(os.path.exists(os.path.join(self.root, 'match_details', '2026_12_10_14_45_ys_1_ys_2.json'))
                         is False)  # the served document is still there
        # the centre re-keys the fixture to a time and the served document is gone: the archive is the way back
        os.remove(os.path.join(self.root, 'match_details', '2026_12_10_14_45_ys_1_ys_2.json'))
        restored = R.plan(self.root, from_archive=True)
        self.assertEqual(len(restored['moves']), 1)
        R.apply(self.root, restored)
        self.assertTrue(os.path.exists(os.path.join(self.root, 'match_details', '2026_12_10_14_45_ys_1_ys_2.json')))
        self.assertEqual(sorted(os.listdir(os.path.join(self.root, ARCHIVE))),
                         ['2026_12_10_05_45_ys_1_ys_2.json'])


if __name__ == '__main__':
    unittest.main()
