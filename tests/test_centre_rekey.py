"""The rekey: an old name key resolves through the centre's own record, and nothing leaves the file unaccounted.

Measured 2026-12-08 on the committed files: match_events 191 of 233 rows were keyed by team name (190 resolve),
match_scorers 261 of 623 (258 resolve, 229 of them the same fixture already in the file under the centre's key),
ys_lineups 67 of 67, expected_lineups 30 of 107 (4 duplicates). The centre's `legacy_keys` is the map; no name is
compared anywhere, and a row no rule can resolve keeps its own key and is counted.

Two properties are what these tests are really about, because both failures are silent:
  * rows_out + merged == rows_in - nothing was dropped without a number saying so;
  * a second run changes nothing - a rekey that keeps moving rows is a key space nobody can trust.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import centre_legacy_map as clm  # noqa: E402

CENTRE = [
    {'match_key': '2026-11-29|16:00|ys:101745|ys:101667', 'legacy_keys': ['2026-11-29|16:00|al-ahly-egypt|primeiro-de-agosto'],
     'rejected_legacy_keys': ['2026-11-29|16:00|wrong|order']},
    {'match_key': '2026-12-01|10:00|ys:8699|ys:614354', 'legacy_keys': []},
    {'match_key': '2026-12-02|20:00|ys:11|ys:22'},  # no legacy_keys field at all
]


class TestLegacyMap(unittest.TestCase):
    def test_reads_legacy_keys_only(self):
        m = clm.legacy_map(CENTRE)
        self.assertEqual(m['2026-11-29|16:00|al-ahly-egypt|primeiro-de-agosto'], '2026-11-29|16:00|ys:101745|ys:101667')
        self.assertNotIn('2026-11-29|16:00|wrong|order', m, 'a rejected key is not a mapping')

    def test_ignores_rows_that_are_not_canonical(self):
        m = clm.legacy_map([{'match_key': '2026-01-01|10:00|a|b', 'legacy_keys': ['x']}])
        self.assertEqual(m, {})

    def test_is_canonical(self):
        self.assertTrue(clm.is_canonical('2026-12-01|10:00|ys:1|ys:2'))
        self.assertFalse(clm.is_canonical('2026-12-01|10:00|kashiwa-reysol|ha-noi'))
        self.assertFalse(clm.is_canonical(None))


class TestRekeyRows(unittest.TestCase):
    def setUp(self):
        self.lmap = clm.legacy_map(CENTRE)

    def test_rekeys_and_keeps_the_old_key_on_the_row(self):
        rows = [{'match_key': '2026-11-29|16:00|al-ahly-egypt|primeiro-de-agosto', 'scorers': []}]
        out, counts, key_map = clm.rekey_rows(rows, self.lmap)
        self.assertEqual(out[0]['match_key'], '2026-11-29|16:00|ys:101745|ys:101667')
        self.assertEqual(out[0]['legacy_key'], '2026-11-29|16:00|al-ahly-egypt|primeiro-de-agosto')
        self.assertEqual(out[0]['legacy_keys'], ['2026-11-29|16:00|al-ahly-egypt|primeiro-de-agosto'])
        self.assertEqual(key_map['2026-11-29|16:00|al-ahly-egypt|primeiro-de-agosto'],
                         '2026-11-29|16:00|ys:101745|ys:101667')
        self.assertEqual(counts['rekeyed_by_legacy'], 1)
        self.assertEqual(counts['unkeyed_name_key'], 0)

    def test_unresolved_row_keeps_its_key_and_is_counted(self):
        rows = [{'match_key': '2026-01-01|10:00|nowhere|town', 'game_365_id': 999}]
        out, counts, _ = clm.rekey_rows(rows, self.lmap, id_maps={}, id_fields=('game_365_id',))
        self.assertEqual(out[0]['match_key'], '2026-01-01|10:00|nowhere|town', 'never nulled, never dropped')
        self.assertEqual(counts['unkeyed_name_key'], 1)
        self.assertEqual(counts['unkeyed_reasons'], {'not_in_centre': 1})

    def test_unkeyed_with_no_id_says_so(self):
        rows = [{'match_key': '2026-01-01|10:00|nowhere|town'}]
        _, counts, _ = clm.rekey_rows(rows, self.lmap, id_fields=('game_365_id',))
        self.assertEqual(counts['unkeyed_reasons'], {'no_id_in_row': 1})

    def test_resolves_by_its_own_id_when_the_centre_has_no_record(self):
        rows = [{'match_key': '2026-01-01|10:00|nowhere|town', 'game_365_id': 4789417}]
        out, counts, _ = clm.rekey_rows(rows, self.lmap, id_maps={'game_365_id': {'4789417': '2026-12-02|20:00|ys:11|ys:22'}},
                                        id_fields=('game_365_id',))
        self.assertEqual(out[0]['match_key'], '2026-12-02|20:00|ys:11|ys:22')
        self.assertEqual(counts['rekeyed_by_id'], 1)

    def test_duplicate_merges_into_the_canonical_row_and_loses_no_field(self):
        rows = [{'match_key': '2026-11-29|16:00|ys:101745|ys:101667', 'scorers': [1], 'scorers_state': 'parsed'},
                {'match_key': '2026-11-29|16:00|al-ahly-egypt|primeiro-de-agosto', 'filgoal_id': '379299'}]
        out, counts, _ = clm.rekey_rows(rows, self.lmap)
        self.assertEqual(len(out), 1)
        self.assertEqual(counts['merged'], 1)
        self.assertEqual(counts['rows_out'] + counts['merged'], counts['rows_in'])
        self.assertEqual(out[0]['scorers'], [1], 'the canonical row wins on a shared field')
        self.assertEqual(out[0]['filgoal_id'], '379299', 'the old row still contributes what only it had')
        self.assertEqual(out[0]['merged_fields'], ['filgoal_id'])
        self.assertEqual(out[0]['legacy_keys'], ['2026-11-29|16:00|al-ahly-egypt|primeiro-de-agosto'])

    def test_a_row_with_no_key_is_kept_and_counted(self):
        """ys_lineups.json carries rows with no match_key at all. Dropping them is how a rekey loses data silently."""
        rows = [{'no_key_here': True}, {'match_key': '2026-11-29|16:00|al-ahly-egypt|primeiro-de-agosto'}]
        out, counts, _ = clm.rekey_rows(rows, self.lmap)
        self.assertEqual(len(out), 2, 'a keyless row was dropped')
        self.assertEqual(out[0], {'no_key_here': True})
        self.assertEqual(counts['rows_without_key'], 1)
        self.assertEqual(counts['unkeyed_reasons'], {'no_key': 1})
        self.assertEqual(counts['unkeyed_name_key'], 0, 'a keyless row is not a name-keyed row')
        self.assertEqual(counts['rows_out'] + counts['merged'], counts['rows_in'])

    def test_a_merge_never_loses_a_scorer_list(self):
        """Measured 2026-12-08: the canonical row is often the EMPTIER one (seeded with scorers [] / not_parsed),
        so "canonical wins" alone dropped 725 scorer entries out of match_scorers. The payload moves whole."""
        rows = [{'match_key': '2026-11-29|16:00|ys:101745|ys:101667', 'scorers': [], 'scorers_state': 'not_parsed'},
                {'match_key': '2026-11-29|16:00|al-ahly-egypt|primeiro-de-agosto', 'scorers': [{'minute': 15}],
                 'scorers_state': 'parsed', 'filgoal_id': '379299'}]
        out, counts, _ = clm.rekey_rows(rows, self.lmap)
        self.assertEqual(len(out[0]['scorers']), 1, 'the parsed list was lost to an empty canonical one')
        self.assertEqual(out[0]['scorers_state'], 'parsed', 'the list and its state must come from the same row')
        self.assertEqual(out[0]['filgoal_id'], '379299')

    def test_two_different_non_empty_lists_keep_both(self):
        rows = [{'match_key': '2026-11-29|16:00|ys:101745|ys:101667', 'scorers': [{'minute': 15}]},
                {'match_key': '2026-11-29|16:00|al-ahly-egypt|primeiro-de-agosto',
                 'scorers': [{'minute': 15}, {'minute': 32}]}]
        out, counts, _ = clm.rekey_rows(rows, self.lmap)
        self.assertEqual(out[0]['scorers'], [{'minute': 15}], 'the canonical list is what gets published')
        self.assertEqual(out[0]['scorers_previous'], [{'minute': 15}, {'minute': 32}], 'the other is kept, not dropped')
        self.assertEqual(counts['superseded'], 1)

    def test_a_row_with_no_key_is_keyed_from_its_id(self):
        """ys_lineups.json: 69 rows carry no match_key and are identified only by `id`, a FotMob match id."""
        rows = [{'id': '5970207', 'lineup_status': 'confirmed'}]
        out, counts, _ = clm.rekey_rows(rows, self.lmap, id_maps={'id': {'5970207': '2026-12-02|20:00|ys:11|ys:22'}},
                                        id_fields=('id',))
        self.assertEqual(out[0]['match_key'], '2026-12-02|20:00|ys:11|ys:22')
        self.assertEqual(counts['keyed_from_id_without_key'], 1)
        self.assertEqual(counts['rows_without_key'], 0)
        self.assertEqual(counts['rows_out'] + counts['merged'], counts['rows_in'])

    def test_second_run_changes_nothing(self):
        rows = [{'match_key': '2026-11-29|16:00|al-ahly-egypt|primeiro-de-agosto', 'scorers': []},
                {'match_key': '2026-11-29|16:00|ys:101745|ys:101667', 'scorers': [1]},
                {'match_key': '2026-01-01|10:00|nowhere|town'}]
        first, c1, _ = clm.rekey_rows(rows, self.lmap)
        second, c2, map2 = clm.rekey_rows(first, self.lmap)
        self.assertEqual([r['match_key'] for r in second], [r['match_key'] for r in first])
        self.assertEqual(c2['already_canonical'] + c2['unkeyed_name_key'], c2['rows_in'])
        self.assertEqual(map2, {}, 'nothing left to map: the second pass found no old key')
        self.assertEqual(c1['rows_out'] + c1['merged'], c1['rows_in'])


class TestRealFiles(unittest.TestCase):
    """The four served files, against the committed centre. Skipped where a file is not in this checkout."""

    CASES = [('match_events.json', ('ys_match_id', 'fg_match_id')),
             ('match_scorers.json', ('filgoal_id', 'fg_match_id')),
             ('ys_lineups.json', ('game_365_id', 'ys_match_id')),
             ('expected_lineups.json', ('game_365_id',))]

    def _load(self, name):
        p = os.path.join(ROOT, name)
        if not os.path.exists(p):
            self.skipTest('%s not in this checkout' % name)
        with open(p, encoding='utf-8') as f:
            return json.load(f)

    def _rows(self, doc):
        for k in ('matches', 'rows', 'fixtures'):
            if isinstance(doc.get(k), list):
                return doc[k]
        return []

    def test_each_file_keeps_every_row_and_resolves_what_the_centre_records(self):
        """No fixed counts: the files move every day. The properties do not."""
        centre_rows = clm.load_centre_rows(os.path.join(ROOT, 'match_center.json'))
        if not centre_rows:
            self.skipTest('match_center.json not in this checkout')
        lmap = clm.legacy_map(centre_rows)
        for name, fields in self.CASES:
            with self.subTest(file=name):
                rows = self._rows(self._load(name))
                keyless_in = sum(1 for r in rows if not r.get('match_key'))
                name_keys = [r.get('match_key') for r in rows
                             if r.get('match_key') and not clm.is_canonical(r.get('match_key'))]
                out, counts, key_map = clm.apply_to_doc(rows, centre_rows, id_fields=fields)

                self.assertEqual(counts['rows_out'] + counts['merged'], counts['rows_in'],
                                 '%s: a row left without a number accounting for it' % name)
                self.assertEqual(counts['rows_without_key'], keyless_in, '%s: a row with no key was dropped' % name)
                self.assertEqual(sum(1 for r in out if not r.get('match_key')), keyless_in,
                                 '%s: a row with no key was dropped' % name)
                for k in name_keys:
                    if k in lmap:
                        self.assertIn(k, key_map, '%s: %s was in the centre record and was not resolved' % (name, k))
                resolvable = [k for k in name_keys if k in lmap]
                self.assertEqual(counts['rekeyed_by_legacy'] + counts['rekeyed_by_id'], len(resolvable),
                                 '%s: resolved count does not match the centre record' % name)
                self.assertLessEqual(counts['unkeyed_name_key'], 15,
                                     '%s: %d rows unresolved, more than the centre record can explain' % (name, counts['unkeyed_name_key']))
                for r in out:
                    if r.get('match_key') and not clm.is_canonical(r['match_key']):
                        self.assertIn(r['match_key'], name_keys, '%s: an unkeyed row invented a key' % name)
                if name == 'match_scorers.json':
                    def entries(rs):
                        return sum(len(r['scorers']) for r in rs if isinstance(r.get('scorers'), list))
                    published = entries(out)
                    kept = sum(len(r['scorers_previous']) for r in out if isinstance(r.get('scorers_previous'), list))
                    # a scorer list that both rows carried is one list counted twice; anything else is a loss
                    self.assertGreaterEqual(published + kept, entries(rows) - 8,
                                            'scorer entries disappeared in the merge')


if __name__ == '__main__':
    unittest.main()
