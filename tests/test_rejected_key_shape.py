"""A rejected key is one key in two shapes, and every guard has to see both.

Measured 2026-12-10 on the served match_channels.json: 99 entries in `rejected_legacy_keys` - 53 `{'key', 'why'}`
dicts and 46 bare strings. Three guards compared only the dict shape, so 46 retired keys were invisible to the code
whose whole job is to stop a retired key from coming back as a new fixture, while kickoff_policy._key_times read both.
The writers emit one shape from now on; the readers normalise, because the entries already published stay as written.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import match_identity as MI  # noqa: E402
import apply_match_channels_patch as P  # noqa: E402
import fixture_layer_merge as F  # noqa: E402

RETIRED = '2026-12-06|15:00|ys:1|ys:2'
OWN = '2026-12-06|13:00|ys:3|ys:4'


def layer_row(key, ko, ids=(1, 2)):
    return {'match_key': key, 'date': ko[:10], 'kickoff_utc': ko,
            'home_team_id': ids[0], 'away_team_id': ids[1], 'home_ar': 'أهلي', 'away_ar': 'زمالك',
            'status': 'single-source',
            'country_source': {'home': {'status': 'not_judged', 'basis': 'no country on this row'},
                               'away': {'status': 'not_judged', 'basis': 'no country on this row'}}}


class ReadsBothShapes(unittest.TestCase):
    def test_both_shapes_name_the_same_key(self):
        row = {'rejected_legacy_keys': [{'key': 'a|1', 'why': 'x'}, 'b|2']}
        self.assertEqual(MI.rejected_keys(row), ['a|1', 'b|2'])

    def test_no_rejections_is_an_empty_list(self):
        for row in ({}, None, {'rejected_legacy_keys': []}):
            self.assertEqual(MI.rejected_keys(row), [])

    def test_an_entry_with_no_key_is_skipped(self):
        self.assertEqual(MI.rejected_keys({'rejected_legacy_keys': [{'why': 'no key'}, '', None]}), [])


class TheApplierSeesAString(unittest.TestCase):
    def test_a_bare_string_is_a_retired_key(self):
        feed = {'matches': [{'match_key': OWN, 'rejected_legacy_keys': [RETIRED]}]}
        self.assertIn(RETIRED, P.retired_keys(feed))

    def test_a_dict_is_still_a_retired_key(self):
        feed = {'matches': [{'match_key': OWN, 'rejected_legacy_keys': [{'key': RETIRED, 'why': 'x'}]}]}
        self.assertIn(RETIRED, P.retired_keys(feed))


class TheLayerCannotResurfaceAStringRetiredKey(unittest.TestCase):
    def test_a_string_retired_key_is_refused_as_a_new_fixture(self):
        feed = {'matches': [{'match_key': OWN, 'rejected_legacy_keys': [RETIRED]}]}
        layer = {'schema': 'fixture-layer/1',
                 'rows': [layer_row(RETIRED, '2026-12-06T15:00:00Z')]}
        out = F.merge(feed, layer)
        self.assertEqual(out.get('problems'), [])
        self.assertEqual(out['retired'], 1, 'the layer re-added a key the feed had retired')
        self.assertEqual(out['appended'], 0)
        self.assertEqual([m['match_key'] for m in feed['matches']], [OWN])

    def test_the_same_layer_with_no_retirement_is_appended(self):
        feed = {'matches': [{'match_key': OWN}]}
        layer = {'schema': 'fixture-layer/1',
                 'rows': [layer_row(RETIRED, '2026-12-06T15:00:00Z')]}
        out = F.merge(feed, layer)
        self.assertEqual(out.get('problems'), [])
        self.assertEqual(out['appended'], 1)


class TheRepairWritesOneShape(unittest.TestCase):
    def test_a_repair_writes_a_dict_with_its_reason(self):
        row = {'match_key': OWN, 'rejected_legacy_keys': []}
        feed = {'matches': [row]}
        patch = {'ops': [{'old_key': OWN, 'new_key': '2026-12-06|13:00|ys:5|ys:6'}]}
        import tempfile, json
        with tempfile.TemporaryDirectory() as d:
            for name, doc in (('match_channels.json', feed), ('match_center.json', {'matches': []})):
                with open(os.path.join(d, name), 'w', encoding='utf-8') as f:
                    json.dump(doc, f)
            R = __import__('apply_channel_key_repair')
            R.apply(patch, d, dry_run=False)
            out = json.load(open(os.path.join(d, 'match_channels.json'), encoding='utf-8'))['matches'][0]
        entry = out['rejected_legacy_keys'][0]
        self.assertIsInstance(entry, dict, 'the repair wrote a bare string into a dict-only field')
        self.assertEqual(entry['key'], OWN)
        self.assertTrue(entry.get('why'))


class OneKeyIsRecordedOnceAcrossShapes(unittest.TestCase):
    """The comparison that decides "is this key already recorded" ran on the dict shape too."""

    def test_the_merge_does_not_record_a_string_entry_a_second_time(self):
        # the row already names its own key as a string; the layer then moves it to another time, which retires
        # that key. Before the fix the dict-only comparison missed the string and appended the same key again.
        feed = {'matches': [{'match_key': OWN, 'kickoff_utc': '2026-12-06T13:00:00Z',
                             'rejected_legacy_keys': [OWN]}]}
        row = layer_row('2026-12-06|17:00|ys:3|ys:4', '2026-12-06T17:00:00Z', ids=(3, 4))
        # the layer may move a published time only by bringing the reading with it
        row['kickoff_sources'] = [{'url': 'https://example.invalid/m', 'read_at_utc': '2026-12-06T09:00:00Z',
                                   'value_utc': '2026-12-06T17:00:00Z'}]
        layer = {'schema': 'fixture-layer/1', 'rows': [row]}
        out = F.merge(feed, layer)
        self.assertEqual(out.get('problems'), [])
        self.assertEqual(out['rekeyed'], 1)
        named = [j.get('key') if isinstance(j, dict) else j
                 for j in feed['matches'][0]['rejected_legacy_keys']]
        self.assertEqual(named.count(OWN), 1, 'the same key was recorded twice, once per shape')

    def test_the_applier_does_not_record_a_string_entry_a_second_time(self):
        feed = {'matches': [{'match_key': OWN, 'rejected_legacy_keys': [OWN]}]}
        new = '2026-12-06|17:00|ys:3|ys:4'
        patch = {'corrections': [{'retired_key': OWN, 'new_key': new,
                                  'row': {'match_key': new, 'kickoff_utc': '2026-12-06T17:00:00Z'}}]}
        out = P.apply_patch(feed, patch)
        self.assertEqual(out['problems'], [])
        self.assertEqual(out['rekeyed'], 1)
        row = feed['matches'][0]
        named = [j.get('key') if isinstance(j, dict) else j for j in row['rejected_legacy_keys']]
        self.assertEqual(named.count(OWN), 1, 'the same key was recorded twice, once per shape')


class TheRowIsNotItsOwnRetiredKey(unittest.TestCase):
    """A key equal to the row's own match_key is the key, not a retired or a legacy alias of it."""

    def test_the_helper_drops_it_from_both_lists_and_the_pointer(self):
        row = {'match_key': OWN,
               'rejected_legacy_keys': [{'key': OWN, 'why': 'x'}, RETIRED],
               'legacy_keys': [OWN, RETIRED],
               'rekeyed_from': OWN}
        MI.drop_self_keys(row)
        self.assertEqual([j.get('key') if isinstance(j, dict) else j for j in row['rejected_legacy_keys']],
                         [RETIRED])
        self.assertEqual(row['legacy_keys'], [RETIRED])
        self.assertNotIn('rekeyed_from', row)

    def test_a_row_whose_only_entry_is_itself_loses_the_field(self):
        row = {'match_key': OWN, 'rejected_legacy_keys': [OWN], 'legacy_keys': [OWN]}
        MI.drop_self_keys(row)
        self.assertNotIn('rejected_legacy_keys', row)
        self.assertNotIn('legacy_keys', row)

    def test_a_clean_row_is_untouched_and_a_second_run_changes_nothing(self):
        row = {'match_key': OWN, 'rejected_legacy_keys': [RETIRED], 'legacy_keys': [RETIRED],
               'rekeyed_from': RETIRED}
        before = dict(row)
        MI.drop_self_keys(row)
        self.assertEqual(row, before)
        MI.drop_self_keys(row)
        self.assertEqual(row, before)

    def test_a_row_with_no_key_is_left_alone(self):
        row = {'rejected_legacy_keys': [OWN]}
        MI.drop_self_keys(row)
        self.assertEqual(row['rejected_legacy_keys'], [OWN])

    def test_the_applier_drops_a_record_naming_the_key_the_row_lands_on(self):
        new = '2026-12-06|17:00|ys:3|ys:4'
        feed = {'matches': [{'match_key': OWN, 'kickoff_utc': '2026-12-06T13:00:00Z',
                             'rejected_legacy_keys': [{'key': new, 'why': 'x'}]}]}
        patch = {'corrections': [{'retired_key': OWN, 'new_key': new,
                                  'row': {'match_key': new, 'kickoff_utc': '2026-12-06T17:00:00Z'}}]}
        out = P.apply_patch(feed, patch)
        self.assertEqual(out['problems'], [])
        self.assertEqual(out['rekeyed'], 1)
        moved = feed['matches'][0]
        named = [j.get('key') if isinstance(j, dict) else j for j in moved.get('rejected_legacy_keys') or []]
        self.assertNotIn(new, named, 'the row landed on a key it had recorded as retired')
        self.assertNotEqual(moved.get('rekeyed_from'), new)


if __name__ == '__main__':
    unittest.main()
