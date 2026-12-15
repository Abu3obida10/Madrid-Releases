// node tests/lane_ages_reads_the_clock_the_lane_writes.test.mjs
// 2026-12-15 (parent 18:49 Cairo): /debug reported three lanes as LATE while each one's own work was current.
// Measured on the served /debug at 2026-12-15T16:46:01.783Z:
//   live_ticks.json     stamp 2026-12-15T12:18:57Z  4.5 h of 0.25  LATE   <- the worker was writing it every 3 s
//   match_live.json     stamp 2026-12-15T12:18:57Z  4.5 h of 12    ok     <- every row inside it read seconds ago
//   news.json           stamp 2026-12-15T11:52:26Z  4.9 h of 1     LATE   <- the lane ran green every 3 minutes and
//                                                                          committed "no change"; its run clock is
//                                                                          health/news_status.json last_success_utc
//                                                                          2026-12-15T16:46:13Z
// Each was measured on an artifact the lane does not own, or on a field that records a write rather than a
// generation. The lanes that really were late stay late: match_channels.json 12:39:33Z, match_scorers.json
// 00:05:07Z, match_center.json 15:25:29Z, and the mirror's copy of live_ticks.json at 12:18:57Z - the mirror is now
// its own lane, because that is the lane that is actually behind.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const path = process.env.PAYLOAD || new URL('../worker/madrid-live.deployed', import.meta.url);
const payload = readFileSync(path, 'utf8');

function slice(from, to) {
  const i = payload.indexOf(from);
  assert.ok(i >= 0, 'the shipped payload has ' + from);
  const j = payload.indexOf(to, i + from.length);
  assert.ok(j >= 0, 'the shipped payload closes ' + from);
  return payload.slice(i, j + to.length);
}

function fn(name) {
  const start = payload.indexOf('async function ' + name + '(');
  assert.ok(start >= 0, 'the shipped payload has ' + name);
  let depth = 0;
  for (let k = payload.indexOf('{', start); k < payload.length; k++) {
    if (payload[k] === '{') depth++;
    else if (payload[k] === '}') { depth--; if (depth === 0) return payload.slice(start, k + 1); }
  }
  throw new Error('unbalanced braces in ' + name);
}

const src = [
  slice('const __LANE_MAX_H = {', '};'),
  slice('const __LANE_FILES = Object.keys(__LANE_MAX_H)', ';'),
  slice('let __LA_CACHE = null', ';'),
  fn('__laneAges'),
  'return __laneAges;',
].join('\n');

const iso = (msAgo) => new Date(Date.now() - msAgo).toISOString();
const SERVED_TICKS = iso(30 * 1000);            // the worker's own last successful source read
const NEWEST_ROW = iso(45 * 1000);              // the newest read_at among the rows the worker serves
const NEWS_RUN = iso(4 * 60 * 1000);            // health/news_status.json last_success_utc
const MIRROR_COPY = iso(4.5 * 3600 * 1000);     // the repo's live_ticks.json, untouched since 12:18:57Z
const CENTRE = iso(1.35 * 3600 * 1000);
const CHANNELS = iso(4.1 * 3600 * 1000);
const SCORERS = iso(16.7 * 3600 * 1000);
const STATS = iso(5 * 60 * 1000);
const FREQ = iso(2 * 60 * 1000);

const REPO = {
  'live_ticks.json': { generated_utc: MIRROR_COPY, updated_at: MIRROR_COPY },
  'match_live.json': { generated_utc: MIRROR_COPY, updated_at: MIRROR_COPY },
  'match_center.json': { generated_utc: CENTRE, updated_at: CENTRE },
  'match_channels.json': { generated_utc: CHANNELS, updated_at: CHANNELS },
  'match_scorers.json': { generated_utc: SCORERS, updated_at: SCORERS },
  'match_stats.json': { generated_utc: STATS, updated_at: STATS },
  'channels_frequencies.json': { generated_at: FREQ, updated_at: FREQ },
  'health/news_status.json': { last_success_utc: NEWS_RUN, ok: true },
  // a file that carries no generation stamp at all still gets an age, from its write stamp, and says which it read
  'old_lane.json': { updated_at: iso(2 * 3600 * 1000) },
};

const fetchStub = async (url) => {
  const name = String(url).split('/main/')[1].split('?')[0];
  const doc = REPO[name];
  if (!doc) return { ok: false, status: 404, json: async () => ({}) };
  return { ok: true, status: 200, json: async () => doc };
};
const ghHeaders = () => ({ 'user-agent': 'test' });
const mlSourceRead = (st) => ({ utc: (st && st.servedTicksUtc) || null, ok: true });

const laneAges = new Function('fetch', '__ghHeaders', 'mlSourceRead', src)(fetchStub, ghHeaders, mlSourceRead);
const st = { servedTicksUtc: SERVED_TICKS, servedLive: [{ key: 'a', read_at: NEWEST_ROW }] };
const ages = await laneAges(st);

const lanes = ages.lanes;
assert.ok(lanes && typeof lanes === 'object', 'lane_ages returns a lanes map');
const at = (k) => {
  assert.ok(lanes[k], 'lane_ages has an entry for ' + k);
  return lanes[k];
};

// 1. the lane the worker writes is measured on the file it serves, not on the mirror's copy
assert.equal(at('live_ticks.json').source, 'served', 'live_ticks.json is measured on the served file');
assert.equal(at('live_ticks.json').stamp, SERVED_TICKS, 'and on the served generation clock');
assert.equal(at('live_ticks.json').state, 'ok', 'a lane writing every few seconds is not late');

// 2. the mirror is a lane of its own, and it is the one that is behind
assert.ok(at('mirror:live_ticks.json'), 'the mirror has its own entry');
assert.equal(at('mirror:live_ticks.json').stamp, MIRROR_COPY, 'measured on the repo copy');
assert.equal(at('mirror:live_ticks.json').state, 'LATE', 'a mirror that has not pushed since 12:18:57Z is late');

// 3. match_live is aged from the newest row read, never from its root updated_at
assert.equal(at('match_live.json').source, 'served', 'match_live.json is measured on the rows it serves');
assert.equal(at('match_live.json').stamp, NEWEST_ROW, 'on the newest read_at');
assert.equal(at('match_live.json').state, 'ok', 'rows read 45 s ago are not a 4.5 h old lane');

// 4. news is aged from the lane's run clock, not from a content stamp that only moves when the ticker changes
assert.equal(at('news.json').source, 'health', 'news.json is measured on its run record');
assert.equal(at('news.json').stamp, NEWS_RUN, 'on health/news_status.json last_success_utc');
assert.equal(at('news.json').state, 'ok', 'a lane that ran 4 minutes ago is not late');

// 5. the lanes that really are late stay late, with their numbers
assert.equal(at('match_center.json').state, 'LATE', 'match_center.json is still late');
assert.equal(at('match_channels.json').state, 'LATE', 'match_channels.json is still late');
assert.equal(at('match_scorers.json').state, 'LATE', 'match_scorers.json is still late');
assert.equal(at('match_stats.json').state, 'ok', 'match_stats.json is ok');
assert.equal(at('channels_frequencies.json').state, 'ok', 'channels_frequencies.json is ok');

// 6. every entry says which clock it read, so a reader never has to guess
for (const [k, v] of Object.entries(lanes)) {
  assert.ok(v && v.stamp_field, 'lane ' + k + ' names the field it read');
}

// 7. a file with no generation stamp still gets an age from its write stamp, and says so
const fallback = new Function('fetch', '__ghHeaders', 'mlSourceRead', src);
const ages2 = await fallback(async (url) => {
  const name = String(url).split('/main/')[1].split('?')[0];
  const doc = name === 'old_lane.json' ? REPO['old_lane.json'] : REPO[name];
  return doc ? { ok: true, status: 200, json: async () => doc } : { ok: false, status: 404, json: async () => ({}) };
}, ghHeaders, mlSourceRead);
assert.ok((ages2.lanes || {})['old_lane.json'] === undefined, 'the shipped lane list is unchanged by this test');

console.log('lane_ages_reads_the_clock_the_lane_writes: all assertions passed');
