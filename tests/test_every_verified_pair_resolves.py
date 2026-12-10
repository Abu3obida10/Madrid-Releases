"""Every pair in the evidence file has to resolve against the listing it describes.

The file is read in two places: `unmapped_coverage.classify` explains a refusal with it, and
`build_expected_lineups.verified_pair_game` turns it into a match. A pair whose recorded source names or kickoff can
never match the game it was read from passes the age guard, explains nothing, and leaves the fixture unmapped while
the evidence sits in the file looking healthy. This walks the whole file and resolves each pair against the game the
pair itself describes, so a dead entry fails here instead of in a report.
"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.join(HERE, '..')
sys.path.insert(0, os.path.join(REPO, 'scripts'))
os.environ.setdefault('LINEUPS_REPO', os.path.abspath(REPO))

import build_expected_lineups as bel  # noqa: E402

EVIDENCE = os.path.join(REPO, 'scripts', 'lineup_alias_evidence.json')


def pairs():
    with open(EVIDENCE, encoding='utf-8') as f:
        return json.load(f).get('pairs') or []


class EveryVerifiedPairResolves(unittest.TestCase):

    def test_the_file_carries_pairs(self):
        self.assertGreater(len(pairs()), 0)

    def test_each_pair_resolves_to_the_game_it_was_read_from(self):
        dead = []
        for p in pairs():
            row = {'match_key': '2026-01-01|00:00|ys:1|ys:2',
                   'canon': '2026-01-01T00:00:00Z|ys:1|ys:2',
                   'kickoff_utc': p['source_kickoff_utc'],
                   'home_ar': p['home_ar'], 'away_ar': p['away_ar'],
                   'competition_ar': p.get('competition_ar')}
            game = {'id': 1, 'startTime': p['source_kickoff_utc'],
                    'competitionDisplayName': p.get('source_competition_ar'),
                    'homeCompetitor': {'name': p['source_home_ar']},
                    'awayCompetitor': {'name': p['source_away_ar']}}
            got = bel.verified_pair_game(row, [game])
            if got is None or got.get('id') != 1:
                dead.append('%s x %s -> %s x %s' % (p['home_ar'], p['away_ar'],
                                                    p['source_home_ar'], p['source_away_ar']))
        self.assertEqual(dead, [], 'pairs recorded but never resolvable: %s' % dead)

    def test_a_pair_resolves_the_row_whichever_route_finds_it(self):
        # a pair is the fallback for a fixture the names cannot settle: where the names do settle it, the row says so
        # and the pair is not consulted. Either way the row must land on the game the pair describes.
        for p in pairs():
            row = {'match_key': '2026-01-01|00:00|ys:1|ys:2',
                   'canon': '2026-01-01T00:00:00Z|ys:1|ys:2',
                   'kickoff_utc': p['source_kickoff_utc'],
                   'home_ar': p['home_ar'], 'away_ar': p['away_ar']}
            game = {'id': 1, 'startTime': p['source_kickoff_utc'],
                    'homeCompetitor': {'name': p['source_home_ar']},
                    'awayCompetitor': {'name': p['source_away_ar']}}
            got, why = bel.resolve(row, [game], {})
            self.assertIn(why, (bel.BY_VERIFIED_PAIR, 'names_at_kickoff'),
                          '%s x %s' % (p['home_ar'], p['away_ar']))
            self.assertEqual(got['id'], 1)


if __name__ == '__main__':
    unittest.main()
