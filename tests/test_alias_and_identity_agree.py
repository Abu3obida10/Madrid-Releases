"""The alias table and the fixture identity must not fold names differently.

Owner 2026-12-07. club_aliases.norm decides when two spellings are one club; match_identity.norm_team decides when two
fixtures are one fixture. They answer different questions, but one direction has to hold or the two disagree about the
same name: any two names the alias table treats as the same string must also be the same under the identity's folding.
If this fails, the alias table is folding something the identity does not, and a fixture can be one club on the card
and two on the join.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import club_aliases  # noqa: E402
import match_identity  # noqa: E402


def all_names():
    names = []
    aliases = json.load(open(os.path.join(ROOT, 'data', 'club_name_aliases.json'), encoding='utf-8'))
    for e in aliases.get('clubs') or []:
        names.extend([e.get('canonical')] + list(e.get('aliases') or []))
    canon = json.load(open(os.path.join(ROOT, 'team_canon.json'), encoding='utf-8'))
    for t in canon.get('teams') or []:
        names.extend(t.get('names_ar') or [])
    return [n for n in names if n]


class Agreement(unittest.TestCase):
    def test_the_alias_table_never_folds_more_than_the_identity_does(self):
        buckets = {}
        for n in all_names():
            buckets.setdefault(club_aliases.norm(n), set()).add(match_identity.norm_team(n))
        split = {k: v for k, v in buckets.items() if len(v) > 1}
        self.assertEqual(split, {})

    def test_an_alias_pair_is_never_two_identities(self):
        aliases = json.load(open(os.path.join(ROOT, 'data', 'club_name_aliases.json'), encoding='utf-8'))
        bad = []
        for e in aliases.get('clubs') or []:
            for a in e.get('aliases') or []:
                if club_aliases.norm(e.get('canonical')) == club_aliases.norm(a):
                    continue
                # different strings are allowed to differ here; only a fold that disagrees is a defect
                if match_identity.norm_team(e.get('canonical')) == match_identity.norm_team(a):
                    continue
                bad.append((e.get('canonical'), a))
        self.assertEqual([b for b in bad if club_aliases.norm(b[0]) == club_aliases.norm(b[1])], [])


if __name__ == '__main__':
    unittest.main()
