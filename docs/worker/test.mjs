// Node harness for the two worker patches: fake KV, real Request/Response. Run: node docs/worker/test.mjs
import { handlePair, handlePairPage } from './pairing-route.js';
import { handleReport } from './error-ingest.js';
import {
  applyGame, coverageOf, detailBlock, gameIdOf, gameUrl, handleDetail, minuteText, mergeEvents, phaseOf,
} from './live-events.js';

class KV {
  constructor() { this.m = new Map(); }
  async get(k) { return this.m.has(k) ? this.m.get(k) : null; }
  async put(k, v) { this.m.set(k, v); }
  async delete(k) { this.m.delete(k); }
}

const env = { PAIR_KV: new KV(), REPORT_KV: new KV(), ARDA_KEY: 'secret-key', REPORT_REQUIRE_KEY: '0' };
const U = (p) => new URL('https://w.example' + p);
let pass = 0, fail = 0;
function chk(name, cond, extra) {
  if (cond) pass++; else { fail++; console.log('FAIL', name, extra === undefined ? '' : JSON.stringify(extra)); }
}

// the app's own rule, quoted from the diagnostics code: 200 + ok:true + no "ignored" key at all
const accepted = (status, body) => status === 200 && body.ok === true && !('ignored' in body);

// ---------- pairing (madrid-live) ----------
let r = await handlePair(new Request('https://w.example/v1/pair/code', { method: 'POST' }), env, U('/v1/pair/code'));
let j = await r.json();
chk('code created', r.status === 200 && /^[A-HJ-NP-Z2-9]{6}$/.test(j.code), j);
const code = j.code;
r = await handlePair(new Request('https://w.example/v1/pair?code=' + code), env, U('/v1/pair?code=' + code));
chk('pending 202', r.status === 202, r.status);
r = await handlePair(new Request('https://w.example/v1/pair', { method: 'POST', body: JSON.stringify({ code, payload: { url: 'x' } }) }), env, U('/v1/pair'));
chk('phone submit', r.status === 200, r.status);
r = await handlePair(new Request('https://w.example/v1/pair', { method: 'POST', body: JSON.stringify({ code, payload: { url: 'y' } }) }), env, U('/v1/pair'));
chk('second submit 409 used', r.status === 409, r.status);
r = await handlePair(new Request('https://w.example/v1/pair?code=' + code), env, U('/v1/pair?code=' + code));
j = await r.json();
chk('tv receives payload once', r.status === 200 && j.payload.url === 'x', j);
r = await handlePair(new Request('https://w.example/v1/pair?code=' + code), env, U('/v1/pair?code=' + code));
chk('code burned -> 410', r.status === 410, r.status);
r = await handlePair(new Request('https://w.example/v1/pair?code=ABC'), env, U('/v1/pair?code=ABC'));
chk('bad code 400', r.status === 400, r.status);
r = await handlePair(new Request('https://w.example/v1/pair', { method: 'POST', body: JSON.stringify({ code: 'ZZZZZZ', payload: 1 }) }), env, U('/v1/pair'));
chk('unknown code 410', r.status === 410, r.status);
r = await handlePairPage(new Request('https://w.example/pair?code=' + code), env, U('/pair?code=' + code));
let html = await r.text();
chk('page renders code', r.headers.get('content-type').includes('text/html') && html.includes(code), r.status);
r = await handlePairPage(new Request('https://w.example/pair'), env, U('/pair'));
chk('page without code', (await r.text()).includes('id="code"'), r.status);

// ---------- report ingest (madrid-control) ----------
const post = (body, key) => new Request('https://w.example/report', {
  method: 'POST',
  headers: Object.assign({ 'content-type': 'application/json', 'cf-connecting-ip': '203.0.113.7', 'user-agent': 'okhttp/4' }, key ? { 'x-arda-key': key } : {}),
  body: typeof body === 'string' ? body : JSON.stringify(body),
});
const boot = (device, extra) => Object.assign({ kind: 'boot', device, events: [{ app_version: '0.1.19', model: 'Chromecast HD', android: '12', density: '1.5', px: '1920x1080', t: '2026-12-07T01:00:00Z' }] }, extra || {});
const fault = (device) => ({ kind: 'fault', device, events: [{ app_version: '0.1.19', model: 'Chromecast HD', android: '12', density: '1.5', px: '1920x1080', t: '2026-12-07T01:00:00Z', what: 'live', error: 'NullPointerException', log: 'x'.repeat(1500) }] });

r = await handleReport(new Request('https://w.example/report'), env);
chk('GET /report is 404 like today', r.status === 404 && (await r.json()).ok === false, r.status);

r = await handleReport(post(boot('0123456789abcdef')), env);
j = await r.json();
chk('boot report is accepted by the app rule', accepted(r.status, j), j);
chk('stored reply is exactly {ok:true}', JSON.stringify(j) === '{"ok":true}', j);
let rows = [...env.REPORT_KV.m.keys()].filter((k) => k.startsWith('report:row:'));
chk('one row written', rows.length === 1, rows.length);
let row = JSON.parse(await env.REPORT_KV.get(rows[0]));
chk('row keeps kind, device, event', row.kind === 'boot' && row.device === '0123456789abcdef'
  && row.events.length === 1 && row.events[0].app_version === '0.1.19', row);

r = await handleReport(post(fault('FEDCBA9876543210')), env);
j = await r.json();
rows = [...env.REPORT_KV.m.keys()].filter((k) => k.startsWith('report:row:'));
row = JSON.parse(await env.REPORT_KV.get(rows[rows.length - 1]));
chk('fault report accepted', accepted(r.status, j), j);
chk('fault row keeps what/error/log clipped', row.kind === 'fault' && row.device === 'fedcba9876543210'
  && row.events[0].what === 'live' && row.events[0].error === 'NullPointerException' && row.events[0].log.length === 1500, row.events[0]);

r = await handleReport(post({ kind: 'boot', device: '0123456789abcdef' }), env);
j = await r.json();
chk('no events -> 400 bad_shape, not accepted', r.status === 400 && j.error === 'bad_shape' && !accepted(r.status, j), j);

r = await handleReport(post({ kind: 'other', device: '0123456789abcdef', events: [{}] }), env);
chk('unknown kind -> 400', r.status === 400 && (await r.json()).error === 'bad_shape', r.status);

r = await handleReport(post('not json'), env);
chk('not json -> 400', r.status === 400 && (await r.json()).error === 'bad_shape', r.status);

r = await handleReport(post({ kind: 'fault', device: '0123456789abcdef', events: [{ log: 'x'.repeat(5000) }] }), env);
chk('body over 4096 bytes -> 413', r.status === 413 && (await r.json()).error === 'too_large', r.status);

const before = [...env.REPORT_KV.m.keys()].filter((k) => k.startsWith('report:row:')).length;
r = await handleReport(post({ kind: 'boot', device: '0123456789abcdef', events: ['nope', 7] }), env);
j = await r.json();
const after = [...env.REPORT_KV.m.keys()].filter((k) => k.startsWith('report:row:')).length;
chk('nothing usable -> 200 with ignored, so the device keeps it', r.status === 200 && j.ok === true && j.ignored === 2 && !accepted(r.status, j), j);
chk('nothing usable writes no row but records the drop', before === after && [...env.REPORT_KV.m.keys()].some((k) => k.startsWith('report:drop:boot:')), after);

r = await handleReport(post(boot('not-a-hash')), env);
j = await r.json();
rows = [...env.REPORT_KV.m.keys()].filter((k) => k.startsWith('report:row:'));
row = JSON.parse(await env.REPORT_KV.get(rows[rows.length - 1]));
chk('a device without a 16-hex hash is still stored, bucketed anon', accepted(r.status, j) && row.device_shape === 'anon' && /^anon-/.test(row.device), row.device);

let capped = null;
for (let i = 0; i < 30; i++) {
  r = await handleReport(post(boot('0123456789abcdef')), env);
  j = await r.json();
  if (r.status === 429) { capped = i; break; }
}
chk('per-device cap at 20/day', capped === 19, capped);
chk('cap reply is 429 cap', j.error === 'cap' && !accepted(r.status, j), j);

const locked = Object.assign({}, env, { REPORT_REQUIRE_KEY: '1' });
r = await handleReport(post(boot('1111222233334444')), locked);
chk('require-key on: no key 401', r.status === 401, r.status);
r = await handleReport(post(boot('1111222233334444'), 'secret-key'), locked);
chk('require-key on: right key accepted', accepted(r.status, await r.json()), r.status);


// ---------- live events (madrid-live, per-game feed) ----------
// The payload shapes below are the ones measured on 2026-12-07: a Substitution carries playerId (coming on) and
// extraPlayers[0] (going off) - verified against the lane's own row for game 4905517 at 58', in Rafael Cruz,
// out Owen Emeka - and members[] resolves both ids to names.
const leGame = (over) => Object.assign({
  id: 4732609, statusId: 6, statusText: '1st Half',
  homeCompetitor: { id: 5244 }, awayCompetitor: { id: 5270 }, isHomeAwayInverted: false,
  members: [
    { id: 77902992, athleteId: 238074, name: 'Rafael Cruz', imageVersion: 1 },
    { id: 78814049, athleteId: 245094, name: 'Owen Emeka', imageVersion: 1 },
    { id: 77859883, athleteId: 236740, name: 'Thiago Perez', imageVersion: 2 },
  ],
  events: [
    { competitorId: 5244, gameTime: 58, addedTime: 0, playerId: 77902992, extraPlayers: [78814049], eventType: { name: 'Substitution' }, order: 5, num: 5 },
    { competitorId: 5270, gameTime: 45, addedTime: 2, playerId: 77859883, eventType: { name: 'Yellow Card' }, order: 1, num: 1 },
    { competitorId: 5270, gameTime: 30, addedTime: 0, playerId: 999999, eventType: { name: 'Yellow Card' }, order: 2, num: 2 },
  ],
}, over || {});

const leRow = (over) => Object.assign({
  match_key: '2026-12-07|19:45|ys:8535|ys:8529', status: 'LIVE', minute: 58,
  events: [], last_event_seq: 0, coverage: 'score_only',
  seen_by: [{ source: '365:4732609', first_seen_utc: '2026-12-07T19:48:39.817Z' }],
}, over || {});

chk('game id read off the lane row', gameIdOf(leRow()) === '4732609', gameIdOf(leRow()));
chk('game url is the per-game endpoint', gameUrl(1).endsWith('gameId=1'), gameUrl(1));
chk('added time renders as 45+2', minuteText({ gameTime: 45, addedTime: 2 }) === "45+2'", minuteText({ gameTime: 45, addedTime: 2 }));

const lv = leRow();
let leOut = applyGame(lv, leGame(), { pollUtc: '2026-12-07T20:00:00Z' });
chk('three non-goal events landed (the goal is the delta path)', leOut.added === 3, leOut);
const leSub = lv.events.find((e) => e.type === 'substitution');
chk('substitution: on and off both named', leSub.player_name === 'Rafael Cruz' && leSub.out_player_name === 'Owen Emeka', leSub);
chk('substitution: photo from athleteId and imageVersion',
  leSub.player_photo === 'https://imagecache.365scores.com/image/upload/v1/Athletes/238074', leSub.player_photo);
chk('substitution: team from competitorId, minute from gameTime, state confirmed',
  leSub.team === 'home' && leSub.minute === 58 && leSub.state === 'confirmed' && leSub.minute_source === '365_game_detail', leSub);
const leCard = lv.events.find((e) => e.type === 'yellow_card' && e.player_name === 'Thiago Perez');
chk('card carries its name', !!leCard && leCard.name_state === 'matched', leCard);
chk('card keeps the added time in note', !!leCard && leCard.note === '+2', leCard && leCard.note);
const leUnknown = lv.events.find((e) => e.type === 'yellow_card' && e.minute === 30);
chk('an unresolved player still gets a row, marked pending',
  !!leUnknown && leUnknown.player_name === null && leUnknown.name_state === 'pending', leUnknown);
chk('coverage turns full on a card or a sub', lv.coverage === 'full' && coverageOf(lv) === 'full', lv.coverage);

const leBefore = lv.events.length;
const leAgain = applyGame(lv, leGame(), { pollUtc: '2026-12-07T20:00:20Z' });
chk('a second poll adds nothing', leAgain.added === 0 && lv.events.length === leBefore, leAgain);
chk('a second poll keeps first_seen_utc and moves post_time_utc',
  lv.events[0].first_seen_utc === '2026-12-07T20:00:00Z' && lv.events[0].post_time_utc === '2026-12-07T20:00:20Z', lv.events[0]);

// a goal the score delta inferred is one event, enriched, never a second row
const leGoalRow = leRow({ events: [{ seq: 1, type: 'goal', minute: 61, team: 'home', player: null, player_name: null,
  state: 'unconfirmed', state_ar: 'غير مؤكد', name_state: 'pending', minute_source: '365_clock_at_detection' }], last_event_seq: 1 });
const leGoalGame = leGame({ events: [{ competitorId: 5244, gameTime: 62, addedTime: 0, playerId: 77902992, eventType: { name: 'Goal' }, order: 9, num: 1 }] });
applyGame(leGoalRow, leGoalGame, { pollUtc: '2026-12-07T20:01:00Z' });
chk('the inferred goal is named, not duplicated',
  leGoalRow.events.filter((e) => e.type === 'goal').length === 1 && leGoalRow.events[0].player_name === 'Rafael Cruz'
  && leGoalRow.events[0].state === 'confirmed', leGoalRow.events);

// half-time is an event, once
const leHt = leRow({ status: 'HT', status_text: 'Halftime' });
applyGame(leHt, leGame({ statusId: 3, statusText: 'Halftime' }), { pollUtc: '2026-12-07T20:10:00Z' });
applyGame(leHt, leGame({ statusId: 3, statusText: 'Halftime' }), { pollUtc: '2026-12-07T20:10:20Z' });
const leHtEvents = leHt.events.filter((e) => e.type === 'half_time');
chk('half_time is one event at 45', leHtEvents.length === 1 && leHtEvents[0].minute === 45, leHtEvents);
chk('the status word is Halftime, not Half Time', leHt.status_text === 'Halftime', leHt.status_text);

// a row of goals only is not "full"
const leGoalsOnly = leRow({ events: [{ seq: 1, type: 'goal', minute: 12, team: 'home', player_name: 'X', state: 'unconfirmed' }] });
chk('goals only reads score_only', coverageOf(leGoalsOnly) === 'score_only', leGoalsOnly.coverage);

// the shootout names its phase
chk('a shootout is phase pens', phaseOf({ shootout: { home: 4, away: 3 } }) === 'pens', phaseOf({ shootout: { home: 4, away: 3 } }));
chk('half-time status is phase ht', phaseOf({ status: 'HT' }) === 'ht', phaseOf({ status: 'HT' }));

// an inverted fixture flips the sides
const leInv = leRow();
applyGame(leInv, leGame({ isHomeAwayInverted: true }), { pollUtc: '2026-12-07T20:02:00Z' });
chk('inverted fixture: the home competitor is the away side',
  leInv.events.find((e) => e.type === 'substitution').team === 'away', leInv.events);

// the detail block the app reads
const leBlock = detailBlock(lv);
chk('detail block: coverage and both blocks', leBlock.coverage === 'full' && leBlock.cards.length === 2 && leBlock.subs.length === 1, leBlock);
chk('detail block: card minute is a display string', leBlock.cards.some((c) => c.minute === "45+2'"), leBlock.cards);
chk('detail block: sub carries in and out with matched names',
  leBlock.subs[0].in.name === 'Rafael Cruz' && leBlock.subs[0].out.name === 'Owen Emeka' && leBlock.subs[0].name_state === 'matched', leBlock.subs[0]);
chk('detail block: a pending card still draws its minute and kind',
  leBlock.cards.some((c) => c.name_state === 'pending' && c.minute === "30'"), leBlock.cards);

const leFile = { matches: { k1: lv, k2: leRow({ status: 'FT', events: leGoalsOnly.events, coverage: 'score_only' }) } };
let leD = handleDetail(leFile, U('/live_ticks.json'));
chk('no detail param -> not ours', leD === null, leD);
leD = handleDetail(leFile, U('/live_ticks.json?detail=1&match_key=k1'));
let leJ = await leD.json();
chk('detail=1 with a key answers that match', leD.status === 200 && leJ.ok === true && leJ.match_key === 'k1' && leJ.cards.length === 2, leJ);
leD = handleDetail(leFile, U('/live_ticks.json?detail=1&match_key=nope'));
chk('unknown key 404', leD.status === 404, leD.status);
leD = handleDetail(leFile, U('/live_ticks.json?detail=1'));
leJ = await leD.json();
chk('detail=1 without a key answers the full-feed rows only',
  leD.status === 200 && Object.keys(leJ.blocks).join() === 'k1', Object.keys(leJ.blocks));

console.log(`pass ${pass} fail ${fail}`);
if (fail) process.exit(1);
