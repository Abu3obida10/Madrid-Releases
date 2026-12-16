import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';

const here = path.dirname(new URL(import.meta.url).pathname);
const payload = fs.readFileSync(path.join(here, '..', 'worker', 'madrid-live.deployed'), 'utf8');

function workerSource(src) {
  for (const p of src.split(/^--[0-9a-f]{16,}(?:--)?$/m)) {
    if (/name="worker\.js"/.test(p)) { const i = p.indexOf('\n\n'); return i < 0 ? p : p.slice(i + 2); }
  }
  return src;
}
const code = workerSource(payload);

/* ------------------------------------------------------------------ the build string
   Everything below hangs off this: a log that says which build wrote it can only say it
   if the file knows its own build. */
const bm = code.match(/^const BUILD='([^']+)';$/m);
assert.ok(bm, 'the shipped file names its own build');
const BUILD = bm[1];
assert.match(BUILD, /^\d{4}-\d\d-\d\dT\d\d:\d\dZ#[0-9a-f]{8}#[a-z0-9-]+$/, 'and the name is a build tag, not a free string');

/* ------------------------------------------------------------------ map_log */
assert.ok(code.includes("'build','need','mapped'"), '__MAP_LOG_KEYS opens with build');
{
  const start = code.indexOf('const __MAP_LOG_KEYS');
  const end = code.indexOf('\n}', code.indexOf('function __mapLogShape(')) + 2;
  assert.ok(start >= 0 && end > start, 'the key list and the shaper ship together');
  const shape = new Function(`${code.slice(start, end)}\nreturn __mapLogShape;`)();
  const s = shape({ build: BUILD, t: '2026-12-16T11:15:15.189Z', need: 15 });
  assert.equal(s.build, BUILD, 'the shaper keeps the build it was given');
  assert.equal(s.build !== null, true, 'a published map log never has build: null');
  const empty = shape(null);
  assert.ok('build' in empty, 'even with no log at all the key is there');
}

/* the map log is opened with the build, not shaped into one later */
const mapInit = code.match(/st\.mapLog=(?:__mapLogShape\()?\{[^}]*\}/g) || [];
assert.ok(mapInit.length >= 1, 'the map log is opened somewhere');
assert.ok(mapInit.every((s) => s.includes('build:BUILD')), 'every map log is opened with build:BUILD');

/* ------------------------------------------------------------------ pin_log */
assert.ok(code.includes("'build','need','games','pinned'"), '__PIN_LOG_KEYS opens with build');
{
  const start = code.indexOf('const __PIN_LOG_KEYS');
  const end = code.indexOf('\n}', code.indexOf('function __pinLogShape(')) + 2;
  assert.ok(start >= 0 && end > start, 'the pin key list and its shaper ship together');
  const shape = new Function(`${code.slice(start, end)}\nreturn __pinLogShape;`)();
  const s = shape({ build: BUILD, t: '2026-12-16T11:15:10.010Z', need: 3 });
  assert.equal(s.build, BUILD, 'the pin shaper keeps the build it was given');
}
const pinInit = code.match(/st\.pinLog=__pinLogShape\(\{[^}]*/g) || [];
assert.equal(pinInit.length, 2, 'pinLog still has the two shapes it had (early return and main)');
assert.ok(pinInit.every((s) => s.includes('build:BUILD')), 'both pin shapes open with build:BUILD');

/* ------------------------------------------------------------------ the error log
   One line per error, and every one of them names the build that wrote it. This is the
   whole point: an error read tomorrow must not look like it came from today's build. */
const errSites = code.split('st.err.push({').length - 1;
const errStamped = code.split('st.err.push({build:BUILD,').length - 1;
assert.ok(errSites >= 60, `the error log still has its call sites (${errSites})`);
assert.equal(errStamped, errSites, `every one of the ${errSites} error sites names the build (${errStamped} do)`);

/* a stamped line is what the route will serve, and what the per-channel summary keeps:
   run the shipped summary over a stamped entry and read the build back out of it. */
{
  const start = code.indexOf('const __ERR_PER_CH');
  const end = code.indexOf('\n}', code.indexOf('function __errSummary(')) + 2;
  assert.ok(start >= 0 && end > start, 'the error summary ships whole');
  const summary = new Function(`${code.slice(start, end)}\nreturn __errSummary;`)();
  const s = summary([
    { build: 'B-old', t: 1797416000000, ch: 'map365', e: 'boom' },
    { build: BUILD, t: 1797419710010, ch: 'pin', e: 'later' },
  ]);
  assert.equal(s.channels.map365.last[0].build, 'B-old', 'the summary keeps the build of an older line');
  assert.equal(s.channels.pin.last[0].build, BUILD, 'and of a newer one');
  assert.equal(s.channels.pin.last[0].at, '2026-12-16T11:15:10.010Z', 'without disturbing the time it already published');
  const bare = summary([{ t: 1797419710010, ch: 'fx', e: 'unstamped' }]);
  assert.ok('build' in bare.channels.fx.last[0], 'a line with no build still carries the key');
  assert.equal(bare.channels.fx.last[0].build, null, 'and says null rather than inventing a build');
}

/* ------------------------------------------------------------------ the tick log and the fixture log */
const glogSites = code.split('st.glog.push({').length - 1;
const glogStamped = code.split('st.glog.push({build:BUILD,').length - 1;
assert.equal(glogSites, 3, `the tick log still has its three sites (${glogSites})`);
assert.equal(glogStamped, glogSites, 'every tick line names the build');

assert.ok(/this\.st\.fxLog=\{build:BUILD,/.test(code), 'the fixture log opens with build:BUILD');

/* ------------------------------------------------------------------ nothing was deleted
   The patch only inserts. If a log line went missing this fails rather than passing quietly. */
for (const k of ['__mapLogShape', '__pinLogShape', '__errSummary', 'map_skip_reason', 'pin_skip_reason', 'err_by_ch']) {
  assert.ok(code.includes(k), `${k} is still shipped`);
}

console.log(`every stored log says which build wrote it (${BUILD}): map_log, pin_log, ${errSites} error lines, ${glogSites} tick lines, fx_log`);
