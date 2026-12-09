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
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PREP = os.path.join(HERE, '..', 'scripts', 'lineups_lane', 'ss_prep.py')

HARNESS = r"""
const ENC = s => encodeURIComponent(s);
const CANNED = [
 [ENC('غزل المحلة'), {results: [{type: 'team', entity: {id: 58319, name: 'Ghazl El Mahalla FC',
   fieldTranslations: {nameTranslation: {ar: 'غزل المحلة'}}}}]}],
 [ENC('الأهلي المصري'), {results: [{type: 'team', entity: {id: 266626, name: 'National Bank of Egypt',
   fieldTranslations: {nameTranslation: {ar: 'البنك الأهلي'}}}}]}],
];
global.fetch = async (u) => { const p = String(u);
  for (const [k, v] of CANNED) if (p.indexOf('/search/teams?q=' + k) >= 0) return {ok: true, status: 200, json: async () => v};
  return {ok: true, status: 200, json: async () => ({events: [], seasons: [], results: []})}; };
const f = new Function('return (async () => {' + __SRC__ + '})()');
f().then(r => console.log(r)).catch(e => { console.log(JSON.stringify({error: e.message})); process.exit(2); });
"""


def _js_source():
    with open(PREP, encoding='utf-8') as fh:
        text = fh.read()
    body = re.search(r'JS = r"""(.*?)"""', text, re.S).group(1)
    cands = [{'k': '2026-12-10|18:00|ys:80591|ys:101745', 'h': 'غزل المحلة', 'a': 'الأهلي المصري',
              'comp': 'الدوري المصري', 'ko': 1796925600}]
    return body.replace('__CANDS__', json.dumps(cands, ensure_ascii=False)).replace('__ALIAS__', '{}')


@unittest.skipUnless(shutil.which('node'), 'node is not installed, so the JS half of the guard is unverified')
class TheGuardInsideTheResolver(unittest.TestCase):
    def test_the_bank_is_refused_and_the_row_says_why(self):
        src = _js_source()
        with tempfile.NamedTemporaryFile('w', suffix='.js', delete=False, encoding='utf-8') as fh:
            fh.write(HARNESS.replace('__SRC__', json.dumps(src)))
            path = fh.name
        try:
            out = subprocess.run(['node', path], capture_output=True, text=True, timeout=60)
        finally:
            os.unlink(path)
        self.assertEqual(out.returncode, 0, out.stderr[-800:])
        doc = json.loads(out.stdout.strip().splitlines()[-1])
        self.assertNotIn('error', doc, doc.get('error'))
        row = doc['rows'][0]
        self.assertEqual(row['how'], 'name-went-to-another-club')
        self.assertEqual([r['id'] for r in row['refused_a']], [266626])
        self.assertEqual(row['refused_h'], [])
        self.assertFalse(row.get('has_xi'))


if __name__ == '__main__':
    unittest.main()
