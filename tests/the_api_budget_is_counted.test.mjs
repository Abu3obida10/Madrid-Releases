// node tests/the_api_budget_is_counted.test.mjs
// 2026-12-15 (parent 20:45 Cairo). /v1/files answered 403 `remaining=0` at 18:28Z. The worker could say that a call
// failed and could not say how many calls it makes or how many come back refused: `__API_N` is a per-request counter
// for one route, and the 403 lived only inside a message string.
//
// Decision and its arithmetic: the __ghSha memo goes from 120 s to 300 s - 30 calls an hour per isolate becomes 12,
// against a budget of 60 an hour shared by every isolate behind the egress. It costs nothing in freshness because the
// tree the sha feeds is cached in KV for 3600 s, so the memo only decides how soon the worker notices a repo change.
//
// Rules held here:
//   1. the memo is five minutes, and the note that called two minutes the limit is superseded with the arithmetic,
//      not deleted;
//   2. api.github.com calls are counted where they are made, and a 403 is counted from the status;
//   3. the rate is published with the uptime it was measured over, and is null - not zero - under a minute.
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

// 1. the memo, from the shipped code
const memo = payload.match(/if \(now - __GH_T < (\d+)\) return __GH_SHA \|\| "main";/);
assert.ok(memo, 'the shipped payload memoises the head sha');
assert.equal(Number(memo[1]), 300000, 'the memo is five minutes');
assert.ok(payload.includes('twelve an hour per isolate'), 'the note carries the arithmetic that set it');
assert.ok(payload.includes('superseded here, with the'), 'and says the older note is superseded, not deleted');

// 2. the counter, run
const decl = payload.match(/const __GH_API=\{[^}]*\};/);
assert.ok(decl, 'the shipped payload declares the counter');
const shipped = [decl[0], fn('__ghApiCount'), fn('__ghApiReport')].join('\n');
const { __ghApiCount, __ghApiReport } = new Function(shipped + '\nreturn {__ghApiCount,__ghApiReport};')();

const fresh = __ghApiReport();
assert.equal(fresh.calls, 0, 'nothing counted yet');
assert.equal(fresh.calls_per_hour, null, 'a rate over a few seconds is not a rate, so it is null and not zero');
assert.match(fresh.rule, /per isolate/, 'the number says what it counts');

__ghApiCount(200);
__ghApiCount(403);
__ghApiCount(403);
__ghApiCount(undefined);
const after = __ghApiReport();
assert.equal(after.calls, 4, 'every call is counted');
assert.equal(after.r403, 2, 'the refused ones are counted from their status');
assert.equal(after.calls, after.r403 + 2, 'a 200 and an unknown status are calls but not refusals');

// 3. the calls are counted where they are made: three api.github.com reads, three counts
const reads = (payload.match(/await fetch\((["'`])https:\/\/api\.github\.com/g) || []).length;
const counts = (payload.match(/__ghApiCount\((r|rt)\.status\)/g) || []).length;
assert.ok(counts >= 3, 'at least the three reads are counted, found ' + counts);
assert.ok(reads >= counts, 'every counted site is an api.github.com read, reads=' + reads + ' counts=' + counts);

// 4. published on both routes
assert.ok(payload.includes('github_api:__ghApiReport()'), '/debug publishes the two numbers');
assert.ok(payload.includes('github_api: __ghApiReport(), kv_error:'), '/v1/files publishes them beside api_calls');

console.log('the api budget is counted, and the sha memo is five minutes');
