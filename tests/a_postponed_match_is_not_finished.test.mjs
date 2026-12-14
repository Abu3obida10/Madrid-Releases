// Owner 2026-12-14 (parent 17:24 Cairo): a postponed fixture is published as finished. 365 reports it as
// statusGroup 4 with statusText "تأجلت" and gameTime -1; both status mappings read statusGroup alone, so
// "postponed" came out as "FT". Measured on the served file at 15:23Z: 2026-12-14|16:00|ys:1860|ys:6033,
// 365 game 4743829, kickoff still 37 minutes ahead, served as FT. A row whose kickoff is ahead cannot be
// finished, at half time or live, whatever the source says.
//
// This test runs the expressions and the guard that ship, taken out of the payload itself, so it cannot
// pass on a copy of the logic. Before the patch it fails on the first assertion: the shipped mapping
// returns FT for a postponed game.
import fs from 'node:fs';
import assert from 'node:assert';

const PAYLOAD = new URL('../worker/madrid-live.deployed', import.meta.url);
const src = fs.readFileSync(PAYLOAD, 'utf8');

function bodyOf(name) {
  const start = src.indexOf('function ' + name + '(');
  assert.ok(start > 0, 'the shipped payload has no ' + name + '() - the mapping or guard this test covers is missing');
  const i = src.indexOf('{', start);
  let depth = 0, end = -1;
  for (let j = i; j < src.length; j++) {
    if (src[j] === '{') depth++;
    else if (src[j] === '}') { depth--; if (depth === 0) { end = j; break; } }
  }
  assert.ok(end > i, 'function ' + name + '() does not close in the payload');
  return src.slice(start, end + 1);
}
function loadOr(name, fallback) {
  return src.indexOf('function ' + name + '(') > 0
    ? new Function(bodyOf(name) + '; return ' + name + ';')()
    : fallback;
}

// ---- the two shipped call sites, taken verbatim from the payload ----
const mDetail = /const sg=gg\.statusGroup; let sx=([^;]+);/.exec(src);
assert.ok(mDetail, 'the detail-read status mapping is not in the payload in the expected shape');
const anchorFeed = 'if(mk){ const f=st.fx.find(x=>x.key===mk); const sx=';
const iFeed = src.indexOf(anchorFeed);
assert.ok(iFeed > 0, 'the games-feed status mapping is not in the payload in the expected shape');
const feedExpr = src.slice(iFeed + anchorFeed.length, src.indexOf(';', iFeed + anchorFeed.length));

// On the unpatched payload s365Status does not exist yet: the shipped expression is the old inline
// ternary, it ignores the argument, and the first assertion reads the FT it really produces.
const s365 = loadOr('s365Status', () => undefined);
const detailStatus = new Function('gg', 's365Status', 'const sg=gg.statusGroup; let sx=' + mDetail[1] + '; return sx;');
const feedStatus = new Function('g', 's365Status', 'const sx=' + feedExpr + '; return sx;');

// ---- the real 365 payload of game 4743829, read at 15:23Z ----
const POSTPONED = { statusGroup: 4, statusText: 'تأجلت', gameTime: -1, justEnded: false, startTime: '2026-12-14T18:00:00+02:00' };

// 1. the defect itself, at both call sites
assert.strictEqual(detailStatus(POSTPONED, s365), 'POSTP', 'a postponed game read on the detail lane must not be published as FT');
assert.strictEqual(feedStatus(POSTPONED, s365), 'POSTP', 'a postponed game read on the games feed must not be published as FT');

// 2. the statuses that must not move
assert.strictEqual(detailStatus({ statusGroup: 4, statusText: 'انتهت', gameTime: 90 }, s365), 'FT', 'a finished game is still FT');
assert.strictEqual(detailStatus({ statusGroup: 3, statusText: '45:12', gameTime: 45 }, s365), 'LIVE', 'a game in play is still LIVE');
assert.strictEqual(detailStatus({ statusGroup: 3, statusText: 'Half Time', gameTime: 45 }, s365), 'HT', 'the break is still HT');
assert.strictEqual(detailStatus({ statusGroup: 2, statusText: '', gameTime: -1 }, s365), 'NS', 'a game that has not started is still NS');

// 3. the guard: a kickoff still ahead cannot carry a played status
const guard = new Function(bodyOf('koMsFromKey') + bodyOf('__contraKick') + '; return __contraKick;')();
const NOW = Date.parse('2026-12-14T15:23:00Z');
const st = {};
const rows = {
  '2026-12-14|16:00|ys:1860|ys:6033': { status: 'FT', minute: null, status_text: null },
  '2026-12-14|15:00|ys:205189|ys:80591': { status: 'FT', home_goals: 2, away_goals: 1 },
  '2026-12-14|18:00|ys:101745|ys:139526': { status: 'LIVE', minute: 30 },
  '2026-12-14|14:00|ys:1531341|ys:6353': { status: 'LIVE', minute: 61 },
  '2026-12-14|19:45|ys:9885|ys:6504': { status: 'POSTP' },
};
const g = guard(rows, NOW, st);

// the served row: kickoff ahead, said FT, and that is what the user would have read
assert.strictEqual(rows['2026-12-14|16:00|ys:1860|ys:6033'].status, 'NOT_STARTED', 'a fixture that has not kicked off cannot be published as FT');
assert.strictEqual(rows['2026-12-14|16:00|ys:1860|ys:6033'].status_contradicts_kickoff, 'FT', 'the status it was given is kept as the reason');
// the same rule catches LIVE on a future kickoff
assert.strictEqual(rows['2026-12-14|18:00|ys:101745|ys:139526'].status, 'NOT_STARTED', 'a fixture that has not kicked off cannot be published as LIVE');
assert.strictEqual(rows['2026-12-14|18:00|ys:101745|ys:139526'].status_contradicts_kickoff, 'LIVE', 'the reason records LIVE');
assert.strictEqual(rows['2026-12-14|18:00|ys:101745|ys:139526'].minute, null, 'the minute of a match that has not started is not kept');

// a finished match whose kickoff has passed is untouched
assert.strictEqual(rows['2026-12-14|15:00|ys:205189|ys:80591'].status, 'FT', 'a real finished match stays FT');
assert.strictEqual(rows['2026-12-14|15:00|ys:205189|ys:80591'].status_contradicts_kickoff, undefined, 'a real finished match gets no contradiction flag');
// a live match in play is untouched
assert.strictEqual(rows['2026-12-14|14:00|ys:1531341|ys:6353'].status, 'LIVE', 'a match in play stays LIVE');
// postponed is not a contradiction, and the guard must not overwrite the fix
assert.strictEqual(rows['2026-12-14|19:45|ys:9885|ys:6504'].status, 'POSTP', 'postponed is not one of the played statuses');

// 4. the count is recorded so the family is watched, and it counts only what it changed
assert.strictEqual(g.n, 2, 'the guard counts the rows it changed');
assert.strictEqual(st.contraKick, 2, 'the count reaches the state /debug reads');
assert.ok(g.keys.some((k) => k.indexOf('ys:1860') > 0), 'the keys it changed are named');

console.log('ok - postponed is not finished, and a future kickoff cannot carry FT/HT/LIVE (' + g.n + ' rows caught)');
