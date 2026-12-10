"""Nine ids carry a youth name, and every published row that carries one is a youth match.

2026-12-10: the number of decided names with «تحت N» was quoted as 22. That was rows, not ids: `data/team_names.json`
carries 9 such ids, and they appear on 64 published rows (23 in match_center, 21 in match_scorers, 20 in
match_stats). Measured on the published files: every one of those rows sits on «كأس العالم تحت 17 سنة», so a
youth name has never been printed on a senior match. This test holds the number and the property, so a tenth id -
or a youth name reaching a senior row - shows up here instead of on the screen.
"""
import json
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

YOUTH_IDS = {'5936', '5977', '6585', '74659', '78789', '78792', '201142', '685307', '1068865'}


def _ys_ids(match_key):
    return set(re.findall(r'ys:(\d+)', str(match_key or '')))


def _is_youth(competition):
    c = str(competition or '')
    return 'تحت' in c or 'ناشئ' in c


class AYouthNameIsOnlyPrintedOnAYouthMatch(unittest.TestCase):

    def test_nine_ids_carry_a_youth_name_and_no_others(self):
        teams = (json.load(open(os.path.join(ROOT, 'data', 'team_names.json'), encoding='utf-8')) or {}).get('teams') or []
        youth = {str(t['id']) for t in teams if t.get('id') and re.search(r'تحت\s*\d+', str(t.get('name') or ''))}
        self.assertEqual(youth, YOUTH_IDS,
                         'the set of ids with a youth name changed: read the new one before it ships')

    def test_every_published_row_carrying_one_is_a_youth_match(self):
        centre = json.load(open(os.path.join(ROOT, 'match_center.json'), encoding='utf-8'))['matches']
        competition_of = {r.get('match_key'): (r.get('competition_ar') or '') for r in centre}
        checked = 0
        senior = []
        unknown = []
        for name in ('match_center.json', 'match_stats.json', 'match_scorers.json'):
            d = json.load(open(os.path.join(ROOT, name), encoding='utf-8'))
            rows = d.get('matches') or d.get('rows') or []
            for r in rows:
                key = r.get('match_key')
                if not (_ys_ids(key) & YOUTH_IDS):
                    continue
                checked += 1
                # the competition comes from the centre by key: match_stats has no competition field at all
                if key not in competition_of:
                    # the centre does not carry this key, so nothing here can say whether the match is a youth
                    # one. Skipping it would let the one case that matters through: a youth name whose row lost
                    # or changed its key. Proven by putting a youth id on a senior row with a key the centre does
                    # not carry - the earlier version of this test stayed green on it.
                    unknown.append((name, key))
                    continue
                comp = competition_of[key]
                if comp and not _is_youth(comp):
                    senior.append((name, key, comp))
        self.assertGreater(checked, 0, 'no row carries a youth id, so this test proves nothing')
        self.assertEqual(senior, [], 'a youth name is printed on a match the centre says is not a youth competition')
        self.assertEqual(unknown, [], 'a row carrying a youth id has a match_key the centre does not carry, so '
                                      'nothing can say whether that match is a youth one: %r' % (unknown[:1],))


if __name__ == '__main__':
    unittest.main()
