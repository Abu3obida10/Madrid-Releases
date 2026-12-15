// node tests/the_goal_keeps_the_name_its_own_event_prints.test.mjs
// 2026-12-15 (parent 17:55 Cairo): the uplift that wired Telegram into the merge changed a name on a card.
// Measured on the served live_ticks.json, generation 2026-12-15T15:54:09.551Z,
// row 2026-12-15|14:50|ys:101911|ys:101919:
//   goal 4'  name "ماتيو ريتيغي"  name_source "telegram"  name_sources ["telegram"]
//            minute_by_source {"365":4,"telegram":6}  source_count 1
//   goal 6'  names_by_source {"365":"ماتيو ريتيغي"}  minute_by_source {"365":6}  source_count 1
//   events[] seq 1 at 4' still says player "جوليان كينيونيس", sources ["365"], id "365/4789398".
// Before that deploy (generation 15:40:06.125Z) the 4' goal was named "جوليان كينيونيس" with
// name_sources ["365_members"]. So the goal kept its identity and lost its name to a goal two minutes later.
//
// Two causes, one row:
//   (a) mergeGoals assigns a source row to the FIRST spine goal within tol, not to the nearest one. The spine is
//       walked in minute order, so the goal at 4' collected the Telegram row at 6' (distance 2 = TOL_MINUTES)
//       before the goal at 6' was even looked at, and the goal at 6' then found that row already used.
//   (b) decorate() skips a goal that already carries a name (`if(__g.name) continue;`) and never writes
//       names_by_source, so the name the goal's own 365 event carries is never registered, the wrong name
//       stands, and the source that lost is not recorded anywhere a reader can see.
// Fixing (b) alone makes the 4' goal count 2 with Telegram still attached to it: a number larger than the truth.
// The two changes are one fix for this row, and this test holds them together.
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
const { mergeGoals } = await import(pathToFileURL(gmPath).href);

const nameLagMs = (a, b) => (a && b) ? (Date.parse(b) - Date.parse(a)) : null;
// k, st and now are the other bindings decorate() gives this block; passing them keeps this test running on a
// payload that also carries the name-seen stamp in the durable state (the next patch), not only on this one.
const runNameBlock = new Function('row', '__nameLagMs', 'k', 'st', 'now', nameBlock());
const TICK = '2026-12-15T15:00:00.000Z';

// The spine as the merge sees it on the tick before the 4' goal has a name: 365's own feed carries no player for
// it yet (that name arrives from the member list, which decorate() applies after the merge).
const spine = [
  { seq: 1, minute: 4, team: 'away', player: null, first_seen_utc: '2026-12-15T14:55:15.036Z' },
  { seq: 2, minute: 6, team: 'away', player: 'ماتيو ريتيغي', first_seen_utc: '2026-12-15T14:57:19.822Z' },
];
// One Telegram row, on the minute its own channel printed.
// shaped the way telegramMergeRows hands rows to the merge: side, minute, player - the same fields ys and filgoal use
const telegram = [{ side: 'away', type: 'goal', minute: 6, player: 'ماتيو ريتيغي',
  first_seen_utc: '2026-12-15T14:57:19.822Z', channels: ['Offsideahdaff', 'OffsideOffside1'] }];

const merged = mergeGoals({ spine, sources: { telegram }, scoreCap: { home: 1, away: 2 } });
const at = (m) => merged.goals.find(g => g.minute === m);
const g4 = at(4), g6 = at(6);

// (a) the Telegram row belongs to the goal on its own minute, not to the neighbour inside the tolerance
assert.ok(!(g4.name_sources || []).includes('telegram'),
  'the goal at 4 minutes does not take a name printed for the goal at 6');
assert.equal(g4.minute_spread, 0, 'and no source is recorded as putting it on a different minute');
assert.deepEqual(g6.name_sources, ['365', 'telegram'], 'the goal at 6 minutes has two publishers');
assert.equal(g6.source_count, 2, 'and counts two, not one and not three');
assert.equal(g6.state, 'multi_source', 'so it is multi_source');

// the same merge on a row with no neighbour still works, so the change is about distance and not about refusing rows
const alone = mergeGoals({
  spine: [{ seq: 1, minute: 30, team: 'home', player: 'أبو بكر دياكيتي', first_seen_utc: '2026-12-15T15:21:27.171Z' }],
  sources: { telegram: [{ side: 'home', type: 'goal', minute: 31, player: 'أبو بكر دياكيتي', first_seen_utc: '2026-12-15T15:25:00.000Z' }] },
});
assert.equal(alone.goals[0].source_count, 2, 'a Telegram row one minute off, with no closer goal, still joins');

// (b) decorate() registers the name the goal's own event carries, and writes names_by_source
const row = {
  goals: JSON.parse(JSON.stringify(merged.goals)),
  events: [
    { seq: 1, type: 'goal', minute: 4, team: 'away', player: 'جوليان كينيونيس', player_name: 'جوليان كينيونيس',
      name_source: '365_members', first_seen_utc: '2026-12-15T14:55:15.036Z', name_seen_utc: null },
    { seq: 2, type: 'goal', minute: 6, team: 'away', player: 'ماتيو ريتيغي', player_name: 'ماتيو ريتيغي',
      name_source: '365', first_seen_utc: '2026-12-15T14:57:19.822Z', name_seen_utc: '2026-12-15T15:02:14.406Z' },
  ],
};
runNameBlock(row, nameLagMs, 'K', {}, TICK);
const r4 = row.goals.find(g => g.minute === 4), r6 = row.goals.find(g => g.minute === 6);

assert.equal(r4.name, 'جوليان كينيونيس', 'the goal at 4 minutes shows the name its own 365 event prints');
assert.notEqual(r4.name_source, 'telegram', 'and not the name of the goal at 6 minutes');
assert.ok('365' in r4.names_by_source, '365 is in the per-source map of the goal it named');
assert.equal(r4.source_count, r4.name_sources.length, 'the count is the number of publishers in the list');
assert.equal(r4.names_by_source['365'], 'جوليان كينيونيس', 'under its own name');
// the goal carries the publisher, not the way the publisher resolved the name: the event keeps '365_members'.
assert.equal(r4.name_source, '365', 'the goal is named by 365, the publisher the score comes from');

assert.equal(r6.source_count, 2, 'the goal at 6 minutes still counts two after decorate()');
assert.deepEqual(r6.name_sources, ['365', 'telegram'], 'and keeps both publishers');

// (b) holds for every goal: a name on a card is always a name in the map that says where it came from
for (const g of row.goals) {
  if (!g.name) continue;
  assert.ok(g.names_by_source && Object.keys(g.names_by_source).length > 0,
    'goal at ' + g.minute + ' has a name and an empty names_by_source');
}

// and a goal with no name in either place stays unnamed rather than borrowing one
const bare = { goals: [{ seq: 9, minute: 70, team: 'home', name: null, name_sources: [], source_count: 0 }], events: [] };
runNameBlock(bare, nameLagMs, 'K', {}, TICK);
assert.equal(bare.goals[0].name, null, 'a goal whose event has no name stays unnamed');

console.log('the_goal_keeps_the_name_its_own_event_prints: all assertions passed');
