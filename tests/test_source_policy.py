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
    """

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
