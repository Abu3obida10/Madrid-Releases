"""Tests for the live-feed.net listing layer and its merge into the published match_channels.json.

The contract these pin, all of it the parent's:

  * a listing row maps only when the DATE, BOTH TEAM NAMES and the KICKOFF TIME agree - a row that
    shares the kickoff but names other teams is dropped with a reason, never attached to the nearest
    fixture (the 2026-12-07 page listed Esteghlal-Neftchi at the same 21:15 as Al-Sadd-Al-Jawiya);
  * the page renders in UTC+3, so 20:30 on the card is 17:30Z in the published file;
  * goal.com/ar wins a disagreement, both values and both sources land on the row, and the published
    value keeps the field the app reads;
  * a row the page gives no channel for writes nothing, and a second apply changes nothing.

No network: the excerpt fixture is four real cards copied out of the 2026-12-07 page.
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))
import channel_listing_layer as cl  # noqa: E402
import channel_name_key as nk  # noqa: E402

FIXTURE = os.path.join(HERE, 'fixtures', 'tvguide_excerpt.html')
KICK = '2026-12-07T17:30:00Z'


def page():
    with open(FIXTURE, encoding='utf-8') as f:
        return f.read()


def fixture(key, home, away, kick=KICK, comp='الدوري الإيطالي', pairs=None, state='not_yet'):
    pairs = pairs or []
    return {'match_key': key, 'legacy_keys': [], 'kickoff_utc': kick, 'home_name_ar': home,
            'away_name_ar': away, 'home': home, 'away': away, 'competition': comp,
            'pairs': pairs, 'channel': next((p.get('channel') for p in pairs if p.get('channel')), None),
            'channel_state': state, 'date': (kick or '')[:10]}


def goal_pair(channel):
    return {'channel': channel, 'commentator': None, 'sources': ['goal.com/ar daily table'],
            'tags': [{'origin': 'goal', 'source': 'goal.com/ar daily table'}], 'origin': 'goal',
            'origin_set': ['goal'], 'source_label': 'goal.com/ar daily table'}


def layer_row(key, channel, home='فينيسيا', away='ساسولو', kick=KICK, commentator=None):
    return {'match_key': key, 'kickoff_utc': kick, 'home': home, 'away': away,
            'competition': 'الدوري الإيطالي', 'channel': channel, 'commentator': commentator,
            'page_url': cl.SOURCE_URL, 'read_at': '2026-12-07T01:05:00Z', 'source': cl.SOURCE_NAME,
            'channel_state': 'announced'}


class Parse(unittest.TestCase):

    def test_cards_and_channels(self):
        rows = cl.parse(page(), page_url='https://example/tv-guide', read_at='2026-12-07T01:05:00Z')
        self.assertEqual(len(rows), 4)
        by_home = {r['home_en']: r for r in rows}
        self.assertEqual(by_home['Venezia']['channels'][0]['name'], 'Starzplay')
        self.assertEqual(by_home['Venezia']['channels'][0]['commentator'], 'فيصل الهندي')
        # Owner 2026-12-12 (parent): the visible block carries one channel row per card and the full list
        # sits in `data-full-channels`, HTML-escaped with its quotes backslashed. River Plate showed no
        # visible row at all and lists eleven broadcasters in the attribute; Venezia shows one and lists
        # twenty-eight. The old expectation here was `[]` - it pinned the reading, not the page.
        self.assertEqual(len(by_home['River Plate']['channels']), 11)
        self.assertEqual(len(by_home['Venezia']['channels']), 28)
        self.assertEqual(len(by_home['Esteghlal FC']['channels']), 6)
        self.assertEqual([c['name'] for c in by_home['River Plate']['channels']][:2],
                         ['Arena Premium 1 SRB', 'Arena Premium 2 BIH'])
        self.assertEqual(by_home['Venezia']['read_at'], '2026-12-07T01:05:00Z')
        self.assertEqual(by_home['Venezia']['page_url'], 'https://example/tv-guide')
        self.assertTrue(all(r['sport'] == 'football' for r in rows))

    def test_team_names_are_not_read_out_of_the_escaped_channel_blob(self):
        rows = cl.parse(page())
        for r in rows:
            self.assertNotIn('sch-ch-name', r['home_en'] + r['away_en'])

    def test_kickoff_is_site_offset_not_cairo(self):
        rows = {r['home_en']: r for r in cl.parse(page())}
        # 20:30 on the card, and the published file has 17:30Z for the same fixture
        self.assertEqual(cl.row_kickoff(rows['Venezia']).strftime('%Y-%m-%dT%H:%M:%SZ'), '2026-12-07T17:30:00Z')
        self.assertEqual(cl.SITE_UTC_OFFSET, 3)


class Identity(unittest.TestCase):

    def test_both_names_required_at_the_same_kickoff(self):
        matches = [fixture('k1', 'فينيسيا', 'ساسولو')]
        row = {'home_en': 'Esteghlal FC', 'home_ar': 'استقلال', 'away_en': 'Neftchi', 'away_ar': 'نفطجي',
               'server_date': '2026-12-07', 'server_time': '20:30'}
        m, score, reason = cl.map_row(row, matches)
        self.assertIsNone(m)
        self.assertIn('names did not match', reason)

    def test_names_alone_never_map(self):
        # same two names, wrong kickoff: the kickoff is the gate
        matches = [fixture('k1', 'فينيسيا', 'ساسولو', kick='2026-12-07T20:00:00Z')]
        row = {'home_en': 'Venezia', 'home_ar': 'فينيسيا', 'away_en': 'Sassuolo', 'away_ar': 'ساسولو',
               'server_date': '2026-12-07', 'server_time': '20:30'}
        m, _s, reason = cl.map_row(row, matches)
        self.assertIsNone(m)
        self.assertIn('no fixture at kickoff', reason)

    def test_small_drift_is_tolerated(self):
        matches = [fixture('k1', 'فينيسيا', 'ساسولو', kick='2026-12-07T17:33:00Z')]
        row = {'home_en': 'Venezia', 'home_ar': 'فينيسيا', 'away_en': 'Sassuolo', 'away_ar': 'ساسولو',
               'server_date': '2026-12-07', 'server_time': '20:30'}
        m, score, reason = cl.map_row(row, matches)
        self.assertIsNotNone(m)
        self.assertIsNone(reason)

    def test_two_candidates_at_one_kickoff_is_ambiguous(self):
        matches = [fixture('k1', 'الوصل', 'الاتحاد', kick='2026-12-07T16:00:00Z'),
                   fixture('k2', 'الوصل', 'الاتحاد', kick='2026-12-07T16:00:00Z', comp='دوري أبطال آسيا')]
        row = {'home_en': 'Al-Wasl', 'home_ar': 'الوصل', 'away_en': 'Al-Ittihad', 'away_ar': 'الاتحاد',
               'server_date': '2026-12-07', 'server_time': '19:00'}
        m, _s, reason = cl.map_row(row, matches)
        self.assertIsNone(m)
        self.assertIn('ambiguous', reason)

    def test_two_fixtures_at_one_minute_in_two_competitions_each_take_their_own(self):
        # the two names are identical on both fixtures, so the 0.05 name margin separates nothing: the row's own
        # competition is the only evidence left, and each row has to reach its own fixture (owner 2026-12-09)
        matches = [fixture('k1', 'فينيسيا', 'ساسولو', kick='2026-12-07T16:00:00Z', comp='الدوري الإيطالي'),
                   fixture('k2', 'فينيسيا', 'ساسولو', kick='2026-12-07T16:00:00Z', comp='الدوري الألماني')]
        base = {'home_en': 'Venezia', 'home_ar': 'فينيسيا', 'away_en': 'Sassuolo', 'away_ar': 'ساسولو',
                'server_date': '2026-12-07', 'server_time': '19:00'}
        it = cl.map_row(dict(base, league_ar='الدوري الإيطالي'), matches)
        de = cl.map_row(dict(base, league_ar='الدوري الألماني'), matches)
        self.assertEqual(it[0]['match_key'], 'k1')
        self.assertEqual(de[0]['match_key'], 'k2')

    def test_a_competition_that_is_not_the_candidate_still_maps_the_row(self):
        # one candidate, both names, the same minute: the row is the fixture and the other label is recorded, not a
        # veto (owner 2026-12-09). Two candidates at that minute are still separated by the competition above.
        matches = [fixture('k1', 'فينيسيا', 'ساسولو', kick='2026-12-07T16:00:00Z', comp='الدوري الألماني')]
        row = {'home_en': 'Venezia', 'home_ar': 'فينيسيا', 'away_en': 'Sassuolo', 'away_ar': 'ساسولو',
               'league_ar': 'الدوري الإيطالي', 'server_date': '2026-12-07', 'server_time': '19:00'}
        m, _s, reason = cl.map_row(row, matches)
        self.assertIsNotNone(m)
        self.assertEqual(m['match_key'], 'k1')
        self.assertIsNone(reason)

    def test_channel_identity_folds_script_but_not_number(self):
        self.assertEqual(cl.channel_key('بي إن سبورت 2'), cl.channel_key('Bein Sport 2'))
        self.assertEqual(cl.channel_key('قنوات ثمانية'), cl.channel_key('Thmanyah منصة ثمانية'))
        self.assertEqual(cl.channel_key('StarzPlay'), cl.channel_key('Starzplay'))
        self.assertNotEqual(cl.channel_key('beIN 1'), cl.channel_key('beIN 2'))
        self.assertNotEqual(cl.channel_key('Shasha منصة شاشا'), cl.channel_key('StarzPlay'))


class Apply(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        os.makedirs(os.path.join(self.root, 'pipeline'), exist_ok=True)
        self._paths = (cl.CHANNELS, cl.LAYER)
        cl.CHANNELS = os.path.join(self.root, 'match_channels.json')
        cl.LAYER = os.path.join(self.root, 'channel_listing_layer.json')

    def tearDown(self):
        cl.CHANNELS, cl.LAYER = self._paths
        self.tmp.cleanup()

    def run_apply(self, pub, layer):
        with open(cl.CHANNELS, 'w', encoding='utf8') as f:
            json.dump(pub, f, ensure_ascii=False)
        with open(cl.LAYER, 'w', encoding='utf8') as f:
            json.dump(layer, f, ensure_ascii=False)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cl.apply_layer({})
        with open(cl.CHANNELS, encoding='utf8') as f:
            return json.load(f), out.getvalue()

    def test_every_channel_on_the_card_lands_on_the_row(self):
        """Owner 2026-12-12 (parent): a card lists 22 to 32 channels and only the first was written, so 513
        channel rows in the layer reached match_channels.json as 30. Every name the card carries becomes a pair,
        the row's own `channel` keeps the first one, and a name the row already has is not written twice."""
        pub = {'matches': [fixture('k1', 'فينيسيا', 'ساسولو')]}
        row = layer_row('k1', 'Starzplay', commentator='فيصل الهندي')
        row['channels'] = [{'name': 'Starzplay'}, {'name': 'DAZN 1 ITA'}, {'name': 'Eleven Sports 1'}]
        merged, log = self.run_apply(pub, {'matches': [row]})
        got = merged['matches'][0]
        self.assertEqual(got['channel'], 'Starzplay')
        self.assertEqual([p['channel'] for p in got['pairs']],
                         ['Starzplay', 'DAZN 1 ITA', 'Eleven Sports 1'])
        self.assertEqual(len(got['pairs']), 3)
        # a second run changes nothing: the same three names are already on the row
        merged2, _ = self.run_apply(merged, {'matches': [row]})
        self.assertEqual(len(merged2['matches'][0]['pairs']), 3)

    def test_a_row_that_already_has_a_channel_still_takes_the_rest_of_the_card(self):
        """The production case, and the one the first version of this missed: the row already carries a channel,
        so nothing is "filled" and the run has to notice that adding the rest is itself a change. Measured on
        the lane run at 14:03Z: 437 channels added in memory and `channel listing already applied - no change`,
        because `changed` was only set by a fill."""
        pub = {'matches': [fixture('k1', 'فينيسيا', 'ساسولو', pairs=[goal_pair('إس تي سي تي في')])]}
        row = layer_row('k1', 'Starzplay')
        row['channels'] = [{'name': 'Starzplay'}, {'name': 'DAZN 1 ITA'}]
        merged, log = self.run_apply(pub, {'matches': [row]})
        got = merged['matches'][0]
        self.assertEqual(got['channel'], 'إس تي سي تي في')
        self.assertIn('DAZN 1 ITA', [p['channel'] for p in got['pairs']])
        self.assertNotIn('already applied - no change', log)

    def test_fills_a_row_with_no_channel(self):
        pub = {'matches': [fixture('k1', 'فينيسيا', 'ساسولو')]}
        merged, log = self.run_apply(pub, {'matches': [layer_row('k1', 'Starzplay', commentator='فيصل الهندي')]})
        row = merged['matches'][0]
        self.assertEqual(row['channel'], 'Starzplay')
        self.assertEqual(row['commentator_ar'], 'فيصل الهندي')
        self.assertEqual(row['pairs'][0]['origin'], 'tvguide')
        self.assertEqual(row['pairs'][0]['source_label'], cl.SOURCE_NAME)
        self.assertEqual(row['channel_state'], 'announced')
        self.assertIn('1 filled', log)

    def test_goal_wins_a_disagreement_and_both_values_are_recorded(self):
        pub = {'matches': [fixture('k1', 'فينورنتينا', 'كالياري', pairs=[goal_pair('StarzPlay')],
                                   state='announced')]}
        merged, log = self.run_apply(
            pub, {'matches': [layer_row('k1', 'Shasha منصة شاشا', home='فيورنتينا', away='كالياري')]})
        row = merged['matches'][0]
        self.assertEqual(row['channel'], 'StarzPlay')          # the published value still leads
        self.assertEqual(row['pairs'][0]['channel'], 'StarzPlay')
        self.assertEqual(row['pairs'][1]['channel'], 'Shasha منصة شاشا')  # the second value is kept, later
        conflict = row['broadcast_conflict'][0]
        self.assertEqual(conflict['chosen'], 'StarzPlay')
        self.assertEqual(conflict['second_channel'], 'Shasha منصة شاشا')
        self.assertEqual(conflict['source'], 'goal.com/ar daily table')
        self.assertEqual(conflict['second_source'], cl.SOURCE_NAME)
        self.assertEqual(conflict['page_url'], cl.SOURCE_URL)
        self.assertIn('1 conflicts', log)

    def test_same_channel_is_agreement_not_conflict(self):
        pub = {'matches': [fixture('k1', 'فينيسيا', 'ساسولو', pairs=[goal_pair('StarzPlay')], state='announced')]}
        merged, log = self.run_apply(pub, {'matches': [layer_row('k1', 'Starzplay', commentator='فيصل الهندي')]})
        row = merged['matches'][0]
        self.assertNotIn('broadcast_conflict', row)
        self.assertEqual(len(row['pairs']), 1)
        self.assertEqual(row['pairs'][0]['commentator'], 'فيصل الهندي')  # the page adds the commentator
        self.assertIn('1 agreed', log)

    def test_a_row_without_a_channel_writes_nothing(self):
        pub = {'matches': [fixture('k1', 'فينيسيا', 'ساسولو')]}
        merged, log = self.run_apply(pub, {'matches': [layer_row('k1', None)]})
        self.assertEqual(merged['matches'][0]['pairs'], [])
        self.assertIsNone(merged['matches'][0].get('channel'))

    def test_a_row_with_no_fixture_writes_nothing(self):
        pub = {'matches': [fixture('k1', 'فينيسيا', 'ساسولو')]}
        merged, log = self.run_apply(
            pub, {'matches': [layer_row('nope', 'Starzplay', home='ريفر بلايت', away='إنديبندينتي')]})
        self.assertEqual(merged['matches'][0]['pairs'], [])
        self.assertIn('not in the published file', log)

    def test_the_page_corrects_the_name_it_gave_on_an_earlier_build(self):
        # Owner 2026-12-07 (parent): the pair used to take a commentator only into an empty field, so the first
        # name the page gave a pair was the name it kept for good. The page is asked again every build, and the
        # name it replaces stays visible on the pair.
        pub = {'matches': [fixture('k1', 'فينيسيا', 'ساسولو', pairs=[goal_pair('StarzPlay')], state='announced')]}
        merged, _ = self.run_apply(pub, {'matches': [layer_row('k1', 'Starzplay', commentator='فيصل الهندي')]})
        pair = merged['matches'][0]['pairs'][0]
        self.assertEqual(pair['commentator'], 'فيصل الهندي')
        self.assertEqual(pair['commentator_source'], 'tvguide')
        merged2, log2 = self.run_apply(
            merged, {'matches': [layer_row('k1', 'Starzplay', commentator='عصام الشوالي')]})
        pair2 = merged2['matches'][0]['pairs'][0]
        self.assertEqual(pair2['commentator'], 'عصام الشوالي', 'the page could not correct its own earlier name')
        self.assertEqual(pair2['commentator_previous'], 'فيصل الهندي')
        self.assertEqual(merged2['matches'][0]['commentator_ar'], 'عصام الشوالي')
        self.assertNotIn('no change', log2)

    def test_second_apply_changes_nothing(self):
        pub = {'matches': [fixture('k1', 'فينيسيا', 'ساسولو')]}
        layer = {'matches': [layer_row('k1', 'Starzplay', commentator='فيصل الهندي')]}
        merged, _ = self.run_apply(pub, layer)
        merged2, log2 = self.run_apply(merged, layer)
        self.assertEqual(len(merged2['matches'][0]['pairs']), 1)
        self.assertIn('no change', log2)

    def test_conflict_is_recorded_once(self):
        pub = {'matches': [fixture('k1', 'فينورنتينا', 'كالياري', pairs=[goal_pair('StarzPlay')], state='announced')]}
        layer = {'matches': [layer_row('k1', 'Shasha منصة شاشا', home='فيورنتينا', away='كالياري')]}
        merged, _ = self.run_apply(pub, layer)
        merged2, _ = self.run_apply(merged, layer)
        self.assertEqual(len(merged2['matches'][0]['broadcast_conflict']), 1)
        self.assertEqual(len(merged2['matches'][0]['pairs']), 2)


class BuildLayer(unittest.TestCase):

    def test_the_competition_gate_is_published_with_the_layer(self):
        """The layer is one of the two lanes that pass the registry, so this is where the gate actually runs. Its
        counts travel with the layer, and a zero here would be the fact that nothing was compared."""
        matches = [fixture('k1', 'فينيسيا', 'ساسولو', kick=KICK)]
        rows = cl.parse(page(), page_url='https://example/tv-guide', read_at='2026-12-07T01:05:00Z')
        _layer, stats = cl.build_layer(rows, matches)
        gate = stats['competition_gate']
        self.assertEqual(sorted(gate), ['differs', 'evaluated', 'no_label', 'one_side_differs',
                                        'one_side_evaluated', 'one_side_unverified', 'unverified'])
        self.assertGreater(gate['evaluated'], 0)

    def test_the_gate_counters_start_from_zero_on_every_build(self):
        matches = [fixture('k1', 'فينيسيا', 'ساسولو', kick=KICK)]
        rows = cl.parse(page(), page_url='https://example/tv-guide', read_at='2026-12-07T01:05:00Z')
        cl.build_layer(rows, matches)
        _layer, stats = cl.build_layer(rows, matches)
        self.assertEqual(stats['competition_gate']['evaluated'], 1)

    def test_layer_rows_carry_url_and_read_time(self):
        matches = [fixture('k1', 'فينيسيا', 'ساسولو', kick=KICK)]
        rows = cl.parse(page(), page_url='https://example/tv-guide', read_at='2026-12-07T01:05:00Z')
        layer, stats = cl.build_layer(rows, matches)
        self.assertEqual(stats['football_rows'], 4)
        self.assertEqual(len(layer['matches']), 1)
        rec = layer['matches'][0]
        self.assertEqual(rec['channel'], 'Starzplay')
        self.assertEqual(rec['page_url'], 'https://example/tv-guide')
        self.assertEqual(rec['read_at'], '2026-12-07T01:05:00Z')
        self.assertEqual(rec['match_key'], 'k1')
        # everything the page could not place is written down with a reason - and a read the centre has no
        # fixture for is stored as out_of_scope instead of being called a drop (owner 2026-12-10: the read has
        # to be kept and the centre filter belongs to publish time).
        self.assertEqual(len(layer['dropped']), 0)
        self.assertEqual(len(layer['out_of_scope']), 3)
        self.assertTrue(all(d['reason'] for d in layer['out_of_scope']))
        self.assertTrue(all(d['state'] == 'out_of_scope' for d in layer['out_of_scope']))


class RegistryIdentityTests(unittest.TestCase):
    """Owner 2026-12-07 (parent): a channel id comes from the registry or it is null.

    channel_key folds 'sports' to 'sport' and then drops it, because it exists to compare two names. Writing it
    into channel_id published `sharjah 2` for «Sharjah Sports 2» - not a registry key, and it named nothing, so
    the row looked identified while pointing at a channel that does not exist.
    """

    def test_the_folded_name_resolves_to_the_registry_id(self):
        idx = cl.registry_index()
        for name in ('Sharjah Sports 2', 'Sharjah Sport 2', 'الشارقة الرياضية 2'):
            self.assertEqual(idx.get(cl.channel_key(name)), 'sharjahsport2', name)

    def test_a_name_the_registry_does_not_carry_has_no_id(self):
        idx = cl.registry_index()
        self.assertIsNone(idx.get(cl.channel_key('Some Channel Nobody Lists 9')))

    def test_a_bare_platform_label_resolves_to_nothing_and_says_why(self):
        """«ثمانية» alone is a platform, not a channel: null with the reason, never the app (owner 2026-12-07)."""
        self.assertEqual(cl.resolve_channel('ثمانية'), (None, cl.PLATFORM_LABEL_STATE))
        self.assertEqual(cl.resolve_channel('Thmanyah'), (None, cl.PLATFORM_LABEL_STATE))
        self.assertEqual(cl.resolve_channel('تطبيق ثمانية'), ('thmanyahapp', None))

    def test_an_unknown_name_is_null_with_its_reason(self):
        self.assertEqual(cl.resolve_channel('Sharjah Sports 2'), ('sharjahsport2', None))
        self.assertEqual(cl.resolve_channel('Some Channel Nobody Lists 9'), (None, cl.NO_MATCH_STATE))

    def test_the_registry_folds_every_name_to_exactly_one_channel(self):
        """A name folding to two channels is the data doing the wrong thing, not the fold.

        Owner 2026-12-07 (parent): `STC TV` sat on the StarzPlay row as well as on `stc-tv`. The fix is to name the
        entries apart, so this test holds the registry to that rather than letting registry_index() quietly drop the
        ambiguous keys. The bare platform word is the one exception, and it is not an identity: «تطبيق ثمانية» and the
        alias «قنوات ثمانية» both fold to `thmanyah`, which names no single channel, so registry_index() leaves that
        key unclaimed exactly as it leaves bare «ثمانية» unclaimed. Every other folded name must name one channel.
        """
        platform = {cl.channel_key(x) for x in cl.PLATFORM_LABELS}
        seen = {}
        for c in json.load(open(cl.REGISTRY, encoding='utf-8'))['channels']:
            # 2026-12-15 (owner): a merged row is a tombstone, not a channel - it publishes no name
            # (channel_name_key.is_merged), because the name it still carries is the target row's now.
            if nk.is_merged(c):
                continue
            cid = c.get('channel_id')
            for n in [cid, c.get('channel_ar'), c.get('ledger_name')] + list(c.get('aliases_ar') or []):
                k = cl.channel_key(n)
                if k and k not in platform:
                    seen.setdefault(k, set()).add(cid)
        clashes = {k: sorted(v) for k, v in seen.items() if len(v) > 1}
        self.assertEqual(clashes, {}, 'two registry entries share a folded name')
        # the platform word stays unclaimed, and the exact spellings still reach their own channels
        self.assertNotIn(cl.channel_key('قنوات ثمانية'), cl.registry_index())
        self.assertEqual(cl.resolve_channel('قنوات ثمانية'), ('thmanyah1', None))
        self.assertEqual(cl.resolve_channel('تطبيق ثمانية'), ('thmanyahapp', None))

    def test_a_folded_key_can_never_be_an_id(self):
        ids = set(cl.registry_index().values())
        self.assertNotIn('sharjah 2', ids)
        for cid in ids:
            self.assertNotIn(' ', cid, cid)


if __name__ == '__main__':
    unittest.main()


class Retired(unittest.TestCase):
    """Owner 2026-12-11 (parent): the lane is retired. It no longer fetches, and a value it is the only witness
    for is marked unverified on the published row rather than deleted in silence."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        os.makedirs(os.path.join(self.root, 'pipeline'), exist_ok=True)
        self._paths = (cl.CHANNELS, cl.LAYER)
        cl.CHANNELS = os.path.join(self.root, 'match_channels.json')
        cl.LAYER = os.path.join(self.root, 'channel_listing_layer.json')

    def tearDown(self):
        cl.CHANNELS, cl.LAYER = self._paths
        self.tmp.cleanup()

    def run_retire(self, pub):
        with open(cl.CHANNELS, 'w', encoding='utf8') as f:
            json.dump(pub, f, ensure_ascii=False)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            n = cl.retire_published_values()
        with open(cl.CHANNELS, encoding='utf8') as f:
            return n, json.load(f), out.getvalue()

    def ours(self, channel):
        return {'channel': channel, 'commentator': None,
                'sources': ['%s (read 2026-12-10T23:38:36Z)' % cl.SOURCE_NAME],
                'tags': [{'origin': 'tvguide', 'source': cl.SOURCE_NAME}], 'origin': 'tvguide'}

    def test_no_request_is_made(self):
        called = []
        old = cl.get
        cl.get = lambda *a, **k: called.append(a) or ''
        try:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                n = cl.maybe_fetch_in_cycle(1, 30)
        finally:
            cl.get = old
        self.assertEqual(n, 0)
        self.assertEqual(called, [])
        self.assertIn('retired', out.getvalue())

    def test_a_value_only_this_lane_witnesses_is_marked_and_kept(self):
        pub = {'matches': [fixture('k1', 'هجر', 'العروبة', pairs=[self.ours('Thmanyah 2')])]}
        n, merged, log = self.run_retire(pub)
        row = merged['matches'][0]
        self.assertEqual(n, 1)
        self.assertEqual(row['channel'], 'Thmanyah 2')          # kept, never deleted
        self.assertTrue(row['pairs'][0]['channel_unverified'])
        self.assertEqual(row['pairs'][0]['source_retired'], cl.SOURCE_NAME)
        self.assertIn('retired', log)

    def test_a_value_another_source_also_names_is_left_alone(self):
        pair = self.ours('Thmanyah 2')
        pair['sources'] = ['goal.com/ar daily table', pair['sources'][0]]
        pub = {'matches': [fixture('k1', 'هجر', 'العروبة', pairs=[pair])]}
        n, merged, _ = self.run_retire(pub)
        self.assertEqual(n, 0)
        self.assertNotIn('channel_unverified', merged['matches'][0]['pairs'][0])

    def test_the_broadcast_on_the_same_row_is_marked_too(self):
        row = fixture('k1', 'هجر', 'العروبة', pairs=[self.ours('Thmanyah 2')])
        row['broadcasts'] = [{'channel': 'Thmanyah 2', 'channel_kind': 'tv'}]
        n, merged, _ = self.run_retire({'matches': [row]})
        self.assertEqual(n, 1)
        self.assertTrue(merged['matches'][0]['broadcasts'][0]['channel_unverified'])

    def test_a_second_run_marks_nothing_again(self):
        pub = {'matches': [fixture('k1', 'هجر', 'العروبة', pairs=[self.ours('Thmanyah 2')])]}
        self.run_retire(pub)
        with open(cl.CHANNELS, encoding='utf8') as f:
            first = json.load(f)
        n, merged, _ = self.run_retire(first)
        self.assertEqual(n, 0)
        self.assertTrue(merged['matches'][0]['pairs'][0]['channel_unverified'])
