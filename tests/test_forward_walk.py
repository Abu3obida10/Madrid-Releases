#!/usr/bin/env python3
"""Tests for scripts/forward_walk.py. No network: the site is faked with canned pages."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import workflow_steps as W  # noqa: E402

import forward_walk as fw


class FakeSite(fw.Site):
    def __init__(self, searches=None, rows=None, titles=None, comps=None):
        super().__init__(pause=0.0)
        self._searches = searches or {}
        self._rows = rows or {}
        self._titles = titles or {}
        self._comps = comps or {}

    def search(self, name):
        return self._searches.get(name, [])

    def team_rows(self, tid):
        return self._rows.get(tid, [])

    def team_title(self, tid):
        return self._titles.get(tid)

    def match_competition(self, match_id):
        return self._comps.get(match_id)


def row(mid, home, hid, away, aid, date='الأحد 20-12-2026'):
    return dict(match_id=mid, date_heading=date, home=home, away=away, home_id=hid, away_id=aid, status='0')


class TestDoubledQualifier(unittest.TestCase):
    """The layer is append-only, so a doubled name written once would stay in it forever."""

    def test_a_stale_row_is_published_with_one_qualifier(self):
        rows = [{'match_key': 'k', 'home_ar': 'الحسين العراقي العراقي', 'away_ar': 'المصافي'}]
        self.assertEqual(fw.repair_layer_names(rows), 1)
        self.assertEqual((rows[0]['home_ar'], rows[0]['away_ar']), ('الحسين العراقي', 'المصافي'))

    def test_a_real_repeated_word_is_left_alone(self):
        rows = [{'home_ar': 'دبليو دبليو كي أرينا', 'away_ar': 'بي بي سي عربي'}]
        self.assertEqual(fw.repair_layer_names(rows), 0)
        self.assertEqual((rows[0]['home_ar'], rows[0]['away_ar']), ('دبليو دبليو كي أرينا', 'بي بي سي عربي'))


class TestKeys(unittest.TestCase):
    def test_build_key_shape(self):
        self.assertEqual(fw.build_key('2026-12-20', '2026-12-20T20:00:00Z', '10260', '9826'),
                         '2026-12-20|20:00|ys:10260|ys:9826')

    def test_no_time_is_keyed_with_NA(self):
        # Owner 2026-12-09 (parent): a fixture whose kickoff the organiser has not announced is still a fixture.
        # match_center publishes date|NA|... and match_channels already carries 14 such rows; raising here made the
        # shape unrepresentable on this lane.
        self.assertEqual(fw.build_key('2026-12-10', None, '101752', '101745'),
                         '2026-12-10|NA|ys:101752|ys:101745')

    def test_a_row_with_neither_date_nor_time_has_no_key(self):
        with self.assertRaises(ValueError):
            fw.build_key('', None, '10260', '9826')


class TestMerge(unittest.TestCase):
    def test_append_only_never_rewrites(self):
        existing = [dict(match_key='a', kickoff_utc='1'), dict(match_key='b', kickoff_utc='2')]
        new = [dict(match_key='b', kickoff_utc='CHANGED'), dict(match_key='c', kickoff_utc='3')]
        refused = []
        out, appended, skipped = fw.merge_append_only(existing, new, refused)
        self.assertEqual([r['match_key'] for r in out], ['a', 'b', 'c'])
        self.assertEqual(out[1]['kickoff_utc'], '2', 'an existing row must not be rewritten')
        self.assertEqual([r['match_key'] for r in appended], ['c'])
        self.assertEqual([r['match_key'] for r in skipped], ['b'])
        self.assertEqual(refused, [])

    def test_row_without_key_is_refused_not_dropped(self):
        refused = []
        out, appended, _ = fw.merge_append_only([], [dict(kickoff_utc='1')], refused)
        self.assertEqual(out, [])
        self.assertEqual(len(refused), 1)
        self.assertIn('no key', refused[0]['reason'])


class TestNames(unittest.TestCase):
    def test_short_and_full_agree(self):
        self.assertTrue(fw.name_matches('ريال مدريد', 'ريال مدريد')[0])
        self.assertTrue(fw.name_matches('اتحاد بن قردان', 'اتحادبنقردان')[0])
        self.assertTrue(fw.name_matches('لوزان', 'ستاد لوزان')[0], 'a longer club title contains the short name')
        self.assertFalse(fw.name_matches('الشباب', 'النصر')[0])

    def test_hamza_and_ta_marbuta(self):
        self.assertTrue(fw.name_matches('الطائي', 'الطايي')[0])
        self.assertTrue(fw.name_matches('النجمة', 'النجمه')[0])


class TestCompetition(unittest.TestCase):
    def test_wording_variants_agree(self):
        self.assertTrue(fw.competition_agrees('الدوري السويسري', 'دوري السوبر السويسري')[0])
        self.assertTrue(fw.competition_agrees('الدوري الإنجليزي', 'الدوري الإنجليزي الممتاز')[0])

    def test_different_leagues_disagree(self):
        self.assertFalse(fw.competition_agrees('الدوري الكويتي', 'الدوري السعودي')[0])
        self.assertFalse(fw.competition_agrees('الدوري المصري', 'الدوري الإماراتي')[0])


class TestParseRows(unittest.TestCase):
    HTML = ('<div class="mb-row-shell"> <span class="date">الأحد 20-12-2026</span>'
            '<a        href="https://www.ysscores.com/ar/match/5795558/Crystal-Palace-vs-Manchester-United" '
            'title="الجولة" home_name="كريستال بالاس" away_name="مان يونايتد" '
            'home_link="https://www.ysscores.com/ar/team/9826/Crystal-Palace" '
            'away_link="https://www.ysscores.com/ar/team/10260/Manchester-United" data-status="0">')

    def test_reads_ids_and_date(self):
        rows = fw.parse_rows(self.HTML)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['home_id'], '9826')
        self.assertEqual(rows[0]['away_id'], '10260')
        self.assertEqual(rows[0]['date_heading'], 'الأحد 20-12-2026')


class TestCandidates(unittest.TestCase):
    def test_not_claimable_time_is_not_carried(self):
        payload = dict(generated_at='2026-12-07T08:00:00Z', matches=[
            dict(date_cairo='2026-12-08', home='أ', away='ب', comp='دوري', kickoff_utc='2026-12-08T20:00:00Z',
                 kickoff_state='corroborated'),
            dict(date_cairo='2026-12-08', home='ج', away='د', comp='دوري', kickoff_utc='2026-12-08T21:00:00Z',
                 kickoff_state='not_claimable')])
        cands = fw.candidates_from_kickoff_map(payload)
        self.assertEqual(len(cands), 2)
        self.assertEqual(cands[0].kickoff_utc, '2026-12-08T20:00:00Z')
        self.assertIsNone(cands[1].kickoff_utc, 'a time the map does not claim must not be carried')
        self.assertEqual(cands[1].kickoff_state, 'time_unread')

    def test_rows_count_field_is_not_mistaken_for_rows(self):
        payload = dict(rows=137, matches=[dict(date_cairo='2026-12-08', home='أ', away='ب', comp='دوري',
                                               kickoff_utc='2026-12-08T20:00:00Z', kickoff_state='single_source')])
        self.assertEqual(len(fw.candidates_from_kickoff_map(payload)), 1)


class TestGate(unittest.TestCase):
    def site(self, **over):
        base = dict(
            searches={'كريستال بالاس': [dict(id='9826', title='كريستال بالاس', short='كريستال بالاس')],
                      'مان يونايتد': [dict(id='10260', title='مانشستر يونايتد', short='مان يونايتد')]},
            rows={'9826': [row('5795558', 'كريستال بالاس', '9826', 'مان يونايتد', '10260')],
                  '10260': [row('5795558', 'كريستال بالاس', '9826', 'مان يونايتد', '10260')]},
            titles={'9826': 'كريستال بالاس', '10260': 'مانشستر يونايتد'},
            comps={'5795558': dict(id='6811', slug='Premier-League', title_ar='الدوري الإنجليزي الممتاز')})
        base.update(over)
        return FakeSite(**base)

    def cand(self, **over):
        d = dict(date='2026-12-20', home_ar='كريستال بالاس', away_ar='مان يونايتد',
                 competition_ar='الدوري الإنجليزي', kickoff_utc='2026-12-20T20:00:00Z',
                 kickoff_state='feed', source=dict(feed='kickoff_map'))
        d.update(over)
        return fw.Candidate(**d)

    def test_happy_path_binds_short_name_through_search(self):
        out, reason = fw.resolve_fixture(self.site(), self.cand())
        self.assertIsNone(reason)
        self.assertEqual(out['match_key'], '2026-12-20|20:00|ys:9826|ys:10260')
        self.assertEqual(out['source']['resolution']['away'], 'search')

    def test_two_pairs_is_a_refusal_not_a_pick(self):
        site = self.site(
            searches={'كريستال بالاس': [dict(id='9826', title='كريستال بالاس', short='كريستال بالاس')],
                      'مان يونايتد': [dict(id='10260', title='مانشستر يونايتد', short='مان يونايتد'),
                                      dict(id='99999', title='مان يونايتد آخر', short='مان يونايتد')]},
            rows={'9826': [row('1', 'كريستال بالاس', '9826', 'مان يونايتد', '10260'),
                           row('2', 'كريستال بالاس', '9826', 'مان يونايتد', '99999')]},
            titles={'9826': 'كريستال بالاس', '10260': 'مانشستر يونايتد', '99999': 'مان يونايتد آخر'},
            comps={'1': dict(id='6811', slug='Premier-League', title_ar='الدوري الإنجليزي الممتاز'),
                   '2': dict(id='6811', slug='Premier-League', title_ar='الدوري الإنجليزي الممتاز')})
        out, reason = fw.resolve_fixture(site, self.cand())
        self.assertIsNone(out)
        self.assertIn('two different verified pairs', reason)

    def test_competition_disagreement_is_refused(self):
        site = self.site(comps={'5795558': dict(id='1', slug='Kuwait-League', title_ar='الدوري الكويتي')})
        out, reason = fw.resolve_fixture(site, self.cand())
        self.assertIsNone(out)
        self.assertIn('no match row', reason)

    def test_no_time_is_keyed_with_the_NA_state_not_refused(self):
        # Owner 2026-12-09 (parent): the lane writes the row instead of declining it, in the vocabulary the served
        # files and the app already use - the 14 NA rows in match_center carry exactly these three fields.
        out, reason = fw.resolve_fixture(self.site(), self.cand(kickoff_utc=None))
        self.assertIsNone(reason)
        self.assertEqual(out['match_key'], '2026-12-20|NA|ys:9826|ys:10260')
        self.assertIsNone(out['kickoff_utc'])
        self.assertTrue(out['kickoff_time_unknown'])
        self.assertEqual(out['kickoff_state'], 'not_announced')
        self.assertTrue(str(out['kickoff_reason_ar']).strip())

    def test_an_NA_row_does_not_duplicate_a_fixture_the_file_already_keys(self):
        existing = [{'match_key': '2026-12-20|20:00|ys:9826|ys:10260', 'date': '2026-12-20',
                     'home_team_id': '9826', 'away_team_id': '10260'}]
        na_row = {'match_key': '2026-12-20|NA|ys:9826|ys:10260', 'date': '2026-12-20', 'kickoff_utc': None,
                  'home_team_id': '9826', 'away_team_id': '10260'}
        self.assertTrue(fw.already_keyed_with_a_time(existing, na_row))
        other_day = dict(na_row, date='2026-12-21', match_key='2026-12-21|NA|ys:9826|ys:10260')
        self.assertFalse(fw.already_keyed_with_a_time(existing, other_day))
        timed = dict(na_row, kickoff_utc='2026-12-20T20:00:00Z')
        self.assertFalse(fw.already_keyed_with_a_time(existing, timed))

    def test_walk_is_append_only_across_runs(self):
        site = self.site()
        existing = [dict(match_key='2026-12-20|20:00|ys:9826|ys:10260', kickoff_utc='2026-12-20T20:00:00Z')]
        rows_out, appended, refused = fw.walk(site, [self.cand()], existing)
        self.assertEqual(len(appended), 0, 'a fixture already in the layer is not appended twice')
        self.assertEqual(len(rows_out), 1)
        self.assertEqual(refused, [])
class TheCycleRunsIt(unittest.TestCase):
    """The walk exists so the repo can regenerate its own fixture layer; a walk nobody calls regenerates nothing.

    Owner 2026-12-07: fixtures were born in a machine-only cycle that never committed, so the served centre thinned
    to 12 rows for today and 1 for the day after. The walk runs in the channels lane, before the rebuild, and appends
    to the fixture_layer.json that lane already commits.
    """

    def test_the_channels_lane_runs_the_walk_before_the_rebuild(self):
        wf = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                          '.github', 'workflows', 'refresh-channels-live.yml')
        body = next(s['run'] for s in W.steps(wf) if 'scripts/forward_walk.py' in (s['run'] or ''))
        lines = W.command_lines(body)
        walk = next(i for i, ln in enumerate(lines) if 'scripts/forward_walk.py' in ln)
        rebuild = next(i for i, ln in enumerate(lines) if 'scripts/refresh_channels.py' in ln)
        self.assertLess(walk, rebuild, 'the walk has to append to the layer before the rebuild reads it')
        self.assertIn('--layer fixture_layer.json', lines[walk])

class TestReadRecord(unittest.TestCase):
    """A row's time has to name the page it was read from and when, and the file block has to agree with it.

    Owner 2026-12-09 03:12 (parent): `fixture_layer.json` carried the url and the fetch time in its `sources` block
    only, so every row from the kickoff map reached the centre with a source that named a feed and nothing else.
    `build_match_center.carry_fixture_source` carries a record only when both are there, so 76 rows published
    `unrecorded` while the file named the read. The fix is one read handed to both writers.
    """

    payload = dict(generated_at='2026-12-07T08:18:25Z', matches=[
        dict(date_cairo='2026-12-08', home='أ', away='ب', comp='دوري',
             kickoff_utc='2026-12-08T20:00:00Z', kickoff_state='corroborated')])

    def test_a_kickoff_map_row_names_its_page_and_read_time(self):
        c = fw.candidates_from_kickoff_map(self.payload, 'https://x/kickoff_map.json',
                                           '2026-12-09T01:20:00Z')[0]
        self.assertEqual(c.source['url'], 'https://x/kickoff_map.json')
        self.assertEqual(c.source['read_at_utc'], '2026-12-09T01:20:00Z')
        self.assertEqual(c.source['feed'], 'kickoff_map')

    def test_a_row_with_no_read_behind_it_claims_none(self):
        c = fw.candidates_from_kickoff_map(self.payload)[0]
        self.assertNotIn('url', c.source)
        self.assertNotIn('read_at_utc', c.source)

    def test_the_block_keeps_what_it_already_knew(self):
        block = fw.sources_block({'kickoff_map': {'sha256': 'abc', 'tag': 'kickoff_map'}},
                                 {'url': 'https://x/kickoff_map.json', 'read_at_utc': '2026-12-09T01:20:00Z',
                                  'payload': {}})
        self.assertEqual(block['kickoff_map']['sha256'], 'abc')
        self.assertEqual(block['kickoff_map']['fetched_at'], '2026-12-09T01:20:00Z')
        self.assertEqual(block['kickoff_map']['url'], 'https://x/kickoff_map.json')

    def test_main_writes_the_row_and_the_block_from_one_read(self):
        """The wiring test: the row's record and the file's block come out of the same read, not two."""
        import json
        import os
        import tempfile
        reads = {'kickoff_map.json': {'payload': self.payload, 'url': 'https://x/kickoff_map.json',
                                      'read_at_utc': '2026-12-09T01:20:00Z'},
                 'match_center.json': {'payload': {'matches': []}, 'url': 'https://x/match_center.json',
                                       'read_at_utc': '2026-12-09T01:20:01Z'}}
        seen = {}
        old = (fw.read_served, fw.walk, fw.Site)
        fw.read_served = lambda base, name, **kw: reads[name]
        class FakeSite:
            reads = 0
        fw.Site = lambda **kw: FakeSite()
        def fake_walk(site, cands, existing):
            seen['cands'] = list(cands)
            return [], [], []
        fw.walk = fake_walk
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'fixture_layer.json')
            try:
                fw.main(['--served', 'https://x', '--layer', path])
            finally:
                fw.read_served, fw.walk, fw.Site = old
            with open(path, encoding='utf-8') as f:
                layer = json.load(f)
        block = layer['sources']['kickoff_map']
        cand = seen['cands'][0]
        self.assertEqual(cand.source['url'], block['url'])
        self.assertEqual(cand.source['read_at_utc'], block['fetched_at'])
        self.assertEqual(layer['sources']['match_center']['url'], 'https://x/match_center.json')

    def test_the_centre_carries_the_record_and_names_the_read(self):
        """End to end through the two functions that decide it: carried, and the kind is the listing read."""
        import build_match_center as bmc
        import kickoff_policy as kp
        c = fw.candidates_from_kickoff_map(self.payload, 'https://x/kickoff_map.json',
                                           '2026-12-09T01:20:00Z')[0]
        rec = {'match_key': 'k', 'kickoff_utc': c.kickoff_utc}
        carried = bmc.carry_fixture_source(rec, {'fixture_layer_source': c.source,
                                                 'kickoff_utc': c.kickoff_utc})
        self.assertEqual(carried, 'carried', 'a record with a page and a read time must be carried')
        self.assertEqual(kp.record_source(rec), 'listing_read')
        self.assertEqual(rec['kickoff_source'], 'https://x/kickoff_map.json')
        self.assertEqual(rec['kickoff_source_read_at'], '2026-12-09T01:20:00Z')


if __name__ == '__main__':
    unittest.main(verbosity=2)
