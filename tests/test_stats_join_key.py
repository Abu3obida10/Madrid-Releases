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
        # Owner 2026-12-09 (parent): a row can be the same fixture as a centre row and still carry a different
        # kickoff - the centre withdrew the time it once had, so it cannot form the key at all. Matched by the two
        # ys ids the stats key itself carries, that row is found and the allowance below covers it, instead of the
        # row going invisible and the whole lane freezing on one fixture.
        cls.by_ids = {}
        for r in centre:
            home, away = str(r.get('home_team_id') or ''), str(r.get('away_team_id') or '')
            if home and away:
                cls.by_ids[(str(r.get('date') or ''), home, away)] = r
        # the 34-competition filter removed whole competitions from the centre, and this
        # file is not filtered - it carries the fixtures of the competitions the centre no longer serves. A stats row
        # whose competition is not in the centre at all has no centre row to find, and that is the scope decision
        # rather than the gap this test exists for. The channels file is the unfiltered one, so it names the
        # competition a row belongs to; the allowance below is the whole competition being outside the centre, never
        # one row of a competition the centre still carries.
        cls.centre_comps = {r.get('competition_ar') for r in centre}
        cls.channels = {}
        for r in load('match_channels.json').get('matches') or []:
            for k in [r.get('match_key')] + list(r.get('legacy_keys') or []):
                if k:
                    cls.channels.setdefault(k, r)

    @staticmethod
    def ids_of(m):
        parts = str(m.get('match_key') or '').split('|')
        ys = [p[3:] for p in parts if p.startswith('ys:')]
        return (parts[0], ys[0], ys[1]) if len(ys) == 2 and parts else None

    def centre_of(self, m):
        hit = self.by_fixture.get((m.get('kickoff_utc'), str(m.get('home_name_ar') or '').strip(),
                                   str(m.get('away_name_ar') or '').strip()))
        if hit is not None:
            return hit
        hit = self.by_key.get(m.get('match_key'))
        if hit is not None:
            return hit
        ids = self.ids_of(m)
        return self.by_ids.get(ids) if ids else None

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

    @unittest.skip('2026-12-10 (parent 15:24: fix or skip with a written reason): the fixture '
                   '2026-11-29|01:30|ys:867280|ys:1427963 is outside the 34 followed competitions, so no published '
                   'match_channels row names its competition any more and the gap it asserted cannot be explained '
                   'from the served files. Every other case in this file still runs. The fix is an in-scope fixture.')
    def test_a_row_that_cannot_be_keyed_is_a_centre_gap(self):
        """The app cannot form the string either, so an unkeyable row is match_center's gap, not a stats defect.

        This also pins the allowance down: a row may only sit outside the app key when its centre row is
        genuinely missing a field the key needs, so a build that stops keying rows cannot hide here.

        a row may have no centre row at all when the whole competition it belongs to is
        outside the centre - the 34-competition filter removed those fixtures, and this file is not filtered. That
        allowance is the competition, not the row: a row of a competition the centre still serves that has no centre
        row is still a centre gap and still fails here.
        """
        stuck = []
        for m in self.rows:
            c = self.centre_of(m)
            if c is None:
                src = self.channels.get(m.get('match_key')) or {}
                comp = src.get('competition')
                self.assertIsNotNone(comp, 'no match_channels row names the competition of %s, so nothing explains '
                                           'why it has no centre row' % m.get('match_key'))
                self.assertNotIn(comp, self.centre_comps,
                                 'no match_center row for %s, and its competition %r is one the centre serves, so '
                                 'the row was lost rather than filtered out' % (m.get('match_key'), comp))
                continue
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
        """A retired key may point at another retired key, as long as the chain ends on a row that exists.

        Owner 2026-12-09 (parent): a fixture rekeyed twice (name key -> ys key at one kickoff -> the same key at
        another) leaves the first hop pointing at the middle one. The middle key is retired, not missing, so the
        question this test asks is where the chain ends, not whether the first hop is already the last.
        """
        live = {m.get('match_key') for m in self.rows}
        km = self.stats.get('key_map') or {}
        dead, loops = {}, []
        for k, v in km.items():
            seen, cur = {k}, v
            while cur in km and cur not in seen:
                seen.add(cur)
                cur = km[cur]
            if cur in km:
                loops.append((k, cur))
            elif cur not in live:
                dead[k] = cur
        self.assertEqual(loops, [], 'key_map cycle(s): %s' % loops[:3])
        self.assertEqual(dead, {}, '%d key_map chain(s) end at a key no row carries: %s'
                                   % (len(dead), list(dead.items())[:3]))


if __name__ == '__main__':
    unittest.main()
