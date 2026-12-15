// node tests/one_writer_and_no_flipping_inside_a_minute.test.mjs
// 2026-12-15 (parent 15:22 Cairo): both live rows flipped status on every document generation for 13 minutes -
// 10 flips in 10 consecutive generations, and both rows flipped together, which rules out two sources disagreeing
// about one match and points at the tick itself. The payload has two writers for one field pair:
//   poll365    every tick   writes when status365 changed, and writes status365_text without comparing it
//   __detOne   detail read  writes when either status365 or status365_text changed
// They run on different ticks, so the winner alternates and the row oscillates LIVE <-> HT with the text
// 'شوط' <-> 'Halftime' (the same 365 status in two locales: statusId 7 for both).
//
// The fix the parent asked for: __detOne reads and does not write; poll365 is the only writer and compares the
// whole pair; and a row may not flip back and forth inside a minute. The guard is on the DIRECTION, not the value:
// LIVE -> HT is a real transition and HT -> LIVE is the second half starting, but the same row going back and forth
// twice inside a minute is the oscillation, and the second flip is refused.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const payload = readFileSync(new URL('../worker/madrid-live.deployed', import.meta.url), 'utf8');

function extract(name) {
  const i = payload.indexOf('function ' + name + '(');
  assert.ok(i >= 0, 'the shipped payload has ' + name);
  let depth = 0;
  for (let k = payload.indexOf('{', i); k < payload.length; k++) {
    if (payload[k] === '{') depth++;
    else if (payload[k] === '}') { depth--; if (depth === 0) return payload.slice(i, k + 1); }
  }
  throw new Error('unbalanced braces in ' + name);
}

const __statusFlipAllowed = new Function(extract('__statusFlipAllowed') + '\nreturn __statusFlipAllowed;')();
const T = Date.parse('2026-12-15T13:20:00.000Z');
const at = (s) => new Date(T - s * 1000).toISOString();

// 1. a real transition is allowed both ways
assert.equal(__statusFlipAllowed({ status365: 'LIVE' }, 'HT', T), true, 'LIVE -> HT is the whistle');
assert.equal(__statusFlipAllowed({ status365: 'HT', status365_at: at(600) }, 'LIVE', T), true, 'HT -> LIVE after 10 min is the second half');

// 2. the oscillation is refused: the same row back the other way inside a minute
assert.equal(__statusFlipAllowed({ status365: 'HT', status365_at: at(20) }, 'LIVE', T), false, 'HT -> LIVE 20 s later is the flip');
assert.equal(__statusFlipAllowed({ status365: 'LIVE', status365_at: at(9) }, 'HT', T), false, 'LIVE -> HT 9 s later is the flip');
assert.equal(__statusFlipAllowed({ status365: 'HT', status365_at: at(59) }, 'LIVE', T), false, '59 s is still inside the minute');
assert.equal(__statusFlipAllowed({ status365: 'HT', status365_at: at(61) }, 'LIVE', T), true, '61 s is outside it');

// 3. the guard never blocks a terminal status, and never blocks a same-value write
assert.equal(__statusFlipAllowed({ status365: 'LIVE', status365_at: at(2) }, 'FT', T), true, 'a final whistle is never refused');
assert.equal(__statusFlipAllowed({ status365: 'LIVE', status365_at: at(2) }, 'LIVE', T), true, 'writing the same status is not a flip');

// 4. no readable stamp is not evidence of a flip
assert.equal(__statusFlipAllowed({ status365: 'HT' }, 'LIVE', T), true, 'no stamp, no refusal');
assert.equal(__statusFlipAllowed({ status365: 'HT', status365_at: 'not a date' }, 'LIVE', T), true, 'unreadable stamp, no refusal');

// 5. one writer: the pair is written in exactly one place, and it compares both halves
assert.equal((payload.match(/status365_text\s*=/g) || []).length, 1, 'exactly one writer for status365_text');
assert.ok(/mm\.status365!==sx\|\|mm\.status365_text!==\(g\.statusText\|\|null\)/.test(payload),
  'the remaining writer compares the whole pair, not just the status');
assert.ok(!/if\(sx&&\(mm\.status365!==sx\|\|mm\.status365_text!==\(gg\.statusText\|\|null\)\)\)/.test(payload),
  '__detOne no longer writes the pair - it reads and leaves the writing to poll365');
assert.ok(/__statusFlipAllowed\(mm,sx,t1\)/.test(payload), 'poll365 consults the flip guard before writing');

console.log('one writer: 14 assertions passed');
