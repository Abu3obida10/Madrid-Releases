"""A source record names a kind the policy defines, and no row documents itself with a forbidden page.

Owner 2026-12-11 (parent): a row carried `kickoff_sources[0].kind = "restore"` - a name outside
`kickoff_policy.KINDS` that no script in the tree writes - beside a `value_utc` from one read and a `raw_clock`
and zone from another. The published kickoff was right; the record of where it came from described something that
never happened. And the same row published a FotMob URL in `kickoff_source`, so it cited the page it is not
allowed to read. Both are checked here by name and by row, because a guard that only counts cannot say which row.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts', 'feed_gate'))

import kickoff_policy  # noqa: E402
import publish_guard  # noqa: E402
import validate_feeds as V  # noqa: E402


def _res():
    return {'errors': [], 'warnings': []}


def _codes(res):
    return [e['check'] for e in res['errors']]


def _row(kind, **extra):
    entry = {'kind': kind, 'url': 'https://www.ysscores.com/ar/match_date_to?December 12,2026',
             'read_at_utc': '2026-12-10T16:18:34Z', 'value_utc': '2026-12-12T12:30:00Z',
             'raw_clock': '04:30 ص', 'source_display_zone': 'America/Los_Angeles',
             'source_display_zone_kind': 'reader_locale'}
    entry.update(extra)
    return {'match_key': '2026-12-12|12:30|ys:8411|ys:8549', 'kickoff_utc': '2026-12-12T12:30:00Z',
            'kickoff_sources': [entry]}


def _ref_path(url):
    """The path with the host cut off: what the record keeps instead of the url."""
    return '/' + url.split('://', 1)[1].split('/', 1)[1]


class AKindOutsideThePolicyIsNamed(unittest.TestCase):
    def test_the_kind_this_defect_carried_is_not_in_the_policy(self):
        # The vocabulary is the policy's, not this test's: if `restore` ever becomes a real kind, this case must
        # change with it rather than keep passing against a stale list.
        self.assertNotIn('restore', kickoff_policy.KINDS)

    def test_a_row_naming_it_is_reported_by_row_and_by_path(self):
        res = _res()
        V.check_source_kind(res, [('#414', _row('restore'))], {'file_name': 'match_channels.json'})
        self.assertEqual(_codes(res), ['source_kind_outside_the_policy'])
        self.assertEqual(res['errors'][0]['count'], 1)
        self.assertIn('kickoff_sources[0].kind', res['errors'][0]['detail'])
        self.assertIn('restore', res['errors'][0]['detail'])

    def test_every_kind_the_policy_defines_passes(self):
        for kind in kickoff_policy.KINDS:
            res = _res()
            V.check_source_kind(res, [('#1', _row(kind))], {'file_name': 'match_channels.json'})
            self.assertEqual(res['errors'], [], '%s is a policy kind and was reported' % kind)

    def test_a_record_with_no_kind_is_not_this_check(self):
        # A missing kind is `unrecorded` machinery's question, not an unknown word. This check names a word that
        # does not exist; it must not absorb a record that says nothing, or the two numbers become one.
        res = _res()
        V.check_source_kind(res, [('#1', _row(None))], {'file_name': 'match_channels.json'})
        self.assertEqual(res['errors'], [])


class AForbiddenHostIsNamed(unittest.TestCase):
    # Owner 2026-12-13 (parent): the shipped policy has no banned host. The mechanism is tested here with a host
    # armed for the length of the test, so the scrub and the assert stay exercised and the day a host has to be
    # refused again is not the day this code is first run.
    def setUp(self):
        import publish_guard as _pg
        self._shipped_hosts = _pg.BANNED_HOSTS
        _pg.BANNED_HOSTS = ('fotmob.com',)

    def tearDown(self):
        import publish_guard as _pg
        _pg.BANNED_HOSTS = self._shipped_hosts

    def test_the_predicate_is_the_write_paths_own(self):
        # One predicate, so the scrub and the check cannot drift about what a banned host is.
        self.assertIn('fotmob.com', publish_guard.BANNED_HOSTS)

    def test_a_claim_citing_a_forbidden_page_is_reported_by_path(self):
        # The owner's line: a banned host may not be the reference for a claim. This is a claim.
        row = _row('listing_read')
        row['referee_latin_provenance'] = {'source_url': 'https://www.fotmob.com/match/5996784',
                                           'read_at_utc': '2026-12-10T13:32:15Z'}
        res = _res()
        V.check_source_banned(res, [('2026-12-14|18:00|ys:585662|ys:103017', row)], {})
        self.assertEqual(_codes(res), ['source_banned'])
        self.assertIn('referee_latin_provenance.source_url', res['errors'][0]['detail'])

    def test_a_crest_on_a_forbidden_host_reports_and_does_not_block(self):
        # A crest is displayed, not cited. Blanking every badge is the worse defect, so this is a warning that
        # lists the rows the move onto our own storage works from.
        row = {'home_crest': 'https://images.fotmob.com/image_resources/logo/teamlogo/10267.png'}
        res = _res()
        V.check_crest_hotlinked(res, [('#1', row)], {})
        self.assertEqual(res['errors'], [])
        self.assertEqual([w['check'] for w in res['warnings']], ['crest_hotlinked_from_a_banned_host'])
        self.assertFalse(V.is_blocking('crest_hotlinked_from_a_banned_host'))

    def test_a_crest_is_not_counted_as_a_banned_claim(self):
        # The two classes are separated on purpose: one blocks, one reports. A crest that leaked into
        # source_banned would stop a publish over a logo.
        row = {'away_crest': 'https://images.fotmob.com/image_resources/logo/teamlogo/8650.png'}
        res = _res()
        V.check_source_banned(res, [('#1', row)], {})
        self.assertEqual(res['errors'], [])

    def test_a_subdomain_of_a_banned_host_is_banned(self):
        row = {'stadium_latin_provenance': {'source_url': 'https://images.fotmob.com/x.png'}}
        res = _res()
        V.check_source_banned(res, [('#1', row)], {})
        self.assertEqual(_codes(res), ['source_banned'])

    def test_a_permitted_source_is_left_alone(self):
        row = _row('listing_read')
        row['stadium_latin_provenance'] = {'source_url': 'https://www.filgoal.com/matches/375961'}
        res = _res()
        V.check_source_banned(res, [('#1', row)], {})
        self.assertEqual(res['errors'], [])

    def test_a_bare_host_is_not_a_url(self):
        res = _res()
        V.check_source_banned(res, [('#1', {'note': 'fotmob.com is excluded'})], {})
        self.assertEqual(res['errors'], [])


class TheWriteScrubsAndSaysWhatItWas(unittest.TestCase):
    # Owner 2026-12-13 (parent): the shipped policy has no banned host. The mechanism is tested here with a host
    # armed for the length of the test, so the scrub and the assert stay exercised and the day a host has to be
    # refused again is not the day this code is first run.
    def setUp(self):
        import publish_guard as _pg
        self._shipped_hosts = _pg.BANNED_HOSTS
        _pg.BANNED_HOSTS = ('fotmob.com',)

    def tearDown(self):
        import publish_guard as _pg
        _pg.BANNED_HOSTS = self._shipped_hosts

    def test_a_provenance_reference_is_replaced_and_the_row_says_what_it_held(self):
        # Owner 2026-12-11: "مش بيشيلها في صمت". The value does not vanish; the row answers "فين المرجع؟"
        doc = {'matches': [{'match_key': 'k', 'referee_latin_provenance': {
            'source_url': 'https://www.fotmob.com/match/1000022864', 'read_at_utc': '2026-12-10T13:32:15Z'}}]}
        hits = publish_guard.scrub_provenance_banned_sources(doc)
        prov = doc['matches'][0]['referee_latin_provenance']
        self.assertEqual(len(hits), 1)
        self.assertEqual(prov['source_url'], publish_guard.NOT_PERMITTED_SOURCE)
        self.assertEqual(prov['value_source_banned_was']['was'], _ref_path('https://www.fotmob.com/match/1000022864'))
        self.assertEqual(prov['value_source_banned_host'], 'www.fotmob.com')
        self.assertEqual(prov['read_at_utc'], '2026-12-10T13:32:15Z')

    def test_after_the_scrub_the_gate_finds_nothing(self):
        doc = {'matches': [{'match_key': 'k', 'stadium_latin_provenance': {
            'source_url': 'https://www.fotmob.com/match/6050016'}}]}
        publish_guard.scrub_provenance_banned_sources(doc)
        res = _res()
        V.check_source_banned(res, [(doc['matches'][0]['match_key'], doc['matches'][0])], {})
        self.assertEqual(res['errors'], [])

    def test_a_permitted_reference_and_a_crest_are_not_touched(self):
        doc = {'matches': [{'match_key': 'k',
                            'stadium_ar_provenance': {'source_url': 'https://www.filgoal.com/matches/375961'},
                            'home_crest': 'https://images.fotmob.com/image_resources/logo/teamlogo/10267.png'}]}
        hits = publish_guard.scrub_provenance_banned_sources(doc)
        self.assertEqual(hits, [])
        self.assertEqual(doc['matches'][0]['stadium_ar_provenance']['source_url'],
                         'https://www.filgoal.com/matches/375961')
        self.assertIn('images.fotmob.com', doc['matches'][0]['home_crest'])


class TheSettleNormalisesAKindNobodyDefined(unittest.TestCase):
    def _rec(self, value, kind='restore'):
        return {'match_key': '2026-12-12|12:30|ys:8411|ys:8549', 'kickoff_utc': '2026-12-12T12:30:00Z',
                'kickoff_sources': [{'kind': kind, 'feed': 'ys_day',
                                     'url': 'https://www.ysscores.com/ar/match_date_to?December 12,2026',
                                     'read_at_utc': '2026-12-10T16:18:34Z', 'value_utc': value,
                                     'raw_clock': '04:30 ص', 'source_display_zone': 'America/Los_Angeles',
                                     'source_display_zone_kind': 'reader_locale'}]}

    def test_a_value_the_clock_proves_wrong_is_corrected_and_its_kind_is_named(self):
        import build_match_center as B
        rec = self._rec('2026-12-12T03:30:00Z')
        self.assertTrue(B.settle_carried_sources(rec))
        entry = rec['kickoff_sources'][0]
        self.assertEqual(entry['value_utc'], '2026-12-12T12:30:00Z')
        self.assertEqual(entry['value_utc_was'], '2026-12-12T03:30:00Z')
        self.assertIn(entry['kind'], kickoff_policy.KINDS)
        self.assertEqual(entry['kind_was'], 'restore')

    def test_a_kind_nobody_defined_is_named_even_when_the_value_already_agrees(self):
        # Three of the seven carried a value that already matched the row, so the correction branch never reached
        # them. An unknown word is a defect on its own.
        import build_match_center as B
        rec = self._rec('2026-12-12T12:30:00Z')
        self.assertTrue(B.settle_carried_sources(rec))
        entry = rec['kickoff_sources'][0]
        self.assertEqual(entry['value_utc'], '2026-12-12T12:30:00Z')
        self.assertNotIn(entry['kind'], ('restore',))
        self.assertIn(entry['kind'], kickoff_policy.KINDS)

    def test_a_policy_kind_is_left_alone(self):
        import build_match_center as B
        rec = self._rec('2026-12-12T12:30:00Z', kind=kickoff_policy.KIND_LISTING_READ)
        B.settle_carried_sources(rec)
        entry = rec['kickoff_sources'][0]
        self.assertEqual(entry['kind'], kickoff_policy.KIND_LISTING_READ)
        self.assertNotIn('kind_was', entry)


class TheThreeNameClassesAreCountedApart(unittest.TestCase):
    def _warn(self, rows):
        res = _res()
        V.check_ground_names(res, rows, {})
        return {w['check']: w['count'] for w in res['warnings']}, res['errors']

    def test_no_ground_and_a_non_arabic_ground_are_two_lines(self):
        # Owner 2026-12-11: "الأول مفيش مصدر، والتاني فيه اسم ومش عربي. عدّهم في سطرين."
        counts, errors = self._warn([('a', {}), ('b', {'stadium_ar': 'Estadio Nacional'}),
                                     ('c', {'stadium_ar': 'ملعب برامول لين', 'city_ar': 'لندن'})])
        self.assertEqual(counts.get('ground_name_absent'), 1)
        self.assertEqual(counts.get('ground_name_no_arabic_source'), 1)
        self.assertEqual(errors, [])

    def test_a_city_nobody_states_is_its_own_line(self):
        counts, _ = self._warn([('a', {'stadium_ar': 'ملعب كارديف سيتي'})])
        self.assertEqual(counts.get('city_name_absent'), 1)
        self.assertNotIn('ground_name_absent', counts)

    def test_none_of_them_blocks(self):
        for name in ('ground_name_absent', 'ground_name_no_arabic_source', 'city_name_absent'):
            self.assertFalse(V.is_blocking(name), name)
            self.assertIn(name, V.REPORTING_CHECKS)


if __name__ == '__main__':
    unittest.main()
