// node tests/worker_smoke.test.mjs
// Loads the shipped payload as a module and runs the tick builder once. `node --check` is a syntax check, not a run:
// on 2026-12-13 a patch passed `node --check` and took /live_ticks.json to zero rows with
// "ReferenceError: st is not defined at Hub.ticks", because a name that exists only in a sibling method was used
// inside ticks(). This test would have caught it before the deploy.
import assert from 'node:assert/strict';
import { readFileSync, writeFileSync, mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

/* 2026-12-15: this test could not run on main. It cut only the `worker.js` part out of the payload and imported that
   one file, so the entry module's own imports ('./parse.js', './rss.js', './sources.js', './detail.js', ...) resolved
   against /tmp and the run died with ERR_MODULE_NOT_FOUND before a single assertion - a guard that fails at import
   guards nothing, and the delayed-row rule it owns went unchecked. The payload is a multipart form of seven modules,
   so every part is written to one directory and the entry module is imported from there: the same bytes the worker
   runs, with the modules it actually asks for beside it.

   2026-12-16: the first version of this loader matched `name="x.js"` followed by a blank line, and the payload gained
   `; filename="x.js"` and a Content-Type line per part, so the pattern matched nothing and the run died on its own
   assertion - the same shape as the defect it was written to catch. The parts are parsed as a form now: headers until
   the blank line, body after it, and the closing boundary (`--<hex>--`) removed from the last body. */
const payload = readFileSync(new URL('../worker/madrid-live.deployed', import.meta.url), 'utf8');
const dir = mkdtempSync(join(tmpdir(), 'worker-smoke-' + process.pid + '-'));
const parts = [];
for (const chunk of payload.split(/^--[0-9a-f]{20,}\r?\n/m)) {
  if (!chunk.trim()) continue;
  const i = chunk.indexOf('\n\n');
  if (i < 0) continue;
  const m = chunk.slice(0, i).match(/name="([^"]+)"/);
  if (!m || !m[1].endsWith('.js')) continue;
  parts.push([m[1], chunk.slice(i + 2).replace(/\n--[0-9a-f]{20,}--[\s\S]*$/, '')]);
}
assert.ok(parts.length > 1, 'the payload is a multipart bundle of the worker modules');
for (const [name, body] of parts) writeFileSync(join(dir, name), body);
assert.ok(parts.some(([n]) => n === 'worker.js'), 'the bundle carries the entry module');

const { Hub } = await import(pathToFileURL(join(dir, 'worker.js')).href);
rmSync(dir, { recursive: true, force: true });
const now = Date.now();
const row = (over) => Object.assign({ h: 1, a: 0, status: 'LIVE', status365: 'LIVE', status365_text: '45',
  lastSeenAt: now - 30e3, minute: 45, minute_text: "45'", minute_at: now - 30e3, seen: [], events: [], pending: [],
  seq: 0, home: 'a', away: 'b', baseline: '365scores', off: false }, over);
const build = (m) => {
  const inst = Object.create(Hub.prototype);
  inst.st = { m, off: {}, fx: [], ok: { s: { at: now } }, s365: {}, lsFields: {}, pinEv: {}, ysu: {}, err: [], ver: 0 };
  return { out: inst.ticks(false, false), st: inst.st };
};

const koKey = (minAgo) => {
  const d = new Date(now - minAgo * 60e3);
  const p2 = (n) => String(n).padStart(2, '0');
  return `${d.getUTCFullYear()}-${p2(d.getUTCMonth() + 1)}-${p2(d.getUTCDate())}|${p2(d.getUTCHours())}:${p2(d.getUTCMinutes())}|ys:1|ys:2`;
};

// 1. the builder runs and returns the row it was given. The key is built from `now`: a hardcoded kickoff ages out and
// turns this assertion red hours later for a reason that has nothing to do with the code (measured 15:08Z, a 12:00 key
// was 188 min old and the kickoff-age guard correctly called it unknown).
{
  const k = koKey(5);
  const { out } = build({ [k]: row() });
  const keys = Object.keys(out.matches || {});
  assert.equal(keys.length, 1);
  assert.equal(out.matches[keys[0]].status, 'LIVE');
  assert.equal(out.matches[keys[0]].home_goals, 1);
}
// 2. a negative score never leaves the builder as a score
{
  const { out, st } = build({ '2026-12-06|15:45|ys:1|ys:2': row({ h: -1, a: -1 }) });
  const r = out.matches['2026-12-06|15:45|ys:1|ys:2'];
  assert.equal(r.home_goals, null);
  assert.equal(r.away_goals, null);
  assert.equal(r.home_goals_invalid, -1);
  assert.ok(st.err.some((e) => e.ch === 'range'), 'the invalid score is logged');
}

// 3. a delayed row does not freeze for ever: past the kickoff window it leaves the document
// Owner 2026-12-15: an invented result is not a smaller wrong than a frozen row - a row with no result must not be
// published at all, so the rule is not "delayed becomes unknown", it is "the row is not there".
{
  const k = koKey(250);
  const { out, st } = build({ [k]: row({ status: 'DELAYED', status365: 'DELAYED', status365_text: 'Delayed',
    minute: null, minute_text: null, minute_at: now - 250 * 60e3, h: null, a: null, lastSeenAt: now - 240 * 60e3 }) });
  assert.equal(out.matches[k], undefined,
    'a row still saying delayed 250 min after kickoff must leave the document, not be published as unknown');
  assert.ok(st.tickGuard && st.tickGuard.dropped_late_delayed >= 1, 'the drop is counted on the guard');
}
// 4. a genuinely delayed row inside the window keeps saying delayed
{
  const k = koKey(20);
  const { out } = build({ [k]: row({ status: 'DELAYED', status365: 'DELAYED', status365_text: 'Delayed',
    minute: null, minute_text: null, minute_at: now - 20 * 60e3, h: null, a: null, lastSeenAt: now - 60e3 }) });
  const r = out.matches[k];
  assert.equal(String(r.status).toUpperCase(), 'DELAYED', '20 min after kickoff the row is still delayed');
}

// 5. a row whose status is UNKNOWN is not a live row: it must not reach the live digest or a channel-added row
{
  const k = koKey(250);
  const inst = Object.create(Hub.prototype);
  inst.st = { m: { [k]: row({ status: 'UNKNOWN', status365: 'UNKNOWN', minute: null, minute_text: null,
    minute_at: now - 250 * 60e3, h: null, a: null, lastSeenAt: now - 240 * 60e3 }) },
    off: {}, fx: [], ok: { s: { at: now } }, s365: {}, lsFields: {}, pinEv: {}, ysu: {}, err: [], ver: 0 };
  const d = inst.liveDigest(now);
  assert.equal(d.count, 0, 'an UNKNOWN row is not in play');
}
// 6. the lineups path is spelled two ways: the files on disk use 2026_12_13, the app builds 2026-12-13.
// A 404 for a file that exists is the worst kind of wrong answer, so both spellings resolve to the name on disk.
{
  const dashed = 'lineups/2026-12-13_11_30_ys_8543_ys_8686.json';
  const under  = 'lineups/2026_12_13_11_30_ys_8543_ys_8686.json';
  assert.equal(Hub.__lvLineupKey(dashed), under, 'the dashed date is normalised to the name on disk');
  assert.equal(Hub.__lvLineupKey(under), under, 'a name already on disk is left alone');
  assert.equal(Hub.__lvLineupKey('match_details/index.json'), 'match_details/index.json', 'only lineups paths are touched');
}
// 7. the raw 365 score stays raw, and a state field says what it means: -1/-1 is "not started", not a score
{
  const k = koKey(-30); // kickoff in 30 min
  const { out } = build({ [k]: row({ status: 'NS', status365: 'NS', minute: null, minute_text: null, h: -1, a: -1, lastSeenAt: now - 60e3 }) });
  const r = out.matches[k];
  assert.equal(r.score_365_folded.home, -1, 'the raw number is kept');
  assert.equal(r.score_365_folded.away, -1, 'the raw number is kept');
  assert.equal(r.score_365_state, 'not_started');
}
// 8. a real score says so
{
  const k = koKey(10);
  const { out } = build({ [k]: row({ h: 2, a: 1 }) });
  assert.equal(out.matches[k].score_365_state, 'scored');
}
// 9. no number at all is its own state, not "scored"
{
  const k = koKey(10);
  const { out } = build({ [k]: row({ h: null, a: null }) });
  assert.equal(out.matches[k].score_365_state, 'absent');
}
// 10. one file, one address: the spelling on disk is canonical and the other one redirects to it
{
  const canonical = 'lineups/2026_12_13_11_30_ys_8543_ys_8686.json';
  const dashed = 'lineups/2026-12-13_11_30_ys_8543_ys_8686.json';
  assert.equal(Hub.__lvLineupRedirect(canonical, canonical), null, 'the canonical name does not redirect');
  assert.equal(Hub.__lvLineupRedirect(dashed, canonical), '/v1/file/lineups/2026_12_13_11_30_ys_8543_ys_8686.json',
    'the other spelling redirects to the name on disk');
}
// 11. the read itself, in one field: when the source was last read successfully, and whether that last read worked
{
  const t1 = Date.parse('2026-12-13T13:00:00Z');
  const t2 = Date.parse('2026-12-13T13:10:00Z');
  const inst = Object.create(Hub.prototype);
  inst.st = { m: {}, off: {}, fx: [], ok: { s: { at: t1 } }, att: { s: t1 }, s365: {}, lsFields: {}, pinEv: {}, ysu: {}, err: [], ver: 0 };
  const a = inst.ticks(false, false);
  assert.equal(a.source_read_utc, '2026-12-13T13:00:00.000Z', 'the last successful read');
  assert.equal(a.source_read_ok, true);
  // an attempt after the last success is a failure, and the time must stay at the last success
  inst.st.att = { s: t2 };
  const b = inst.ticks(false, false);
  assert.equal(b.source_read_utc, '2026-12-13T13:00:00.000Z', 'a failed read does not move the read time');
  assert.equal(b.source_read_ok, false, 'and it says the last read failed');
  // never read at all is its own fact
  const inst2 = Object.create(Hub.prototype);
  inst2.st = { m: {}, off: {}, fx: [], ok: {}, att: {}, s365: {}, lsFields: {}, pinEv: {}, ysu: {}, err: [], ver: 0 };
  const c = inst2.ticks(false, false);
  assert.equal(c.source_read_utc, null, 'never read is null, not now');
  assert.equal(c.source_read_ok, false);
  assert.equal(typeof a.stale_ms, 'number', 'stale_ms is still there and still measures something else');
}
console.log('worker smoke: 11 cases pass');
