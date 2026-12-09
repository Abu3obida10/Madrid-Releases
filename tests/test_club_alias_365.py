"""Tests for the documented club-name table between this repo's spelling and 365's.

The contract, all of it the owner's (2026-12-09): "التشابه اقتراح، والدليل تأكيد" - similarity proposes a pair,
evidence confirms it. So the table may not be built by a matcher, a pair without a fixture that shows both
spellings is refused, and one name may never be documented against two clubs.
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))
import club_alias_365 as A  # noqa: E402
import fixture_match as F  # noqa: E402


def write(doc):
    f = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8')
    json.dump(doc, f, ensure_ascii=False)
    f.close()
    return f.name


def pair(ours, theirs, kick='2026-12-13T05:00:00Z'):
    return {'ours': ours, 'c365': theirs,
            'evidence': [{'match_key': '2026-12-13|05:00|ys:1|ys:2', 'kickoff_utc': kick, 'c365_id': 9,
                          'our_opponent': 'كيوتو سانغا'}]}


class Table(unittest.TestCase):

    def test_every_pair_carries_the_fixture_that_confirms_it(self):
        t = A.load()
        self.assertEqual(t['refused'], [])
        self.assertGreaterEqual(len(t['pairs']), 21)
        for p in t['pairs']:
            ev = [e for e in p.get('evidence') or [] if e.get('kickoff_utc') and e.get('c365_id')]
            self.assertTrue(ev, 'no evidence on %r' % p['ours'])

    def test_a_pair_no_similarity_function_could_propose(self):
        # تشيبا / جيف يونايتد إيتشيهارا: almost no shared letters, and the same club. This is the pair that proves
        # the table is evidence and not a threshold.
        real = A._LOADED
        A._LOADED = {'pairs': [], 'refused': [], 'map': {}, 'generated_at': None}
        try:
            self.assertLess(F.team_sim('تشيبا', 'جيف يونايتد إيتشيهارا'), F.NAME_MIN)
        finally:
            A._LOADED = real
        self.assertTrue(A.same_club('تشيبا', 'جيف يونايتد إيتشيهارا'))
        self.assertEqual(F.team_sim('تشيبا', 'جيف يونايتد إيتشيهارا'), 1.0)

    def test_similarity_never_creates_a_pair(self):
        self.assertFalse(A.same_club('ماينتس', 'كولن'))
        self.assertFalse(A.same_club('الأهلي المصري', 'الأهلي طرابلس'))

    def test_a_pair_without_evidence_is_refused(self):
        path = write({'pairs': [{'ours': 'أ', 'c365': 'ب', 'evidence': []}]})
        t = A.load(path)
        self.assertEqual(t['pairs'], [])
        self.assertIn('no fixture in the evidence', t['refused'][0]['reason'])

    def test_a_pair_whose_two_spellings_are_the_same_name_is_refused(self):
        path = write({'pairs': [pair('ماينتس', 'ماينتس')]})
        t = A.load(path)
        self.assertEqual(t['pairs'], [])
        self.assertIn('same name', t['refused'][0]['reason'])

    def test_one_name_cannot_be_documented_against_two_clubs(self):
        path = write({'pairs': [pair('س', 'ص'), pair('س', 'ق')]})
        t = A.load(path)
        self.assertEqual(len(t['pairs']), 1)
        self.assertIn('cannot be two clubs', t['refused'][0]['reason'])

    def test_the_pair_confirms_the_name_not_the_kickoff(self):
        # the game is an hour away from the fixture: the documented pair does not move the window
        row = {'home_ar': 'كيوتو سانجا', 'away_ar': 'تشيبا', 'kickoff_utc': '2026-12-13T05:00:00Z'}
        games = [{'startTime': '2026-12-13T06:00:00Z', 'homeCompetitor': {'name': 'كيوتو سانغا'},
                  'awayCompetitor': {'name': 'جيف يونايتد إيتشيهارا'}}]
        g, _dec = F.pick(row, games, None)
        self.assertIsNone(g)

    def test_the_pair_resolves_the_fixture_at_its_own_kickoff(self):
        row = {'home_ar': 'كيوتو سانجا', 'away_ar': 'تشيبا', 'kickoff_utc': '2026-12-13T05:00:00Z'}
        games = [{'startTime': '2026-12-13T05:00:00Z', 'homeCompetitor': {'name': 'كيوتو سانغا'},
                  'awayCompetitor': {'name': 'جيف يونايتد إيتشيهارا'}, 'id': 7}]
        g, dec = F.pick(row, games, None)
        self.assertIsNotNone(g)
        self.assertEqual(dec['state'], F.RESOLVED)


if __name__ == '__main__':
    unittest.main()
