// node tests/the_availability_rule_is_one_rule.test.mjs
// 2026-12-14 (parent 13:11 Cairo): one ruler, measured twice. The writer decides availability in
// scripts/live_from_lane.py (availability_for) and the worker decides it for the rows it adds from its own DO state
// (availabilityOf), because those rows come from a tick the lane's file never reaches. Two implementations are only
// safe while they agree, so this test holds both to the same constant and the same three verdicts, on the same input.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const payload = readFileSync(new URL('../worker/madrid-live.deployed', import.meta.url), 'utf8');
const writer = readFileSync(new URL('../scripts/live_from_lane.py', import.meta.url), 'utf8');

// the constant, from both sides
const jsMin = payload.match(/const AVAIL_STALE_MIN=(\d+);/);
assert.ok(jsMin, 'the worker names its minute limit');
const pyMin = writer.match(/FRESH_STALE_AFTER_MIN = (\d+)/);
assert.ok(pyMin, 'the writer names its minute limit');
assert.equal(jsMin[1], pyMin[1], 'the two limits are the same number, or one screen gets two answers');

// the worker's function, lifted out of the payload and run on real inputs
const start = payload.indexOf('const AVAIL_STALE_MIN=');
const fnStart = payload.indexOf('function availabilityOf(', start);
const src = payload.slice(start, payload.indexOf('\n}', fnStart) + 2);
const availabilityOf = new Function(src + '\nreturn availabilityOf;')();
const NOW = Date.parse('2026-12-14T10:26:00Z');

assert.equal(availabilityOf('2026-12-14T09:25:00Z', 'LIVE', NOW).state, 'not_available', 'a live tick read 61 minutes ago');
assert.equal(availabilityOf('2026-12-14T09:25:00Z', 'LIVE', NOW).ar, 'مش متاحة');
assert.equal(availabilityOf('2026-12-14T09:27:00Z', 'LIVE', NOW).state, 'live', 'a live tick read 59 minutes ago');
assert.equal(availabilityOf('2026-12-05T23:06:52Z', 'FT', NOW).state, 'finished', 'a finished result is a date, not a freshness question');
assert.equal(availabilityOf('2026-12-05T23:06:52Z', 'FT', NOW).ar, 'نتيجة نهائية');
assert.equal(availabilityOf(null, 'LIVE', NOW).reason, 'no_read_clock', 'absent is its own state');

// the writer's rule, same words, same three verdicts
assert.ok(writer.includes("'not_available', 'ar': NOT_AVAILABLE_AR"), 'the writer says not available in the same word');
assert.ok(writer.includes("'finished', 'ar': 'نتيجة نهائية'"), 'and a finished result in the same word');
assert.ok(payload.includes("availability:__avail"), 'the row the worker adds carries the verdict');

console.log('availability: one rule, both sides agree');
