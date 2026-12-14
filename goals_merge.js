// goals_merge.js - one goal list assembled from every source that names a goal.
//
// The rule this file exists for (owner 2026-12-14 21:30 Cairo): the merge is a CORRECTION layer, not a gate.
// A goal appears the moment any source names it, carrying the number of sources that named it. A second source
// that names a different player is written down beside the first name and never replaces it. Waiting for two
// sources before showing a name is exactly the delay the owner rejected.
//
// The score is not decided here. It comes from the fastest source (365scores' score field, which the worker
// already reads every few seconds) and is corrected on the next read; this module only counts what the sources
// say so a disagreement is visible instead of silent.
//
// No network, no state, no clock: pure functions over rows the caller already has.

export const TOL_MINUTES = 2;                 // the owner's key: match + team + minute, tolerant to +-2
// FilGoal prints 'goal' where ysscores prints 'normal', and 365 prints neither: the class is what the key uses,
// so the spellings of a scored goal are listed once, here.
export const SCORED_TYPES = new Set(['normal', 'goal', 'penalty', 'penalty_goal', 'own', 'own_goal']);
export const NOT_SCORED_TYPES = new Set(['disallowed', 'penalty_missed']);
// A goal and a disallowed goal on the same minute are two different events, never one. The class is part of the key.
export const DEFAULT_PRIORITY = ['365', 'telegram', 'ys', 'filgoal'];
// A source that only ever CONFIRMS: it may name a goal the spine already has, and it may add a goal another source
// named too, but it may not create a goal on its own. FilGoal is here because the publisher records it as not
// trustworthy for some competitions (Iraq, La Liga) and that warning could not be scoped to a fixture from inside
// this file - so FilGoal is used where a second source already stands, and a goal only FilGoal names is held in
// `held`, written down and off the card, until a second source names it.
export const DEFAULT_CONFIRM_ONLY = ['filgoal'];

// Arabic that differs only in spelling is the same name: أ/ا/إ/آ, ة/ه, ى/ي, and the diacritics.
export function nameKey(s) {
  let x = String(s == null ? '' : s).normalize('NFKC');
  x = x.replace(/[\u064B-\u065F\u0670\u0640\u200c-\u200f\u202a-\u202e]/g, '');
  x = x.replace(/[أإآٱ]/g, 'ا').replace(/ة/g, 'ه').replace(/ى/g, 'ي').replace(/ک/g, 'ك').replace(/ی/g, 'ي');
  x = x.replace(/\s+/g, ' ').trim();
  return x;
}
export function samePlayer(a, b) {
  const x = nameKey(a), y = nameKey(b);
  if (!x || !y) return false;
  if (x === y) return true;
  // one printed with an extra word (بن شرقي / أشرف بن شرقي) is the same scorer, not a conflict, and the space
  // inside a compound name (بن شرقي / بنشرقي) is a spelling, not a second player
  const flatX = x.replace(/\s+/g, ''), flatY = y.replace(/\s+/g, '');
  return flatX === flatY || flatX.includes(flatY) || flatY.includes(flatX);
}

function typeClass(t) {
  const v = String(t || 'normal');
  if (SCORED_TYPES.has(v)) return 'scored';
  return v;                                    // 'disallowed' | 'penalty_missed'
}

function normRow(source, i, g) {
  const minute = Number(g && g.minute);
  if (!g || g.side == null || !Number.isFinite(minute)) return null;
  return {
    source, i,
    side: g.side === 'home' || g.side === 'away' ? g.side : null,
    minute,
    type: String(g.type || 'normal'),
    player: g.player || null,
    assist: g.assist || null,
    photo: g.photo || null,
    id: g.event_id != null ? String(g.event_id) : (g.player_id != null ? 'p' + g.player_id : (g.post || null)),
    first_seen_utc: g.first_seen_utc || null,
  };
}

function byMinuteThenOrder(a, b) {
  return a.minute - b.minute || a.priority - b.priority || a.i - b.i;
}

/**
 * mergeGoals({spine, sources, tol, priority})
 *   spine   the events the score already drives on, usually 365scores:
 *           [{seq, minute, team:'home'|'away', player, player_photo, assist, type}]
 *   sources {ys:[...], filgoal:[...], telegram:[...]} rows:
 *           [{side:'home'|'away', minute, type, player, assist, photo, event_id, player_id, post, first_seen_utc}]
 * Returns {goals, extra_goals, score_from_sources, unnamed, disputed, sources_seen}.
 *
 * Every returned goal carries its own provenance: which sources named it, what each of them called the scorer,
 * which minute each of them printed, and whether a name is disputed. Nothing is dropped for being alone.
 */
export function mergeGoals({ spine = [], sources = {}, tol = TOL_MINUTES, priority = DEFAULT_PRIORITY, scoreCap = null, confirmOnly = DEFAULT_CONFIRM_ONLY } = {}) {
  const order = (s) => { const k = priority.indexOf(s); return k < 0 ? priority.length + 1 : k; };
  const pool = [];
  for (const s of Object.keys(sources)) {
    for (let i = 0; i < (sources[s] || []).length; i++) {
      const r = normRow(s, i, sources[s][i]);
      if (r && r.side) { r.priority = order(s); pool.push(r); }
    }
  }
  const used = new Set();
  const goals = [];

  // 1. the spine keeps its own order and its own minute: it is what the score is counted from.
  // The name of a spine event can arrive in either field. Measured on the published lane 2026-12-14: a 365 goal
  // carried `player: null` beside `player_name: "علي محمود"`, and reading only `player` lost the name for ever -
  // the publisher counts 326 events in that state in the file. So the spine row is resolved here, once, and no
  // caller can get it wrong by passing the event as it stands.
  const spineRows = (spine || [])
    .filter(e => e && (e.team === 'home' || e.team === 'away') && Number.isFinite(Number(e.minute)))
    .map(e => ({
      ...e,
      side: e.team,
      minute: Number(e.minute),
      type: String(e.type || 'normal'),
      player: e.player || e.player_name || e.alt_player_name || null,
    }))
    .sort((a, b) => a.minute - b.minute || (a.seq || 0) - (b.seq || 0));

  for (const e of spineRows) {
    const cls = typeClass(e.type);
    const cands = [];
    for (const r of pool) {
      if (used.has(r.source + '#' + r.i)) continue;
      if (r.side !== e.side) continue;
      if (typeClass(r.type) !== cls) continue;
      const d = Math.abs(r.minute - e.minute);
      if (d > tol) continue;
      cands.push({ r, d });
    }
    cands.sort((a, b) => a.d - b.d || a.r.priority - b.r.priority || a.r.i - b.r.i);
    const hit = cands.map(c => c.r);
    // one spine goal may collect one row from EACH source, never two rows from the same source
    const taken = [];
    for (const r of hit) { if (!taken.some(t => t.source === r.source)) { taken.push(r); used.add(r.source + '#' + r.i); } }
    goals.push(finish({ spine: e, taken, side: e.side, minute: e.minute, type: e.type, from_spine: true }));
  }

  // 2. a goal no spine row has (ys or filgoal named it and 365 has not yet) is still a goal, marked as what it is.
  const rest = pool.filter(r => !used.has(r.source + '#' + r.i));
  rest.sort(byMinuteThenOrder);
  const groups = [];
  for (const r of rest) {
    const cls = typeClass(r.type);
    const g = groups.find(x => x.side === r.side && x.cls === cls && Math.abs(x.minute - r.minute) <= tol
      && !x.rows.some(t => t.source === r.source));
    if (g) g.rows.push(r); else groups.push({ side: r.side, cls, minute: r.minute, rows: [r] });
  }
  const held = [];
  const extra = [];
  // "No room for another goal" is a fact the score gives us, and it is stronger than the tolerance. Measured on
  // 2026-12-14 19:35Z: the same Petrol Asyut goal sat at 71' in 365scores and ysscores and at 76' in FilGoal, while
  // the score said 3-1 - one away goal. A +-2 filter alone would have drawn it twice. When a side already has as
  // many scored goals as the fastest source's score for that side, an unmatched row cannot be a new goal: it is the
  // same goal printed on a different minute, so it is attached to the nearest one and the minute it disagreed on is
  // written on the row.
  if (scoreCap) {
    for (const side of ['home', 'away']) {
      const cap = Number(scoreCap[side]);
      if (!Number.isFinite(cap)) continue;
      const scored = goals.filter(g => g.team === side && g.counts_in_score);
      if (scored.length < cap) continue;                 // there is room: a goal the spine has not got yet
      for (let i = groups.length - 1; i >= 0; i--) {
        const g = groups[i];
        if (g.side !== side || g.cls !== 'scored') continue;
        const near = scored.slice().sort((a, b) => Math.abs(a.minute - g.minute) - Math.abs(b.minute - g.minute))[0];
        if (!near) continue;
        for (const r of g.rows) {
          if (near.minute_by_source[r.source] != null) continue;   // that source already named this goal
          near.minute_by_source[r.source] = r.minute;
          near.minute_spread = Math.max(...Object.values(near.minute_by_source)) - Math.min(...Object.values(near.minute_by_source));
          (near.minute_conflicts = near.minute_conflicts || []).push({ source: r.source, minute: r.minute, matched_minute: near.minute });
          if (r.player && !near.names_by_source[r.source]) {
            if (!near.name) {
              near.name = r.player; near.name_source = r.source; near.name_first_seen_utc = r.first_seen_utc;
              near.state = 'single_source'; near.name_sources = [r.source];
            } else if (!samePlayer(r.player, near.name)) {
              near.conflicts.push({ source: r.source, player: r.player, minute: r.minute });
              near.name_disputed = true;
            }
            near.names_by_source[r.source] = r.player;
            if (!near.name_sources.includes(r.source)) near.name_sources.push(r.source);
            near.source_count = near.name_sources.length;
            if (near.source_count >= 2) near.state = 'multi_source';
          }
          near.photo = near.photo || r.photo || null;
          near.assist = near.assist || r.assist || null;
        }
        groups.splice(i, 1);
      }
    }
  }
  for (const g of groups) {
    const sources_named = [...new Set(g.rows.map(r => r.source))];
    if (confirmOnly.length && sources_named.every(s => confirmOnly.includes(s))) {
      const one = finish({ spine: null, taken: g.rows, side: g.side, minute: g.minute, type: g.rows[0].type, from_spine: false });
      one.held_reason = 'confirm_only_source:' + sources_named.join('+');
      held.push(one);
      continue;
    }
    extra.push(finish({
      spine: null, taken: g.rows, side: g.side, minute: Math.min(...g.rows.map(r => r.minute)), type: g.rows[0].type, from_spine: false,
    }));
  }

  const all = goals.concat(extra).sort((a, b) => a.minute - b.minute || (a.seq || 0) - (b.seq || 0));
  // A goal no source but one has, sitting past the tolerance of the spine, must never raise the score above the
  // fastest source's own number: that would be a goal this file invented. The cap is the 365 score field, and the
  // goal stays in the list with counts_in_score false so a later read can promote it when a second source names it.
  if (scoreCap) {
    for (const side of ['home', 'away']) {
      const cap = Number(scoreCap[side]);
      if (!Number.isFinite(cap)) continue;
      let n = all.filter(g => g.team === side && g.counts_in_score).length;
      if (n <= cap) continue;
      const demote = all.filter(g => g.team === side && g.counts_in_score && !g.from_spine)
        .sort((a, b) => a.source_count - b.source_count || b.minute - a.minute);
      for (const g of demote) {
        if (n <= cap) break;
        g.counts_in_score = false; g.capped_by_score = true; n -= 1;
      }
    }
  }
  const score = { home: 0, away: 0 };
  for (const g of all) if (g.counts_in_score) score[g.team] += 1;
  return {
    goals: all,
    held,
    extra_goals: extra.length,
    score_from_sources: score,
    unnamed: all.filter(g => !g.name).length,
    disputed: all.filter(g => g.name_disputed).length,
    sources_seen: Object.keys(sources).filter(s => (sources[s] || []).length),
  };
}

function finish({ spine, taken, side, minute, type, from_spine }) {
  const counts = SCORED_TYPES.has(String(type));
  // the spine's own name is the first one shown, because that is the source the score and the photo come from
  const names = [];
  if (spine && spine.player) names.push({ source: '365', player: spine.player, first_seen_utc: spine.first_seen_utc || null });
  for (const r of taken) if (r.player) names.push({ source: r.source, player: r.player, first_seen_utc: r.first_seen_utc || null });
  // first seen wins; a source that has no stamp keeps its place after the stamped ones, never before them
  const stamped = names.filter(n => n.first_seen_utc).sort((a, b) => String(a.first_seen_utc).localeCompare(String(b.first_seen_utc)));
  const unstamped = names.filter(n => !n.first_seen_utc);
  const ranked = stamped.concat(unstamped);
  const first = ranked[0] || null;
  const conflicts = ranked.slice(1).filter(n => !samePlayer(n.player, first.player))
    .map(n => ({ source: n.source, player: n.player, minute: minuteOf(taken, n.source) }));
  const minuteBy = {};
  if (spine) minuteBy['365'] = minute;
  for (const r of taken) minuteBy[r.source] = r.minute;
  const minutes = Object.values(minuteBy);
  const photo = (spine && (spine.player_photo || spine.photo)) || (taken.find(r => r.photo) || {}).photo || null;
  const earliest = taken.filter(r => r.first_seen_utc).sort((a, b) => String(a.first_seen_utc).localeCompare(String(b.first_seen_utc)))[0] || null;
  const assist = (spine && spine.assist) || (taken.find(r => r.assist) || {}).assist || null;
  // The field names are the ones the row already publishes: events[] uses `team: home|away` and `type: goal`, so a
  // second list on the same row uses the same two names instead of teaching the app a second vocabulary.
  const goalType = String(type || 'normal');
  return {
    seq: spine ? spine.seq : null,
    team: side, minute,
    type: counts ? 'goal' : goalType,
    goal_type: goalType,
    counts_in_score: counts,
    name: first ? first.player : null,
    name_source: first ? first.source : null,
    name_first_seen_utc: first ? first.first_seen_utc : null,
    name_sources: ranked.map(n => n.source),
    source_count: ranked.length,
    state: !first ? 'unnamed' : ranked.length >= 2 ? 'multi_source' : 'single_source',
    name_disputed: conflicts.length > 0,
    conflicts,
    names_by_source: ranked.reduce((o, n) => { o[n.source] = n.player; return o; }, {}),
    minute_by_source: minuteBy,
    minute_spread: minutes.length ? Math.max(...minutes) - Math.min(...minutes) : 0,
    assist, photo,
    // the two fields a measurement joins on. Without them a goal read from goals[] alone has no clock and no
    // first sighting, and the latency numbers can only be taken by joining events[] by hand.
    minute_source: spine ? (spine.minute_source || null) : (earliest ? earliest.source : null),
    first_seen_utc: spine ? (spine.first_seen_utc || null) : (earliest ? earliest.first_seen_utc : null),
    from_spine: !!from_spine,
    capped_by_score: false,
  };
}

function minuteOf(taken, source) {
  const r = taken.find(x => x.source === source);
  return r ? r.minute : null;
}


// ---------------------------------------------------------------------------------------------------------------
// The goal trigger (owner 2026-12-14 21:42 Cairo): the name must not wait for a five-minute lane. The moment the
// fastest source reports a goal with no name, one request goes out for THAT match's ysscores page and the name is
// written on the row the next tick reads.
//
// What this pair of functions owns is the decision, not the request: when to ask, how often at most, and when to
// stop asking because the page refuses us. The caller does the GET and hands the rows back to mergeGoals, which is
// what fills the name - there is no second merge path to drift.
export const DEFAULT_FETCH_GAP_MS = 20000;   // one request per match per 20 s, and it covers every unnamed goal
export const DEFAULT_CHALLENGE_LIMIT = 3;    // three refusals in a row stop the trigger instead of burning requests
export const DEFAULT_BLOCK_MS = 1800000;     // 30 minutes off, then one probe; the lane keeps reading meanwhile

/**
 * planGoalFetch({goals, state, now, gapMs})
 *   goals  the merged goal list for one match (mergeGoals(...).goals)
 *   state  {last_fetch_ms, blocked_until_ms, challenge_streak}
 * Returns {fetch:boolean, reason, ...}. A goal that is not counted (disallowed, held, capped) never triggers a
 * request: there is no name to look for on a goal that does not exist.
 */
export function planGoalFetch({ goals = [], state = {}, now = Date.now(), gapMs = DEFAULT_FETCH_GAP_MS } = {}) {
  if (state.blocked_until_ms && now < state.blocked_until_ms) {
    return { fetch: false, reason: 'circuit_open', until_ms: state.blocked_until_ms };
  }
  const unnamed = (goals || []).filter(g => !g.name && g.counts_in_score !== false);
  if (!unnamed.length) return { fetch: false, reason: 'no_unnamed_goal' };
  if (state.last_fetch_ms && now - state.last_fetch_ms < gapMs) {
    // three goals inside the gap are one request, not three: the page lists every goal of the match anyway
    return { fetch: false, reason: 'debounced', unnamed: unnamed.length,
             minutes: unnamed.map(g => g.minute), wait_ms: gapMs - (now - state.last_fetch_ms) };
  }
  return { fetch: true, reason: 'unnamed_goal', unnamed: unnamed.length, minutes: unnamed.map(g => g.minute) };
}

/**
 * noteGoalFetchResult(state, {ok, at_ms, challenge, limit, blockMs})
 * The state after one attempt. A failure is never fatal: the score keeps running on the fastest source and the name
 * stays null, which is what the row already does when no source has named the goal.
 */
export function noteGoalFetchResult(state = {}, { ok = false, at_ms = Date.now(), challenge = false,
  limit = DEFAULT_CHALLENGE_LIMIT, blockMs = DEFAULT_BLOCK_MS } = {}) {
  const out = { ...state, last_fetch_ms: at_ms, last_ok: !!ok, last_at_ms: at_ms };
  if (ok) { out.challenge_streak = 0; out.blocked_until_ms = 0; return out; }
  if (!challenge) { out.challenge_streak = 0; return out; }   // a timeout or a 500 is retried on the normal gap
  const streak = (state.challenge_streak || 0) + 1;
  out.challenge_streak = streak;
  if (streak >= limit) { out.blocked_until_ms = at_ms + blockMs; out.blocked_reason = 'cloudflare_challenge x' + streak; }
  return out;
}
