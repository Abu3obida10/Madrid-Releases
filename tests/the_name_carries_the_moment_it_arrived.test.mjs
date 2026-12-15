// node tests/the_name_carries_the_moment_it_arrived.test.mjs
// 2026-12-15 (parent 18:05 Cairo): `name_first_seen_utc` is published as "the moment the name arrived", and it was
// saying "now". Measured on the served live_ticks.json, 2026-12-15|14:50|ys:101911|ys:101919, goal at 30':
//   generation 2026-12-15T15:53:39.571Z  -> name_first_seen_utc 2026-12-15T15:53:43.281Z
//   generation 2026-12-15T15:53:59.547Z  -> name_first_seen_utc 2026-12-15T15:54:01.789Z
//   generation 2026-12-15T15:54:19.548Z  -> name_first_seen_utc 2026-12-15T15:54:21.268Z
//   generation 2026-12-15T15:54:29.554Z  -> name_first_seen_utc 2026-12-15T15:54:36.683Z
// The value moved on every generation and sat LATER than the generated_utc of the file that carried it.
//
// Cause: the stamp was written onto the event object (`__e.name_seen_utc`), and decorate() rebuilds row.events with
// .map() on every tick, so the value did not survive the tick that wrote it; and the clock it used was
// `new Date(Date.now())` read at decorate time, after the file's own generated_utc had already been fixed.
//
// What this test holds: the stamp is written once, with the tick's own clock, kept in the durable state, and read
// back unchanged on every later tick - so a reader can subtract the goal's first sighting from it and get the
// latency the name actually took, and the value is never later than the file that publishes it.
import assert from 'node:assert/strict';
import { readFileSync, writeFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';

const path = process.env.PAYLOAD || new URL('../worker/madrid-live.deployed', import.meta.url);
const payload = readFileSync(path, 'utf8');

function part(name) {
  const i = payload.indexOf('name="' + name + '"');
  assert.ok(i >= 0, 'the shipped payload carries the ' + name + ' module');
  const start = payload.indexOf('\n\n', i) + 2;
  const rest = payload.slice(start);
  const m = rest.match(/\n--[A-Za-z0-9_-]+\n/);
  return m ? rest.slice(0, m.index) : rest;
}

// The goal-naming block of decorate(), exactly as the payload ships it.
function nameBlock() {
  const anchor = 'if(Array.isArray(row.goals)&&row.goals.length){';
  const i = payload.indexOf(anchor);
  assert.ok(i >= 0, 'the shipped payload has the decorate() goal-naming block');
  const s = i + anchor.length - 1;
  let depth = 0;
  for (let k = s; k < payload.length; k++) {
    if (payload[k] === '{') depth++;
    else if (payload[k] === '}') { depth--; if (depth === 0) return payload.slice(s, k + 1); }
  }
  throw new Error('unbalanced braces in the decorate() goal-naming block');
}

const gmPath = '/tmp/gm_' + process.pid + '.mjs';
writeFileSync(gmPath, part('goals_merge.js'));
await import(pathToFileURL(gmPath).href);

const nameLagMs = (a, b) => (a && b) ? (Date.parse(b) - Date.parse(a)) : null;
const runNameBlock = new Function('row', '__nameLagMs', 'k', 'st', 'now', nameBlock());

const K = '2026-12-15|14:50|ys:101911|ys:101919';
const TICK1 = '2026-12-15T15:00:00.000Z';
const TICK2 = '2026-12-15T15:00:12.000Z';

// a tick's row: the goal came back from the merge with no name (365's feed has no player for it), and the member
// list resolved the name - so decorate() is the place that first sees it.
const tick = (nameSeen) => ({
  goals: [{ seq: 1, minute: 30, team: 'home', name: null, name_sources: [], source_count: 0, names_by_source: {} }],
  events: [{ seq: 1, type: 'goal', minute: 30, team: 'home', player: 'أبو بكر دياكيتي',
    player_name: 'أبو بكر دياكيتي', name_source: '365_members',
    first_seen_utc: '2026-12-15T14:51:00.000Z', name_seen_utc: nameSeen }],
});

const st = {};
const row1 = tick(null);
runNameBlock(row1, nameLagMs, K, st, TICK1);
assert.equal(row1.goals[0].name, 'أبو بكر دياكيتي', 'the name the member list resolved is on the goal');
assert.equal(row1.goals[0].name_first_seen_utc, TICK1,
  'the stamp is the tick clock that first carried the name, not a clock read later');
assert.ok(Date.parse(row1.goals[0].name_first_seen_utc) <= Date.parse(TICK1),
  'and it is never later than the file it is published in');

// the next tick: the goal is rebuilt from the merge and the event is rebuilt too - only the state survives.
const row2 = tick(null);
runNameBlock(row2, nameLagMs, K, st, TICK2);
assert.equal(row2.goals[0].name_first_seen_utc, TICK1, 'the stamp does not walk forward on the next generation');

// and it keeps holding: a third tick a minute later still reports the first sighting
const row3 = tick(null);
runNameBlock(row3, nameLagMs, K, st, '2026-12-15T15:01:00.000Z');
assert.equal(row3.goals[0].name_first_seen_utc, TICK1, 'and not on the one after that');

// a stamp the event already carries is kept as it is: 365 prints one when it resolves the name itself
const row4 = tick('2026-12-15T14:58:30.000Z');
runNameBlock(row4, nameLagMs, K, st, TICK2);
assert.equal(row4.goals[0].name_first_seen_utc, '2026-12-15T14:58:30.000Z',
  'the stamp the event carries is not replaced by the tick clock');

// two goals in the same match do not share a stamp
const two = { goals: [{ seq: 1, minute: 30, team: 'home', name: null, name_sources: [], names_by_source: {} },
                      { seq: 2, minute: 44, team: 'away', name: null, name_sources: [], names_by_source: {} }],
  events: [{ seq: 1, type: 'goal', minute: 30, team: 'home', player: 'A', name_source: '365_members', first_seen_utc: '2026-12-15T14:51:00.000Z', name_seen_utc: null },
           { seq: 2, type: 'goal', minute: 44, team: 'away', player: 'B', name_source: '365_members', first_seen_utc: '2026-12-15T14:55:00.000Z', name_seen_utc: null }] };
const st2 = {};
runNameBlock(two, nameLagMs, K, st2, TICK1);
runNameBlock(two, nameLagMs, K, st2, TICK2);
assert.equal(two.goals[0].name_first_seen_utc, TICK1, 'the first goal keeps its own stamp');
assert.equal(two.goals[1].name_first_seen_utc, TICK1, 'and the second keeps its own');

console.log('the_name_carries_the_moment_it_arrived: all assertions passed');
