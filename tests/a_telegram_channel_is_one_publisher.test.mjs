// node tests/a_telegram_channel_is_one_publisher.test.mjs
// 2026-12-15 (parent 17:35 Cairo): the goal list was merged from {ys, filgoal} only, so a goal a Telegram channel
// named reached goals[] with source_count 1 while events[] carried three sources. Measured on
// 2026-12-15|14:50|ys:101911|ys:101919, minute 6: events sources ["365","Offsideahdaff","OffsideOffside1"],
// goals[] name_sources ["365"], source_count 1. The count is not wrong arithmetic - the merge never saw Telegram.
// The channels are one publisher, so every channel collapses to `telegram` at the boundary. Wiring Telegram without
// that collapse would publish source_count 3 for a goal two publishers named, which is worse than 1.
import assert from 'node:assert/strict';
import { readFileSync, writeFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';

const path = process.env.PAYLOAD || new URL('../worker/madrid-live.deployed', import.meta.url);
const payload = readFileSync(path, 'utf8');

function part(name) {
  const i = payload.indexOf('name="' + name + '"');
  assert.ok(i >= 0, 'the shipped payload carries the ' + name + ' module');
  const start = payload.indexOf('\n\n', i) + 2;
  const end = payload.indexOf('\n\n--', start);
  return payload.slice(start, end < 0 ? payload.length : end);
}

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

const gmPath = '/tmp/gm_' + process.pid + '.mjs';
writeFileSync(gmPath, part('goals_merge.js'));
const { mergeGoals } = await import(pathToFileURL(gmPath).href);
const telegramMergeRows = new Function(extract('telegramMergeRows') + '\nreturn telegramMergeRows;')();

const spine = [{ seq: 2, minute: 6, team: 'away', player: 'ماتيو ريتيجي', first_seen_utc: '2026-12-15T14:57:19.822Z' }];

// 1. the measured goal: two Telegram channels name it, the spine names it, and that is two publishers
const twoChannels = [{ type: 'goal', minute: 6, team: 'away', player_name: 'ماتيو ريتيجي', first_seen_utc: '2026-12-15T14:58:00.000Z',
  sources: ['365', 'Offsideahdaff', 'OffsideOffside1'] }];
const tg = telegramMergeRows(twoChannels);
assert.equal(tg.length, 1, 'two channels naming one goal is one telegram row, not two');
assert.equal(tg[0].channels.length, 2, 'and both channels are recorded on it');
const merged = mergeGoals({ spine, sources: { telegram: tg }, scoreCap: { home: 1, away: 2 } });
assert.equal(merged.goals[0].source_count, 2, 'the goal has two publishers, not one and not three');
assert.deepEqual(merged.goals[0].name_sources, ['365', 'telegram'], 'and the second one is telegram, by that name');
assert.equal(merged.goals[0].state, 'multi_source', 'so the goal is multi_source');

// 2. three channels on the same goal are still one publisher
const threeChannels = [{ type: 'goal', minute: 6, team: 'away', player_name: 'ماتيو ريتيجي',
  sources: ['365', 'a', 'b', 'c'] }];
assert.equal(telegramMergeRows(threeChannels).length, 1, 'three channels is still one row');

// 3. what is not a telegram witness
assert.equal(telegramMergeRows([{ type: 'goal', minute: 6, team: 'away', player_name: 'X', sources: ['365', 'ys', 'filgoal'] }]).length, 0,
  'a goal named by 365, ys and filgoal is not a telegram row');
assert.equal(telegramMergeRows([{ type: 'goal', minute: 6, team: 'away', player_name: null, sources: ['365', 'chan'] }]).length, 0,
  'a channel with no name names nothing');
assert.equal(telegramMergeRows([{ type: 'goal', minute: 6, team: 'away', player_name: 'X', state: 'cancelled', sources: ['365', 'chan'] }]).length, 0,
  'a cancelled goal is not a witness');

// 4. a disallowed goal never enters the pool
const dis = (e) => e.minute === 27 && e.team === 'home';
assert.equal(telegramMergeRows([{ type: 'goal', minute: 27, team: 'home', player_name: 'X', sources: ['365', 'chan'] }], dis).length, 0,
  'a disallowed goal the channel named is not counted twice');

// 5. the call site actually passes it
assert.ok(/sources:\{ys:[^}]*telegram:telegramMergeRows\(/.test(payload), 'the merge call hands telegram to mergeGoals');

console.log('telegram publisher: 10 assertions passed');
