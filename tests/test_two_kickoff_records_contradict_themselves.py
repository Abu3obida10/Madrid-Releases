"""Two kickoff records that contradict their own arithmetic, and a pin that outranks a later read.

Pipeline parent 2026-12-11 02:20: `value_utc: 04:00Z` sat beside a clock that converts to 13:00Z and 13:30Z in the
zone the record itself names, the rows' `rejected_legacy_keys` refused the correct time, and the centre kept a
pinned 15:00Z that the channels file had already declared moved to 18:00Z.

What is pinned here: the replacement keeps the old value, the row's published time is not moved by it, the repair
stays inside the two fixtures it was scoped to, a refused key is only un-refused when it is the row's own key, and a
pin is only retired when a later read of the same fixture states another time.
"""
import json
import os
import shutil
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import match_identity  # noqa: E402  the owner of "a key is not its own retired key"
import repair_kickoff_records as R  # noqa: E402

U17 = '2026-12-10|13:00|ys:6585|ys:1068865'
LEV = '2026-12-12|13:00|ys:8581|ys:9866'
OUT = '2026-12-12|18:00|ys:8344|ys:8466'   # outside SCOPED, and the test says so


def record(value='2026-12-10T04:00:00Z', raw='05:30 ص', zone='America/Los_Angeles', **extra):
    out = {'kind': 'restore', 'url': 'https://www.ysscores.com/ar/match_date_to?December 10,2026',
           'read_at_utc': '2026-12-10T16:18:34Z', 'value_utc': value, 'raw_clock': raw, 'clock_zone': zone}
    out.update(extra)
    return out


def row(key=U17, kickoff='2026-12-10T13:00:00Z', sources=None, **extra):
    out = {'match_key': key, 'kickoff_utc': kickoff, 'kickoff_sources': sources if sources is not None else [record()]}
    out.update(extra)
    return out


class TheValueIsItsOwnArithmetic(unittest.TestCase):
    def test_a_value_that_is_not_its_own_conversion_is_replaced(self):
        doc = {'matches': [row()]}
        changed = R.repair_record_values(doc)
        self.assertEqual(len(changed), 1)
        self.assertEqual(doc['matches'][0]['kickoff_sources'][0]['value_utc'], '2026-12-10T13:30:00Z')

    def test_the_replaced_value_is_kept_and_the_rule_is_written(self):
        doc = {'matches': [row()]}
        R.repair_record_values(doc)
        src = doc['matches'][0]['kickoff_sources'][0]
        self.assertEqual(src['value_utc_was'], '2026-12-10T04:00:00Z')
        self.assertEqual(src['value_rule'], R.CLOCK)

    def test_the_published_kickoff_is_not_moved(self):
        doc = {'matches': [row()]}
        R.repair_record_values(doc)
        self.assertEqual(doc['matches'][0]['kickoff_utc'], '2026-12-10T13:00:00Z')

    def test_a_value_that_is_its_own_conversion_is_left_alone(self):
        doc = {'matches': [row(sources=[record(value='2026-12-10T13:30:00Z')])]}
        self.assertEqual(R.repair_record_values(doc), [])
        self.assertNotIn('value_rule', doc['matches'][0]['kickoff_sources'][0])

    def test_a_record_with_a_declared_rule_is_not_this_repairs_business(self):
        doc = {'matches': [row(sources=[record(value_rule='riyadh_8h')])]}
        self.assertEqual(R.repair_record_values(doc), [])

    def test_a_row_outside_the_scope_is_untouched(self):
        self.assertNotIn(OUT, R.SCOPED)
        doc = {'matches': [row(key=OUT, kickoff='2026-12-12T12:30:00Z',
                               sources=[record(value='2026-12-12T03:30:00Z', raw='04:30 ص')])]}
        self.assertEqual(R.repair_record_values(doc), [])
        self.assertEqual(doc['matches'][0]['kickoff_sources'][0]['value_utc'], '2026-12-12T03:30:00Z')

    def test_a_row_with_no_kickoff_has_no_reference_and_is_skipped(self):
        doc = {'matches': [row(kickoff=None)]}
        self.assertEqual(R.repair_record_values(doc), [])


class TheRowDoesNotRefuseItsOwnTime(unittest.TestCase):
    def test_its_own_key_leaves_the_refused_list_and_is_kept_with_the_reason(self):
        r = row(rejected_legacy_keys=[{'key': U17, 'why': 'retired by a kickoff correction to 04:00Z'}])
        got = R.repair_keys(r, {'2026-12-10T04:00'})
        self.assertEqual(got['unrefused'], [U17])
        self.assertEqual(r['rejected_legacy_keys'], [])
        self.assertEqual(r['unrejected_legacy_keys'][0]['key'], U17)
        self.assertTrue(r['unrejected_legacy_keys'][0]['why'])

    def test_a_key_naming_the_replaced_time_moves_to_the_refused_list(self):
        r = row(legacy_keys=[U17, '2026-12-10|13:30|ys:6585|ys:1068865', '2026-12-10|04:00|ys:6585|ys:1068865'])
        got = R.repair_keys(r, {'2026-12-10T04:00'})
        self.assertEqual(got['moved'], ['2026-12-10|04:00|ys:6585|ys:1068865'])
        self.assertNotIn('2026-12-10|04:00|ys:6585|ys:1068865', r['legacy_keys'])
        self.assertIn('2026-12-10|13:30|ys:6585|ys:1068865', r['legacy_keys'])
        self.assertEqual([e['key'] for e in r['rejected_legacy_keys']], ['2026-12-10|04:00|ys:6585|ys:1068865'])

    def test_a_refused_key_that_is_not_the_rows_own_is_left_alone(self):
        # 79 rows in the served files refuse a key of another spelling whose time happens to match: a name-form
        # key is a real retirement, not this defect
        other = '2026-11-29|14:05|ys:10204|n:نيوكاسل'
        r = row(key='2026-11-29|14:05|ys:10204|ys:10261', kickoff='2026-11-29T14:05:00Z',
                sources=[], rejected_legacy_keys=[{'key': other, 'why': 'a name form retired'}])
        self.assertIsNone(R.repair_keys(r, set()))
        self.assertEqual(r['rejected_legacy_keys'], [{'key': other, 'why': 'a name form retired'}])


class TheDeclaredRekeyIsFollowed(unittest.TestCase):
    def channels(self):
        return {'matches': [{'match_key': '2026-12-14|18:00|ys:585662|ys:103017',
                             'rekeyed_from': '2026-12-14|15:00|ys:585662|ys:103017',
                             'kickoff_utc': '2026-12-14T18:00:00Z', 'kickoff_gmt': '18:00',
                             'kickoff_policy': 'restored_from_source', 'kickoff_state': 'recorded',
                             'kickoff_corrected_note': 'the page states 18:00Z'}]}

    def test_the_centre_takes_the_key_and_the_time(self):
        centre = {'matches': [{'match_key': '2026-12-14|15:00|ys:585662|ys:103017',
                               'kickoff_utc': '2026-12-14T15:00:00Z'}]}
        got = R.follow_declared_rekey(centre, self.channels())
        self.assertEqual(len(got), 1)
        r = centre['matches'][0]
        self.assertEqual(r['match_key'], '2026-12-14|18:00|ys:585662|ys:103017')
        self.assertEqual(r['kickoff_utc'], '2026-12-14T18:00:00Z')

    def test_the_old_key_is_refused_and_the_move_is_recorded(self):
        centre = {'matches': [{'match_key': '2026-12-14|15:00|ys:585662|ys:103017',
                               'kickoff_utc': '2026-12-14T15:00:00Z'}]}
        R.follow_declared_rekey(centre, self.channels())
        r = centre['matches'][0]
        self.assertEqual(r['rekeyed_from'], '2026-12-14|15:00|ys:585662|ys:103017')
        self.assertEqual(r['kickoff_corrected_from'], '2026-12-14T15:00:00Z')
        self.assertEqual([e['key'] for e in r['rejected_legacy_keys']], ['2026-12-14|15:00|ys:585662|ys:103017'])

    def test_a_row_that_declares_itself_is_not_a_rekey(self):
        centre = {'matches': [{'match_key': '2026-12-12|13:00|ys:8581|ys:9866',
                               'kickoff_utc': '2026-12-12T13:00:00Z'}]}
        channels = {'matches': [{'match_key': '2026-12-12|13:00|ys:8581|ys:9866',
                                 'rekeyed_from': '2026-12-12|13:00|ys:8581|ys:9866',
                                 'kickoff_utc': '2026-12-12T13:00:00Z'}]}
        self.assertEqual(R.follow_declared_rekey(centre, channels), [])


class ThePinWeighsPagesNotRecency(unittest.TestCase):
    """A pin is retired by more pages than it states, never by a newer read.

    The rule changed in 0096d and this class was written on the one before it: a read dated later than the pin
    retired it. That made the newest read the strongest, which is how a day listing's repeated slot could outvote two
    pages that agreed. A pin's strength is the number of independent pages it states - the page it was read from plus
    each corroboration - and the row's is the number of its own page reads that state the row's time. The pin stands
    unless the row has more, and a tie is not more.
    """

    KEY = '2026-12-14|18:00|ys:585662|ys:103017'
    PAGE = 'https://www.ysscores.com/ar/match/5996784/x'

    def pins(self, corroborated_by=()):
        return {'corrections': [{'home_team_id': 585662, 'away_team_id': 103017, 'date': '2026-12-14',
                                 'kickoff_utc': '2026-12-14T15:00:00Z',
                                 'evidence': {'read_at_utc': '2026-12-08T04:31:00Z', 'source_url': 'fotmob',
                                              'corroborated_by': list(corroborated_by)}}],
                'not_announced': []}

    def centre(self, reads=1):
        sources = [{'url': self.PAGE if n == 0 else self.PAGE.replace('/x', '/page%d' % n),
                    'read_at_utc': '2026-12-10T22:49:36Z' if n == 0 else '2026-12-11T00:10:46Z',
                    'value_utc': '2026-12-14T18:00:00Z'} for n in range(reads)]
        return {'matches': [{'match_key': self.KEY, 'home_team_id': 585662, 'away_team_id': 103017,
                             'date': '2026-12-14', 'kickoff_utc': '2026-12-14T18:00:00Z',
                             'kickoff_sources': sources}]}

    def test_one_page_against_one_page_keeps_the_pin(self):
        pins = self.pins()
        got = R.retire_contradicted_pins(pins, self.centre(), [{'to': self.KEY}])
        self.assertEqual(got, [])
        self.assertEqual(len(pins['corrections']), 1)
        self.assertNotIn('retired', pins)

    def test_two_pages_against_one_pin_retire_it_and_name_both_readings(self):
        pins = self.pins()
        got = R.retire_contradicted_pins(pins, self.centre(reads=2), [{'to': self.KEY}])
        self.assertEqual(len(got), 1)
        self.assertEqual(pins['corrections'], [])
        self.assertEqual(pins['retired'][0]['kickoff_utc'], '2026-12-14T15:00:00Z')
        self.assertIn('2026-12-10T22:49:36Z', pins['retired'][0]['retired_why'])
        self.assertIn('2026-12-14T15:00:00Z', pins['retired'][0]['retired_why'])

    def test_two_pages_against_a_pin_that_states_two_keep_it(self):
        pins = self.pins(corroborated_by=['https://www.ysscores.com/ar/match/5996784/z'])
        got = R.retire_contradicted_pins(pins, self.centre(reads=2), [{'to': self.KEY}])
        self.assertEqual(got, [])
        self.assertEqual(len(pins['corrections']), 1)

    def test_a_pin_with_no_later_read_stays(self):
        pins = self.pins()
        centre = self.centre()
        centre['matches'][0]['kickoff_sources'][0]['read_at_utc'] = '2026-12-01T00:00:00Z'
        got = R.retire_contradicted_pins(pins, centre, [{'to': self.KEY}])
        self.assertEqual(got, [])
        self.assertEqual(len(pins['corrections']), 1)

    def test_a_pin_on_a_fixture_no_rekey_touched_stays(self):
        pins = self.pins()
        got = R.retire_contradicted_pins(pins, self.centre(), [{'to': '2026-01-01|12:00|ys:1|ys:2'}])
        self.assertEqual(got, [])
        self.assertEqual(len(pins['corrections']), 1)


if __name__ == '__main__':
    unittest.main()


ZED_OLD = '2026-12-14|15:00|ys:585662|ys:103017'
ZED_NEW = '2026-12-14|18:00|ys:585662|ys:103017'
MOVE = {'from': ZED_OLD, 'to': ZED_NEW, 'was': '2026-12-14T15:00:00Z', 'now': '2026-12-14T18:00:00Z'}


class TheKeyMovesEverywhereItIsLookedUp(unittest.TestCase):
    """A cache still keyed on the old name does not carry a stale label: the next build asks by the new key, misses,
    and the id it holds is gone for that fixture - the way the pin put the old time back."""

    def setUp(self):
        import tempfile
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        for rel in R.KEY_MIGRATION_FILES:
            path = os.path.join(self.dir, rel)
            os.makedirs(os.path.dirname(path) or self.dir, exist_ok=True)
            with open(path, 'w', encoding='utf-8') as f:
                json.dump({'ids': {ZED_OLD: 'fotmob-6112245'}, 'fixtures': {ZED_OLD: {'match_key': ZED_OLD}},
                           'matches': {ZED_OLD: {'kickoff_utc': '2026-12-14T15:00:00Z'}},
                           'rows': [{'match_key': ZED_OLD}]}, f)
        os.makedirs(os.path.join(self.dir, 'match_details'), exist_ok=True)
        with open(os.path.join(self.dir, 'match_details', R._shard_name(ZED_OLD)), 'w', encoding='utf-8') as f:
            json.dump({'match_key': ZED_OLD, 'kickoff_utc': '2026-12-14T15:00:00Z',
                       'round': {'source_key': ZED_OLD}}, f)

    def _migrate(self):
        return R.migrate_keys(self.dir, [MOVE])

    def test_every_lookup_file_asks_for_the_new_key(self):
        out = self._migrate()
        for x in out:
            # the shard is the one document that keeps the old key: it says `rekeyed_from` (tested below)
            if x.get('missing') or x.get('shard_to'):
                continue
            self.assertNotIn(ZED_OLD, json.dumps(x['doc'], ensure_ascii=False), x['file'])
            self.assertIn(ZED_NEW, json.dumps(x['doc'], ensure_ascii=False), x['file'])

    def test_a_dict_key_keeps_its_position(self):
        out = self._migrate()
        doc = next(x['doc'] for x in out if x['file'] == os.path.join('data', 'fotmob_match_ids.json'))
        self.assertEqual(list(doc['ids']), [ZED_NEW])

    def test_the_published_kickoff_follows_with_the_old_beside_it(self):
        out = self._migrate()
        doc = next(x['doc'] for x in out if x['file'] == os.path.join('match_details', 'index.json'))
        entry = doc['matches'][ZED_NEW]
        self.assertEqual(entry['kickoff_utc'], '2026-12-14T18:00:00Z')
        self.assertEqual(entry['kickoff_utc_was'], '2026-12-14T15:00:00Z')

    def test_the_shard_moves_with_the_key_and_says_where_it_came_from(self):
        out = self._migrate()
        shard = next(x for x in out if x.get('shard_to'))
        self.assertEqual(os.path.basename(shard['shard_to']),
                         '2026_12_14_18_00_ys_585662_ys_103017.json')
        self.assertEqual(shard['doc']['match_key'], ZED_NEW)
        self.assertEqual(shard['doc']['round']['source_key'], ZED_NEW)
        self.assertEqual(shard['doc']['rekeyed_from'], ZED_OLD)
        self.assertEqual(shard['doc']['kickoff_utc_was'], '2026-12-14T15:00:00Z')

    def test_a_file_that_keeps_the_old_key_is_the_record_of_the_move(self):
        why = R.KEY_RECORD_FILES.get(os.path.join('data', 'match_channels_patch_20261210_zed.json'))
        self.assertTrue(why)
        self.assertIn('retired', why)

    def test_the_served_files_are_named_as_the_record_not_migrated(self):
        for rel in ('match_center.json', 'match_channels.json'):
            self.assertIn(rel, R.KEY_RECORD_FILES)
            self.assertNotIn(rel, R.KEY_MIGRATION_FILES)


class TheBuildKeepsTheRefusalItCannotRecompute(unittest.TestCase):
    """`split_legacy_keys` recomputes `rejected_legacy_keys` from `legacy_keys`, so a rekeyed row - whose old key is
    gone from `legacy_keys` by design - had its record popped by the next build."""

    def test_a_rekeyed_row_keeps_its_refusal_after_the_split(self):
        import build_match_center as B
        rows = [{'match_key': ZED_NEW, 'date': '2026-12-14', 'rekeyed_from': ZED_OLD,
                 'kickoff_corrected_from': '2026-12-14T15:00:00Z', 'legacy_keys': []}]
        B.split_legacy_keys(rows)
        keys = [x['key'] for x in rows[0]['rejected_legacy_keys']]
        self.assertEqual(keys, [ZED_OLD])

    def test_the_refusal_is_not_written_twice(self):
        import build_match_center as B
        rows = [{'match_key': ZED_NEW, 'date': '2026-12-14', 'rekeyed_from': ZED_OLD,
                 'rejected_legacy_keys': [{'key': ZED_OLD, 'why': 'already there'}], 'legacy_keys': []}]
        B.split_legacy_keys(rows)
        self.assertEqual(len(rows[0]['rejected_legacy_keys']), 1)
        self.assertEqual(rows[0]['rejected_legacy_keys'][0]['why'], 'already there')

    def test_a_row_without_a_rekey_is_unchanged(self):
        import build_match_center as B
        rows = [{'match_key': ZED_NEW, 'date': '2026-12-14', 'legacy_keys': []}]
        B.split_legacy_keys(rows)
        self.assertNotIn('rejected_legacy_keys', rows[0])


def record_v2(value='2026-12-10T04:00:00Z', raw='05:30 ص', zone='America/Los_Angeles', **extra):
    """The shape the served files carry since 2026-12-08: the zone is `source_display_zone`."""
    out = {'kind': 'restore', 'url': 'https://www.ysscores.com/ar/match_date_to?December 10,2026',
           'read_at_utc': '2026-12-10T16:18:34Z', 'value_utc': value, 'raw_clock': raw,
           'source_display_zone': zone, 'source_display_zone_kind': 'reader_locale'}
    out.update(extra)
    return out


class TheZoneFieldTheServedFilesCarry(unittest.TestCase):
    """`clock_zone` was renamed to `source_display_zone` (+ `source_display_zone_kind`). A repair that only reads the
    old name finds nothing on the served files and reports zero records, which reads exactly like "nothing to fix"."""

    def test_a_record_that_names_source_display_zone_is_repaired(self):
        doc = {'matches': [row(sources=[record_v2()])]}
        self.assertEqual(len(R.repair_record_values(doc)), 1)
        self.assertEqual(doc['matches'][0]['kickoff_sources'][0]['value_utc'], '2026-12-10T13:30:00Z')

    def test_the_record_says_which_field_the_zone_was_read_from(self):
        doc = {'matches': [row(sources=[record_v2()])]}
        R.repair_record_values(doc)
        self.assertEqual(doc['matches'][0]['kickoff_sources'][0]['zone_field_read'], 'source_display_zone')

    def test_the_old_name_still_converts_and_says_so(self):
        doc = {'matches': [row(sources=[record()])]}
        R.repair_record_values(doc)
        src = doc['matches'][0]['kickoff_sources'][0]
        self.assertEqual(src['value_utc'], '2026-12-10T13:30:00Z')
        self.assertEqual(src['zone_field_read'], 'clock_zone')

    def test_the_new_name_wins_when_both_are_present(self):
        doc = {'matches': [row(sources=[record_v2(clock_zone='Asia/Riyadh')])]}
        R.repair_record_values(doc)
        self.assertEqual(doc['matches'][0]['kickoff_sources'][0]['zone_field_read'], 'source_display_zone')


class ARowDoesNotCallItsOwnKeyDead(unittest.TestCase):
    """The gate's `legacy_key_is_the_own_key` reads `legacy_keys` only, so a row naming its own live key inside
    `rejected_legacy_keys`, or carrying `rekeyed_from` equal to its own key, was never counted. Measured on the
    served centre: 11 and 20."""

    def test_a_row_rekeyed_to_itself_writes_no_refusal(self):
        import build_match_center as B
        rows = [{'match_key': ZED_NEW, 'date': '2026-12-14', 'rekeyed_from': ZED_NEW, 'legacy_keys': []}]
        B.split_legacy_keys(rows)
        self.assertNotIn('rejected_legacy_keys', rows[0])

    def test_the_own_key_leaves_both_lists_and_the_self_rekey(self):
        import build_match_center as B
        rows = [{'match_key': ZED_NEW, 'rekeyed_from': ZED_NEW,
                 'rejected_legacy_keys': [{'key': ZED_NEW, 'why': 'says the live key is dead'}],
                 'legacy_keys': [ZED_NEW]}]
        self.assertEqual(match_identity.drop_keys_a_row_calls_dead(rows), 1)
        self.assertNotIn('rejected_legacy_keys', rows[0])
        self.assertNotIn('legacy_keys', rows[0])
        self.assertNotIn('rekeyed_from', rows[0])

    def test_a_row_that_names_another_key_is_untouched(self):
        import build_match_center as B
        rows = [{'match_key': ZED_NEW, 'rekeyed_from': ZED_OLD,
                 'rejected_legacy_keys': [{'key': ZED_OLD, 'why': 'the old time'}]}]
        self.assertEqual(match_identity.drop_keys_a_row_calls_dead(rows), 0)
        self.assertEqual([x['key'] for x in rows[0]['rejected_legacy_keys']], [ZED_OLD])
        self.assertEqual(rows[0]['rekeyed_from'], ZED_OLD)
