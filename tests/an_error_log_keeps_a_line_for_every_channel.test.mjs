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
assert.ok(code.includes('function __errSummary('), 'the shipped payload summarises errors per channel');
assert.ok(code.includes('err_by_ch:__errSummary('), 'and publishes it');

const start = code.indexOf('const __ERR_PER_CH');
const end = code.indexOf('\n}', code.indexOf('function __errSummary(')) + 2;
const src = code.slice(start, end);
const summary = new Function(`${src}\nreturn __errSummary;`)();

const T = (s) => Date.parse('2026-12-16T09:00:0' + s + 'Z');

/* a busy channel must not push a quiet channel's only line out of the window */
const err = [
  { t: T('1'), ch: 'map365', e: 'x TypeError: x is not a function' },
  { t: T('2'), ch: 'fx', e: 'tolerant: 2 of 872 row(s) missing a field' },
  { t: T('3'), ch: 'map365', e: 'http 503' },
  { t: T('4'), e: 'fx something with no channel at all' },
  { t: T('5'), ch: 'fx', e: 'tolerant: 2 of 872 row(s) missing a field' },
  { t: T('6'), ch: 'fx', e: 'tolerant: 2 of 872 row(s) missing a field' },
  { t: T('7'), ch: 'fx', e: 'tolerant: 2 of 872 row(s) missing a field' },
  { t: T('8'), ch: 'fx', e: 'tolerant: 2 of 872 row(s) missing a field' },
  { t: T('9'), ch: 'fx', e: 'tolerant: 2 of 872 row(s) missing a field' },
  { t: T('9'), ch: 'live', e: 'row past the live window: 1' },
];
const s = summary(err);

assert.equal(s.total, 10, 'every line is counted, not just the ones that fit a window');
assert.equal(s.per_channel, 5, 'the per-channel window is five');
assert.equal(s.channels.fx.n, 6, 'the busy channel counts all six of its lines');
assert.equal(s.channels.fx.last.length, 5, 'and shows the last five');
assert.equal(s.channels.fx.last[4].e, 'tolerant: 2 of 872 row(s) missing a field');
assert.equal(s.channels.map365.n, 2, 'the channel that threw twice is still visible');
assert.equal(s.channels.map365.last.length, 2);
assert.equal(s.channels.map365.last[0].e, 'x TypeError: x is not a function', 'oldest first, so a cause reads before its repeats');
assert.equal(s.channels.live.n, 1, 'a channel with a single line survives the busy one');
assert.equal(s.no_channel, 1, 'a line pushed with no channel is counted, not dropped');
assert.ok(s.channels.no_channel, 'and appears under its own name');

/* the shape is fixed: no key disappears because nothing happened */
const empty = summary([]);
assert.deepEqual(Object.keys(empty).sort(), Object.keys(s).sort(), 'an empty log has the same keys');
assert.equal(empty.total, 0);
assert.deepEqual(empty.channels, {}, 'a channel that did not err is absent, which is a fact');
const junk = summary(null);
assert.deepEqual(Object.keys(junk).sort(), Object.keys(s).sort(), 'and so does a missing log');
assert.equal(junk.total, 0);

console.log('an error log keeps a line for every channel');
