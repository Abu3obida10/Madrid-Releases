/* The pin must prove the fixture from the crosswalk, and say how much proof it had.
 *
 * Owner 2026-12-13: `2026-12-10|17:45|ys:9752|ys:7758` took `365:4828867` from another match because the pin
 * matched on a name and a kickoff minute and never asked for a team id - and the crosswalk it needed was already
 * loaded in the worker. The rule now: both ids in the crosswalk -> verified; one -> 0.99 and the same minute;
 * none -> refused.
 *
 * This test reads the payload the worker runs and the crosswalk it reads, so it fails if either side drifts.
 */
import fs from 'node:fs';
import path from 'node:path';
import assert from 'node:assert';

const ROOT = path.resolve(import.meta.dirname, '..');
const payload = fs.readFileSync(path.join(ROOT, 'worker', 'madrid-live.deployed'), 'utf8');

function moduleText(name) {
  const parts = payload.split(/^--[0-9a-zA-Z]{20,}\r?\n/m);
  for (const chunk of parts) {
    const head = chunk.split('\r\n\r\n')[0].split('\n\n')[0];
    if (head.includes(`name="${name}"`)) {
      return chunk.split(/\r?\n\r?\n/).slice(1).join('\r\n\r\n').replace(/\r?\n--[0-9a-zA-Z]{20,}--\s*$/, '');
    }
  }
  return '';
}

const worker = moduleText('worker.js');
const crosswalk = JSON.parse(fs.readFileSync(path.join(ROOT, 'ys_365_crosswalk.json'), 'utf8'));
const have = new Set((crosswalk.pairs || []).map((p) => p.ys_id));

let passed = 0;
function check(name, fn) { fn(); passed++; console.log('ok', name); }

check('the payload carries the one-id threshold', () => {
  assert.ok(worker.includes('PIN_ONE_MIN=0.99'), 'PIN_ONE_MIN=0.99 is missing from the payload');
});

check('a fixture with no crosswalk id is refused, not pinned unverified', () => {
  assert.ok(worker.includes("why:'no_team_id_refused'"), 'the no-id refusal is missing');
  assert.ok(!worker.includes("why:'no_team_id'}:{game:g.id,ok:'verified'"), 'the old unconditional unverified pin is back');
});

check('teamEvidence tells one id apart from none', () => {
  assert.ok(worker.includes("return {ok:false,why:'no_team_id',have:0}"), 'zero ids is not its own verdict');
  assert.ok(worker.includes("return {ok:false,why:'one_team_id',have:1}"), 'one id is not its own verdict');
});

check('the row carries pin_confidence', () => {
  assert.ok(worker.includes('pin_confidence:'), 'pin_confidence is not on the row');
});

check('the one-id branch demands the same minute', () => {
  const i = worker.indexOf("evid.why==='one_team_id'");
  assert.ok(i > 0, 'the one-id branch is missing');
  const window = worker.slice(i, i + 500);
  assert.ok(window.includes('Math.abs(f.ko-ko)!==0'), 'the one-id branch does not demand the same minute');
  assert.ok(window.includes('sum<PIN_ONE_MIN'), 'the one-id branch does not raise the name bar');
});

check('the row that took another match has one crosswalk id, and that one id is checked', () => {
  // ys:9752 is Trabzonspor, c365 950. ys:7758 has no id. So this fixture is the ONE-id case: the id that exists
  // must match the game's competitor on its own side, and a game carrying another club is refused on the id, not
  // on a name score. A first reading of the crosswalk called this fixture "no id" and it was wrong.
  assert.ok(have.has('ys:9752'), 'ys:9752 is no longer in the crosswalk');
  assert.ok(!have.has('ys:7758'), 'ys:7758 is now in the crosswalk');
  assert.ok(worker.includes("String(gh1)!==String(h365)"), 'the one-id home side is not checked against the game');
  assert.ok(worker.includes("String(ga1)!==String(a365)"), 'the one-id away side is not checked against the game');
});

check('a fixture with both ids in the crosswalk still has a path to verified', () => {
  const both = (crosswalk.pairs || []).filter((p) => have.has(p.ys_id));
  assert.ok(both.length > 0, 'the crosswalk is empty');
  assert.ok(worker.includes("conf:'both'"), 'the both-ids path is missing');
});

console.log(`pin confidence: ${passed} cases pass`);
