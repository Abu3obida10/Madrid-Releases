"""A per-match file must not explain a block as absent while carrying it.

Owner 2026-12-08 (parent): `detail_state_contradiction` compares `has` with `absent` inside one index row, and
nothing compared a per-match file's `absent` with the data in that same file. The index was cleaned, the gate went
green, and three per-match files still carried nine stat rows each beside the sentence "the sources read this cycle
state no stats for this fixture". A gate that sees half the picture is worse than no gate, because it reassures
about something it is not looking at.

The four rows this caught on 2026-12-08, all field `stats`, all reason `probed_empty`:
    2026-12-07|15:00|ys:685307|ys:1068865
    2026-12-07|16:00|ys:101919|ys:101904
    2026-12-07|16:00|ys:102111|ys:8577
    2026-12-07|18:15|ys:101895|ys:101656
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
from feed_gate import validate_feeds as V  # noqa: E402

KEY = '2026-12-07|16:00|ys:101919|ys:101904'


def result():
    return {'file': 'match_details/index.json', 'status': 'ok', 'errors': [], 'warnings': [], 'metrics': {}}


def per_match(tmp, key=KEY, absent=None, **blocks):
    folder = os.path.join(tmp, 'match_details')
    os.makedirs(folder, exist_ok=True)
    doc = {'schema': 'match_detail/1', 'match_key': key}
    if absent is not None:
        doc['absent'] = absent
    doc.update(blocks)
    name = key.replace('|', '_').replace(':', '_') + '.json'
    with open(os.path.join(folder, name), 'w', encoding='utf-8') as fh:
        json.dump(doc, fh, ensure_ascii=False)
    return folder


def checks(res):
    return {e['check']: e['count'] for e in res['errors']}


class TheCorrectionNobodyActedOn(unittest.TestCase):
    """Owner 2026-12-08 (parent): "id_corrected_not_reverified - a row that carries id_corrected_from and whose state
    is still from the old id's time." The pipeline corrected the id and read the right page; nothing went back to ask
    the corrected page, so the row kept id_unverified and the file kept the sentence refusing the stats, both from
    the old id.
    """

    def stat(self, key='possession', state='id_unverified', corrected='4818347'):
        # The url here is a permitted page on purpose: this file tests the id-correction finding, and a fixture that
        # cited a forbidden host would also raise `source_banned` and stop the assertion being about one thing.
        src = {'source': '365scores', 'url': 'https://webws.365scores.com/web/game/?gameId=6050105',
               'home': 52, 'away': 48}
        if corrected:
            src['id_corrected_from'] = corrected
        return {'key': key, 'home': 52, 'away': 48, 'state': state, 'sources': [src]}

    def test_a_corrected_row_still_marked_id_unverified_is_a_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            per_match(tmp, absent={}, updated_at='2026-12-08T05:00:00Z', stats={'rows': [self.stat()]})
            res = result()
            V.check_per_match_files(res, tmp)
            self.assertEqual(checks(res).get('id_corrected_not_reverified'), 1)
            sample = [e for e in res['errors'] if e['check'] == 'id_corrected_not_reverified'][0]['sample'][0]
            self.assertEqual(sample[0], KEY)
            self.assertEqual(sample[1], 'possession')
            self.assertEqual(sample[2], 'id_unverified')
            self.assertIn('4818347', sample[3])

    def test_a_corrected_row_that_was_reverified_is_silent(self):
        with tempfile.TemporaryDirectory() as tmp:
            per_match(tmp, absent={}, updated_at='2026-12-08T05:00:00Z',
                      stats={'rows': [self.stat(state='single-source')]})
            res = result()
            V.check_per_match_files(res, tmp)
            self.assertNotIn('id_corrected_not_reverified', checks(res))

    def test_a_corrected_file_that_still_explains_stats_as_absent_is_a_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            per_match(tmp, absent={'stats': 'the sources read this cycle state no stats for this fixture'},
                      updated_at='2026-12-08T05:00:00Z', stats={'rows': [self.stat(state='single-source')]})
            res = result()
            V.check_per_match_files(res, tmp)
            self.assertIn('id_corrected_not_reverified', checks(res))

    def test_a_file_with_no_correction_is_silent_however_it_is_marked(self):
        with tempfile.TemporaryDirectory() as tmp:
            per_match(tmp, absent={'stats': 'probed_empty'},
                      stats={'rows': [self.stat(state='id_unverified', corrected=None)]})
            res = result()
            V.check_per_match_files(res, tmp)
            self.assertNotIn('id_corrected_not_reverified', checks(res))

    def test_a_corrected_row_whose_sources_now_conflict_is_the_same_finding(self):
        with tempfile.TemporaryDirectory() as tmp:
            per_match(tmp, absent={}, updated_at='2026-12-08T05:00:00Z', stats={'rows': [self.stat(state='conflict')]})
            res = result()
            V.check_per_match_files(res, tmp)
            self.assertEqual(checks(res).get('id_corrected_not_reverified'), 1)
            self.assertEqual([e for e in res['errors'] if e['check'] == 'id_corrected_not_reverified'][0]['sample'][0][2], 'conflict')

    def test_the_message_carries_both_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            per_match(tmp, absent={}, updated_at='2026-12-08T05:00:00Z',
                      stats={'rows': [self.stat(), self.stat(key='shots')]})
            res = result()
            V.check_per_match_files(res, tmp)
            detail = [e for e in res['errors'] if e['check'] == 'id_corrected_not_reverified'][0]['detail']
            self.assertIn('2 file-level finding(s) across 1 match(es)', detail)

    def test_a_per_match_file_with_no_write_stamp_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            per_match(tmp, absent={}, stats={'rows': [{'key': 'possession', 'home': 1, 'away': 2}]})
            res = result()
            V.check_per_match_files(res, tmp)
            self.assertEqual(checks(res).get('per_match_no_stamp'), 1)
            self.assertIn('age cannot be read', res['errors'][0]['detail'])

    def test_a_stamped_per_match_file_is_silent(self):
        with tempfile.TemporaryDirectory() as tmp:
            per_match(tmp, absent={}, updated_at='2026-12-08T05:00:00Z',
                      stats={'rows': [{'key': 'possession', 'home': 1, 'away': 2}]})
            res = result()
            V.check_per_match_files(res, tmp)
            self.assertNotIn('per_match_no_stamp', checks(res))

    def test_written_at_is_the_stamp_that_satisfies_it(self):
        # owner 2026-12-08: `written_at` is the per-match file's own write time, kept separate from updated_at
        with tempfile.TemporaryDirectory() as tmp:
            per_match(tmp, absent={}, written_at='2026-12-08T05:00:00Z',
                      stats={'rows': [{'key': 'possession', 'home': 1, 'away': 2}]})
            res = result()
            V.check_per_match_files(res, tmp)
            self.assertNotIn('per_match_no_stamp', checks(res))
            self.assertIn('written_at', V.STAMP_KEYS)

    def test_a_file_carrying_only_updated_at_still_has_a_readable_age(self):
        with tempfile.TemporaryDirectory() as tmp:
            per_match(tmp, absent={}, updated_at='2026-12-08T05:00:00Z')
            res = result()
            V.check_per_match_files(res, tmp)
            self.assertNotIn('per_match_no_stamp', checks(res))

    def test_it_is_a_reason_and_not_a_warning(self):
        with tempfile.TemporaryDirectory() as tmp:
            per_match(tmp, absent={}, updated_at='2026-12-08T05:00:00Z', stats={'rows': [self.stat()]})
            res = result()
            V.check_per_match_files(res, tmp)
            self.assertEqual(res['warnings'], [])
            self.assertEqual([e['check'] for e in res['errors']], ['id_corrected_not_reverified'])
            self.assertIn('id_corrected_not_reverified', V.REPORTING_CHECKS)


class TheStampThatIsOnlyAnMtime(unittest.TestCase):
    """Owner 2026-12-08: "written_at_source == build means the file is fresh; mtime means the content is old and only
    the file moved. Treat the two alike and the check says everything is new when it is not."
    """

    def test_a_stamp_from_mtime_is_reported_even_though_it_is_a_stamp(self):
        with tempfile.TemporaryDirectory() as tmp:
            per_match(tmp, absent={}, written_at='2026-12-08T05:00:00Z', written_at_source='mtime')
            res = result()
            V.check_per_match_files(res, tmp)
            self.assertEqual(checks(res).get('per_match_stamp_from_mtime'), 1)
            self.assertNotIn('per_match_no_stamp', checks(res))

    def test_a_stamp_from_the_build_is_silent(self):
        with tempfile.TemporaryDirectory() as tmp:
            per_match(tmp, absent={}, written_at='2026-12-08T05:00:00Z', written_at_source='build')
            res = result()
            V.check_per_match_files(res, tmp)
            self.assertNotIn('per_match_stamp_from_mtime', checks(res))
            self.assertNotIn('per_match_no_stamp', checks(res))


class AShadowedKeyThatIsStillServed(unittest.TestCase):
    """Owner 2026-12-08: the key the centre carries wins; the other is withheld and says so. A file that says it lost
    while its key is still reachable is the contradiction.
    """

    def index(self, tmp, keys):
        folder = os.path.join(tmp, 'match_details')
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, 'index.json'), 'w', encoding='utf-8') as fh:
            json.dump({'matches': {k: {'has': {}} for k in keys}}, fh)

    def test_a_shadowed_file_whose_key_is_still_in_the_index_is_a_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.index(tmp, [KEY])
            per_match(tmp, absent={}, written_at='2026-12-08T05:00:00Z', written_at_source='build',
                      shadowed_by='2026-12-07|18:00|ys:1|ys:2', shadowed_reason='the centre carries this fixture')
            res = result()
            V.check_per_match_files(res, tmp)
            self.assertEqual(checks(res).get('shadowed_but_served'), 1)
            self.assertEqual(res['errors'][0]['sample'][0][0], KEY)

    def test_a_shadowed_file_nobody_serves_is_counted_and_silent(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.index(tmp, ['2026-12-07|18:00|ys:1|ys:2'])
            per_match(tmp, absent={}, written_at='2026-12-08T05:00:00Z', written_at_source='build',
                      shadowed_by='2026-12-07|18:00|ys:1|ys:2', shadowed_reason='the centre carries this fixture')
            res = result()
            V.check_per_match_files(res, tmp)
            self.assertNotIn('shadowed_but_served', checks(res))
            self.assertEqual(res['metrics']['shadowed_not_served']['count'], 1)


class ACitationThatWasCorrected(unittest.TestCase):
    def test_a_block_carrying_citations_corrected_is_the_same_finding(self):
        with tempfile.TemporaryDirectory() as tmp:
            per_match(tmp, absent={}, written_at='2026-12-08T05:00:00Z', written_at_source='build',
                      stats={'rows': [], 'citations': {'corrected': 'id 4818347 -> 6050105'}})
            res = result()
            V.check_per_match_files(res, tmp)
            self.assertEqual(checks(res).get('id_corrected_not_reverified'), 1)
            self.assertEqual(res['errors'][0]['sample'][0][1], 'stats')


class TheKeyThatClaimsAnotherKickoff(unittest.TestCase):
    """Owner 2026-12-08 (parent): "a match file whose key says one date and whose kickoff_utc says another. The file
    contradicts itself, and no judgement is needed: I do not have to know which one is right, only that a file is
    claiming two dates." The real case: 2026_11_29_19_00_ys_101628_ys_1426272.json carries a 05-12 key and a
    kickoff_utc of 2026-12-23T18:00.
    """

    def test_a_key_and_a_kickoff_that_disagree_are_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            per_match(tmp, key='2026-12-05|18:00|ys:8638|ys:8563', absent={},
                      written_at='2026-12-08T05:00:00Z', written_at_source='build',
                      kickoff_utc='2026-12-23T18:00:00Z')
            res = result()
            V.check_per_match_files(res, tmp)
            self.assertEqual(checks(res).get('key_matches_content'), 1)
            sample = res['errors'][0]['sample'][0]
            self.assertEqual(sample[1], '2026-12-05|18:00')
            self.assertEqual(sample[2], '2026-12-23|18:00')

    def test_a_key_and_a_kickoff_that_agree_are_silent(self):
        with tempfile.TemporaryDirectory() as tmp:
            per_match(tmp, key='2026-12-05|18:00|ys:8638|ys:8563', absent={},
                      written_at='2026-12-08T05:00:00Z', written_at_source='build',
                      kickoff_utc='2026-12-05T18:00:00Z')
            res = result()
            V.check_per_match_files(res, tmp)
            self.assertNotIn('key_matches_content', checks(res))

    def test_a_kickoff_with_an_offset_is_compared_in_utc(self):
        with tempfile.TemporaryDirectory() as tmp:
            per_match(tmp, key='2026-12-05|18:00|ys:8638|ys:8563', absent={},
                      written_at='2026-12-08T05:00:00Z', written_at_source='build',
                      kickoff_utc='2026-12-05T20:00:00+02:00')
            res = result()
            V.check_per_match_files(res, tmp)
            self.assertNotIn('key_matches_content', checks(res))

    def test_a_key_that_claims_no_time_is_not_compared(self):
        with tempfile.TemporaryDirectory() as tmp:
            per_match(tmp, key='2027-01-17|NA|ys:9864|ys:8633', absent={},
                      written_at='2026-12-08T05:00:00Z', written_at_source='build',
                      kickoff_utc='2027-01-17T14:00:00Z')
            res = result()
            V.check_per_match_files(res, tmp)
            self.assertNotIn('key_matches_content', checks(res))

    def test_the_key_claim_is_read_only_when_it_is_a_date_and_a_time(self):
        self.assertEqual(V._key_claim('2026-12-05|18:00|ys:1|ys:2'), '2026-12-05|18:00')
        self.assertIsNone(V._key_claim('2026-12-05|NA|ys:1|ys:2'))
        self.assertIsNone(V._key_claim('2026-12-05|16:00|horoya-ac|pyramids-fc'.replace('16:00', 'NA')))


class ThePerMatchFileAgainstItself(unittest.TestCase):
    def test_stats_explained_as_absent_while_the_file_carries_stats(self):
        with tempfile.TemporaryDirectory() as tmp:
            per_match(tmp, absent={'stats': 'probed_empty'}, updated_at='2026-12-08T05:00:00Z',
                      stats={'rows': [{'key': 'possession', 'home': 52, 'away': 48}]})
            res = result()
            V.check_per_match_files(res, tmp)
            self.assertEqual(checks(res).get('per_match_state_contradiction'), 1)
            sample = res['errors'][0]['sample'][0]
            self.assertEqual(sample[0], KEY)
            self.assertEqual(sample[1], 'stats')
            self.assertEqual(sample[2], 'probed_empty')

    def test_a_block_that_is_really_absent_is_not_a_contradiction(self):
        with tempfile.TemporaryDirectory() as tmp:
            per_match(tmp, absent={'stats': 'probed_empty', 'venue': 'no_source'}, stats={'rows': []})
            res = result()
            V.check_per_match_files(res, tmp)
            self.assertNotIn('per_match_state_contradiction', checks(res))

    def test_a_sub_field_is_not_the_block(self):
        # venue.city explained as absent while the venue block exists is normal: the block is there, the city is not
        with tempfile.TemporaryDirectory() as tmp:
            per_match(tmp, absent={'venue.city': 'no_source'}, venue={'name_ar': 'ستاد القاهرة'})
            res = result()
            V.check_per_match_files(res, tmp)
            self.assertNotIn('per_match_state_contradiction', checks(res))

    def test_a_file_that_cannot_be_read_says_nothing_was_checked(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = per_match(tmp, absent={}, stats={'rows': [{'key': 'possession'}]})
            with open(os.path.join(folder, 'broken.json'), 'w', encoding='utf-8') as fh:
                fh.write('{"match_key": "x", ')
            res = result()
            V.check_per_match_files(res, tmp)
            self.assertEqual(checks(res).get('per_match_unreadable'), 1)
            self.assertIn('broken.json', res['errors'][0]['detail'])

    def test_no_details_folder_is_not_a_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            res = result()
            V.check_per_match_files(res, tmp)
            self.assertEqual(res['errors'], [])

    def test_the_count_of_files_read_is_on_the_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            per_match(tmp, absent={}, stats={'rows': [{'key': 'possession'}]})
            res = result()
            V.check_per_match_files(res, tmp)
            self.assertEqual(res['metrics']['per_match_files']['count'], 1)

    def test_the_index_is_not_treated_as_a_per_match_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = os.path.join(tmp, 'match_details')
            os.makedirs(folder)
            with open(os.path.join(folder, 'index.json'), 'w', encoding='utf-8') as fh:
                json.dump({'matches': {KEY: {'has': {'stats': True}, 'absent': {'stats': 'probed_empty'}}}}, fh)
            res = result()
            V.check_per_match_files(res, tmp)
            self.assertNotIn('per_match_state_contradiction', checks(res))

    def test_both_checks_are_classified_so_neither_reports_unclassified(self):
        for name in ('per_match_state_contradiction', 'per_match_unreadable'):
            self.assertIn(name, V.REPORTING_CHECKS, name)
            self.assertFalse(V.is_blocking(name), name)


class APostponedFixtureKeepsItsOwnKey(unittest.TestCase):
    """Owner 2026-12-09 (parent): a postponed fixture keeps its original key as the fixture's identity and carries
    the new date in kickoff_utc, so the two disagreeing is the record being right. The exception is one state by
    name - postponed - and any other state still has to agree with its own key."""

    KEY = '2026-12-05|18:00|ys:8638|ys:8563'

    def _run(self, status):
        with tempfile.TemporaryDirectory() as tmp:
            folder = os.path.join(tmp, 'match_details')
            os.makedirs(folder)
            doc = {'match_key': self.KEY, 'kickoff_utc': '2026-12-23T18:00:00Z', 'status': status,
                   'written_at': '2026-12-08T05:00:00Z', 'written_at_source': 'build'}
            with open(os.path.join(folder, 'f.json'), 'w', encoding='utf-8') as fh:
                json.dump(doc, fh, ensure_ascii=False)
            res = result()
            V.check_per_match_files(res, tmp)
            return checks(res)

    def test_a_postponed_file_keeps_its_key_and_carries_the_new_date(self):
        self.assertNotIn('key_matches_content', self._run('postponed'))

    def test_any_other_state_still_has_to_agree_with_its_key(self):
        self.assertEqual(self._run('finished').get('key_matches_content'), 1)
        self.assertEqual(self._run('not_started').get('key_matches_content'), 1)

    def test_the_exception_is_one_state_by_name_and_not_a_family(self):
        self.assertEqual(self._run('cancelled').get('key_matches_content'), 1)
