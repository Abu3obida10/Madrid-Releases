"""The per-matchday lineup shards: the builder's contract, the gate that guards them, and the make_state pattern.

Owner 2026-12-07: a shard that lags its own index is the defect the night was spent killing, a lineup that is an empty
array reads as an answer, and a future edit must not silently unregister the day files.
"""
import datetime as dt
import json
import os
import re
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'feed_gate'))
import build_lineups_day as B  # noqa: E402
import build_match_details as D  # noqa: E402
import make_state as M  # noqa: E402
import validate_feeds as V  # noqa: E402

IDX_STAMP = '2026-12-07T08:00:00Z'
NOW = dt.datetime(2026, 12, 7, 9, 0, tzinfo=dt.timezone.utc)


def side(n):
    return {'team_id': n, 'team_name_latin': 'T%d' % n, 'formation': '4-4-2',
            'starters': [{'player_id': i, 'name_latin': 'P%d' % i, 'source_url': 'x', 'photo': 'u'} for i in range(11)],
            'bench': [], 'coach': {'name_latin': 'C', 'source_url': 'x'}}


class Repo:
    def __enter__(self):
        self.d = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.d, 'lineups'))
        fn = 'lineups/m1.json'
        json.dump({'lineup_source': 's', 'source_url': 'u', 'read_at_utc': 'r', 'fotmob_match_id': '1',
                   'home': side(1), 'away': side(2)}, open(os.path.join(self.d, fn), 'w'))
        json.dump({'updated_at': IDX_STAMP, 'matches': {
            '2026-12-07|10:00|a|b': {'file': fn, 'lineup_type': 'standard'},
            '2026-12-07|12:00|c|d': {'file': None, 'lineup_type': 'predicted'},
            '2026-12-08|12:00|e|f': {'file': None, 'lineup_type': None},
            '2026-12-09|12:00|g|h': {'file': None, 'lineup_type': 'standard', 'note': 'carries no starters'},
            '2026-12-07|09:00|old|key': {'file': None, 'lineup_type': 'standard'},   # dead: the feed dropped it
        }}, open(os.path.join(self.d, 'lineups_index.json'), 'w'))
        keys = ['2026-12-07|10:00|a|b', '2026-12-07|12:00|c|d', '2026-12-08|12:00|e|f', '2026-12-09|12:00|g|h',
                '2026-12-07|15:00|n|o']
        json.dump({'matches': [{'match_key': k} for k in keys]}, open(os.path.join(self.d, 'match_center.json'), 'w'))
        json.dump({'fixtures': [{'match_key': '2026-12-07|12:00|c|d', 'checked_at': 'c',
                                 'home': {'team_name_ar': 'x', 'status': 'predicted', 'formation': '4-4-2',
                                          'starters': [{'player_id': 1, 'name_ar': 'ا'}], 'first_seen_utc': 'f'},
                                 'away': {'team_name_ar': 'y', 'starters': []}}]},
                  open(os.path.join(self.d, 'expected_lineups.json'), 'w'))
        return self

    def __exit__(self, *a):
        shutil.rmtree(self.d)


def build_window(repo, today='2026-12-07'):
    return B.write_window(today, 7, root=repo.d)


class BuilderTest(unittest.TestCase):
    def setUp(self):
        self._root = B.ROOT

    def test_window_is_seven_files_and_empty_days_are_files(self):
        with Repo() as r:
            B.ROOT = r.d
            try:
                build_window(r)
            finally:
                B.ROOT = self._root
            names = sorted(n for n in os.listdir(r.d) if n.startswith('lineups_2'))
            self.assertEqual(names, ['lineups_2026120%d.json' % d for d in range(7, 10)] + ['lineups_20261210.json',
                             'lineups_20261211.json', 'lineups_20261212.json', 'lineups_20261213.json'])
            quiet = json.load(open(os.path.join(r.d, 'lineups_20261211.json')))
            self.assertEqual(quiet['counts'], {'matches': 0})
            self.assertEqual(quiet['matches'], {})

    def test_state_is_explicit_and_only_standard_carries_a_lineup(self):
        with Repo() as r:
            B.ROOT = r.d
            try:
                doc = B.build('2026-12-07')
            finally:
                B.ROOT = self._root
            st = {v['state']: v for v in doc['matches'].values()}
            self.assertIsNone(st['predicted']['lineup'])
            p = st['predicted']['predicted']
            self.assertEqual((p['checked_at'], p['first_seen_utc'], p['source']), ('c', 'f', '365scores'))
            self.assertEqual(p['home']['status_label_ar'], 'متوقعة')
            self.assertEqual(len(p['home']['starters']), 1)
            self.assertEqual(len(st['standard']['lineup']['home']['starters']), 11)
            self.assertNotIn('source_url', st['standard']['lineup']['home']['starters'][0])
            self.assertEqual(doc['counts'], {'matches': 3, 'standard': 1, 'predicted': 1, 'not_indexed': 1})
            self.assertEqual(doc['dropped_index_keys'], 1)
            self.assertNotIn('2026-12-07|09:00|old|key', doc['matches'])
            self.assertEqual(doc['index_updated_at'], IDX_STAMP)

    def test_standard_without_a_file_is_not_an_xi(self):
        with Repo() as r:
            doc = B.build('2026-12-09', root=r.d)
            (v,) = doc['matches'].values()
            self.assertEqual((v['state'], v['lineup']), ('no_starters', None))

    def test_predicted_without_a_source_row_is_not_called_predicted(self):
        with Repo() as r:
            os.remove(os.path.join(r.d, 'expected_lineups.json'))
            doc = B.build('2026-12-07', root=r.d)
            self.assertEqual(doc['counts'].get('predicted_not_carried'), 1)
            self.assertNotIn('predicted', doc['counts'])

    def test_closed_and_unindexed_are_stated(self):
        with Repo() as r:
            fp = os.path.join(r.d, 'match_center.json')
            feed = json.load(open(fp))
            for m in feed['matches']:
                if m['match_key'] == '2026-12-08|12:00|e|f':
                    m['status'] = 'Postponed'
            json.dump(feed, open(fp, 'w'))
            self.assertEqual(B.build('2026-12-08', root=r.d)['counts'], {'matches': 1, 'postponed': 1})
            doc = B.build('2026-12-07', root=r.d)
            self.assertEqual(doc['matches']['2026-12-07|15:00|n|o']['state'], 'not_indexed')

    def test_an_unchanged_rebuild_does_not_rewrite(self):
        with Repo() as r:
            B.ROOT = r.d
            try:
                self.assertEqual(len(build_window(r)), 7)
                self.assertEqual(build_window(r), [])
            finally:
                B.ROOT = self._root


class GateTest(unittest.TestCase):
    def build(self, r):
        old = B.ROOT
        B.ROOT = r.d
        try:
            build_window(r)
        finally:
            B.ROOT = old

    def checks(self, r):
        res = V.check_lineup_shards(r.d, NOW)
        return {e['check']: e['count'] for e in res['errors']}

    def test_a_fresh_window_is_clean(self):
        with Repo() as r:
            self.build(r)
            self.assertEqual(self.checks(r), {})

    def test_a_shard_built_from_an_older_index_fails(self):
        with Repo() as r:
            self.build(r)
            idx = json.load(open(os.path.join(r.d, 'lineups_index.json')))
            idx['updated_at'] = '2026-12-07T08:30:00Z'
            json.dump(idx, open(os.path.join(r.d, 'lineups_index.json'), 'w'))
            self.assertEqual(self.checks(r), {'shard_behind_index': 7})

    def test_a_missing_day_fails(self):
        with Repo() as r:
            self.build(r)
            os.remove(os.path.join(r.d, 'lineups_20261213.json'))
            self.assertEqual(self.checks(r), {'shard_window_missing': 1})

    def test_an_empty_lineup_that_claims_standard_fails(self):
        with Repo() as r:
            self.build(r)
            p = os.path.join(r.d, 'lineups_20261207.json')
            doc = json.load(open(p))
            for v in doc['matches'].values():
                if v['state'] == 'standard':
                    v['lineup'] = {'home': [], 'away': []}
            json.dump(doc, open(p, 'w'))
            self.assertEqual(self.checks(r), {'shard_state': 1})

    def test_a_lineup_on_a_predicted_match_fails(self):
        with Repo() as r:
            self.build(r)
            p = os.path.join(r.d, 'lineups_20261207.json')
            doc = json.load(open(p))
            for v in doc['matches'].values():
                if v['state'] == 'predicted':
                    v['lineup'] = {'home': {'x': 1}, 'away': {'x': 1}}
            json.dump(doc, open(p, 'w'))
            self.assertEqual(self.checks(r), {'shard_state': 1})

    def test_predicted_that_lost_its_xi_fails(self):
        with Repo() as r:
            self.build(r)
            p = os.path.join(r.d, 'lineups_20261207.json')
            doc = json.load(open(p))
            for v in doc['matches'].values():
                if v['state'] == 'predicted':
                    v.pop('predicted')
            json.dump(doc, open(p, 'w'))
            self.assertEqual(self.checks(r), {'shard_state': 1})

    def test_a_key_the_feed_dropped_fails(self):
        with Repo() as r:
            self.build(r)
            fp = os.path.join(r.d, 'match_center.json')
            feed = json.load(open(fp))
            feed['matches'] = [m for m in feed['matches'] if m['match_key'] != '2026-12-07|15:00|n|o']
            json.dump(feed, open(fp, 'w'))
            self.assertEqual(self.checks(r), {'shard_dead_key': 1})

    def test_past_shards_are_not_checked(self):
        with Repo() as r:
            self.build(r)
            json.dump({'schema': 'lineups-day/1', 'date': '2026-12-01', 'index_updated_at': '2020-01-01T00:00:00Z',
                       'counts': {'matches': 0}, 'matches': {}}, open(os.path.join(r.d, 'lineups_20261201.json'), 'w'))
            self.assertEqual(self.checks(r), {})


class OwnershipTest(unittest.TestCase):
    def test_a_365_entry_is_owned_and_a_fotmob_refresh_leaves_it(self):
        self.assertTrue(D.is_owned({'lineup_type': 'predicted', 'source': '365scores'}))
        self.assertFalse(D.is_owned({'lineup_type': 'standard', 'file': 'lineups/x.json'}))
        self.assertFalse(D.is_owned(None))

    def test_an_announced_sheet_replaces_a_prediction_and_nothing_else(self):
        # Owner 2026-12-08 (parent): this used to grep build_match_details.py for a line of source. A grep breaks
        # whenever anyone reformats the file and never tested the rule it named - it went red on e1c5ae2c, a change
        # that kept the rule and reworded it. The rule, tested as behaviour: an entry the 365 lane owns is kept
        # unless it is only a prediction and this run can see an announced sheet for the same match.
        predicted = {'lineup_type': 'predicted', 'source': '365scores', 'checked_at': '2026-12-07T15:08:00Z'}
        announced = {'lineup_type': 'standard', 'file': 'lineups/x.json', 'source': '365scores'}
        k = '2026-12-07|17:30|venezia|sassuolo'
        # a FotMob cycle that carries no announced sheet leaves the owner's entry exactly as it is
        self.assertFalse(D.replaces_owned(predicted, k, {}))
        self.assertFalse(D.replaces_owned(announced, k, {}))
        # an announced sheet this run can see replaces a prediction: the Venezia-Sassuolo row, 2026-12-07 17:30
        self.assertTrue(D.replaces_owned(predicted, k, {k}))
        # a standard entry the 365 lane wrote is never replaced, sheet or no sheet
        self.assertFalse(D.replaces_owned(announced, k, {k}))
        # an entry nobody owns is not a replacement decision at all
        self.assertFalse(D.replaces_owned(None, k, {k}))
        self.assertFalse(D.replaces_owned({'lineup_type': 'standard'}, k, {k}))


class NoRestampTest(unittest.TestCase):
    """A rebuild that changed nothing must not rewrite the shard.

    Owner 2026-12-07 (parent): the 15-minute lane rebuilds today and tomorrow every quarter of an hour, so a no-op
    that still rewrites the file is a diff every fifteen minutes with nothing in it. same_content() stripped
    updated_at and generated_at but not updated - the third name the marker carries - so the check always said the
    content had moved. This runs the real writer twice and proves the second run writes nothing and leaves the
    bytes alone.
    """

    def test_a_second_identical_run_writes_no_shard_and_changes_no_byte(self):
        with Repo() as r:
            first = B.write_window('2026-12-07', 7, root=r.d)
            self.assertEqual(len(first), 7, 'the first run has to write the shards')
            before = {n: open(os.path.join(r.d, n), 'rb').read()
                      for n in os.listdir(r.d) if n.startswith('lineups_2')}
            second = B.write_window('2026-12-07', 7, root=r.d)
            self.assertEqual(second, [], 'a run that changed nothing rewrote the shards: %s' % second)
            after = {n: open(os.path.join(r.d, n), 'rb').read()
                     for n in os.listdir(r.d) if n.startswith('lineups_2')}
            self.assertEqual(before, after, 'the shard bytes moved without a content change')

    def test_a_real_change_still_rewrites_the_shard(self):
        with Repo() as r:
            B.write_window('2026-12-07', 7, root=r.d)
            idx = json.load(open(os.path.join(r.d, 'lineups_index.json'), encoding='utf-8'))
            idx['matches']['2026-12-07|12:00|c|d'] = {'file': None, 'lineup_type': 'unavailable'}
            json.dump(idx, open(os.path.join(r.d, 'lineups_index.json'), 'w', encoding='utf-8'))
            changed = B.write_window('2026-12-07', 7, root=r.d)
            self.assertTrue(any(n.endswith('20261207.json') for n in changed),
                            'a real change did not reach the shard: %s' % changed)


class MakeStateTest(unittest.TestCase):
    def test_day_files_are_registered_by_pattern(self):
        src = open(os.path.join(ROOT, 'scripts', 'make_state.py')).read()
        self.assertRegex(src, r'lineups_\\d\{8\}')
        with tempfile.TemporaryDirectory() as d:
            doc = {'updated_at': 'x', 'matches': {'a': {}, 'b': {}}}
            json.dump(doc, open(os.path.join(d, 'lineups_20261207.json'), 'w'))
            old = M.ROOT
            M.ROOT = d
            try:
                e = M.entry('lineups_20261207.json', {})
            finally:
                M.ROOT = old
            self.assertEqual(e['rows'], 2)
            self.assertEqual(e['group'], 'main')


if __name__ == '__main__':
    unittest.main()


class PostponedRowLandsInItsOwnDay(unittest.TestCase):
    """Owner 2026-12-07 (parent): a postponed fixture is keyed postponed|ys:HOME|ys:AWAY, which names no date, so
    the shard has to be chosen from the row's own date. Read off the key, that fixture sat in no shard at all and
    the gate reported its old key as dead."""

    def test_the_postponed_key_lands_in_the_shard_of_its_date(self):
        with Repo() as r:
            centre = json.load(open(os.path.join(r.d, 'match_center.json')))
            centre['matches'].append({'match_key': 'postponed|ys:7866|ys:207873', 'date': '2026-12-08',
                                      'status': 'postponed', 'kickoff_time_unknown': True})
            json.dump(centre, open(os.path.join(r.d, 'match_center.json'), 'w'))
            doc = B.build('2026-12-08', photos=False, root=r.d)
            self.assertIn('postponed|ys:7866|ys:207873', doc['matches'])
            self.assertEqual(doc['matches']['postponed|ys:7866|ys:207873']['state'], 'postponed')
            other = B.build('2026-12-07', photos=False, root=r.d)
            self.assertNotIn('postponed|ys:7866|ys:207873', other['matches'])
