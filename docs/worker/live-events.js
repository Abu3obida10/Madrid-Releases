// Per-game event feed for the madrid-live worker. NOT DEPLOYED - this is a reviewed patch.
//
// Why: the live tick reads https://webws.365scores.com/web/games/current/ , and that payload carries no events
// array at all - checked on all 100 games in it, `events` is present on none. So during play a row can only carry
// goals inferred from the score, and every card and substitution arrives hours later in one batch. The per-game
// endpoint does carry them while the match is being played:
//
//   https://webws.365scores.com/web/game/?appTypeId=5&langId=1&timezoneName=Africa/Cairo&userCountryId=21&gameId=<id>
//
// Verified on 2026-12-07 against a finished match (game 4905517, Spain U17 x Argentina U17): a Substitution event
// at 58' has playerId 77902992 and extraPlayers[0] 78814049, and game.members[] resolves them to Rafael Cruz and
// Owen Emeka - which is exactly how the lane's own row reads it (in Rafael Cruz, out Owen Emeka). So playerId is the
// player coming on and extraPlayers[0] the player going off. A goal carries extraPlayers[0] as the assist.
// Photos follow members[].athleteId and members[].imageVersion: the lane's photo for Juan Cruz Policella is
// https://imagecache.365scores.com/image/upload/v4/Athletes/236744 and his member entry is athleteId 236744,
// imageVersion 4.
//
// What this module does, per live match, once per poll:
//   - cards, substitutions, disallowed goals and shootout kicks become real events with full proof fields
//   - the names are filled from game.members[] in the same payload, so a card row carries its player
//   - a goal that the score delta already inferred is enriched with its name, never duplicated
//   - half_time is an event, once per match, at the transition to Halftime
//   - coverage becomes "full" only when the row carries a non-goal event, so the flag cannot say "cards" on a row
//     that has none
//   - phase becomes "pens" whenever the match carries a shootout
//   - GET /live_ticks.json?detail=1&match_key=<key> answers the card/sub block the app's LiveDetailReader reads
//
// Wiring (madrid-live, before the catch-all that answers "madrid-live"):
//   import { handleDetail } from './live-events.js';
//   const detail = handleDetail(liveFile, url);
//   if (detail) return detail;
// And in the per-match poll that builds the tick:
//   import { applyGame, gameUrl } from './live-events.js';
//   const res = await fetch(gameUrl(gameIdOf(match)));
//   const game = (await res.json()).game;
//   applyGame(match, game, { pollUtc: new Date().toISOString() });

export const GAME_URL_BASE = 'https://webws.365scores.com/web/game/?appTypeId=5&langId=1'
  + '&timezoneName=Africa/Cairo&userCountryId=21&gameId=';

export const gameUrl = (gameId) => GAME_URL_BASE + String(gameId);

// 365's own names, mapped to the lane's types. Anything not in this table is not carried: an unknown name is not
// evidence of a type, and inventing one would put a guess on a timeline.
export const EVENT_TYPE_MAP = {
  'Goal': 'goal',
  'Penalty Goal': 'penalty_goal',
  'Own Goal': 'own_goal',
  'Yellow Card': 'yellow_card',
  'Red Card': 'red_card',
  'Second Yellow Card': 'second_yellow',
  'Substitution': 'substitution',
  'Penalty Miss': 'pen_shootout',
  'Penalty': 'pen_shootout',
};

// What makes a row "full". A goal can be inferred from a score change, so a row of goals is not evidence of an
// event feed. A card, a substitution or the half-time marker can only come from one.
export const NON_GOAL_TYPES = ['yellow_card', 'red_card', 'second_yellow', 'substitution', 'half_time'];

// A substitution is the only event with two people in it, and the app draws both sides.
const CARD_TYPES = ['yellow_card', 'red_card', 'second_yellow'];

// Goals are not taken from this feed. The lane already creates a goal from the score delta at 3 s, and the delta's
// minute is the clock at the moment it saw the change, not the minute the goal happened - so the same goal would
// arrive twice, a minute apart, and one goal would draw as two. This feed names the delta's goal instead
// (enrichGoals) and never adds one.
const GOAL_TYPES = ['goal', 'penalty_goal', 'own_goal'];

// The lane publishes "Halftime". One value, used by the status and by the event, so a reader keying on the word
// never has to know two spellings. Key on status === 'HT' rather than on this string.
export const HT_STATUS_TEXT = 'Halftime';

const STATE_AR = { confirmed: 'مؤكد', unconfirmed: 'غير مؤكد' };

const PHOTO_BASE = 'https://imagecache.365scores.com/image/upload/';

export function photoUrl(member) {
  if (!member || !member.athleteId) return null;
  const v = member.imageVersion || 1;
  return `${PHOTO_BASE}v${v}/Athletes/${member.athleteId}`;
}

// The 365 game id for a lane row: the lane records the id it read the match from in seen_by[].source ("365:4732609")
// and on every event it created ("365/4732609"). A caller that knows the id should pass it instead.
export function gameIdOf(match) {
  const m = match || {};
  if (m.game_id) return String(m.game_id);
  for (const s of m.seen_by || []) {
    const hit = /^365:(\d+)$/.exec(String(s && s.source));
    if (hit) return hit[1];
  }
  for (const e of m.events || []) {
    const hit = /^365\/(\d+)$/.exec(String(e && e.id));
    if (hit) return hit[1];
  }
  return null;
}

const whole = (v) => typeof v === 'number' && Number.isInteger(v);

// "63'", and "45+2'" when the source adds time. The app prints this string as it is.
export function minuteText(ev) {
  if (!ev || !whole(ev.gameTime)) return null;
  const base = `${Math.trunc(ev.gameTime)}'`;
  return whole(ev.addedTime) && ev.addedTime > 0 ? `${Math.trunc(ev.gameTime)}+${ev.addedTime}'` : base;
}

function teamOf(ev, game) {
  const home = game && game.homeCompetitor ? game.homeCompetitor.id : null;
  const away = game && game.awayCompetitor ? game.awayCompetitor.id : null;
  if (ev.competitorId === home) return game.isHomeAwayInverted ? 'away' : 'home';
  if (ev.competitorId === away) return game.isHomeAwayInverted ? 'home' : 'away';
  return null;
}

// The proof key an event is deduplicated on. The minute is part of it because a player can be booked twice.
const eventKey = (e) => [e.type, e.minute, e.team, e.player || e.player_name || ''].join('|');

export function membersById(game) {
  const map = new Map();
  for (const m of (game && game.members) || []) if (m && m.id !== undefined) map.set(m.id, m);
  return map;
}

// One event from the per-game feed, in the lane's shape. `seq` is the lane's own monotonic counter, never 365's
// num/order (those are per team and repeat across the two sides).
export function laneEvent(ev, game, members, opts) {
  const o = opts || {};
  const name = (ev.eventType && ev.eventType.name) || '';
  const type = EVENT_TYPE_MAP[name];
  if (!type) return null;
  if (!whole(ev.gameTime)) return null;          // no minute, no timeline position: nothing to place
  const team = teamOf(ev, game);
  if (!team) return null;
  const on = members.get(ev.playerId) || null;
  const off = (ev.extraPlayers || []).length ? members.get(ev.extraPlayers[0]) || null : null;
  const minute = Math.trunc(ev.gameTime);
  const row = {
    seq: o.seq,
    type,
    minute,
    team,
    player: on ? on.name : null,
    player_name: on ? on.name : null,
    player_photo: photoUrl(on),
    name_state: on ? 'matched' : 'pending',
    minute_source: '365_game_detail',
    sources: ['365'],
    state: 'confirmed',
    state_ar: STATE_AR.confirmed,
    post_time_utc: o.pollUtc || null,
    first_seen_utc: o.pollUtc || null,
    id: `365/${game.id}/${ev.order}/${ev.num}`,
    note: whole(ev.addedTime) && ev.addedTime > 0 ? `+${ev.addedTime}` : null,
  };
  if (type === 'substitution') {
    row.out_player_id = off ? off.id : ((ev.extraPlayers || [])[0] || null);
    row.out_player_name = off ? off.name : null;
    row.out_player_photo = photoUrl(off);
    row.note = row.out_player_name ? null : 'the player going off is not named in this payload';
  } else if (type === 'goal' || type === 'penalty_goal' || type === 'own_goal') {
    row.assist_name = off ? off.name : null;
  }
  return row;
}

export function eventsFromGame(game, match, opts) {
  const o = opts || {};
  const members = membersById(game);
  const rows = [];
  let seq = whole(match && match.last_event_seq) ? match.last_event_seq : 0;
  for (const ev of (game && game.events) || []) {
    const row = laneEvent(ev, game, members, { seq: seq + 1, pollUtc: o.pollUtc });
    if (!row || GOAL_TYPES.includes(row.type)) continue;
    seq += 1;
    rows.push(row);
  }
  return rows;
}

// Goals keep the path they already have: the score delta at 3 s. This only puts the name on the goal the delta
// already created, and only when the minute is within two of the source's - the delta records the clock at the
// moment it saw the change, which is not the same minute the event happened.
export function enrichGoals(events, game, members) {
  let touched = 0;
  const goals = ((game && game.events) || [])
    .filter((e) => EVENT_TYPE_MAP[(e.eventType && e.eventType.name) || ''] === 'goal' && whole(e.gameTime))
    .map((e) => ({ team: teamOf(e, game), minute: Math.trunc(e.gameTime), member: members.get(e.playerId) || null }))
    .filter((g) => g.team && g.member);
  for (const g of goals) {
    const hit = events.find((e) => e.type === 'goal' && e.team === g.team && !e.player_name
      && whole(e.minute) && Math.abs(e.minute - g.minute) <= 2);
    if (!hit) continue;
    hit.player = g.member.name;
    hit.player_name = g.member.name;
    hit.player_photo = photoUrl(g.member);
    hit.name_state = 'matched';
    hit.state = 'confirmed';
    hit.state_ar = STATE_AR.confirmed;
    hit.minute_source = '365_game_detail';
    hit.note = [hit.note, `source minute ${g.minute}'`].filter(Boolean).join('; ');
    touched += 1;
  }
  return touched;
}

export function halfTimeEvent(match, opts) {
  const o = opts || {};
  const seq = whole(match && match.last_event_seq) ? match.last_event_seq : 0;
  return {
    seq: seq + 1,
    type: 'half_time',
    minute: 45,
    team: null,
    player: null,
    player_name: null,
    player_photo: null,
    name_state: 'not_applicable',
    minute_source: '365_status',
    sources: ['365'],
    state: 'confirmed',
    state_ar: STATE_AR.confirmed,
    post_time_utc: o.pollUtc || null,
    first_seen_utc: o.pollUtc || null,
    id: null,
    note: 'the break, as an event: before this a timeline built from events skipped it',
  };
}

// Merge the per-game events into the row. An event already on the row keeps its first_seen_utc and its seq; only
// post_time_utc moves. A goal the delta inferred and the feed also reports is one event, not two.
export function mergeEvents(match, incoming) {
  const events = (match && match.events ? match.events.slice() : []);
  const seen = new Map(events.map((e) => [eventKey(e), e]));
  let added = 0;
  let seq = whole(match && match.last_event_seq) ? match.last_event_seq : 0;
  for (const row of incoming) {
    const key = eventKey(row);
    const already = seen.get(key);
    if (already) {
      already.post_time_utc = row.post_time_utc || already.post_time_utc;
      if (!already.player_name && row.player_name) {
        already.player = row.player;
        already.player_name = row.player_name;
        already.player_photo = row.player_photo;
        already.name_state = row.name_state;
      }
      continue;
    }
    seq += 1;
    row.seq = seq;
    events.push(row);
    seen.set(key, row);
    added += 1;
  }
  events.sort((a, b) => (a.minute || 0) - (b.minute || 0) || (a.seq || 0) - (b.seq || 0));
  return { events, added, last_event_seq: seq };
}

// The flag the app keys on. It may only say "full" when the row carries something a score change cannot produce.
export function coverageOf(match) {
  const has = (match && match.events ? match.events : []).some((e) => NON_GOAL_TYPES.includes(e.type));
  return has ? 'full' : 'score_only';
}

export function phaseOf(match) {
  const s = match && match.shootout;
  if (s && whole(s.home) && whole(s.away)) return 'pens';
  if (match && (match.status === 'HT' || match.status_text === HT_STATUS_TEXT)) return 'ht';
  return match ? (match.phase === 'ht' && match.status === 'HT' ? 'ht' : null) : null;
}

// The whole per-game merge. Returns the row it changed, so the caller can log `changed`.
export function applyGame(match, game, opts) {
  const o = opts || {};
  if (!match || !game) return { match, added: 0, goals_named: 0, half_time: false };
  const members = membersById(game);
  const incoming = eventsFromGame(game, match, { pollUtc: o.pollUtc });
  const merged = mergeEvents(match, incoming);
  match.events = merged.events;
  match.last_event_seq = merged.last_event_seq;
  const goalsNamed = enrichGoals(match.events, game, members);
  let half = false;
  const ht = (game.statusId === 3) || /halftime/i.test(String(game.statusText || ''))
    || match.status === 'HT' || match.status_text === HT_STATUS_TEXT;
  if (ht && !match.events.some((e) => e.type === 'half_time')) {
    const ev = halfTimeEvent(match, { pollUtc: o.pollUtc });
    match.events.push(ev);
    match.last_event_seq = ev.seq;
    match.events.sort((a, b) => (a.minute || 0) - (b.minute || 0) || (a.seq || 0) - (b.seq || 0));
    half = true;
  }
  if (match.status === 'HT' || /halftime/i.test(String(game.statusText || ''))) match.status_text = HT_STATUS_TEXT;
  match.coverage = coverageOf(match);
  const phase = phaseOf(match);
  if (phase) match.phase = phase;
  match.events_poll = { source: '365_game_detail', game_id: String(game.id || ''), poll_utc: o.pollUtc || null };
  return { match, added: merged.added, goals_named: goalsNamed, half_time: half };
}

// "45+2'" from the event the lane already carries: the minute it happened, and the added time kept in note.
export function displayMinute(e) {
  if (!e || !whole(e.minute)) return null;
  const added = typeof e.note === 'string' && e.note.startsWith('+') ? e.note : '';
  return `${e.minute}${added}'`;
}

// The block the app's LiveDetailReader reads for one match.
export function detailBlock(match) {
  const m = match || {};
  const cards = [];
  const subs = [];
  for (const e of m.events || []) {
    const minute = displayMinute(e);
    if (CARD_TYPES.includes(e.type)) {
      cards.push({ type: e.type, team: e.team, minute, player_name: e.player_name || null,
        player_photo: e.player_photo || null, name_state: e.name_state || 'pending' });
    } else if (e.type === 'substitution') {
      const outName = e.out_player_name || null;
      subs.push({ team: e.team, minute,
        in: { name: e.player_name || null, photo: e.player_photo || null },
        out: { name: outName, photo: e.out_player_photo || null },
        name_state: e.player_name && outName ? 'matched' : 'pending' });
    }
  }
  return { coverage: m.coverage || coverageOf(m), cards, subs };
}

function json(body, status) {
  return new Response(JSON.stringify(body), {
    status: status || 200,
    headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' },
  });
}

// GET /live_ticks.json?detail=1[&match_key=<key>]
// Returns null when the request is not a detail read, so the caller falls through to the full file untouched.
export function handleDetail(file, url) {
  if (!url || url.searchParams.get('detail') !== '1') return null;
  const matches = (file && file.matches) || {};
  const key = url.searchParams.get('match_key') || url.searchParams.get('key');
  if (key) {
    const match = matches[key];
    if (!match) return json({ ok: false, error: 'unknown_match', match_key: key }, 404);
    return json(Object.assign({ ok: true, match_key: key }, detailBlock(match)));
  }
  // no key: the blocks for the matches that are in play or carry a full event feed, and nothing else, so the
  // answer stays small enough to be useful on a phone
  const blocks = {};
  for (const [k, m] of Object.entries(matches)) {
    if (m && (m.status === 'LIVE' || m.status === 'HT' || m.coverage === 'full')) blocks[k] = detailBlock(m);
  }
  return json({ ok: true, blocks });
}
