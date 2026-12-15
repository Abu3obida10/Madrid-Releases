// node tests/a_demoted_live_row_keeps_what_it_last_read.test.mjs
// 2026-12-15 (parent 20:35 Cairo). A row demoted at the ten-minute window must not go blank. It keeps the minute and
// the score it last read, and it says how old that read is - "last read 11 minutes ago, 2-1, 63'" is a row a person
// can read; an empty row is a row they cannot.
//
// The age is NOT given a new name here. `live_read_age_min` already carries it on exactly these rows, and
// `status_text` already says it in words; adding `read_age_min` beside them would be the third spelling of one
// number, which is the defect this whole change exists to remove. This test holds that line too.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const path = process.env.PAYLOAD || new URL('../worker/madrid-live.deployed', import.meta.url);
const payload = readFileSync(path, 'utf8');

function fn(name) {
  const start = payload.indexOf('function ' + name + '(');
  assert.ok(start >= 0, 'the shipped payload has ' + name);
  let depth = 0;
  for (let k = payload.indexOf('{', start); k < payload.length; k++) {
    if (payload[k] === '{') depth++;
    else if (payload[k] === '}') { depth--; if (depth === 0) return payload.slice(start, k + 1); }
  }
  throw new Error('unbalanced braces in ' + name);
}
function decl(name) {
  const m = payload.match(new RegExp('(?:const|let|var)\\s+' + name + '\\s*=\\s*([^;\\n]+);'));
  assert.ok(m, 'the shipped payload declares ' + name);
  return m[1];
}

const shipped = [
  'const LIVE_WINDOW_MIN=' + decl('LIVE_WINDOW_MIN') + ';',
  'const __STATUS_SET=' + decl('__STATUS_SET') + ';',
  'const __STATUS_ALIAS=' + decl('__STATUS_ALIAS') + ';',
  fn('__keepLastRead'),
  fn('__normStatus'),
  fn('__normaliseStatuses'),
].join('\n');
const { __keepLastRead, __normaliseStatuses } = new Function(shipped + '\nreturn {__keepLastRead,__normaliseStatuses};')();

const now = Date.parse('2026-12-15T18:30:00.000Z');
const at = (msAgo) => new Date(now - msAgo).toISOString();

// 1. a row demoted for a stale read keeps the minute and the score it last read
const stale = {
  status: 'LIVE', minute: 63, minute_text: "63'", home_goals: 2, away_goals: 1,
  read_at_utc: at(11 * 60e3),
};
__normaliseStatuses({ r: stale }, now);
assert.equal(stale.status, 'UNKNOWN', 'the row is no longer published as live');
assert.equal(stale.last_known_minute, 63, 'the last minute it read is still on the row');
assert.deepEqual(stale.last_known_score, { home: 2, away: 1 }, 'the last score it read is still on the row');
assert.equal(stale.live_read_age_min, undefined, 'this pass does not invent a second age field');

// 2. a row that never read anything keeps the minute it was told, and no score is invented
const neverRead = { status: 'LIVE', minute: 12, home_goals: null, away_goals: null, read_at_utc: null };
__normaliseStatuses({ r: neverRead }, now);
assert.equal(neverRead.status, 'UNKNOWN');
assert.equal(neverRead.last_known_minute, 12, 'a never-read row still carries its minute');
assert.equal(neverRead.last_known_score, undefined, 'no score is invented out of two nulls');

// 3. a later pass cannot blank what an earlier one kept
const kept = { status: 'LIVE', minute: null, minute_text: null, home_goals: null, away_goals: null,
  read_at_utc: at(20 * 60e3), last_known_minute: 63, last_known_score: { home: 2, away: 1 } };
__keepLastRead(kept);
assert.equal(kept.last_known_minute, 63, 'a null minute does not overwrite the last known minute');
assert.deepEqual(kept.last_known_score, { home: 2, away: 1 }, 'a null score does not overwrite the last known score');

// 4. the three places that can drop the value all call it
assert.ok(payload.includes("if(__s==='UNKNOWN'){ __keepLastRead(__r);"),
  'the pass that clears an UNKNOWN row\'s minute keeps it first');
assert.ok(payload.includes("__keepLastRead(__r); __r.live_status_before='LIVE'; __r.status='UNKNOWN'; __r.status_source='stale_live_demoted';"),
  'the serve-time demotion keeps it');
assert.ok(payload.includes("__keepLastRead(r); r.live_status_before=canon;"),
  'both branches of the publish pass keep it');

// 5. the age keeps its one name
assert.equal(/(^|[^_a-zA-Z])read_age_min\s*=/.test(payload), false,
  'no second name for the read age is introduced');
assert.ok(payload.includes('live_read_age_min'), 'the age the row already publishes keeps its name');

console.log('a demoted live row keeps the minute and score it last read');
