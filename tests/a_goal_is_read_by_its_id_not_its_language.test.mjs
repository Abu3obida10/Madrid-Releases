// Owner 2026-12-14 (parent 17:54 Cairo): a goal read on the detail lane loses its minute, because the filter
// looks for the English word "goal" in eventType.name while 365 answers in Arabic here (langId=27) and the
// name is "هدف". Measured on the served file at 15:54Z: match 2026-12-14|14:20|ys:101713|ys:479160
// (365 game 4884305) carried five goals with gameTime 25/35/53/60/67 in the source payload, and our row had
// a minute for one of them. The id is the language-free key, and the goal-sync lane already uses it.
//
// This test runs the filter that ships, taken out of the payload itself, so it cannot pass on a copy.
import fs from 'node:fs';
import assert from 'node:assert';

const PAYLOAD = new URL('../worker/madrid-live.deployed', import.meta.url);
const src = fs.readFileSync(PAYLOAD, 'utf8');

// the whole shipped statement, from `const gl=` to its closing semicolon
const start = src.indexOf('const gl=(gg.events||[])');
assert.ok(start > 0, 'the detail-lane goal filter is not in the shipped payload');
const end = src.indexOf(';', start);
assert.ok(end > start, 'the detail-lane goal filter does not close');
const statement = src.slice(start, end + 1);
const readGoals = new Function('gg', 'hid', statement + ' return gl;');

// the source payload exactly as 365 returns it (game 4884305, read 15:54Z)
const HOME = 10290, AWAY = 10552;
const GOALS = [25, 35, 53, 60, 67].map((t, i) => ({
  competitorId: i === 3 ? AWAY : HOME,
  gameTime: t,
  gameTimeDisplay: t + "'",
  num: i + 1,
  order: i + 1,
  eventType: { id: 1, name: 'هدف', subTypeId: 1, subTypeName: 'هدف ميداني' },
}));

// 1. the defect: every goal the source labels with id 1 must come back with its minute
const gl = readGoals({ events: GOALS }, HOME);
assert.strictEqual(gl.length, 5, 'all five goals must be read - the source labels each one eventType.id 1 with name "هدف"');
assert.deepStrictEqual(gl.map((g) => g.min), [25, 35, 53, 60, 67], 'each goal keeps the minute the source published');
assert.deepStrictEqual(gl.map((g) => g.side), ['home', 'home', 'home', 'away', 'home'], 'the side comes from competitorId, not from the name');

// 2. a goal whose name is English still counts - the id is the key, not the language
const en = readGoals({ events: [{ competitorId: HOME, gameTime: 12, eventType: { id: 1, name: 'Goal' } }] }, HOME);
assert.deepStrictEqual(en.map((g) => g.min), [12], 'an English goal is still a goal');

// 3. a disallowed goal (id 11) is not a goal, whatever its name says
const disallowed = readGoals({ events: [{ competitorId: HOME, gameTime: 40, eventType: { id: 11, name: 'هدف ملغي', subTypeName: 'Var' } }] }, HOME);
assert.strictEqual(disallowed.length, 0, 'a disallowed goal must not enter the goal counter');

// 4. cards and substitutions are not goals
const others = readGoals({ events: [
  { competitorId: HOME, gameTime: 20, eventType: { id: 2, name: 'إنذار' } },
  { competitorId: AWAY, gameTime: 30, eventType: { id: 3, name: 'طرد' } },
  { competitorId: HOME, gameTime: 50, eventType: { id: 4, name: 'تبديل' } },
] }, HOME);
assert.strictEqual(others.length, 0, 'only eventType.id 1 is a goal');

// 5. a goal with no gameTime keeps a null minute instead of inventing one
const noTime = readGoals({ events: [{ competitorId: HOME, eventType: { id: 1, name: 'هدف' } }] }, HOME);
assert.strictEqual(noTime[0].min, null, 'a goal without a source minute stays null, it is not guessed');

console.log('ok - every goal the source labels eventType.id 1 is read with its minute (' + gl.map((g) => g.min).join('/') + ')');
