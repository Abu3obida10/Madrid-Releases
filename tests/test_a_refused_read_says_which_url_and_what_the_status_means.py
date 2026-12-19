"""A refused read names the url and what the status says, instead of handing back a status code.

Owner 2026-12-19 (parent 20:05 EET): "http 404 كود HTTP، مش سبب." Measured that evening with the ids the parent
named: https://www.fotmob.com/match/5996772 answers 200 and carries matchId=5996772, while
https://www.fotmob.com/api/matchDetails?matchId=5996772 answers 404 with an empty body - and /api/matches?date=...
answers 404 for every id too. The id was right and the read path was gone, and the row said "http 404".
"""
import os, sys, urllib.error
from unittest import mock
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
import build_match_stats as S

URL = 'https://www.fotmob.com/api/matchDetails?matchId=5996772'


def _raise(code):
    return urllib.error.HTTPError(URL, code, 'x', {}, None)


def test_a_404_names_the_url_and_says_it_may_be_the_reader():
    with mock.patch('urllib.request.urlopen', side_effect=_raise(404)):
        body, why = S.fetch(URL)
    assert body is None
    assert why.startswith('fotmob_rejected_the_read')
    assert URL in why
    assert 'the reader, not the fixture' in why


def test_a_403_says_blocked_and_names_the_url():
    with mock.patch('urllib.request.urlopen', side_effect=_raise(403)):
        body, why = S.fetch(URL)
    assert why.startswith('fotmob_blocked_the_read')
    assert URL in why


def test_any_other_status_carries_the_code_and_the_url():
    with mock.patch('urllib.request.urlopen', side_effect=_raise(500)):
        body, why = S.fetch(URL)
    assert why.startswith('fotmob_http_500')
    assert URL in why
