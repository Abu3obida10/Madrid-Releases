"""A goal post whose club name is shorter than the centre's is attributed, or named as a defect.

Owner 2026-12-16 (parent 23:18 EET). Al-Fayha x Al-Nassr (`2026-12-16|17:30|ys:582749|ys:101918`) finished 2-4 and
the centre serves `unknown`: fourteen goal posts were parked `not-attributed` because the post says "النصر" and the
centre says "النصر السعودي", and `sim` of the two keys is 0.333 against a threshold of 0.85.

These tests run the resolver **out of the shipped payload**, not a copy: `worker/madrid-live.deployed` is the live
payload byte for byte, so the module this test extracts is the module the worker runs. Three cases, the ones the
decision names: one match by both names is attributed; no match and more than one are both refused with a reason and
a count, so the caller records a named defect instead of dropping the event.
"""
import json
import os
import re
import subprocess
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAYLOAD = os.path.join(ROOT, 'worker', 'madrid-live.deployed')

RUNNER = r'''
import { attribute2, key } from './parse.mjs';
/* the worker builds its fixture list with key() on both names (worker: home:key(m.home_ar), away:key(m.away_ar)),
   and attribute() compares those keys against key(team) - so the fixture here is built the same way, not with raw
   names, or the strict pass would be measured against a shape the worker never produces. */
const f = (k, h, a) => ({ key: k, home: key(h), away: key(a) });
const fx = [f('k1', 'الفيحاء', 'النصر السعودي')];
const two = [f('k1', 'الفيحاء', 'النصر السعودي'), f('k2', 'الفيحاء', 'النصر الليبي')];
const out = {
  containment: attribute2('الفيحاء', 'النصر', fx),
  strict: attribute2('الفيحاء', 'النصر السعودي', fx),
  none: attribute2('فريق لا وجود له', 'فريق آخر', fx),
  ambiguous: attribute2('الفيحاء', 'النصر', two),
};
console.log(JSON.stringify(out));
'''


def module_text():
    """The parse.js module exactly as it is inside the multipart payload."""
    raw = open(PAYLOAD, encoding='utf-8').read()
    i = raw.index('name="parse.js"')
    start = raw.index('\n\n', i) + 2
    end = raw.index('\n--', start)
    return raw[start:end]


def run_resolver():
    with tempfile.TemporaryDirectory() as d:
        open(os.path.join(d, 'parse.mjs'), 'w', encoding='utf-8').write(module_text())
        open(os.path.join(d, 'run.mjs'), 'w', encoding='utf-8').write(RUNNER)
        out = subprocess.run(['node', 'run.mjs'], cwd=d, capture_output=True, text=True, timeout=60)
        assert out.returncode == 0, 'node refused the payload module: %s' % (out.stderr or '')[:400]
        return json.loads(out.stdout.strip().splitlines()[-1])


def test_one_match_by_both_names_is_attributed():
    got = run_resolver()['containment']
    assert got['why'] == 'containment', got
    assert got['cands'] == 1
    assert got['match']['f']['key'] == 'k1'
    assert got['match']['side'] == 'home'
    assert got['match']['via'] == 'containment'


def test_the_strict_pass_still_answers_first():
    got = run_resolver()['strict']
    assert got['why'] == 'strict', got
    assert got['match']['f']['key'] == 'k1'


def test_names_that_match_nothing_are_refused_with_a_count():
    got = run_resolver()['none']
    assert got['match'] is None
    assert got['why'] == 'no-candidate'
    assert got['cands'] == 0


def test_two_candidates_are_ambiguity_and_no_choice_is_made():
    got = run_resolver()['ambiguous']
    assert got['match'] is None, 'the resolver guessed between two fixtures'
    assert got['why'] == 'ambiguous'
    assert got['cands'] == 2


def test_the_worker_records_the_reason_and_the_binding():
    raw = open(PAYLOAD, encoding='utf-8').read()
    assert "return this.park(c,p,'not-attributed:'+A2.why)" in raw, 'a refused goal is parked without its reason'
    assert "e:'goal not attributed ('+A2.why+')" in raw, 'a refused goal is not written to err'
    assert "via:'containment'" in raw, 'a containment binding is not logged'
    assert 'retryParkedGoals' in raw, 'a goal parked before the resolver could read it is never retried'
    assert "home:key(m.home_ar||'')" in raw, 'the fixture list no longer carries keys, so this test measures a shape the worker does not produce'


def test_the_payload_comments_are_balanced():
    raw = open(PAYLOAD, encoding='utf-8').read()
    assert raw.count('/*') == raw.count('*/')
