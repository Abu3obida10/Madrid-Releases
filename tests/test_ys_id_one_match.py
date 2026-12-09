"""One ys match id is one match: one kickoff instant and one pair of teams, in every published file.

Owner 2026-12-08 (parent, rule set at 11:37): identity is not the ys_match_id on its own, because most rows carry no
id at all - 2261 of 3212 rows across the five files have none. So this guards the id where it exists, on the one
fact that cannot be argued with: the same id must mean the same kickoff instant and the same two teams, in every
file that carries it.

Kickoff is used rather than the date label on purpose. Two files can print different `date` values for the same
instant and both be honest - the published `date` is the Cairo calendar day in some files and the UTC day in others
(6667260 carries kickoff 2026-12-02T23:00:00Z, which is 2026-12-03 in Cairo, and the files disagree on the label
while agreeing on the match). A differing kickoff has no such reading: it is two different matches under one id.

Reads the published copies at the repository root. A file that is not there is skipped, not failed.
"""
import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILES = ['match_center.json', 'match_channels.json', 'match_live.json', 'match_scorers.json', 'match_stats.json']


def rows_of(path):
    with open(path, encoding='utf-8') as f:
        doc = json.load(f)
    return doc.get('rows') or doc.get('matches') or []


def clean(value):
    if value in (None, '', 'None', 'null'):
        return None
    return str(value)


def pair_of(row):
    home = clean(row.get('home_team_id') or row.get('home_slug') or row.get('ys_home_team_id') or row.get('home_id'))
    away = clean(row.get('away_team_id') or row.get('away_slug') or row.get('ys_away_team_id') or row.get('away_id'))
    if home and away:
        return (home, away)
    home = row.get('home_ar') or row.get('home_name_ar') or row.get('home')
    away = row.get('away_ar') or row.get('away_name_ar') or row.get('away')
    if home and away:
        return (str(home).strip(), str(away).strip())
    return None


def id_pair(row):
    """The team pair only when both sides are ys team ids: a name pair cannot be compared with an id pair, and
    treating them as different would report every row that carries one and not the other."""
    home = clean(row.get('home_team_id') or row.get('home_slug') or row.get('ys_home_team_id') or row.get('home_id'))
    away = clean(row.get('away_team_id') or row.get('away_slug') or row.get('ys_away_team_id') or row.get('away_id'))
    bare = [part.replace('ys:', '') for part in (home, away)] if home and away else []
    if bare and all(part.isdigit() for part in bare):
        # the files prefix the same team id differently (ys:109373 and 109373), which is a spelling of the id, not a
        # second team, so the prefix is stripped before the pairs are compared.
        return tuple(bare)
    return None


def kickoff_of(row):
    kickoff = row.get('kickoff_utc') or ''
    return kickoff[:19] or None


class OneIdIsOneMatch(unittest.TestCase):
    def setUp(self):
        self.seen = {}
        for name in FILES:
            path = os.path.join(ROOT, name)
            if not os.path.exists(path):
                continue
            for row in rows_of(path):
                mid = clean(row.get('ys_match_id'))
                if not mid:
                    continue
                self.seen.setdefault(mid, {}).setdefault(name, set()).add(
                    (kickoff_of(row), id_pair(row)))

    # Owner 2026-12-08 (parent): this test documents four known cases where one ys_match_id still carries two
    # kickoffs across match_channels / match_live / match_scorers. It is expected to fail until those four are
    # fixed, and it must not be added to a workflow or to the gate. When the four are fixed this turns into an
    # unexpected success and fails on its own, which is the point: it is a forcing function, not a hidden skip.
    # 2026-12-09: the forcing function fired - the four kickoff sources were repaired, the test passes on its own
    # merits now, so the decorator comes off. If the four ever regress this fails loudly again, which is the point.
    def test_a_ys_match_id_never_carries_two_kickoffs_or_two_fixtures(self):
        # kickoff and team pair are collected separately: a file that carries the id but no team ids is not a second
        # match, and folding the two into one value would report every such row as a violation.
        bad = []
        for mid, per_file in self.seen.items():
            kickoffs = {k for values in per_file.values() for k, _pair in values if k}
            pairs = {p for values in per_file.values() for _k, p in values if p}
            if len(kickoffs) > 1 or len(pairs) > 1:
                bad.append((mid, {name: sorted(values) for name, values in per_file.items()}))
        self.assertEqual(
            bad, [],
            'the same ys_match_id is used for more than one match: %s' % (bad[:5],))

    def test_the_check_can_see_the_ids_it_claims_to_guard(self):
        self.assertGreater(len(self.seen), 100,
                           'no ys_match_id was read at all, so the check above proves nothing')


if __name__ == '__main__':
    unittest.main()
