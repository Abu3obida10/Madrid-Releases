"""Which field gives the 365 id, and does the builder say so.

Fifteen entries in league_scorers_ar.json carry their 365 id as source_365_competition_id, which the builder never
read: they searched by name on every run. Name matching is what produced the Arabic collision groups, so an id
already in the file has to be used, and the run has to say which field supplied it - a fetch that returns an odd
shape must be traceable to the field it came from.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_league_scorers_ar as B  # noqa: E402



class TheIdTheBuilderReads(unittest.TestCase):
    def test_the_hand_verified_field_wins(self):
        comp = {'competition_id_365': '15', 'source_365_competition_id': '999'}
        assert B.given_id(comp) == ('15', 'competition_id_365')

    def test_the_source_field_is_read(self):
        assert B.given_id({'source_365_competition_id': 649}) == ('649', 'source_365_competition_id')

    def test_no_id_means_no_id(self):
        assert B.given_id({'competition_ar': 'الدوري المصري الممتاز'}) == (None, None)
        assert B.given_id({'competition_id_365': '', 'source_365_competition_id': None}) == (None, None)

    def test_an_id_is_always_a_string(self):
        # ids compare as exact strings elsewhere; an int that reaches a URL or a comparison as 649 is the same value
        # and a different type, which is how a filter silently matches nothing
        assert B.given_id({'source_365_competition_id': 7})[0] == '7'

    def test_the_builder_uses_the_helper_and_prints_the_field(self):
        src = open(os.path.join(ROOT, 'scripts', 'build_league_scorers_ar.py'), encoding='utf-8').read()
        assert 'given_id(comp)' in src
        assert "'  id   %s: %s from %s' % (name, given, id_field)" in src  # the log line names the field
        assert "competition_id_365') or ''" not in src  # the old single-field read is gone

    def test_the_fifteen_entries_that_carry_only_the_source_field_exist(self):
        import json
        doc = json.load(open(os.path.join(ROOT, 'league_scorers_ar.json'), encoding='utf-8'))
        only_source = [c for c in doc['competitions']
                       if c.get('source_365_competition_id') and not c.get('competition_id_365')]
        assert len(only_source) >= 15, len(only_source)
        for c in only_source:
            cid, field = B.given_id(c)
            assert cid and field == 'source_365_competition_id', c.get('competition_ar')
