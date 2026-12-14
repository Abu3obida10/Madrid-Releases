// node tests/live_claim_ends_at_60_minutes.test.mjs
// 2026-12-14 (parent 09:49 Cairo): a row the worker still called LIVE eighteen to thirty-eight hours after its last
// read is a bug, not a slow source. Measured that morning on /debug: rows_still_marked_live = 6, live_n = 0, and the
// oldest was 2026-12-12|17:30|ys:101918|ys:101916 - LIVE 0-1 at 53' against a fixture the centre has FT 2-1.
//
// The rule under test: a live claim ends when the last read is LIVE_CLAIM_MAX_MIN (60) minutes old. The row is
// published as FT when it carries a score and UNKNOWN when it does not, it says why in stale_reason, and the counter
// that used to keep counting it (live_n_all) stops. 60 is above the read lane's measured 41.3-minute ceiling, so the
// 2026-12-13 objection to a 30-minute limit - a genuinely live match demoted between two reads - cannot fire here.
import assert from 'node:assert/strict';
import { readFileSync, writeFileSync, unlinkSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

const payload = readFileSync(new URL('../worker/madrid-live.deployed', import.meta.url), 'utf8');
const open = payload.indexOf('name="worker.js"');
const from = payload.indexOf('\n\n', open) + 2;
const to = payload.indexOf('\n--', from);
const file = join(tmpdir(), 'live-claim-' + process.pid + '.mjs');
writeFileSync(file, payload.slice(from, to));

globalThis.MAP365 = globalThis.MAP365 || {};
globalThis.resolveGoals = globalThis.resolveGoals || (() => []);
globalThis.classifyNews = globalThis.classifyNews || (() => null);

const { Hub } = await import(pathToFileURL(file).href);
unlinkSync(file);

const now = Date.now();
const p2 = (n) => String(n).padStart(2, '0');
const koKey = (minAgo) => {
  const d = new Date(now - minAgo * 60e3);
  return `${d.getUTCFullYear()}-${p2(d.getUTCMonth() + 1)}-${p2(d.getUTCDate())}|${p2(d.getUTCHours())}:${p2(d.getUTCMinutes())}|ys:1|ys:2`;
};
const row = (over) => Object.assign({ h: 1, a: 0, status: 'LIVE', status365: 'LIVE', status365_text: '45',
  lastSeenAt: now - 30e3, minute: 45, minute_text: "45'", minute_at: now - 30e3, seen: [], events: [], pending: [],
  seq: 0, home: 'a', away: 'b', baseline: '365scores', off: false }, over);

const build = (m) => {
  const inst = Object.create(Hub.prototype);
  inst.st = { m, off: {}, fx: [], ok: { s: { at: now } }, s365: {}, lsFields: {}, pinEv: {}, ysu: {}, err: [], ver: 0 };
  return { inst, out: inst.ticks(false, false) };
};

// 1. a live row read 38 hours ago is not published as live, and says why
{
  const k = koKey(5);
  const { out } = build({ [k]: row({ lastSeenAt: now - 38 * 3600e3, minute_at: now - 38 * 3600e3 }) });
  const r = out.matches[k];
  assert.ok(r, 'the row is still in the document');
  assert.equal(r.status, 'FT', 'a row with a score stops claiming live at the 60-minute mark');
  assert.equal(r.claim_demoted, true);
  assert.equal(r.stale, true, 'and it is marked stale');
  assert.match(String(r.stale_reason || ''), /2,?280 min ago|2280 min ago/,
    'the reason names the age: ' + r.stale_reason);
  assert.match(String(r.stale_reason || ''), /60-minute/);
}

// 2. a row with no score is never published as a 0-0 result
// 2026-12-14 (parent 09:51 Cairo): `m.h` null minus nothing is a number, so an unscored row came out as 0-0 finished.
// A match with no score is published with no score: goals null, or the row leaves the document. Never 0-0.
{
  const k = koKey(5);
  const { out } = build({ [k]: row({ h: null, a: null, lastSeenAt: now - 26 * 3600e3 }) });
  const r = out.matches[k];
  if (r) {
    assert.equal(r.home_goals, null, 'no score means no home goals, not zero');
    assert.equal(r.away_goals, null, 'no score means no away goals, not zero');
  } else {
    assert.equal(r, undefined, 'or the row is dropped - both are honest, 0-0 is not');
  }
}

// 2b. a finished row that has no score either is not a 0-0 result
{
  const k = koKey(5);
  const { out } = build({ [k]: row({ status: 'FT', status365: 'FT', status365_text: 'FT', h: null, a: null,
    lastSeenAt: now - 60e3 }) });
  const r = out.matches[k];
  if (r) {
    assert.ok(!(r.home_goals === 0 && r.away_goals === 0 && !r.score_state),
      'an unscored finished row must not publish 0-0 without saying where the score came from');
    assert.equal(r.home_goals, null);
    assert.equal(r.away_goals, null);
  }
}

// 2c. a finished row that does have a score keeps it
{
  const k = koKey(5);
  const { out } = build({ [k]: row({ status: 'FT', status365: 'FT', status365_text: 'FT', h: 2, a: 1,
    lastSeenAt: now - 60e3 }) });
  const r = out.matches[k];
  assert.equal(r.home_goals, 2);
  assert.equal(r.away_goals, 1);
  assert.equal(r.status, 'FT');
}

// 3. a live row read a minute ago is untouched
{
  const k = koKey(5);
  const { out } = build({ [k]: row({ lastSeenAt: now - 60e3 }) });
  const r = out.matches[k];
  assert.equal(r.status, 'LIVE');
  assert.equal(r.claim_demoted, false);
  assert.notEqual(r.stale, true);
  assert.equal(r.stale_reason, undefined);
}

// 4. the boundary: 59 minutes still claims live, 60 does not
{
  const k59 = koKey(5);
  const a = build({ [k59]: row({ lastSeenAt: now - 59 * 60e3 }) }).out.matches[k59];
  assert.equal(a.status, 'LIVE', '59 minutes is inside the limit');
  const k60 = koKey(5);
  const b = build({ [k60]: row({ lastSeenAt: now - 60 * 60e3 }) }).out.matches[k60];
  assert.notEqual(b.status, 'LIVE', '60 minutes is the limit, and the limit is not inside it');
}

// 5. a finished row is never touched by the claim rule
{
  const k = koKey(5);
  const { out } = build({ [k]: row({ status: 'FT', status365: 'FT', status365_text: 'FT', lastSeenAt: now - 40 * 3600e3 }) });
  const r = out.matches[k];
  assert.equal(r.status, 'FT');
  assert.equal(r.claim_demoted, false);
}

// 6. the counter stops counting an expired claim
// The counter lives inside detailCands(), which walks only rows it has a 365 id for, so a fixture key invented here
// never reaches it. What is checked instead is the shipped line itself: the row is skipped when its read age is past
// LIVE_CLAIM_MAX_MIN and counted in liveNExpired instead of disappearing.
{
  assert.ok(payload.includes('if(__age>LIVE_CLAIM_MAX_MIN*60e3){ liveExpired++; continue; }'),
    'the counter skips an expired claim instead of counting it as live');
  assert.ok(payload.includes('st.liveN=liveN; st.liveNAll=liveAll; st.liveNExpired=liveExpired;'));
  assert.ok(payload.includes('rows_live_claim_expired:this.st.liveNExpired??null'),
    'and /debug publishes how many expired, so none of them is dropped silently');
}

// 7. the slim centre is asked for before the full one, and the full one keeps its size guard
{
  // both files are fetched in the same Promise.all, so position proves nothing: what proves the order is which
  // response the loader reads first, and that is the line that names the source.
  const slimAt = payload.indexOf("__csrc='match_center.slim.json'");
  const fullAt = payload.indexOf("__csrc='match_center.json'");
  assert.ok(slimAt > 0 && fullAt > 0);
  assert.ok(slimAt < fullAt, 'the slim response is the one the loader reads first; the full file is the fallback');
  assert.ok(payload.includes('if(!ch){\n    if(!rc.ok)'), 'and the full file is only read when the slim one failed');
  assert.ok(payload.includes('if(__txt.length>MC_MAX_BYTES)'), 'the full file is still guarded by the parse limit');
  assert.ok(payload.includes("__csrc='match_center.slim.json'"), 'the served source is named');
}

console.log('live claim tests: 7 passed');
