// tests/goals_merge.test.mjs - the merge proved against one real match, not against made-up shapes.
// Fixture: Al Ahly 3-0 Petrol Asyut, Egyptian Premier League, 2026-12-14 20:00 Cairo (kickoff 18:00Z).
// The three spines, three ys goals and three FilGoal goals below are the values those sources printed on the
// match at 19:31Z, copied from live_ticks.json (365), the ysscores match page 5996785 and the FilGoal page 375963.
import test from 'node:test';
import assert from 'node:assert/strict';
import { mergeGoals, nameKey, samePlayer, TOL_MINUTES, planGoalFetch, noteGoalFetchResult } from '../goals_merge.js';

const SPINE = [
  { seq: 1, minute: 7, team: 'home', player: 'أشرف بنشرقي', player_photo: 'https://imagecache.365scores.com/image/upload/v29/Athletes/52811', first_seen_utc: '2026-12-14T18:07:49.047Z' },
  { seq: 2, minute: 61, team: 'home', player: null, first_seen_utc: '2026-12-14T19:23:59.877Z' },
  { seq: 3, minute: 63, team: 'home', player: 'إمام عاشور', player_photo: 'https://imagecache.365scores.com/image/upload/v52/Athletes/60463', first_seen_utc: '2026-12-14T19:26:02.046Z' },
];
const YS = [
  { side: 'home', minute: 7, type: 'normal', player: 'أشرف بن شرقي', assist: null, photo: 'https://imgs.ysscores.com/player/48/9471758297089.png', event_id: '72268089', first_seen_utc: '2026-12-14T19:31:20Z' },
  { side: 'home', minute: 61, type: 'normal', player: 'علي محمود', assist: 'أشرف بن شرقي', photo: 'https://imgs.ysscores.com/player/48/17834321106591.png', event_id: '72268197', first_seen_utc: '2026-12-14T19:31:20Z' },
  { side: 'home', minute: 63, type: 'normal', player: 'إمام عاشور', assist: null, photo: 'https://imgs.ysscores.com/player/48/17964455653120.png', event_id: '72268200', first_seen_utc: '2026-12-14T19:31:20Z' },
];
const FG = [
  { side: 'home', minute: 63, type: 'goal', player: 'إمام عاشور', player_id: '120179', first_seen_utc: '2026-12-14T19:31:51Z' },
  { side: 'home', minute: 61, type: 'goal', player: 'علي محمود', player_id: '222851', first_seen_utc: '2026-12-14T19:31:51Z' },
  { side: 'home', minute: 7, type: 'goal', player: 'أشرف بنشرقي', player_id: '114594', first_seen_utc: '2026-12-14T19:31:51Z' },
];
const TG = [
  { side: 'home', minute: 7, type: 'normal', player: 'أشرف بن شرقي', post: 'MEDIAYSMSPORTS1/5131', first_seen_utc: '2026-12-14T18:09:56.574Z' },
  { side: 'home', minute: 61, type: 'normal', player: 'علي محمود', post: 'magicoo3/36611', first_seen_utc: '2026-12-14T19:24:48.288Z' },
  { side: 'home', minute: 63, type: 'normal', player: 'إمام عاشور', post: 'YSMSPRZ72/123234', first_seen_utc: '2026-12-14T19:27:31.537Z' },
];

test('today: every goal is on the card once, and the one 365 left unnamed gets a name from the other sources', () => {
  const m = mergeGoals({ spine: SPINE, sources: { ys: YS, filgoal: FG, telegram: TG }, scoreCap: { home: 3, away: 0 } });
  assert.equal(m.goals.length, 3);
  assert.deepEqual(m.score_from_sources, { home: 3, away: 0 });
  assert.equal(m.extra_goals, 0);
  assert.equal(m.unnamed, 0);
  assert.equal(m.disputed, 0);
  const g61 = m.goals.find(g => g.minute === 61);
  assert.equal(g61.name, 'علي محمود', 'the name 365 never carried comes from ys/filgoal/telegram');
  assert.deepEqual(g61.name_sources.sort(), ['filgoal', 'telegram', 'ys']);
  assert.equal(g61.state, 'multi_source');
  assert.equal(g61.minute_spread, 0);
  // 365's own name wins where 365 has one, and it is still counted with the others
  const g63 = m.goals.find(g => g.minute === 63);
  assert.equal(g63.name, 'إمام عاشور');
  assert.equal(g63.name_source, '365');
  assert.equal(g63.source_count, 4);
});

test('the key tolerates two minutes, and only two', () => {
  assert.equal(TOL_MINUTES, 2);
  const m = mergeGoals({
    spine: [{ seq: 1, minute: 63, team: 'home', player: 'إمام عاشور' }],
    sources: { ys: [{ side: 'home', minute: 65, type: 'normal', player: 'إمام عاشور' }],
               filgoal: [{ side: 'home', minute: 62, type: 'goal', player: 'إمام عاشور' }] },
    scoreCap: { home: 1, away: 0 },
  });
  assert.equal(m.goals.length, 1);
  assert.equal(m.goals[0].state, 'multi_source');
  assert.deepEqual(m.goals[0].minute_by_source, { '365': 63, ys: 65, filgoal: 62 });
  assert.equal(m.goals[0].minute_spread, 3, 'the disagreement in minutes is published, not smoothed away');
  // three minutes apart, and the score says there is only one home goal: the row cannot be a second goal, so it is
  // the same goal with its disagreement written down
  const far = mergeGoals({
    spine: [{ seq: 1, minute: 63, team: 'home', player: 'إمام عاشور' }],
    sources: { ys: [{ side: 'home', minute: 66, type: 'normal', player: 'إمام عاشور' }] },
    scoreCap: { home: 1, away: 0 },
  });
  assert.equal(far.goals.length, 1, 'no room in the score means no second goal');
  assert.equal(far.goals[0].minute_spread, 3);
  assert.deepEqual(far.goals[0].minute_conflicts, [{ source: 'ys', minute: 66, matched_minute: 63 }]);
  // and when the score does leave room for another goal, three minutes apart IS a second goal
  const room = mergeGoals({
    spine: [{ seq: 1, minute: 63, team: 'home', player: 'إمام عاشور' }],
    sources: { ys: [{ side: 'home', minute: 66, type: 'normal', player: 'لاعب آخر' }] },
    scoreCap: { home: 2, away: 0 },
  });
  assert.equal(room.goals.length, 2);
});

test('a goal one source named is shown, marked single_source, and never dropped', () => {
  const m = mergeGoals({
    spine: [],
    sources: { ys: [{ side: 'away', minute: 88, type: 'penalty', player: 'أحمد شكري', event_id: 'x1' }] },
    scoreCap: { home: 0, away: 1 },
  });
  assert.equal(m.goals.length, 1);
  assert.equal(m.goals[0].state, 'single_source');
  assert.equal(m.goals[0].name, 'أحمد شكري');
  assert.equal(m.goals[0].type, 'goal', 'the type the row already uses for a goal event');
  assert.equal(m.goals[0].goal_type, 'penalty', 'and the variant is a field of its own');
  assert.equal(m.goals[0].counts_in_score, true);
  assert.equal(m.goals[0].from_spine, false);
});

test('a different name from a second source is written down, and the first name is not removed', () => {
  const m = mergeGoals({
    spine: [{ seq: 3, minute: 63, team: 'home', player: 'إمام عاشور', first_seen_utc: '2026-12-14T19:26:02.046Z' }],
    sources: { filgoal: [{ side: 'home', minute: 63, type: 'goal', player: 'محمد شريف', first_seen_utc: '2026-12-14T19:40:00Z' }] },
    scoreCap: { home: 1, away: 0 },
  });
  const g = m.goals[0];
  assert.equal(g.name, 'إمام عاشور');
  assert.equal(g.name_disputed, true);
  assert.deepEqual(g.conflicts, [{ source: 'filgoal', player: 'محمد شريف', minute: 63 }]);
  assert.deepEqual(g.names_by_source, { '365': 'إمام عاشور', filgoal: 'محمد شريف' });
  assert.equal(m.disputed, 1);
});

test('a disallowed goal is published as its own event and never counts', () => {
  const m = mergeGoals({
    spine: [],
    sources: { ys: [{ side: 'home', minute: 44, type: 'disallowed', player: 'حسين الشحات', event_id: 'd1' }] },
    scoreCap: { home: 0, away: 0 },
  });
  assert.equal(m.goals.length, 1);
  const dis = m.goals[0];
  assert.equal(dis.counts_in_score, false);
  assert.equal(dis.name, 'حسين الشحات');
  assert.deepEqual(m.score_from_sources, { home: 0, away: 0 });
});

test('a goal nobody named stays unnamed - the merge never invents a player', () => {
  const m = mergeGoals({
    spine: [{ seq: 1, minute: 22, team: 'away', player: null }],
    sources: { ys: [{ side: 'home', minute: 22, type: 'normal', player: 'لاعب آخر' }] },
    scoreCap: { home: 0, away: 1 },
  });
  const away = m.goals.find(g => g.team === 'away');
  assert.equal(away.name, null);
  assert.equal(away.state, 'unnamed');
  assert.equal(m.unnamed, 1);
  // and the other side's goal on the same minute is not used to name it
  assert.equal(away.name_sources.length, 0);
});

test('spelling that differs only in Arabic letters is the same name, not a conflict', () => {
  assert.equal(nameKey('أشرف بن شرقي'), nameKey('اشرف بن شرقي'));
  assert.equal(samePlayer('أشرف بن شرقي', 'أشرف بنشرقي'), true);
  assert.equal(samePlayer('إمام عاشور', 'محمد شريف'), false);
});

test('a goal only FilGoal names is written down and held off the card, never shown as its own source', () => {
  const m = mergeGoals({
    spine: [],
    sources: { filgoal: [{ side: 'away', minute: 77, type: 'goal', player: 'مهاجم', player_id: '9' }] },
    scoreCap: { home: 0, away: 0 },
  });
  assert.equal(m.goals.length, 0);
  assert.equal(m.held.length, 1);
  assert.equal(m.held[0].held_reason, 'confirm_only_source:filgoal');
  assert.equal(m.held[0].name, 'مهاجم');
  // the same goal with ysscores beside it is a goal, because a second source stands
  const both = mergeGoals({
    spine: [],
    sources: { filgoal: [{ side: 'away', minute: 77, type: 'goal', player: 'مهاجم' }],
               ys: [{ side: 'away', minute: 78, type: 'normal', player: 'مهاجم', event_id: 'z' }] },
    scoreCap: { home: 0, away: 1 },
  });
  assert.equal(both.goals.length, 1);
  assert.equal(both.held.length, 0);
  assert.equal(both.goals[0].source_count, 2);
});

test('RULE: no room in the score means one goal on another minute - and room in the score means a real second goal', () => {
  // measured live 2026-12-14 19:35Z: 365scores and ysscores print the Petrol Asyut goal at 71', FilGoal at 76',
  // and the score is 3-1. One away goal, so one row - with the disagreement kept.
  const m = mergeGoals({
    spine: [{ seq: 4, minute: 71, team: 'away', player: null, first_seen_utc: '2026-12-14T19:34:15.448Z' }],
    sources: { ys: [{ side: 'away', minute: 71, type: 'normal', player: 'محمد عيد', event_id: '72268301', first_seen_utc: '2026-12-14T19:34:35Z' }],
               filgoal: [{ side: 'away', minute: 76, type: 'goal', player: 'محمد عيد', player_id: '1', first_seen_utc: '2026-12-14T19:35:42Z' }] },
    scoreCap: { home: 3, away: 1 },
  });
  assert.equal(m.goals.length, 1, 'one goal, not two');
  assert.equal(m.goals[0].name, 'محمد عيد');
  assert.equal(m.goals[0].source_count, 2);
  assert.equal(m.goals[0].minute, 71);
  assert.deepEqual(m.goals[0].minute_by_source, { '365': 71, ys: 71, filgoal: 76 });
  assert.equal(m.goals[0].minute_spread, 5);
  assert.deepEqual(m.goals[0].minute_conflicts, [{ source: 'filgoal', minute: 76, matched_minute: 71 }]);
  assert.deepEqual(m.score_from_sources, { home: 0, away: 1 });
  assert.equal(m.extra_goals, 0);
  // the other direction, in the same test because the failure that matters is the one where the rule HIDES a goal:
  // the score says 3-2, the spine has one away goal, so a row at 76' is a second away goal and must appear
  const room = mergeGoals({
    spine: [{ seq: 4, minute: 71, team: 'away', player: 'محمد عيد' }],
    sources: { ys: [{ side: 'away', minute: 76, type: 'normal', player: 'لاعب تاني', event_id: 'r1' }] },
    scoreCap: { home: 3, away: 2 },
  });
  assert.equal(room.goals.length, 2, 'a real second goal is not swallowed by the rule');
  assert.equal(room.score_from_sources.away, 2);
});


const SPINE_71 = [{ seq: 4, minute: 71, team: 'away', player: null, first_seen_utc: '2026-12-14T19:34:15.448Z' }];
const YS_71 = [{ side: 'away', minute: 71, type: 'normal', player: 'محمد عيد', event_id: '72268301',
                 first_seen_utc: '2026-12-14T19:34:35Z' }];

test('TRIGGER: a goal with no name fires one request, and the fetched page names it on the same row', () => {
  const cap = { home: 3, away: 1 };
  const before = mergeGoals({ spine: SPINE_71, sources: {}, scoreCap: cap });
  assert.equal(before.goals[0].name, null);
  const plan = planGoalFetch({ goals: before.goals, state: {}, now: 1000 });
  assert.equal(plan.fetch, true);
  assert.equal(plan.reason, 'unnamed_goal');
  assert.deepEqual(plan.minutes, [71]);
  // the same tick, after the page came back: one merge call, name attached, source honest, score untouched
  const after = mergeGoals({ spine: SPINE_71, sources: { ys: YS_71 }, scoreCap: cap });
  assert.equal(after.goals[0].name, 'محمد عيد');
  assert.equal(after.goals[0].name_source, 'ys', 'the name is credited to the source that printed it');
  assert.equal(after.goals[0].name_first_seen_utc, '2026-12-14T19:34:35Z');
  assert.deepEqual(after.score_from_sources, before.score_from_sources);
});

test('TRIGGER: the debounce holds a second request, and three goals inside the gap are one request', () => {
  const cap = { home: 3, away: 1 };
  const goals = mergeGoals({ spine: SPINE_71, sources: {}, scoreCap: cap }).goals;
  const st = noteGoalFetchResult({}, { ok: true, at_ms: 1000 });
  const again = planGoalFetch({ goals, state: st, now: 5000 });
  assert.equal(again.fetch, false);
  assert.equal(again.reason, 'debounced');
  assert.equal(planGoalFetch({ goals, state: st, now: 25000 }).fetch, true, 'after the gap it may ask again');
  // 63, 66 and 68 - the three goals that came inside one minute on 2026-12-14 - are one plan, one request
  const three = mergeGoals({ spine: [
    { seq: 2, minute: 63, team: 'home', player: null }, { seq: 3, minute: 66, team: 'home', player: null },
    { seq: 4, minute: 68, team: 'home', player: null }], sources: {}, scoreCap: { home: 3, away: 0 } }).goals;
  const p3 = planGoalFetch({ goals: three, state: {}, now: 1000 });
  assert.equal(p3.fetch, true);
  assert.equal(p3.unnamed, 3);
  assert.deepEqual(p3.minutes, [63, 66, 68]);
});

test('TRIGGER: a failed request leaves the name null and the score running, and a refusing page stops the trigger', () => {
  const cap = { home: 3, away: 1 };
  const before = mergeGoals({ spine: SPINE_71, sources: {}, scoreCap: cap });
  const failed = mergeGoals({ spine: SPINE_71, sources: { ys: [] }, scoreCap: cap });
  assert.equal(failed.goals[0].name, null, 'no name is invented from a page that did not answer');
  assert.deepEqual(failed.score_from_sources, before.score_from_sources, 'the score is untouched by the failure');
  // three Cloudflare challenges in a row open the circuit; the lane keeps reading meanwhile
  let st = {};
  for (let i = 1; i <= 3; i++) st = noteGoalFetchResult(st, { ok: false, challenge: true, at_ms: i * 1000 });
  assert.equal(st.challenge_streak, 3);
  const blocked = planGoalFetch({ goals: before.goals, state: st, now: 5000 });
  assert.equal(blocked.fetch, false);
  assert.equal(blocked.reason, 'circuit_open');
  // one good read closes it again
  const healed = noteGoalFetchResult(st, { ok: true, at_ms: 60000 });
  assert.equal(planGoalFetch({ goals: before.goals, state: healed, now: 85000 }).fetch, true, 'one good read closes the circuit');
});

test('TRIGGER: a goal that does not count never fires a request', () => {
  const m = mergeGoals({ spine: [], sources: { ys: [{ side: 'home', minute: 44, type: 'disallowed', player: null, event_id: 'd' }] },
                         scoreCap: { home: 0, away: 0 } });
  assert.equal(m.goals[0].counts_in_score, false);
  assert.equal(planGoalFetch({ goals: m.goals, state: {}, now: 1000 }).fetch, false);
});

test('NAME IN player_name: a spine event that carries player:null and player_name:"X" keeps X, and unnamed does not rise', () => {
  // measured on the published lane 2026-12-14: minute 61 of Al Ahly - Petrol Asyut carried player:null beside
  // player_name:"علي محمود", and goals[] published it with no name (goals_meta.unnamed: 1).
  const m = mergeGoals({
    spine: [{ seq: 2, minute: 61, team: 'home', player: null, player_name: 'علي محمود',
              minute_source: '365_game_detail', first_seen_utc: '2026-12-14T19:23:59.877Z' }],
    sources: {},
    scoreCap: { home: 1, away: 0 },
  });
  assert.equal(m.goals[0].name, 'علي محمود');
  assert.equal(m.goals[0].name_source, '365');
  assert.equal(m.unnamed, 0);
});

test('MEASUREMENT: every goal carries minute_source and first_seen_utc, so goals[] measures on its own', () => {
  const m = mergeGoals({
    spine: [{ seq: 1, minute: 7, team: 'home', player: 'أشرف بنشرقي', minute_source: '365_game_detail',
              first_seen_utc: '2026-12-14T18:07:49.047Z' }],
    sources: { ys: [{ side: 'away', minute: 88, type: 'normal', player: 'مهاجم', event_id: 'z',
                      first_seen_utc: '2026-12-14T20:30:00Z' }] },
    scoreCap: { home: 1, away: 1 },
  });
  const fromSpine = m.goals.find(g => g.team === 'home');
  assert.equal(fromSpine.minute_source, '365_game_detail');
  assert.equal(fromSpine.first_seen_utc, '2026-12-14T18:07:49.047Z');
  const extra = m.goals.find(g => g.team === 'away');
  assert.equal(extra.minute_source, 'ys');
  assert.equal(extra.first_seen_utc, '2026-12-14T20:30:00Z');
});
