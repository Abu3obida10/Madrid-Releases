// node tests/kickoff_age_guard.test.mjs
// The rules that decide whether a live claim or a published number survives, tested against the shipped payload rather
// than a copy of the logic: the helpers are pulled out of worker/madrid-live.deployed and run as they ship.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const payload = readFileSync(new URL('../worker/madrid-live.deployed', import.meta.url), 'utf8');

const start = payload.indexOf('const KICKOFF_AGE_UNKNOWN_MIN=');
const end = payload.indexOf('async function __lvDerivedCentre', start);
assert.ok(start > 0 && end > start, 'the kickoff-age helpers are missing from the payload');
const H = new Function(payload.slice(start, end) + '; return {mlKickAgeMin, mlKickoffVerdict, mlReadAgeMin, __rangeCheckRow, RANGE_RULES, KICKOFF_AGE_UNKNOWN_TEXT, KICKOFF_AGE_UNKNOWN_MIN, KICKOFF_AGE_STALE_UNKNOWN_MIN, KICKOFF_AGE_DEAD_READ_MIN};')();

const effStart = payload.indexOf('function __effStatus(m,now,k){');
const effEnd = payload.indexOf('\n}\n', effStart);
assert.ok(effStart > 0 && effEnd > effStart, '__effStatus is missing from the payload');
// __effStatus reads mlKickAgeMin and the kickoff bound, so it is compiled with the helpers above it rather than on its own
const __effStatus = new Function(payload.slice(start, end) + '\n' + payload.slice(effStart, effEnd + 3) + '; return __effStatus;')();

const at = (s) => Date.parse(s);
const now = at('2026-12-13T13:10:00Z');
const readAgo = (min) => ({ status: 'LIVE', read_at_utc: new Date(now - min * 60e3).toISOString() });

// the thresholds, and the parent's 30 for a dead read
/* 2026-12-13 (parent 22:57Z): 180 -> 210. A live claim may not outlive 3.5 h past kickoff - the longest a match can
   run plus a margin - and the parent set that bound, so this is the number the test pins. */
assert.equal(H.KICKOFF_AGE_UNKNOWN_MIN, 210);
assert.equal(H.KICKOFF_AGE_STALE_UNKNOWN_MIN, 90);
assert.equal(H.KICKOFF_AGE_DEAD_READ_MIN, 30);

// 1. the row that was on the screen at 12:07Z: kickoff 02:00Z, read 03:11Z, live at 45'
{
  const n = at('2026-12-13T12:05:00Z');
  const v = H.mlKickoffVerdict('2026-12-13|02:00|ys:307691|ys:1427963', { status: 'LIVE', read_at_utc: '2026-12-13T03:11:55Z' }, n);
  assert.ok(v, 'a match 605 min past kickoff must not stay live');
  assert.equal(v.age_min, 605);
}
// 2. a match that is genuinely being played: kickoff 40 min ago, read 20 s ago
assert.equal(H.mlKickoffVerdict('2026-12-13|11:30|ys:8543|ys:8686', readAgo(0.33), now), null);
// 3. a match in its last minutes whose row was read 4 min ago stays live (measured 13:09Z: three of these went unknown)
assert.equal(H.mlKickoffVerdict('2026-12-13|11:15|ys:8640|ys:6414', readAgo(4), now), null);
assert.equal(H.mlKickoffVerdict('2026-12-13|10:30|ys:1569|ys:7800', readAgo(4), now), null);
// 4. the same band with a read nobody refreshed for 40 min is a dead feed
{
  const v = H.mlKickoffVerdict('2026-12-13|10:30|ys:1569|ys:7800', readAgo(40), now);
  assert.ok(v, 'a read 40 min old, 160 min after kickoff, is a dead feed');
  assert.equal(v.age_min, 160);
}
// 5. a row with NO read stamp is not evidence of a dead feed: inside the band it is left alone, and only the 180 min
// rule can still turn it. Measured 15:07Z: two delayed rows at 97 min with no read stamp were turned unknown by the
// band, which read "we never read this" as "the read died".
assert.equal(H.mlKickoffVerdict('2026-12-13|10:30|ys:1|ys:2', { status: 'LIVE' }, now), null, 'no read stamp is not a dead feed');
assert.ok(H.mlKickoffVerdict('2026-12-13|07:30|ys:1|ys:2', { status: 'LIVE' }, now), 'past 180 min the rule still applies with no read');
// the kickoff bound is 210 min now (parent 22:57Z): 209 min past kickoff with a fresh read is still inside it, and
// 210 is past it. The old boundary at 180 is no longer the rule.
assert.equal(H.mlKickoffVerdict('2026-12-13|09:41|ys:1|ys:2', readAgo(0.5), now), null);
assert.ok(H.mlKickoffVerdict('2026-12-13|09:40|ys:1|ys:2', readAgo(0.5), now));
// 6. a key with no kickoff time (a hash key) is not judged on age
assert.equal(H.mlKickAgeMin('h:abc123', now), null);
assert.equal(H.mlKickoffVerdict('h:abc123', { status: 'LIVE' }, now), null);
// 7. the text a downgraded row carries is the one the parent set
assert.equal(H.KICKOFF_AGE_UNKNOWN_TEXT, 'غير معروف — القراءة اللحظية وقفت، والنتيجة آخر ما اتقرأ');
// 8. the pass runs on the finished row list, after the channel overlay adds its rows
{
  const pass = payload.indexOf('{ let __kn=0;');
  const channels = payload.indexOf('rows.push({match_key:k,');
  const counted = payload.indexOf('const ys_urls_n=__ysApply');
  assert.ok(pass > 0 && channels > 0 && pass > channels, 'the pass must run after the channel overlay');
  assert.ok(counted > pass, 'the pass must run before the live count and the published document');
}
// 9. the read window is one number written once, the band never keys off the 180 s `stale` flag, and the guard no
// longer invents a status of its own (owner 2026-12-13, parent 22:57Z: a row nobody re-read keeps its word and says
// the read is stale; only the kickoff bound ends a live claim)
{
  assert.equal(payload.split('const LIVE_READ_MAX_MIN=').length - 1, 1, 'the read window must be defined exactly once');
  assert.ok(payload.includes('const __rs=__readState(__age,LIVE_READ_MAX_MIN);'), 'the guard must test the read age through the one rule, against the one window');
  // the guard still stages its verdict as `unknown`; what may not survive is the publishing of it, so the retirement
  // pass is defined once and runs on both documents
  assert.equal(payload.split('function __retireUnknown(').length - 1, 1, 'the retirement pass must be defined once');
  assert.equal(payload.split("__retireUnknown(ms,now,'FT')").length - 1, 1, 'live_ticks must retire its UNKNOWN rows, in the word live_ticks uses');
  assert.equal(payload.split("__retMl=__retireUnknown(rows,now,'finished')").length - 1, 1, 'match_live must retire its UNKNOWN rows, in the word match_live uses');
  assert.equal(/KICKOFF_AGE_STALE_UNKNOWN_MIN&&__r\.stale===true/.test(payload), false, 'the stale flag must not decide the band');
  assert.equal(payload.split('const KICKOFF_AGE_UNKNOWN_MIN=').length - 1, 1, 'the constant must be defined exactly once');
  assert.equal(payload.includes('__mins<150'), false, 'the __dst line must read the constant');
  assert.ok(payload.includes('__mins<KICKOFF_AGE_UNKNOWN_MIN'), 'the __dst line must read the constant');
  assert.ok(/now-ko>KICKOFF_AGE_UNKNOWN_MIN\*60e3/.test(payload), 'the schedule window guard must read the same constant');
}
// 10. a number outside its range is not published, and the original rides along
{
  const row = { home_goals: -1, away_goals: 2, score_home: 21, score_away: 20, minute: 131 };
  const st = { err: [] };
  const bad = H.__rangeCheckRow(row, 'k1', st);
  assert.equal(bad, 3);
  assert.equal(row.home_goals, null); assert.equal(row.home_goals_invalid, -1);
  assert.equal(row.score_home, null); assert.equal(row.score_home_invalid, 21);
  assert.equal(row.minute, null); assert.equal(row.minute_invalid, 131);
  assert.equal(row.away_goals, 2, 'a legal score is untouched');
  assert.equal(row.score_away, 20, 'the boundary is legal');
  assert.equal(st.err.length, 3, 'one line per field, not one per row');
  assert.equal(H.__rangeCheckRow({ home_goals: -1 }, 'k1', st), 1);
  assert.equal(st.err.length, 3, 'the same key and field is logged once');
}
// 11. a text minute is not a number to range check
{
  const row = { minute: "45'", minute_text: '90+2' };
  assert.equal(H.__rangeCheckRow(row, 'k2', { err: [] }), 0);
  assert.equal(row.minute, "45'");
}
// 12. a terminal status word cannot survive a text that says the match was suspended or postponed
{
  const base = { status365: 'FT', status365_text: null, lastSeenAt: at('2026-12-13T13:09:00Z') };
  assert.equal(__effStatus(base, now), 'FT');
  assert.equal(__effStatus({ ...base, status365_text: 'Postponed' }, now), 'UNKNOWN');
  assert.equal(__effStatus({ ...base, status365_text: 'Suspended' }, now), 'UNKNOWN');
  assert.equal(__effStatus({ ...base, status365_text: 'مؤجل' }, now), 'UNKNOWN');
  assert.equal(__effStatus({ status365: 'LIVE', lastSeenAt: now - 60e3 }, now), 'LIVE');
}
console.log('kickoff-age guard: 12 cases pass');
