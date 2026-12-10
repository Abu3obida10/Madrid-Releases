"""The guard inside the resolver script, run for real.

The name guard has to run where the search runs, so it lives twice: as Python in ss_name_guard.py and as JS inside
ss_prep.py. Two copies drift, so this test pulls the JS out of ss_prep.py and runs it against the two searches that
went wrong, with the network stubbed. It skips (loudly) when node is not installed rather than pretending to pass.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PREP = os.path.join(HERE, '..', 'scripts', 'lineups_lane', 'ss_prep.py')
# `ss_prep` is imported by bare name inside one of the tests, and it lives in the lane directory. Without this line
# the import only resolves when a runner has put that directory on sys.path, and `python3 -m unittest
# tests.test_ss_resolver_guard` from the repo root fails with ModuleNotFoundError.
sys.path.insert(0, os.path.join(HERE, '..', 'scripts', 'lineups_lane'))

HARNESS = r"""
const ENC = s => encodeURIComponent(s);
const TEAMS = [
 [ENC('غزل المحلة'), {results: [{type: 'team', entity: {id: 58319, name: 'Ghazl El Mahalla FC',
   fieldTranslations: {nameTranslation: {ar: 'غزل المحلة'}}}}]}],
 [ENC('الأهلي المصري'), {results: [{type: 'team', entity: {id: 266626, name: 'National Bank of Egypt',
   fieldTranslations: {nameTranslation: {ar: 'البنك الأهلي'}}}}]}],
 [ENC('أندرلخت'), {results: [{type: 'team', entity: {id: 90144, name: 'Anderlecht U19',
   fieldTranslations: {nameTranslation: {ar: 'أندرلخت تحت 19'}}}}]}],
 [ENC('ليون'), {results: [
   {type: 'team', entity: {id: 1649, name: 'Olympique Lyonnais', fieldTranslations: {nameTranslation: {ar: 'ليون'}}}},
   {type: 'team', entity: {id: 36534, name: 'Club León', fieldTranslations: {nameTranslation: {ar: 'ليون'}}}}]}],
];
const TOURS = [
 [ENC('الدوري العراقي'), {results: [
   {type: 'uniqueTournament', entity: {id: 25360, name: 'Iraqi Premier League',
     fieldTranslations: {nameTranslation: {ar: 'الدوري الممتاز العراقي'}}}}]}],
 [ENC('الدوري المصري'), {results: [
   {type: 'uniqueTournament', entity: {id: 808, name: 'Egyptian Premier League',
     fieldTranslations: {nameTranslation: {ar: 'الدوري المصري الممتاز'}}}},
   {type: 'uniqueTournament', entity: {id: 10536, name: 'Egyptian Second Division A',
     fieldTranslations: {nameTranslation: {ar: 'الدوري المصري الدرجة الثانية (أ)'}}}}]}],
 [ENC('الدوري السوداني الممتاز'), {results: [
   {type: 'uniqueTournament', entity: {id: 185, name: 'Stoiximan Super League',
     fieldTranslations: {nameTranslation: {ar: 'الدوري اليوناني الممتاز ستويكسي مان'}}}},
   {type: 'uniqueTournament', entity: {id: 152, name: 'SuperLiga României',
     fieldTranslations: {nameTranslation: {ar: 'الدوري الروماني الممتاز'}}}}]}],
];
global.fetch = async (u) => { const p = String(u);
  if (global.__REFUSE_TEAMS__ && p.indexOf('/search/teams?q=') >= 0) return {ok: false, status: 403, json: async () => ({})};
  for (const [k, v] of TEAMS) if (p.indexOf('/search/teams?q=' + k) >= 0) return {ok: true, status: 200, json: async () => v};
  for (const [k, v] of TOURS) if (p.indexOf('/search/all?q=' + k) >= 0) return {ok: true, status: 200, json: async () => v};
  return {ok: true, status: 200, json: async () => ({events: [], seasons: [], results: []})}; };
const f = new Function('return (async () => {' + __SRC__ + '})()');
f().then(r => console.log(r)).catch(e => { console.log(JSON.stringify({error: e.message})); process.exit(2); });
"""


BILBAO = {'k': '2026-12-10|18:00|ys:80591|ys:101745', 'h': 'غزل المحلة', 'a': 'الأهلي المصري',
          'comp': 'الدوري المصري', 'ko': 1796925600}
IRAQ = {'k': '2026-12-10|12:00|ys:2344638|ys:53920209', 'h': 'الموصل', 'a': 'غاز الشمال',
        'comp': 'الدوري العراقي', 'ko': 1796904000}
EGYPT = {'k': '2026-12-10|18:00|ys:101752|ys:101745', 'h': 'غزل المحلة', 'a': 'الأهلي المصري',
         'comp': 'الدوري المصري', 'ko': 1796925600}
SUDAN = {'k': '2026-12-10|13:00|ys:95923155|ys:6863488', 'h': 'كوبر', 'a': 'حي الوادي نيالا',
         'comp': 'الدوري السوداني الممتاز', 'ko': 1796908800}
ANDERLECHT = {'k': '2026-12-10|18:00|ys:9001|ys:101745', 'h': 'أندرلخت', 'a': 'غزل المحلة',
              'comp': 'الدوري المصري', 'ko': 1796925600}
LYON = {'k': '2026-12-10|18:00|ys:9002|ys:101745', 'h': 'ليون', 'a': 'غزل المحلة',
        'comp': 'الدوري المصري', 'ko': 1796925600}


def _js_source(cands):
    with open(PREP, encoding='utf-8') as fh:
        text = fh.read()
    body = re.search(r'JS = r"""(.*?)"""', text, re.S).group(1)
    return body.replace('__CANDS__', json.dumps(cands, ensure_ascii=False)).replace('__ALIAS__', '{}')


def _run(cands, refuse_teams=False):
    src = _js_source(cands)
    with tempfile.NamedTemporaryFile('w', suffix='.js', delete=False, encoding='utf-8') as fh:
        fh.write(HARNESS.replace('__SRC__', json.dumps(src)).replace(
            'const ENC =', 'global.__REFUSE_TEAMS__ = %s;\nconst ENC =' % ('true' if refuse_teams else 'false')))
        path = fh.name
    try:
        out = subprocess.run(['node', path], capture_output=True, text=True, timeout=60)
    finally:
        os.unlink(path)
    if out.returncode != 0:
        raise AssertionError(out.stderr[-800:] or out.stdout[-800:])
    doc = json.loads(out.stdout.strip().splitlines()[-1])
    if 'error' in doc:
        raise AssertionError(doc['error'])
    return doc


@unittest.skipUnless(shutil.which('node'), 'node is not installed, so the JS half of the guard is unverified')
class TheGuardInsideTheResolver(unittest.TestCase):
    def test_the_bank_is_refused_and_the_row_says_why(self):
        row = _run([BILBAO])['rows'][0]
        self.assertEqual(row['how'], 'name-went-to-another-club')
        self.assertEqual([r['id'] for r in row['refused_a']], [266626])
        self.assertEqual(row['refused_h'], [])
        self.assertFalse(row.get('has_xi'))

    def test_a_competition_that_is_another_league_is_refused(self):
        """«الدوري السوداني الممتاز» comes back as the Greek and the Romanian league. Every fixture in that
        competition would be poisoned at once, so the tournament is refused and carried on the row."""
        row = _run([SUDAN])['rows'][0]
        self.assertEqual(sorted(c['id'] for c in row['refused_comps']), [152, 185])
        self.assertIsNone(row.get('ev'))
        self.assertEqual(row['how'], 'searched-and-absent')

    def test_a_youth_side_is_refused_where_the_search_runs(self):
        """The level rule lives twice, so it is checked where the resolver runs it: a name whose only hit is
        the U19 side of the right club keeps no id and the row says why."""
        row = _run([ANDERLECHT])['rows'][0]
        self.assertEqual([r['id'] for r in row['refused_h']], [90144])
        self.assertEqual(row['how'], 'name-went-to-another-club')

    def test_two_clubs_answering_to_one_name_take_no_id(self):
        """«ليون» is Olympique Lyonnais and Club León in the source's own Arabic. The row records the ambiguity
        instead of taking the first two ids it kept."""
        row = _run([LYON])['rows'][0]
        self.assertEqual(row['how'], 'two_candidates')
        self.assertIsNone(row.get('ev'))

    def test_a_word_moved_is_still_the_same_competition(self):
        """«الدوري العراقي» against «الدوري الممتاز العراقي»: one word moved, one default qualifier added. The
        guard used to refuse this, and a guard that fires on a healthy name is worse than no guard."""
        row = _run([IRAQ])['rows'][0]
        self.assertEqual(row['refused_comps'], [])

    def test_the_second_division_is_not_the_premier_league(self):
        """Our name «الدوري المصري» contains the second division's name word for word. The qualifier decides."""
        row = _run([EGYPT])['rows'][0]
        refused = [c['id'] for c in row['refused_comps']]
        self.assertEqual(refused, [10536])
        self.assertNotIn(808, refused)   # the premier league is kept, the second division is not

    def test_a_search_that_never_answered_does_not_claim_the_source_is_empty(self):
        """A 403 is not "the source has no club by that name". The row carries the difference per side, and the
        row-level `how` says could_not_ask instead of searched-and-absent."""
        row = _run([BILBAO], refuse_teams=True)['rows'][0]
        self.assertEqual(row['how'], 'could_not_ask')
        self.assertEqual(row['state_h'], 'could_not_ask')
        self.assertEqual(row['state_a'], 'could_not_ask')
        self.assertEqual(row['searched'], {'h': False, 'a': False})


class TheScope(unittest.TestCase):
    """The owner's own list is the scope. «الـ34 هي النطاق، مش الدوري المصري والمغربي»."""

    def test_the_list_is_read_from_the_table_the_app_reads(self):
        import ss_prep
        followed, mapping = ss_prep.scope_of()
        self.assertEqual(len(followed), 34)
        self.assertTrue(ss_prep.in_scope('كأس العالم تحت 17 سنة', followed, mapping))
        self.assertTrue(ss_prep.in_scope('الدوري المصري', followed, mapping))     # maps_to «دوري ORA»
        self.assertFalse(ss_prep.in_scope('الدوري السوداني الممتاز', followed, mapping))
        self.assertFalse(ss_prep.in_scope('دوري الدرجة الثانية المصري', followed, mapping))  # maps_to null


if __name__ == '__main__':
    unittest.main()
