"""The correction path for a team id the canon got wrong, run over small documents.

Owner 2026-12-07 06:46Z: "an evidence-backed binding has to move the centre row's id and the stats row's key in
the same change, or it is not a fix... where the existing key names a different club it is a correction rather
than a fill. If any of the three cannot be established, the null stays."

So these tests are about the refusals as much as the write: a canon the entry did not name, a stats row that
already moved, a kickoff that does not match, and a second run that must change nothing.
"""
import copy
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))

import apply_team_id_correction as fix  # noqa: E402

CORR = {
    'patch': 'test.caf_hilal',
    'match_key': '2026-11-29|19:00|ys:102769|ys:164919',
    'kickoff_utc': '2026-11-29T19:00:00Z',
    'side': 'home',
    'team_id': 102769,
    'canon_from': '2026-11-29T19:00:00|ys:2529|ys:164919',
    'canon_to': '2026-11-29T19:00:00|ys:102769|ys:164919',
    'stats_from': '2026-11-29|19:00|ys:2529|ys:164919',
    'stats_to': '2026-11-29|19:00|ys:102769|ys:164919',
    'source_url': 'https://www.ysscores.com/ar/team/102769/Al-Hilal-Club-(Omdurman)',
    'note': 'correction: the canon named the Saudi club',
}


def channels_doc():
    return {'matches': [{'match_key': CORR['stats_from'], 'canon': CORR['canon_from'],
                         'legacy_keys': [CORR['match_key']]}]}


def centre_doc():
    return {'matches': [{'match_key': CORR['match_key'], 'kickoff_utc': CORR['kickoff_utc'],
                         'home_team_id': None, 'home_team_id_source': 'canon ys:2529',
                         'away_team_id': 164919, 'canon': CORR['canon_from'],
                         'home_team_id_refused': 'match_key names ys:102769, canon names ys:2529'}]}


def stats_doc():
    return {'matches': [{'match_key': CORR['stats_from'], 'kickoff_utc': CORR['kickoff_utc'],
                         'rekeyed_from': ['2026-11-29|19:00|al-hilal|horoya']}],
            'key_map': {}}


class CentreTest(unittest.TestCase):
    def test_binds_the_id_and_drops_the_refusal(self):
        doc = centre_doc()
        status, _ = fix.apply_to_centre(doc, CORR)
        row = doc['matches'][0]
        self.assertEqual(status, 'ok')
        self.assertEqual(row['home_team_id'], 102769)
        self.assertNotIn('home_team_id_refused', row)
        self.assertIn('ys:102769', row['home_team_id_source'])
        self.assertIn('Al-Hilal-Club-(Omdurman)', row['home_team_id_source'])
        self.assertEqual(row['canon'], CORR['canon_to'])
        self.assertEqual(row['away_team_id'], 164919)

    def test_refuses_a_canon_the_entry_does_not_name(self):
        doc = centre_doc()
        doc['matches'][0]['canon'] = '2026-11-29T19:00:00|ys:157194|ys:164919'
        status, msg = fix.apply_to_centre(doc, CORR)
        self.assertEqual(status, 'refused')
        self.assertIn('157194', msg)
        self.assertIsNone(doc['matches'][0]['home_team_id'])

    def test_refuses_to_overwrite_a_different_id(self):
        doc = centre_doc()
        doc['matches'][0]['home_team_id'] = 2529
        status, _ = fix.apply_to_centre(doc, CORR)
        self.assertEqual(status, 'refused')

    def test_keeps_the_rows_own_kickoff_form(self):
        # The correction is about the ids, so a row keeps the kickoff form it already had. Every writer now spells
        # that form the same way (match_identity.canon_time, 2026-12-08); this pins that the applier still passes
        # through whatever form it is handed rather than rewriting the row's time.
        doc = centre_doc()
        doc['matches'][0]['canon'] = CORR['canon_from'].replace('19:00:00', '19:00:00Z')
        self.assertEqual(fix.apply_to_centre(doc, CORR)[0], 'ok')
        self.assertEqual(doc['matches'][0]['canon'], CORR['canon_to'].replace('19:00:00', '19:00:00Z'))

    def test_second_run_is_a_no_op(self):
        doc = centre_doc()
        fix.apply_to_centre(doc, CORR)
        status, _ = fix.apply_to_centre(doc, CORR)
        self.assertEqual(status, 'already')


class IdMoveAndKeyMoveTest(unittest.TestCase):
    def test_id_from_moves_a_wrong_id(self):
        doc = centre_doc()
        doc['matches'][0]['home_team_id'] = 2529
        c = dict(CORR)
        c['id_from'] = 2529
        self.assertEqual(fix.apply_to_centre(doc, c)[0], 'ok')
        self.assertEqual(doc['matches'][0]['home_team_id'], 102769)

    def test_id_from_refuses_when_the_row_carries_another_id(self):
        doc = centre_doc()
        doc['matches'][0]['home_team_id'] = 1111
        c = dict(CORR)
        c['id_from'] = 2529
        self.assertEqual(fix.apply_to_centre(doc, c)[0], 'refused')
        self.assertEqual(doc['matches'][0]['home_team_id'], 1111)

    def test_key_to_moves_the_row_key_and_keeps_the_old_one(self):
        doc = centre_doc()
        old = '2026-11-29|19:00|ys:101714|ys:164919'
        doc['matches'][0]['match_key'] = old
        c = dict(CORR)
        c['match_key'] = old
        c['key_to'] = '2026-11-29|19:00|ys:102769|ys:164919'
        self.assertEqual(fix.apply_to_centre(doc, c)[0], 'ok')
        self.assertEqual(doc['matches'][0]['match_key'], c['key_to'])
        self.assertIn(old, doc['matches'][0]['legacy_keys'])

    def test_key_to_refuses_when_the_row_is_not_on_the_key_the_entry_names(self):
        doc = centre_doc()
        doc['matches'][0]['match_key'] = '2026-11-29|19:00|ys:777|ys:164919'
        c = dict(CORR)
        c['match_key'] = '2026-11-29|19:00|ys:101714|ys:164919'
        c['key_to'] = '2026-11-29|19:00|ys:102769|ys:164919'
        self.assertEqual(fix.apply_to_centre(doc, c)[0], 'refused')


class ChannelsTest(unittest.TestCase):
    def test_moves_the_canon_and_records_the_source(self):
        doc = channels_doc()
        status, _ = fix.apply_to_channels(doc, CORR)
        row = doc['matches'][0]
        self.assertEqual(status, 'ok')
        self.assertEqual(row['canon'], CORR['canon_to'])
        self.assertEqual(row['canon_source'], CORR['source_url'])
        self.assertEqual(row['match_key'], CORR['stats_from'])

    def test_second_run_is_a_no_op(self):
        doc = channels_doc()
        fix.apply_to_channels(doc, CORR)
        self.assertEqual(fix.apply_to_channels(doc, CORR)[0], 'already')

    def test_refuses_when_the_row_is_gone(self):
        status, _ = fix.apply_to_channels({'matches': []}, CORR)
        self.assertEqual(status, 'refused')


class StatsTest(unittest.TestCase):
    def test_rekeys_and_keeps_the_retired_key(self):
        doc = stats_doc()
        status, _ = fix.apply_to_stats(doc, CORR)
        row = doc['matches'][0]
        self.assertEqual(status, 'ok')
        self.assertEqual(row['match_key'], CORR['stats_to'])
        self.assertIn(CORR['stats_from'], row['rekeyed_from'])
        self.assertIn('2026-11-29|19:00|al-hilal|horoya', row['rekeyed_from'])
        self.assertEqual(doc['key_map'][CORR['stats_from']], CORR['stats_to'])

    def test_refuses_a_kickoff_mismatch(self):
        doc = stats_doc()
        doc['matches'][0]['kickoff_utc'] = '2026-11-29T21:00:00Z'
        self.assertEqual(fix.apply_to_stats(doc, CORR)[0], 'refused')

    def test_refuses_when_a_row_already_carries_the_new_key(self):
        doc = stats_doc()
        doc['matches'].append({'match_key': CORR['stats_to'], 'kickoff_utc': CORR['kickoff_utc']})
        self.assertEqual(fix.apply_to_stats(doc, CORR)[0], 'refused')

    def test_a_missing_stats_row_is_a_skip_not_a_refusal(self):
        # a fixture with no stats row at all is the ordinary case for a match nobody covered; it must not stop
        # the id from being bound on the centre row.
        self.assertEqual(fix.apply_to_stats({'matches': [], 'key_map': {}}, CORR)[0], 'skip')


class FillAndMultiSideTest(unittest.TestCase):
    def fill_doc(self, canon_side='ys:102769'):
        return {'matches': [{'match_key': CORR['match_key'], 'kickoff_utc': CORR['kickoff_utc'],
                             'home_team_id': None, 'away_team_id': 164919,
                             'canon': '2026-11-29T19:00:00Z|%s|ys:164919' % canon_side}]}

    def test_a_fill_needs_no_canon_from(self):
        c = {k: v for k, v in CORR.items() if k not in ('canon_from',)}
        doc = self.fill_doc()
        self.assertEqual(fix.apply_to_centre(doc, c)[0], 'ok')
        self.assertEqual(doc['matches'][0]['home_team_id'], 102769)

    def test_a_fill_refuses_a_canon_that_names_another_club(self):
        c = {k: v for k, v in CORR.items() if k not in ('canon_from',)}
        self.assertEqual(fix.apply_to_centre(self.fill_doc('ys:2529'), c)[0], 'refused')

    def test_both_sides_in_one_entry(self):
        c = dict(CORR)
        c.pop('side'), c.pop('team_id')
        c['sides'] = [{'side': 'home', 'team_id': 102769}, {'side': 'away', 'team_id': 164919}]
        doc = {'matches': [{'match_key': CORR['match_key'], 'kickoff_utc': CORR['kickoff_utc'],
                            'home_team_id': None, 'away_team_id': None,
                            'canon': '2026-11-29T19:00:00Z|ys:2529|ys:164919'}]}
        self.assertEqual(fix.apply_to_centre(doc, c)[0], 'ok')
        self.assertEqual(doc['matches'][0]['away_team_id'], 164919)


class WholePatchTest(unittest.TestCase):
    def test_the_three_files_move_together_and_only_once(self):
        docs = {'channels': channels_doc(), 'centre': centre_doc(), 'stats': stats_doc()}
        before = copy.deepcopy(docs)
        for name, fn in (('channels', fix.apply_to_channels), ('centre', fix.apply_to_centre),
                         ('stats', fix.apply_to_stats)):
            self.assertEqual(fn(docs[name], CORR)[0], 'ok', name)
        self.assertEqual(docs['centre']['matches'][0]['home_team_id'], 102769)
        self.assertEqual(docs['centre']['matches'][0]['canon'], docs['channels']['matches'][0]['canon'])
        self.assertEqual(docs['stats']['matches'][0]['match_key'], CORR['stats_to'])
        self.assertNotEqual(before['centre'], docs['centre'])
        for name, fn in (('channels', fix.apply_to_channels), ('centre', fix.apply_to_centre),
                         ('stats', fix.apply_to_stats)):
            self.assertEqual(fn(docs[name], CORR)[0], 'already', name)

    def test_a_refused_entry_is_rolled_back_and_the_next_one_still_runs(self):
        docs = {'channels': channels_doc(), 'centre': centre_doc(), 'stats': stats_doc()}
        bad = dict(CORR)
        bad['patch'] = 'test.bad'
        bad['team_id'] = 999999          # the canon does not name it, so the centre refuses
        status, _ = fix.apply_entry(docs, bad)
        self.assertEqual(status, 'refused')
        self.assertIsNone(docs['centre']['matches'][0]['home_team_id'])
        self.assertEqual(docs['stats']['matches'][0]['match_key'], CORR['stats_from'])
        self.assertEqual(docs['channels']['matches'][0]['canon'], CORR['canon_from'])
        self.assertEqual(fix.apply_entry(docs, CORR)[0], 'ok')
        self.assertEqual(docs['centre']['matches'][0]['home_team_id'], 102769)


class AbortTest(unittest.TestCase):
    """Owner 2026-12-07 07:15Z: three refusals in 36 is drift, thirty-six is a bad file or a changed schema, and
    the second must not be reported as the first. So a run over the threshold writes nothing at all."""

    def setUp(self):
        import shutil
        import tempfile
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.addCleanup(shutil.rmtree, self.root)
        fix.dump(os.path.join(self.root, 'match_channels.json'), channels_doc())
        fix.dump(os.path.join(self.root, 'match_center.json'), centre_doc())
        fix.dump(os.path.join(self.root, 'match_stats.json'), stats_doc())
        self.orig = fix.CORRECTIONS
        self.addCleanup(setattr, fix, 'CORRECTIONS', self.orig)

    def run_entries(self, entries):
        path = os.path.join(self.root, 'corrections.json')
        fix.dump(path, {'corrections': entries})
        fix.CORRECTIONS = path
        return fix.main(['--root', self.root, '--write'])

    def bad(self, n):
        out = []
        for i in range(n):
            c = dict(CORR)
            c['patch'] = 'bad%d' % i
            c['team_id'] = 999990 + i
            out.append(c)
        return out

    def test_more_than_three_refusals_aborts_and_writes_nothing(self):
        self.assertEqual(self.run_entries(self.bad(4)), 2)
        centre = fix.load(os.path.join(self.root, 'match_center.json'))
        self.assertIsNone(centre['matches'][0]['home_team_id'])
        stats = fix.load(os.path.join(self.root, 'match_stats.json'))
        self.assertEqual(stats['matches'][0]['match_key'], CORR['stats_from'])

    def test_three_refusals_do_not_stop_the_good_entries(self):
        self.assertEqual(self.run_entries(self.bad(3) + [CORR]), 0)
        centre = fix.load(os.path.join(self.root, 'match_center.json'))
        self.assertEqual(centre['matches'][0]['home_team_id'], 102769)


if __name__ == '__main__':
    unittest.main()
