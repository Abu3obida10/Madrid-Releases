"""The app's own stats key, written from the bytecode and run over the published files.

Owner 2026-12-07 (relayed 03:50Z): "the test has to fail before the change and pass after. Not a test written
afterwards to describe what the code does." So the format below is not imported from the build: it is the
instruction sequence the verifier read out of StatsBook.key in the 0.1.24 bytecode, written out again - pattern
"yyyy-MM-dd|HH:mm", zone UTC, format the kickoff, append "|ys:" plus the home ysId, append "|ys:" plus the away
ysId - with the ids from match_center's home_team_id/away_team_id, which is where MatchJson reads them.

StatsBook.parse then compares that string to matches[].match_key with exact string equality, no key_map and no
fallback, so a row that does not carry it is a fixture card the app cannot fill. Against the published file as
it stood at f84803e this fails on 276 rows; it passes once every keyable row carries the computed key.
"""
import datetime
import json
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def app_key(centre_row):
    """StatsBook.key, rebuilt from the instruction sequence."""
    ko = str(centre_row.get('kickoff_utc') or '').strip()
    home, away = centre_row.get('home_team_id'), centre_row.get('away_team_id')
    if not ko or home in (None, '') or away in (None, ''):
        return None
    dt = datetime.datetime.fromisoformat(ko.replace('Z', '+00:00'))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    dt = dt.astimezone(datetime.timezone.utc)
    return dt.strftime('%Y-%m-%d|%H:%M') + '|ys:' + str(home) + '|ys:' + str(away)


def load(name):
    return json.load(open(os.path.join(ROOT, name), encoding='utf-8'))


class StatsJoinKey(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stats = load('match_stats.json')
        cls.rows = cls.stats.get('matches') or []
        centre = load('match_center.json').get('matches') or []
        cls.by_fixture = {}
        for r in centre:
            nk = (r.get('kickoff_utc'), str(r.get('home_ar') or '').strip(), str(r.get('away_ar') or '').strip())
            if all(nk):
                cls.by_fixture[nk] = r
        cls.by_key = {r['match_key']: r for r in centre if r.get('match_key')}

    def centre_of(self, m):
        hit = self.by_fixture.get((m.get('kickoff_utc'), str(m.get('home_name_ar') or '').strip(),
                                   str(m.get('away_name_ar') or '').strip()))
        return hit if hit is not None else self.by_key.get(m.get('match_key'))

    def test_every_keyable_row_carries_the_key_the_app_computes(self):
        misses = []
        for m in self.rows:
            c = self.centre_of(m)
            if c is None:
                continue
            want = app_key(c)
            if want and m.get('match_key') != want:
                misses.append((m.get('match_key'), want))
        self.assertEqual(misses, [], 'the app computes a different key for %d of %d rows, so it finds no stats '
                                     'for them; first: %s' % (len(misses), len(self.rows), misses[:3]))

    def test_a_row_that_cannot_be_keyed_is_a_centre_gap(self):
        """The app cannot form the string either, so an unkeyable row is match_center's gap, not a stats defect.

        This also pins the allowance down: a row may only sit outside the app key when its centre row is
        genuinely missing a field the key needs, so a build that stops keying rows cannot hide here.
        """
        stuck = []
        for m in self.rows:
            c = self.centre_of(m)
            self.assertIsNotNone(c, 'no match_center row for %s' % m.get('match_key'))
            if app_key(c) is None:
                stuck.append(m.get('match_key'))
                missing = [f for f in ('kickoff_utc', 'home_team_id', 'away_team_id')
                           if c.get(f) in (None, '') or (f == 'kickoff_utc' and not str(c.get(f)).strip())]
                self.assertTrue(missing, '%s cannot be keyed but its centre row carries every field the key '
                                         'needs' % m.get('match_key'))
        self.assertTrue(stuck, 'no unkeyable rows at all: the allowance this test exists to bound is untested')

    def test_no_two_rows_share_a_key(self):
        keys = [m.get('match_key') for m in self.rows]
        self.assertEqual(len(keys), len(set(keys)), 'duplicate match_key in match_stats')

    def test_key_map_points_only_at_keys_a_row_carries(self):
        live = {m.get('match_key') for m in self.rows}
        dead = {k: v for k, v in (self.stats.get('key_map') or {}).items() if v not in live}
        self.assertEqual(dead, {}, '%d key_map target(s) point at a key no row carries: %s'
                                   % (len(dead), list(dead.items())[:3]))


if __name__ == '__main__':
    unittest.main()
