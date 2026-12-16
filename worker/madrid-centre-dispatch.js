// madrid-centre-dispatch v10 (only a working run is busy)
//
// v10 (parent 2026-12-08 06:36Z, approved): runInFlight now counts a run only while it is in_progress. It used
// to count `queued` as well, and that is what turned four dispatches on 2026-12-07 into ghosts: the runs at
// 19:15:55, 19:18:55, 19:21:55 and 19:24:55Z were still status=queued with conclusion=None eleven hours later,
// because each one suppressed the next dispatch and the newer dispatch that would have superseded it never
// arrived. They never started, so no failure count could see them - a hole with no error in it. The lane now
// carries cancel-in-progress: true, so a newer dispatch clears a queued run instead of waiting behind it, and
// this check must not block the dispatch that does the clearing. A run that is working still suppresses a
// duplicate for up to maxAgeMin; past that it is hung and the newer dispatch should take the group.
//
// madrid-centre-dispatch v9 (watchdog + per-file age list)
//
// v7 (parent 2026-12-08 06:19Z): a per-file age list, not one global freshness number. The dangerous case is not a
// served file with no writer - it is a served file whose writer runs green every few minutes and produces nothing.
// Nine files were measured at 04:19Z sitting between 6.6h and 50.8h old while every workflow that names them was
// succeeding in Actions. A global "is anything fresh" check passes all nine. So each file carries its own
// threshold, generous enough that a quiet night does not trip it, and a stale entry names the workflow that should
// have written it plus that workflow's last run and conclusion - so the alert says "green in Actions, stale on
// disk" instead of just "stale".
//
// madrid-centre-dispatch v3 (watchdog)
// Same dispatch clock as v2 (min%3 centre+live, min%5 news, min%10 kickoff, min%30 channels) plus an
// output-side dead-man's switch for match_center.json.
//
// Why (parent 2026-12-08 04:15Z): the centre published nothing for 24 minutes on 2026-12-07T21:06:55Z ->
// 21:33:10Z while seven dispatched runs died on one malformed row, and for 18 minutes at 19:12:55Z ->
// 19:30:55Z while four dispatches sat in `queued` and one hit startup_failure. Nothing in the repo watches
// the output: a run that succeeds and publishes no change looks exactly like a dead lane from outside.
//
// v5 adds the channels file to the same watchdog (parent 2026-12-08 04:14Z). The duplicate-clock guard above is
// safe when the GitHub run it yields to publishes, and unsafe when that run fails: the dispatcher has spent its
// slot and the lane waits 30 minutes instead of 3. GitHub's own clock failed 5 of 26 runs in 29.5h, so the
// watchdog now also watches match_channels.json, at 45 minutes (30-minute cadence plus a 13-minute run, so a
// healthy lane never trips it), and it yields to a run that is still working rather than cancelling it. Fires are
// recorded in KV under fires / count:<day> so "how often did it fire" is answerable a week later.
//
// v3 also stops the duplicate clock: refresh-channels-30 has GitHub's own */30 (which lands about hourly on
// this repo, jittered across the hour: 26 runs, median gap 64 min, only 13 of 26 succeeded) plus this
// dispatcher's :00/:30, and `cancel-in-progress: true` makes whichever starts second kill the first after ~13
// minutes of work - 8 cancelled runs in 29.5h. A dispatch now yields to a run that is already queued or
// working for the same workflow, unless that run has been going longer than 20 minutes (then it is hung and
// the newer dispatch should take the group, which is the 2026-12-07 21:10Z design intent).
//
// The check is the output, not the run: the newest commit that touched match_center.json, against whether
// the live route currently carries a live fixture. Stateless by design - the run a dispatch starts resets the
// staleness by committing, so no storage is needed; when it cannot, the re-dispatch is capped to minutes
// divisible by 5 so a broken lane cannot be hammered 60 times an hour.
const OWNER = 'Abu3obida10';
const REPO = 'Madrid-Releases';
const REF = 'main';
const DEFAULT_TARGET = 'refresh-centre.yml';
const T3 = ['live-lane-mirror.yml', 'refresh-centre.yml'];
const T5 = ['refresh-news-ticker.yml'];
const T10 = ['kickoff-map.yml'];
const T30 = ['refresh-channels-30.yml']; // 2026-12-12 (parent): the tick is hourly, not every 30 min - see dueAt()
// 2026-12-16 (parent 06:21 Cairo): refresh-channels-frequencies.yml was in no plan at all, and its own
// cron produced one run in 6.5 hours (run 115 at 21:50:01Z) while every earlier run came from a manual
// dispatch. A lane that only runs when a person remembers is a lane whose data ages: channels_frequencies.json
// read KingOfSat last at 2026-12-15T21:51:48Z. It is dispatched here on its own hourly cadence.
const T60 = ['refresh-channels-frequencies.yml'];
const LIVE_URL = 'https://madrid-live.mostafahassan1582000.workers.dev/match_live.json';
const STALE_MIN = 12;
const CH_STALE_MIN = 90;
const MAX_FIRES = 50;
// Per-file age list. staleMin is minutes since the newest commit that touched the file. Every threshold is set
// well above the healthy case measured on 2026-12-08: a quiet night is allowed, a stopped lane is not.
// reportOnly: these are other lanes' files. This switch names the file and the workflow's last run; it does not
// redispatch them, because the cause is usually content that did not change and a redispatch would only prove it.
const WATCH_FILES = [
  // live_news.json is deliberately NOT here: refresh-live-news.yml was paused on 2026-12-06 15:47Z (its cron is
  // commented out) because the launcher polls the worker route /live_news.json directly. The repo copy is a retired
  // lane, not a stopped one. Measured 2026-12-08 04:19Z: the workflow has zero runs on record and its state is
  // active, which is what a paused cron looks like from the API. Do not re-add it without restoring the cron.
  { file: 'ys_cards.json', staleMin: 24 * 60, wf: 'refresh-live.yml', why: 'venue/referee read with the fixture' },
  { file: 'competition_scorers.json', staleMin: 24 * 60, wf: 'refresh-competition-tables.yml', why: 'scorer table' },
  { file: 'league_scorers.json', staleMin: 36 * 60, wf: 'refresh-competition-tables.yml', why: 'scorer table' },
  { file: 'player_names_ar.json', staleMin: 48 * 60, wf: 'refresh-competition-tables.yml', why: 'Arabic names, rarely changes' },
  { file: 'ys_365_crosswalk.json', staleMin: 48 * 60, wf: 'refresh-team-numbers.yml', why: 'id map, rarely changes' },
  { file: 'crests_by_id.json', staleMin: 48 * 60, wf: 'refresh-match-details.yml', why: 'crest ids' },
  // cycle_decisions.json is NOT here (parent 2026-12-08 06:27Z). It is the retired publisher lane's own decision log:
  // scripts/publish/pub_api.py writes it outside GitHub Actions and its heartbeat stopped at 2026-12-05T23:53:32Z,
  // five minutes before ys_lineups.json's last commit. Nothing should write it any more - the Actions lanes replaced
  // that publisher - so watching it for staleness would raise the same true alert every 45 minutes and teach us to
  // ignore the alert. Retirement is the decision; it waits on one measurement (does the app read it) before the file
  // stops being served. Do not re-add it here without also restoring a writer.
  { file: 'frequencies.json', staleMin: 72 * 60, wf: null, why: 'written outside CI (last commits by channels-worker); no workflow runs scripts/fix_frequencies_from_verified.py' },
];
const FILE_AGE_TTL_MS = 10 * 60000;
let fileAges = {};
let wfCache = { at: 0, list: [] };
let lastCheck = null;

function gh(env, path, init) {
  return fetch(`https://api.github.com/repos/${OWNER}/${REPO}${path}`, {
    ...init,
    headers: {
      Authorization: `Bearer ${env.GITHUB_PAT}`,
      Accept: 'application/vnd.github+json',
      'X-GitHub-Api-Version': '2022-11-28',
      'User-Agent': 'madrid-centre-dispatch',
      'Content-Type': 'application/json',
      ...((init && init.headers) || {}),
    },
  });
}
// a run already queued or working for this workflow, younger than maxAgeMin; null when none or unknown
async function runInFlight(env, wf, maxAgeMin) {
  const res = await gh(env, `/actions/workflows/${encodeURIComponent(wf)}/runs?per_page=10`);
  if (!res.ok) return null;
  const j = await res.json();
  for (const r of j.workflow_runs || []) {
    const st = String(r.status || '');
    // 2026-12-15 (parent 22:13 Cairo): "no lane is dispatched while it is working or waiting". v10 called a
    // queued run a ghost because a newer dispatch supersedes it - but with cancel-in-progress: false the queued
    // run is not superseded, it is the next turn in the queue, and dispatching again stacks another behind it.
    if (st !== 'in_progress' && st !== 'queued' && st !== 'pending' && st !== 'waiting') continue;
    const started = Date.parse(r.run_started_at || r.created_at || '') || 0;
    const ageMin = started ? (Date.now() - started) / 60000 : 0;
    if (ageMin <= maxAgeMin) return { id: r.id, status: st, ageMin: Math.round(ageMin) };
  }
  return null;
}
// 2026-12-15 (parent 22:28 Cairo): the rule, above the one function every caller goes through.
//
// A watchdog that fires while its own rescue is still running is not a watchdog, it is the failure.
// If the watchdog finds a run working, its job is done - the thing it guards is being repaired right now.
//
// Every path below checks runInFlight() first: the cron list (dueAt), the centre's stale branch, and the
// channels lane's stale branch. The centre branch did not, and that is the loop that froze the centre all
// evening: stale file -> dispatch -> the new run replaces the queued one -> the centre never finishes ->
// the file stays stale -> dispatch again in five minutes.
async function dispatchOne(env, wf, source) {
  const at = new Date().toISOString();
  if (!env.GITHUB_PAT) return { ok: false, workflow: wf, source, at, error: 'no GITHUB_PAT secret' };
  if (source === 'cron') {
    const busy = await runInFlight(env, wf, 20);
    if (busy) return { ok: true, skipped: 'a run is already ' + busy.status, run: busy.id, run_age_min: busy.ageMin, workflow: wf, source, at };
  }
  const res = await gh(env, `/actions/workflows/${encodeURIComponent(wf)}/dispatches`, { method: 'POST', body: JSON.stringify({ ref: REF }) });
  const body = (await res.text()).slice(0, 300);
  return { ok: res.ok, status: res.status, workflow: wf, source, at, body };
}
// 2026-12-12 (parent): the channels lane takes ~26 min and its cap is 45, so a 30-minute tick put a run in the
// queue behind every cycle and three of the last four runs were cancelled or timed out. The tick is hourly and the
// staleness threshold moved with it (90 = the hour plus a run), because a watchdog set below the cadence fires on
// a healthy lane. The workflow keeps its name: the dispatcher and the docs name the file, not the cadence.
// 2026-12-15 (parent 22:13 Cairo): the tick was min % 3 for the centre, so a ~300 s lane was dispatched every
// 180 s and never finished a run before the next one landed; and min % 60 cannot express 78. The interval is now
// 3x the measured run duration per lane, read from jobs[].started_at -> completed_at, and it is modulo on epoch
// minutes so a number that does not divide 60 is still exact.
const DUE = [
  ['live-lane-mirror.yml', 15], // measured ~180 s
  ['refresh-centre.yml', 15], // measured ~300 s
  ['refresh-news-ticker.yml', 5],
  ['kickoff-map.yml', 10], // measured 200 s
  ['refresh-channels-30.yml', 78], // measured 2164 s (26 min) x 3
  ['refresh-channels-frequencies.yml', 60], // the lane's own cron is hourly; runInFlight above still guards it
];
function dueAt(epochMin) {
  return DUE.filter(([, every]) => epochMin % every === 0).map(([wf]) => wf);
}
// newest commit that touched a file; null when the API does not answer
async function commitAge(env, path) {
  const res = await gh(env, `/commits?path=${encodeURIComponent(path)}&per_page=1`);
  if (!res.ok) return null;
  const j = await res.json();
  const t = j && j[0] && j[0].commit && j[0].commit.committer && j[0].commit.committer.date;
  if (!t) return null;
  return { at: t, ageMin: Math.round(((Date.now() - Date.parse(t)) / 60000) * 10) / 10 };
}
// cached commit age: the age is computed from the commit time on every call, but the API is asked at most once
// per file per FILE_AGE_TTL_MS, so a minute-by-minute cron costs about 54 calls an hour for nine files
async function fileAge(env, path) {
  const c = fileAges[path];
  if (c && c.at && Date.now() - c.fetchedAt < FILE_AGE_TTL_MS) return c;
  const r = await commitAge(env, path);
  if (r) { const rec = { at: r.at, fetchedAt: Date.now() }; fileAges[path] = rec; return rec; }
  return c && c.at ? c : null;
}
async function lastRun(env, wf) {
  try {
    const res = await gh(env, `/actions/workflows/${encodeURIComponent(wf)}/runs?per_page=1`);
    if (!res.ok) return { error: 'runs api ' + res.status };
    const j = await res.json();
    const r = (j.workflow_runs || [])[0];
    if (!r) return { runs: 0, note: 'no run on record' };
    return { id: r.id, at: r.created_at, status: r.status, conclusion: r.conclusion,
             age_min: Math.round(((Date.now() - Date.parse(r.created_at)) / 60000) * 10) / 10 };
  } catch (e) { return { error: String((e && e.message) || e).slice(0, 60) }; }
}
// the per-file age list; returns every entry with its measured age, and only asks GitHub for the last run of a
// workflow whose file is already stale
async function fileWatch(env, liveAtFire) {
  const rows = [];
  for (const w of WATCH_FILES) {
    const rec = await fileAge(env, w.file);
    if (!rec) { rows.push({ file: w.file, stale: null, action: 'unknown (commits API did not answer)', stale_after_min: w.staleMin, why: w.why }); continue; }
    const ageMin = Math.round(((Date.now() - Date.parse(rec.at)) / 60000) * 10) / 10;
    const stale = ageMin > w.staleMin;
    const row = { file: w.file, last_commit: rec.at, age_min: ageMin, stale_after_min: w.staleMin, stale,
                  writer_workflow: w.wf, why: w.why, live_at_fire: liveAtFire, action: 'none' };
    if (stale) {
      row.action = 'stale; reported, not redispatched';
      if (w.wf) { const lr = await lastRun(env, w.wf); row.writer_last_run = lr;
        if (lr && lr.conclusion === 'success') row.reading = 'green in Actions, stale on disk';
        else if (lr && lr.runs === 0) row.reading = 'its workflow has no run on record';
        else if (lr && lr.error) row.reading = 'workflow state unknown: ' + lr.error;
        else row.reading = 'its workflow last ended ' + (lr && lr.conclusion ? lr.conclusion : 'unknown'); }
      else row.reading = 'no workflow names this file';
    }
    rows.push(row);
  }
  return rows;
}
// the fire log lives in KV so it survives an isolate; without a binding the watchdog still works, it just cannot
// answer "how often" later, and it says so in /watch instead of pretending it has a record
async function noteFire(env, rec) {
  if (!env.WATCH) return;
  try {
    const day = new Date().toISOString().slice(0, 10);
    const prev = JSON.parse((await env.WATCH.get('fires')) || '[]');
    prev.unshift(rec);
    await env.WATCH.put('fires', JSON.stringify(prev.slice(0, MAX_FIRES)));
    const ck = 'count:' + day;
    const n = parseInt((await env.WATCH.get(ck)) || '0', 10) || 0;
    await env.WATCH.put(ck, String(n + 1), { expirationTtl: 60 * 60 * 24 * 60 });
  } catch (e) {}
}
async function readFires(env) {
  const out = { storage: !!env.WATCH, today: 0, recent: [] };
  if (!env.WATCH) return out;
  try {
    const day = new Date().toISOString().slice(0, 10);
    out.today = parseInt((await env.WATCH.get('count:' + day)) || '0', 10) || 0;
    out.recent = JSON.parse((await env.WATCH.get('fires')) || '[]');
  } catch (e) {}
  return out;
}
// Is anything in play, per the live route. workers.dev answers 403 to a request with no user-agent, which is
// what a worker-to-worker fetch sends by default, so the UA is explicit; the repo copy is the fallback so a
// route outage reads as unknown rather than as "nothing is live".
async function liveCount() {
  const urls = [LIVE_URL, 'https://raw.githubusercontent.com/Abu3obida10/Madrid-Releases/main/match_live.json'];
  for (const u of urls) {
    try {
      const r = await fetch(u, { headers: { 'user-agent': 'madrid-centre-dispatch', accept: 'application/json' }, cf: { cacheTtl: 0, cacheEverything: false } });
      if (!r.ok) continue;
      const d = await r.json();
      const rows = d.rows || d.matches || [];
      if (!rows.length) continue;
      const live = rows.filter((x) => String(x.status || '').toLowerCase() === 'live').length;
      return { rows: rows.length, live, source: u.includes('raw.githubusercontent') ? 'repo' : 'worker' };
    } catch (e) {}
  }
  return null;
}
async function watchdog(env) {
  const min = new Date().getUTCMinutes();
  const centre = await commitAge(env, 'match_center.json');
  const channels = await commitAge(env, 'match_channels.json');
  const route = await liveCount();
  const out = { at: new Date().toISOString(), route, live_at_fire: route ? route.live : null, checks: [], action: 'none' };
  if (!centre || !route) {
    out.action = 'skipped (source unavailable)';
    lastCheck = out;
    return out;
  }
  // match_center.json: only while something is in play, because a quiet centre that publishes nothing overnight is
  // doing its job (2026-12-07T23:16Z to 03:49Z was 4.5 hours of successful runs with no content change)
  const cStale = route.live > 0 && centre.ageMin > STALE_MIN;
  const c = { file: 'match_center.json', last_commit: centre, stale_after_min: STALE_MIN, only_while: 'route has a live fixture', stale: cStale, action: 'none' };
  if (cStale) {
    if (min % 5 !== 0) c.action = 'stale; redispatch waits for a minute divisible by 5';
    else {
      // 2026-12-15 (parent 22:21 Cairo): this branch had no busy check at all. With match_center.json stale it
      // redispatched the centre every 5 minutes whether or not a centre run was working, so a 300 s lane was
      // stacked on top of itself all evening and nothing it built ever landed. The same runInFlight() the cron
      // path uses now guards it.
      const cbusy = await runInFlight(env, DEFAULT_TARGET, 120);
      if (cbusy) c.action = 'stale, but a run started ' + cbusy.ageMin + ' min ago is still working (' + cbusy.status + ')';
      else {
        const r = await dispatchOne(env, DEFAULT_TARGET, 'watchdog');
        c.action = r.ok ? 'redispatched ' + DEFAULT_TARGET : 'redispatch failed ' + (r.status || r.error || '');
        if (r.ok) await noteFire(env, { at: out.at, file: 'match_center.json', why: 'no new commit in ' + centre.ageMin + ' min while ' + route.live + ' fixture(s) were live', action: c.action });
      }
    }
  }
  out.checks.push(c);
  // match_channels.json: all day. 45 minutes is 30-minute cadence plus a 13-minute run, so a healthy lane never
  // trips it; a run that is still working is left alone rather than cancelled, because cancelling it is the waste
  // the duplicate-clock guard exists to remove
  const hStale = channels ? channels.ageMin > CH_STALE_MIN : false;
  const h = { file: 'match_channels.json', last_commit: channels, stale_after_min: CH_STALE_MIN, stale: hStale, action: 'none' };
  if (!channels) h.action = 'unknown (commits API did not answer)';
  else if (hStale) {
    // 2026-12-15 (parent 22:13 Cairo): the lane takes 26-36 min and its cap is 45. A 20-minute window called
    // a working run dead and redispatched it every 5 minutes for the rest of its life. The window is above the cap.
    const busy = await runInFlight(env, 'refresh-channels-30.yml', 60);
    if (busy) h.action = 'stale, but a run started ' + busy.ageMin + ' min ago is still working (' + busy.status + ')';
    else if (min % 5 !== 0) h.action = 'stale; redispatch waits for a minute divisible by 5';
    else {
      const r = await dispatchOne(env, 'refresh-channels-30.yml', 'watchdog');
      h.action = r.ok ? 'redispatched refresh-channels-30.yml' : 'redispatch failed ' + (r.status || r.error || '');
      if (r.ok) await noteFire(env, { at: out.at, file: 'match_channels.json', why: 'no new commit in ' + channels.ageMin + ' min', action: h.action });
    }
  }
  out.checks.push(h);
  const files = await fileWatch(env, route ? route.live : null);
  const staleFiles = files.filter((x) => x.stale === true);
  out.files = files;
  out.files_stale = staleFiles.map((x) => x.file + ' ' + Math.round(x.age_min / 6) / 10 + 'h (limit ' + Math.round(x.stale_after_min / 60) + 'h)');
  out.files_checked = files.length;
  out.stale = cStale || staleFiles.length > 0;
  out.centre_commit = centre;
  out.file = 'match_center.json';
  out.action = out.checks.map((x) => x.file + ': ' + x.action).join(' | ');
  lastCheck = out;
  // the only durable trace this script can leave without a KV binding or a repo write: Workers Logs keeps the
  // line, and it is written only when a file is actually stale, so a healthy minute is silent
  if (cStale || hStale || staleFiles.length) {
    try { console.log(JSON.stringify({ watchdog: 'stale', at: out.at, live: out.live_at_fire, checks: out.checks, files: staleFiles })); } catch (e) {}
  }
  return out;
}
async function knownWorkflows(env) {
  const now = Date.now();
  if (now - wfCache.at < 300000 && wfCache.list.length) return wfCache.list;
  const res = await gh(env, '/actions/workflows?per_page=100', { method: 'GET' });
  if (!res.ok) return wfCache.list;
  const j = await res.json();
  const list = (j.workflows || []).map((w) => ({ name: w.name, file: String(w.path || '').split('/').pop() }));
  wfCache = { at: now, list };
  return list;
}
function resolveWf(list, q) {
  const s = String(q || '').trim();
  if (!s) return null;
  const low = s.toLowerCase();
  return (
    list.find((w) => w.file === s || w.name === s || w.file === s + '.yml') ||
    list.find((w) => w.file.toLowerCase() === low || w.name.toLowerCase() === low || w.file.toLowerCase() === low + '.yml') ||
    null
  );
}
const json = (o, status = 200) => new Response(JSON.stringify(o), { status, headers: { 'content-type': 'application/json' } });
export default {
  async scheduled(event, env, ctx) {
    const epochMin = Math.floor(((event && event.scheduledTime) || Date.now()) / 60000);
    const due = dueAt(epochMin);
    const jobs = [];
    // 2026-12-15 (parent 22:13 Cairo): the numbers matter less than this - a lane that is already working or
    // waiting is skipped and takes its next turn when it is done. This is what stops the swapping.
    if (due.length) jobs.push((async () => {
      const out = [];
      for (const wf of due) {
        const busy = await runInFlight(env, wf, 120);
        if (busy) { out.push(wf + ' skipped (' + busy.status + ' ' + busy.ageMin + 'm)'); continue; }
        const r = await dispatchOne(env, wf, 'cron');
        out.push(wf + ' ' + (r.ok ? 'dispatched' : 'failed ' + (r.status || r.error || '')));
      }
      return out;
    })());
    jobs.push(watchdog(env));
    ctx.waitUntil(Promise.all(jobs));
  },
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname === '/watch') {
      const key = request.headers.get('x-dispatch-key') || url.searchParams.get('key');
      if (!env.DISPATCH_KEY || key !== env.DISPATCH_KEY) return json({ error: 'forbidden' }, 403);
      const w = await watchdog(env);
      w.fires = await readFires(env);
      return json(w);
    }
    if (url.pathname === '/dispatch') {
      const key = request.headers.get('x-dispatch-key') || url.searchParams.get('key');
      if (!env.DISPATCH_KEY || key !== env.DISPATCH_KEY) return json({ error: 'forbidden' }, 403);
      const asked = url.searchParams.get('workflow');
      if (!asked) {
        const r = await dispatchOne(env, DEFAULT_TARGET, 'manual');
        return json(r, r.ok ? 200 : 502);
      }
      const list = await knownWorkflows(env);
      const wf = resolveWf(list, asked);
      if (!wf) return json({ error: 'unknown workflow', asked, known: list.map((w) => w.file) }, 404);
      const r = await dispatchOne(env, wf.file, 'manual');
      return json(r, r.ok ? 200 : 502);
    }
    return json({
      worker: 'madrid-centre-dispatch',
      cron: '* * * * *',
      every_3_min: T3,
      every_5_min: T5,
      every_10_min: T10,
      every_60_min: T30,
      every_60_min_frequencies: T60,
      watchdog: { watches: ['match_center.json', 'match_channels.json'], file_ages: WATCH_FILES.map((w) => w.file + ' >' + Math.round(w.staleMin / 60) + 'h'), stale_after_min: { 'match_center.json': STALE_MIN, 'match_channels.json': CH_STALE_MIN }, only_while: 'match_center.json only while the route has a live fixture', redispatch_cap: 'minute % 5', fire_log: 'GET /watch returns fires.today and fires.recent; fires.storage false means this script has no KV binding, so only the in-memory ring and the Workers Logs line exist', last_check: lastCheck },
      manual: 'GET/POST /dispatch?workflow=<file|name> with x-dispatch-key; GET /watch for a watchdog check',
      repo: OWNER + '/' + REPO,
    });
  },
};