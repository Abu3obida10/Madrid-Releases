// node tests/in_play_now_is_the_state_count.test.mjs
// 2026-12-15 (parent 14:29 Cairo): `in_play` on /debug is the number the alarm wakes on, and by design it prefers
// the SERVED count while that snapshot is under 300 s old (payload: st.inPlay=((st.inPlayServedAt&&...)?st.inPlayServed:__inPlay)).
// Measured today at 12:19-12:21Z: live_n 1 with in_play 0, because the snapshot predated the kickoff while the state
// already had the row. That is correct for the alarm and wrong for a reader - a monitoring number that lags up to
// five minutes reads as "nothing is live" on a live match.
//
// So the state count gets its own name, beside it, and the alarm gate is not touched: one line assigns it, one line
// publishes it. This test runs those shipped lines out of the payload with a fake state, so it proves the number
// rather than the shape of the diff.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const payload = readFileSync(new URL('../worker/madrid-live.deployed', import.meta.url), 'utf8');

const start = payload.indexOf('const __inPlay=Object.values(st.m');
assert.ok(start >= 0, 'the shipped payload still computes __inPlay');
const endMark = 'st.inPlayNow=__inPlay;';
const end = payload.indexOf(endMark, start);
assert.ok(end >= 0, 'the shipped payload publishes in_play_now from __inPlay');
const block = payload.slice(start, end + endMark.length);

// the shipped lines, run against a fake durable state
const run = new Function('st', 'now', block + '\nreturn {in_play:st.inPlay, in_play_now:st.inPlayNow, in_play_state:st.inPlayState};');

const NOW = Date.parse('2026-12-15T12:25:00.000Z');
const live = (off) => ({ status365: 'LIVE', lastSeenAt: NOW - 5000, off: off === true });

// 1. the case measured today: one live row in state, the served snapshot 2 s old and empty
let out = run({ m: { k1: live() }, inPlayServed: 0, inPlayServedAt: NOW - 2000 }, NOW);
assert.equal(out.in_play_now, 1, 'in_play_now reads the state, not the snapshot');
assert.equal(out.in_play, 0, 'the alarm gate still prefers the fresh served snapshot - untouched');
assert.equal(out.in_play_state, 1, 'in_play_state keeps its meaning');

// 2. the snapshot goes stale (over 300 s): the gate falls back to state, and the two numbers agree
out = run({ m: { k1: live() }, inPlayServed: 0, inPlayServedAt: NOW - 400e3 }, NOW);
assert.equal(out.in_play, 1, 'past 300 s the gate falls back to the state count');
assert.equal(out.in_play_now, 1, 'and in_play_now already said so');

// 3. a served snapshot that is AHEAD of state (a row retired since) is still the gate's number
out = run({ m: {}, inPlayServed: 2, inPlayServedAt: NOW - 1000 }, NOW);
assert.equal(out.in_play, 2, 'the gate keeps the served count while it is fresh');
assert.equal(out.in_play_now, 0, 'in_play_now reports the state honestly');

// 4. off rows and non-live statuses are not in play, in either number
out = run({ m: { a: live(true), b: { status: 'FT' }, c: { status365: 'HT' } }, inPlayServed: 0, inPlayServedAt: NOW - 1000 }, NOW);
assert.equal(out.in_play_now, 1, 'HT counts, FT and off rows do not');

// 5. /debug publishes it and the alarm field is unchanged
assert.ok(/in_play:this\.st\.inPlay\|\|0,in_play_now:this\.st\.inPlayNow\?\?null,/.test(payload),
  '/debug carries in_play_now beside in_play');
assert.ok(payload.includes('st.inPlay=((st.inPlayServedAt&&(now-st.inPlayServedAt)<300e3)?st.inPlayServed:__inPlay);'),
  'the alarm gate line is byte-identical to what shipped');

console.log('in_play_now: 11 assertions passed');
