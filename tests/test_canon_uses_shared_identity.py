"""build_canon folds club names the same way the fixture identity does.

Owner 2026-12-07. build_canon carried its own norm, byte for byte the same folding as match_identity.norm_team. It now
calls the shared one, and this is the proof that the switch changed no name: every Arabic name in the canon table and in
the channel file folds to the same string under both. If a future edit to either folding splits them, a club resolves to
one cid in the canon and another in the join.
"""
import json
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import match_identity  # noqa: E402


def the_old_folding(s):
    s = re.sub(r'[\u064b-\u0652\u0640]', '', s or '')
    s = s.translate(str.maketrans('أإآىةؤئ', 'ااايهوي'))
    return re.sub(r'[^\w]+', '', s.lower())


def all_names():
    names = set()
    canon = json.load(open(os.path.join(ROOT, 'team_canon.json'), encoding='utf-8'))
    for t in canon.get('teams') or []:
        names.update(t.get('names_ar') or [])
    channels = json.load(open(os.path.join(ROOT, 'match_channels.json'), encoding='utf-8'))
    for m in channels.get('matches') or []:
        for f in ('home_name_ar', 'away_name_ar', 'home', 'away'):
            if m.get(f):
                names.add(m[f])
    return names


class SharedFolding(unittest.TestCase):
    def test_every_name_folds_the_same_under_both(self):
        split = [n for n in all_names() if the_old_folding(n) != match_identity.norm_team(n)]
        self.assertEqual(split, [])

    def test_build_canon_uses_the_shared_function(self):
        import build_canon
        self.assertIs(build_canon.norm, match_identity.norm_team)


if __name__ == '__main__':
    unittest.main()
