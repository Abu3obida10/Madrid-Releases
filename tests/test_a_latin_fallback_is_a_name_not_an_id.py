"""A fallback that is an id is not a fallback.

Parent 2026-12-18 06:50 Cairo: `latin_names()` handed `ys:101667` to a search where a Latin name belongs, so the
"try the Latin name" branch sent `query=ys:101667`, 365 answered nothing, and the row looked like a club nobody
could find while the fallback looked like it had been tried. Measured on the two feeds the map is built from:
match_scorers.json carried 910 `*_slug` values shaped `ys:<id>` against 56 real slugs, and the built map came out
580 entries of which 415 were ids. After the guard: 184 entries, 0 ids, 910 dropped.
"""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_events as B

ID_SHAPED = re.compile(r'^ys:\d+$')


class NoFallbackIsAnId(unittest.TestCase):
    def setUp(self):
        self._latin, self._dead, self._http = B.LATIN, list(B.DEAD_ALIASES), B.http_json

    def tearDown(self):
        B.LATIN, B.DEAD_ALIASES, B.http_json = self._latin, self._dead, self._http

    def test_the_two_feeds_that_carry_an_id_do_not_reach_the_map(self):
        def fake_http(url, *a, **kw):
            if 'ys_names' in url:
                # the ysscores map keys some teams by id instead of by a Latin name
                return {'teams': {'ys:101667': 'بريميرو دي اغوستو', 'Primero de Agosto': 'بريميرو دي اغوستو'}}
            return {'rows': [{'home_name_ar': 'كاشيوا ريسول', 'home_slug': 'ys:8699',
                              'away_name_ar': 'بوهانج ستيلرز', 'away_slug': 'pohang-steelers'}]}
        B.LATIN = {}
        del B.DEAD_ALIASES[:]
        B.http_json = fake_http
        got = B.latin_names()
        self.assertEqual(got.get(B.norm('بريميرو دي اغوستو')), 'Primero de Agosto')
        self.assertEqual(got.get(B.norm('بوهانج ستيلرز')), 'pohang steelers')
        self.assertNotIn(B.norm('كاشيوا ريسول'), got, 'an id-shaped slug must not become a fallback')
        for value in got.values():
            self.assertIsNone(ID_SHAPED.match(str(value)), 'a fallback value is a name: %r' % (value,))
        self.assertEqual(sorted(B.DEAD_ALIASES), ['ys:101667', 'ys:8699'])

    def test_the_map_this_repo_loads_carries_no_id(self):
        B.LATIN = {}
        del B.DEAD_ALIASES[:]
        got = B.latin_names()
        self.assertTrue(got, 'the map has to load something to be worth a guard')
        ids = [v for v in got.values() if ID_SHAPED.match(str(v))]
        self.assertEqual(ids, [], 'the published map still carries %d id-shaped fallbacks' % len(ids))


if __name__ == '__main__':
    unittest.main()
