"""A published row never keeps a URL on a source the policy forbids.

Owner 2026-12-11: the centre row `2026-12-14|18:00|ys:585662|ys:103017` published a FotMob URL in
`kickoff_source`, and the correction that moved that row off 15:00Z rested on the same page. A row may not
carry a source we are not allowed to read: the scrub replaces it at the write, and the assert fails the
run by name when a shape the scrub does not know about still holds one.
"""
import json
import unittest
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import publish_guard as pg


def _doc():
    return {'schema': 4, 'matches': [{
        'match_key': '2026-12-14|18:00|ys:585662|ys:103017',
        'kickoff_source': 'https://www.fotmob.com/match/5996784',
        'stadium_ar_provenance': {'source_url': 'https://www.filgoal.com/matches/375961',
                                  'read_at_utc': '2026-12-10T13:32:15Z'},
        'kickoff_evidence': {'source_url': 'https://www.fotmob.com/match/5996784',
                             'says': 'the page states 18:00Z'},
    }]}


def case_a_banned_url_on_the_row_is_replaced_and_reported():
    doc = _doc()
    hits = pg.scrub_banned_sources(doc)
    row = doc['matches'][0]
    assert row['kickoff_source'] == pg.NOT_PERMITTED_SOURCE, row['kickoff_source']
    assert [h['path'] for h in hits] == ['matches[0].kickoff_source',
                                         'matches[0].kickoff_evidence.source_url'], hits


def case_a_banned_url_inside_evidence_is_reached_too():
    doc = _doc()
    pg.scrub_banned_sources(doc)
    assert doc['matches'][0]['kickoff_evidence']['source_url'] == pg.NOT_PERMITTED_SOURCE


def case_a_permitted_url_is_left_alone():
    doc = _doc()
    pg.scrub_banned_sources(doc)
    prov = doc['matches'][0]['stadium_ar_provenance']
    assert prov['source_url'] == 'https://www.filgoal.com/matches/375961'
    assert prov['read_at_utc'] == '2026-12-10T13:32:15Z'


def case_the_assert_names_the_file_and_the_host():
    doc = _doc()
    try:
        pg.assert_no_banned_sources(doc, 'match_center.json')
    except pg.BannedSource as e:
        msg = str(e)
        assert 'match_center.json' in msg and 'fotmob.com' in msg, msg
        assert 'matches[0].kickoff_source' in msg, msg
    else:
        raise AssertionError('a banned source must refuse the write')


def case_after_the_scrub_the_assert_passes():
    doc = _doc()
    pg.scrub_banned_sources(doc)
    pg.assert_no_banned_sources(doc, 'match_center.json')


def case_a_bare_host_is_not_a_url_and_is_not_touched():
    doc = {'note': 'fotmob.com is not permitted here'}
    assert pg.find_banned_sources(doc) == []
    pg.scrub_banned_sources(doc)
    assert doc['note'] == 'fotmob.com is not permitted here'


def case_a_subdomain_of_a_banned_host_is_banned():
    assert pg.is_banned_source('https://cdn.fotmob.com/x.png') is True
    assert pg.is_banned_source('https://notfotmob.com/x') is False


def case_a_list_of_sources_is_walked():
    doc = {'corroborated_by': ['https://www.fotmob.com/a', 'https://www.filgoal.com/b']}
    hits = pg.scrub_banned_sources(doc)
    assert doc['corroborated_by'] == [pg.NOT_PERMITTED_SOURCE, 'https://www.filgoal.com/b']
    assert hits[0]['path'] == 'corroborated_by[0]'


class SourcePolicy(unittest.TestCase):
    """The same eight cases, in the shape this repo's runner collects.

    scripts/run_tests.py drives unittest.TestLoader, so a module of bare functions collects nothing and
    a module that runs nothing is not a pass. Each method calls its case unchanged: no assertion here.

    Owner 2026-12-13 (parent): the shipped policy has no banned host - every source is carried, and the only limit is
    nothing behind a login or a captcha. The scrub, the assert and the predicate still exist and are still tested
    here, with a host armed for the length of each test: a mechanism nobody exercises is a mechanism that rots, and
    the day a host has to be refused again it must not be the day the code is first run.
    """

    def setUp(self):
        self._shipped = pg.BANNED_HOSTS
        pg.BANNED_HOSTS = ('fotmob.com',)

    def tearDown(self):
        pg.BANNED_HOSTS = self._shipped

    def test_a_banned_url_on_the_row_is_replaced_and_reported(self):
        case_a_banned_url_on_the_row_is_replaced_and_reported()

    def test_a_banned_url_inside_evidence_is_reached_too(self):
        case_a_banned_url_inside_evidence_is_reached_too()

    def test_a_permitted_url_is_left_alone(self):
        case_a_permitted_url_is_left_alone()

    def test_the_assert_names_the_file_and_the_host(self):
        case_the_assert_names_the_file_and_the_host()

    def test_after_the_scrub_the_assert_passes(self):
        case_after_the_scrub_the_assert_passes()

    def test_a_bare_host_is_not_a_url_and_is_not_touched(self):
        case_a_bare_host_is_not_a_url_and_is_not_touched()

    def test_a_subdomain_of_a_banned_host_is_banned(self):
        case_a_subdomain_of_a_banned_host_is_banned()

    def test_a_list_of_sources_is_walked(self):
        case_a_list_of_sources_is_walked()


class TheShippedPolicyHasNoBannedHost(unittest.TestCase):
    """Owner 2026-12-13 (parent): «متشلش اي مصادر مفيش اي شروط نهائي» - every source is carried."""

    def test_no_host_is_banned(self):
        self.assertEqual(pg.BANNED_HOSTS, (),
                         'a host is still refused, so a source the user said to carry is still dropped')
        self.assertFalse(pg.is_banned_source('https://www.fotmob.com/match/5996784'),
                         'the predicate still refuses a host the policy no longer names')
        self.assertEqual(pg.find_banned_sources(_doc()), [],
                         'the write path still finds something to remove')

    def test_the_url_the_old_policy_removed_is_rebuilt_from_the_row(self):
        doc = {'matches': [{'match_key': 'k', 'source_url': pg.NOT_PERMITTED_SOURCE,
                            'value_source_banned_host': 'www.fotmob.com',
                            'value_source_banned_was': 'https://www.fotmob.com/match/5996784'}]}
        out = pg.restore_banned_source_urls(doc)
        row = doc['matches'][0]
        self.assertEqual(row['source_url'], 'https://www.fotmob.com/match/5996784',
                         'the URL the old policy replaced was not put back from the row own evidence')
        self.assertEqual(out['restored'], 1)
        for k in pg.BANNED_RESIDUE:
            self.assertNotIn(k, row, 'a field recording a rule that no longer exists stayed on the row')

    def test_a_row_that_recorded_the_placeholder_as_its_value_is_not_given_an_invented_url(self):
        # Owner 2026-12-13 (parent): 601 published rows carried `value_source_banned_was = not_permitted_source` -
        # the placeholder recorded as if it were the value that was removed - and rebuilding host + path turned that
        # into `https://www.fotmob.com/not_permitted_source`, a URL that never existed. A link that is checkable and
        # false is worse than a value that stays missing, so the row keeps its placeholder and its evidence.
        doc = {'matches': [{'match_key': 'k', 'source_url': pg.NOT_PERMITTED_SOURCE,
                            'value_source_banned_host': 'www.fotmob.com',
                            'value_source_banned_was': pg.NOT_PERMITTED_SOURCE}]}
        out = pg.restore_banned_source_urls(doc)
        row = doc['matches'][0]
        self.assertEqual(out['unrestorable'], 1, 'the row was not counted as unrestorable')
        self.assertEqual(out['restored'], 0, 'a URL was built out of a placeholder')
        # 2026-12-18 (parent 09:42 EET): this asserted the placeholder stays on the row as evidence. The rule was
        # reversed on 2026-12-15 11:40 (parent, in `restore_banned_source_urls`): a field whose whole value is
        # `not_permitted_source` is deleted, not published as a word - a published file that mentions it tells a
        # reader a source is forbidden when the user has authorised every source. The evidence that the URL could not
        # be rebuilt is the counter.
        self.assertNotIn('source_url', row,
                         'a placeholder is deleted, not published as if it were a page')
        # 2026-12-15 11:40 (parent): the residue goes even when nothing was rebuilt from it - it is a claim about a
        # rule nobody holds any more. `unrestorable` is the count that survives, and the row stops telling a reader
        # that its source is forbidden.
        self.assertNotIn('value_source_banned_host', row)

    def test_a_url_that_already_names_a_page_is_not_overwritten(self):
        doc = {'matches': [{'source_url': 'https://www.filgoal.com/matches/1',
                            'value_source_banned_host': 'www.fotmob.com',
                            'value_source_banned_was': '/match/2'}]}
        out = pg.restore_banned_source_urls(doc)
        self.assertEqual(doc['matches'][0]['source_url'], 'https://www.filgoal.com/matches/1')
        self.assertEqual(out['kept'], 1)
        self.assertNotIn('value_source_banned_host', doc['matches'][0])

    def test_a_row_with_no_recorded_page_is_counted_not_invented(self):
        doc = {'matches': [{'source_url': pg.NOT_PERMITTED_SOURCE, 'value_source_banned_host': ''}]}
        out = pg.restore_banned_source_urls(doc)
        self.assertEqual(out['unrestorable'], 1)
        # the same reversal: nothing was invented and nothing was published as a word - the key is gone and the
        # counter says why.
        self.assertNotIn('source_url', doc['matches'][0],
                         'a placeholder is deleted, not published as if it were a page')
