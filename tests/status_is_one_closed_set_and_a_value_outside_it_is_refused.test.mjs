// node tests/status_is_one_closed_set_and_a_value_outside_it_is_refused.test.mjs
// 2026-12-15 (parent 20:29 Cairo). Measured on the served /live_ticks.json at 18:28:43Z, 411 rows, `status` counted
// with its exact casing: FT 405, LIVE 4, delayed 2. One file, two casings. A guard written the way the parent wrote
// it - "a row whose status is live" - matches zero of the four live rows, and a reader that assumes one spelling
// counts zero and says nothing.
//
// Cause: every writer in the payload spells the word its own way. The row builder writes `LIVE`, the schedule rows
// write `delayed`, the window guard writes `UNKNOWN`, the digest writes `live`, and no pass ever put them together.
// The same class of defect as `stale`, `cap` and `last_read_at`: a name that means one thing carrying values that
// mean several.
//
// Rules held here:
//   1. `status` on a published row is one of a closed set, upper case, one spelling per state;
//   2. a value outside the set is refused by name - the row is not removed, it is published as UNKNOWN with the raw
//      value written on it and counted;
//   3. a row claiming LIVE/HT with no read, or with a read older than the live window, is demoted with the reason on
//      the row - the minute is read off the row's own timestamp, never off a counter;
//   4. one window: the literal 30 that spelled the same window a second time is gone.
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

// the shipped code, not a copy of it
const shipped = [
  'const LIVE_WINDOW_MIN=' + decl('LIVE_WINDOW_MIN') + ';',
  'const __STATUS_SET=' + decl('__STATUS_SET') + ';',
  'const __STATUS_ALIAS=' + decl('__STATUS_ALIAS') + ';',
  fn('__keepLastRead'),
  fn('__normStatus'),
  fn('__normaliseStatuses'),
].join('\n');
const factory = new Function(shipped + '\nreturn {LIVE_WINDOW_MIN,__STATUS_SET,__STATUS_ALIAS,__normStatus,__normaliseStatuses};');
const { LIVE_WINDOW_MIN, __STATUS_SET, __STATUS_ALIAS, __normStatus, __normaliseStatuses } = factory();

// 1. the window is the parent's ten minutes
assert.equal(LIVE_WINDOW_MIN, 10, 'the live window is ten minutes, read off the row timestamp');

// 2. the set is closed, upper case, and one spelling per state
assert.deepEqual([...__STATUS_SET].slice().sort(), ['DELAYED', 'FT', 'HT', 'LIVE', 'NS', 'UNKNOWN'],
  'the closed set is exactly these six values');
for (const v of __STATUS_SET) {
  assert.equal(v, v.toUpperCase(), 'every value in the set is upper case: ' + v);
  assert.equal(__STATUS_ALIAS[v], v, 'a canonical value maps to itself: ' + v);
}

// 3. every spelling this payload writes lands on a canonical value, and an unknown one lands on nothing
const map = {
  live: 'LIVE', Live: 'LIVE', LIVE: 'LIVE', HT: 'HT', ht: 'HT',
  ft: 'FT', FT: 'FT', AET: 'FT', PEN: 'FT', finished: 'FT',
  delayed: 'DELAYED', DELAYED: 'DELAYED', postponed: 'DELAYED', suspended: 'DELAYED',
  ns: 'NS', NS: 'NS', not_started: 'NS', 'NOT STARTED': 'NS', scheduled: 'NS',
  unknown: 'UNKNOWN', UNKNOWN: 'UNKNOWN',
};
for (const [raw, want] of Object.entries(map)) {
  assert.equal(__normStatus(raw), want, 'status ' + JSON.stringify(raw) + ' is ' + want);
}
for (const bad of ['weird', 'team_links_missing', 'corroborated', '', null, undefined, 'LIV3']) {
  assert.equal(__normStatus(bad), null, 'status ' + JSON.stringify(bad) + ' is outside the set');
}

// 4. one pass over the rows that are about to be published
const now = Date.parse('2026-12-15T18:30:00.000Z');
const at = (msAgo) => new Date(now - msAgo).toISOString();
const ms = {
  'fresh-live': { status: 'live', read_at_utc: at(18e3) },
  'stale-live': { status: 'LIVE', read_at_utc: at(11 * 60e3) },
  'just-inside': { status: 'LIVE', read_at_utc: at(9.5 * 60e3) },
  'never-read': { status: 'LIVE', read_at_utc: null },
  'schedule-delayed': { status: 'delayed', read_at_utc: null, status_source: 'schedule' },
  'finished': { status: 'FT', read_at_utc: at(6 * 3600e3) },
  'nonsense': { status: 'weird_thing', status_source: 'some_writer' },
};
const before = Object.keys(ms).length;
const out = __normaliseStatuses(ms, now);

assert.equal(Object.keys(ms).length, before, 'no row is removed from the file by this pass');

assert.equal(ms['fresh-live'].status, 'LIVE', 'a fresh live row is published as LIVE');
assert.equal(ms['just-inside'].status, 'LIVE', 'a read inside the window is still live');
assert.equal(ms['stale-live'].status, 'UNKNOWN', 'a live row read past the window is not published as live');
assert.equal(ms['stale-live'].status_source, 'stale_live_demoted', 'the demotion says which pass did it');
assert.equal(ms['stale-live'].live_status_before, 'LIVE', 'the row keeps the claim it made');
assert.match(ms['stale-live'].status_text, /11 min/, 'the row states the age it was demoted on');
assert.equal(ms['never-read'].status, 'UNKNOWN', 'a live row with no read at all is not published as live');
assert.equal(ms['never-read'].status_source, 'no_read_refused', 'and it says it was never read');
assert.equal(ms['schedule-delayed'].status, 'DELAYED', 'a delayed row is canonically DELAYED');
assert.equal(ms['finished'].status, 'FT', 'a finished row is not demoted for an old read');
assert.equal(ms['nonsense'].status, 'UNKNOWN', 'a value outside the set is refused');
assert.equal(ms['nonsense'].status_source, 'status_refused', 'and the refusal is named');
assert.equal(ms['nonsense'].status_raw, 'weird_thing', 'the refused value is written on the row');
assert.match(ms['nonsense'].status_note, /weird_thing/, 'the note names the value that was refused');

assert.deepEqual(out.demoted.map((d) => d.key).sort(), ['never-read', 'stale-live'],
  'both demotions are listed by key');
assert.equal(out.demoted.find((d) => d.key === 'stale-live').age_min, 11,
  'the age is read off the row timestamp');
assert.deepEqual(out.refused.map((r) => r.key + '=' + r.status_raw), ['nonsense=weird_thing'],
  'a refusal names the row and the raw value it carried');

// 5. the pass is called once, on the built rows, before the document is assembled
const callAt = payload.indexOf('const __sn=__normaliseStatuses(ms,now);');
assert.ok(callAt > 0, 'the tick route calls the pass on the rows it is about to publish');
assert.ok(callAt < payload.indexOf('live_rows:(()=>{const c='),
  'the pass runs before live_rows is counted, so the counter counts the rows that are published');
assert.ok(payload.indexOf('this.decorate(ms,now,wantDetail);') < callAt,
  'the pass runs after every writer in this file has had its say');

// 6. the refusal is published, not just logged
assert.ok(payload.includes('status_refused:this.st.statusRefused||null'),
  '/debug publishes the refusals');
assert.ok(payload.includes('status_values:__STATUS_SET.slice()'),
  '/debug and the served document both name the closed set');

// 7. one window: the second spelling of it is gone
assert.equal(payload.includes('(now-__t)>30*60e3){ __r.live_status_before'), false,
  'the serve-time demotion reads LIVE_WINDOW_MIN, not a literal 30');

console.log('status is one closed set, and a value outside it is refused by name');
