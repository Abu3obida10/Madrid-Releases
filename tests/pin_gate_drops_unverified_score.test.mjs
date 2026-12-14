// The owner's rule (parent 14:20 Cairo): a row whose pin is not verified publishes NO score.
// This test measures that rule on the payload's own function, with the two cases that matter:
// a verified pin keeps its score, an unverified pin loses it and says why.
import fs from 'node:fs';
import assert from 'node:assert/strict';

const src = fs.readFileSync(new URL('../worker/madrid-live.deployed', import.meta.url), 'utf8');
const m = src.match(/function __pinGate\(rows,pinEv\)\{[\s\S]*?\n\}\n/);
assert.ok(m, '__pinGate must exist in the payload');
const __pinGate = new Function(`${m[0]}; return __pinGate;`)();

const rows = {
  'verified':   { status: 'LIVE', home_goals: 2, away_goals: 1, score_365_folded: '2-1', score_365_state: 'folded', score_source: '365_score', score_state: null },
  'stale':      { status: 'LIVE', home_goals: 0, away_goals: 0, score_365_folded: '0-0', score_365_state: 'folded', score_source: '365_score', score_state: null },
  'nopin':      { status: 'HT',   home_goals: 1, away_goals: 0, score_365_folded: '1-0', score_365_state: 'folded', score_source: '365_score', score_state: null },
  'finished':   { status: 'FT',   home_goals: 2, away_goals: 2, score_365_folded: '2-2', score_365_state: 'folded', score_source: '365_score', score_state: null },
};
const pins = {
  'verified': { game: 1, ok: 'verified', conf: 'both' },
  'stale':    { game: 4795655, ok: 'unverified', why: 'game_not_in_feed', source: 'dyn', conf: 'stale_pin' },
  'finished': { game: 4700001, ok: 'unverified', why: 'game_not_in_feed', source: 'dyn', conf: 'stale_pin' },
};

const dropped = __pinGate(rows, pins);

assert.deepEqual(dropped, ['stale'], 'only the unverified pin is dropped');
assert.equal(rows['verified'].home_goals, 2, 'a verified pin keeps its score');
assert.equal(rows['verified'].away_goals, 1, 'a verified pin keeps its score');
assert.equal(rows['nopin'].home_goals, 1, 'a row with no pin entry at all is untouched');

assert.equal(rows['stale'].home_goals, null, 'unverified pin: no score');
assert.equal(rows['stale'].away_goals, null, 'unverified pin: no score');
assert.equal(rows['stale'].score_365_folded, null, 'the folded score goes too');
assert.equal(rows['stale'].score_365_state, 'pin_unverified');
assert.equal(rows['stale'].score_state, 'pin_unverified', 'the row says why it has no score');
assert.equal(rows['stale'].score_source, null, 'no source is claimed for a score that is not published');
assert.deepEqual(rows['stale'].score_dropped.pin, pins['stale'], 'the evidence stays on the row');
assert.equal(rows['stale'].score_dropped.had_score, true, 'the row records that a number was withheld');

// the owner's correction (14:28 Cairo): a finished row keeps the score its own page gave it
assert.equal(rows['finished'].home_goals, 2, 'an FT row keeps its score: an old pin verdict does not make it wrong');
assert.equal(rows['finished'].away_goals, 2, 'an FT row keeps its score');
assert.equal(rows['finished'].score_state, null, 'an FT row is not relabelled');
assert.equal(rows['finished'].score_dropped, undefined, 'nothing is recorded as withheld on an FT row');
console.log('pin gate: 16 assertions passed');
