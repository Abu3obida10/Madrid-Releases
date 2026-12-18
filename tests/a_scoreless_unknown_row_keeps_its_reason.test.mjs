// __retireUnknown used to delete an UNKNOWN row with no numeric score in the same cycle, with no trace.
// Measured: 8 keys ended 2026-12-17 as `unknown` and left nothing behind. The row now stays and says why, and is
// removed once seven days have passed since its kickoff. Both call sites go through this one function.
import fs from 'node:fs';
import assert from 'node:assert/strict';

const src = fs.readFileSync(new URL('../worker/madrid-live.deployed', import.meta.url), 'utf8');
const m = src.match(/function __retireUnknown\([\s\S]*?\n\}\n/);
assert.ok(m, '__retireUnknown must exist in the payload');
const __retireUnknown = new Function(`${m[0]}; return __retireUnknown;`)();

const now = Date.parse('2026-12-18T12:00:00Z');
const hour = 3600e3, day = 24 * hour;

// a scoreless UNKNOWN row an hour old stays, with its reason on it
let rows = [
  { match_key: 'a', status: 'UNKNOWN', kickoff_utc: new Date(now - hour).toISOString() },
  { match_key: 'b', status: 'UNKNOWN', kickoff_utc: new Date(now - 8 * day).toISOString() },
  { match_key: 'c', status: 'UNKNOWN', kickoff_utc: new Date(now - hour).toISOString(), home_goals: 1, away_goals: 0 },
  { match_key: 'd', status: 'FT', kickoff_utc: new Date(now - 5 * hour).toISOString(), home_goals: 2, away_goals: 2 },
];
const r = __retireUnknown(rows, now, 'FT');
const byKey = Object.fromEntries(rows.map(x => [x.match_key, x]));
assert.ok(byKey.a, 'a scoreless UNKNOWN row an hour old must stay in the document');
assert.equal(byKey.a.score_state, 'score_unreadable', 'and it must say why');
assert.ok(byKey.a.score_unreadable_since, 'with the instant it started saying so');
assert.equal(byKey.b, undefined, 'a scoreless UNKNOWN row past seven days is removed');
assert.equal(byKey.c.status, 'FT', 'an UNKNOWN row with a numeric score is finished, not removed');
assert.equal(byKey.d.status, 'FT', 'a finished row is untouched');
assert.equal(r.kept, 1, 'one row kept');
assert.equal(r.dropped, 1, 'one row dropped');
assert.equal(r.finished, 1, 'one row finished');
assert.equal(r.unknown_unexplained, 0, 'no published UNKNOWN row is left without a reason');

// the seven-day edge: six days stays, eight days goes
rows = [
  { match_key: 'e', status: 'UNKNOWN', kickoff_utc: new Date(now - 6 * day).toISOString() },
  { match_key: 'f', status: 'UNKNOWN', kickoff_utc: new Date(now - 8 * day).toISOString() },
];
__retireUnknown(rows, now, 'FT');
assert.deepEqual(rows.map(x => x.match_key), ['e'], 'six days stays, eight days goes');
console.log('retire: a scoreless UNKNOWN row stays with score_unreadable and is removed after seven days');
