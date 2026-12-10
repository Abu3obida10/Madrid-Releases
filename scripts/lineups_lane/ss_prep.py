#!/usr/bin/env python3
"""Prepare the SofaScore pass: pick the candidates and emit the resolver script.

the name search is not evidence. Searching «الأهلي المصري» returns 266626 = National Bank of
Egypt, whose own Arabic is «البنك الأهلي»; searching «جينت» returns the right club under «كيه أي أي جنت». So every
search hit is now judged by `ss_name_guard.judge` (ported to JS below so it runs where the search runs), and a row
says which of the two empty results it got instead of the single word `no-match`:
  searched-and-absent         the source answered and has no club by that name (state: none_in_source)
  could_not_ask               the search never answered, so the row says nothing about the source (state: unreachable)
  name-went-to-another-club   the search answered with clubs that are not ours; we learned nothing
A hit the guard refuses is never dropped silently: it is carried on the row as `refused_*` so the map can be
built from evidence.

`time-only` used to accept the one event at the same kickoff minute with no team check at all. It is now
`time-only-refused` unless a team id or a name matched, because that was the only path that could put another
match's sheet on our fixture.

Candidate = a fixture in /tmp/expected_lineups.json that has no 365 XI on either side,
kicks off within the window (default -1h .. +24h), and is not postponed/cancelled.

Writes:
  /tmp/ss_cands.json        the candidate list (for the record)
  /tmp/ss_resolve_run.js    the script to run in the browser (candidates injected)
"""
import json, datetime, os, sys

DS = '/tmp/expected_lineups.json'
OUT_C = '/tmp/ss_cands.json'
OUT_JS = '/tmp/ss_resolve_run.js'
ALIASES = os.environ.get('SS_ALIASES') or os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'data', 'ss_aliases.json')
DEAD = ('postponed', 'cancelled', 'canceled', 'abandoned')

JS = r"""
const C = __CANDS__;
const ALIAS = __ALIAS__;   // learned arabic-name -> SofaScore team ids, so a known club is never re-searched
const sleep = ms => new Promise(r => setTimeout(r, ms));
const get = async p => { try { const r = await fetch(p, {headers: {accept: 'application/json'}}); return {s: r.status, j: r.ok ? await r.json() : null}; } catch (e) { return {s: 0, j: null}; } };
const norm = s => (s || '').toLowerCase().replace(/[^a-z0-9]/g, '');
const nameHit = (a, b) => { const x = norm(a), y = norm(b); if (!x || !y) return false; return x === y || (x.length > 3 && y.length > 3 && (x.indexOf(y) === 0 || y.indexOf(x) === 0)); };

// --- the name guard: the source's own Arabic is the witness, never a transliteration of ours ----------------
const gnorm = s => (s || '').toLowerCase()
  .replace(/[\u064B-\u0652\u0640\u0670]/g, '')
  .replace(/[أإآٱ]/g, 'ا').replace(/ى/g, 'ي').replace(/ة/g, 'ه').replace(/ؤ/g, 'و').replace(/ئ/g, 'ي')
  .replace(/[^\u0600-\u06FFa-z0-9 ]/g, ' ').split(/\s+/).filter(Boolean)
  .map(w => (w.length > 3 && w.indexOf('ال') === 0) ? w.slice(2) : w).filter(w => w.length > 1);
const gsim = (a, b) => { if (a === b) return 1; if (a.length < 3 || b.length < 3) return 0;
  if (a.indexOf(b) >= 0 || b.indexOf(a) >= 0) return Math.min(a.length, b.length) / Math.max(a.length, b.length);
  let prev = []; for (let j = 0; j <= b.length; j++) prev.push(j);
  for (let i = 1; i <= a.length; i++) { const cur = [i];
    for (let j = 1; j <= b.length; j++) cur.push(Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1)));
    prev = cur; }
  return 1 - prev[b.length] / Math.max(a.length, b.length); };
const gnearest = (w, ours) => { let best = w, sc = 0; for (const o of ours) { const r = gsim(o, w); if (r > sc) { best = o; sc = r; } } return sc >= 0.8 ? best : w; };
const gcontain = (big, small) => { if (!small.length || small.length > big.length) return false;
  for (let i = 0; i + small.length <= big.length; i++) { let ok = true;
    for (let j = 0; j < small.length; j++) if (big[i + j] !== small[j]) { ok = false; break; }
    if (ok) return true; } return false; };
// The division qualifier is part of the identity: «الدوري المصري» must not take «الدوري المصري الدرجة الثانية».
const GDIV = [['الدرجة الثالثة', 'd3'], ['الدرجه الثالثه', 'd3'], ['الدرجة الثانية', 'd2'], ['الدرجه الثانيه', 'd2'],
  ['الدرجة الأولى', 'd1'], ['الدرجه الاولي', 'd1'], ['الدرجة الاولى', 'd1'], ['ممتاز', 'premier']];
const gdiv = s => { const t = String(s || ''); for (const [n, tag] of GDIV) if (t.indexOf(n) >= 0) return tag; return null; };
const gsameDiv = (a, b) => { const x = gdiv(a), y = gdiv(b); if (x === y) return true;
  if (x === null && y === 'premier') return true; if (y === null && x === 'premier') return true; return false; };
// Word sets, not text inside text: «الدوري العراقي» and «الدوري الممتاز العراقي» are one competition with a word
// moved and the default qualifier added. Order is not identity. A guard that fires on a healthy name is worse than
// no guard (owner 2026-12-10).
const GSPORT = [['سله', 'basketball'], ['سلة', 'basketball'], ['طايره', 'volleyball'], ['طائرة', 'volleyball'],
  ['يد', 'handball'], ['قدم', 'football']];
const gsport = s => { for (const w of gnorm(s)) for (const [n, t] of GSPORT) if (w === n) return t; return null; };
// Club words are not part of a name: «Abha» and «Abha Club» are one club, and «الدوري الممتاز العراقي»
// is the Iraqi league. The default qualifier «ممتاز» is compared on its own by gsameDiv.
const GDROP = ['نادي', 'نادى', 'فريق', 'fc', 'club', 'sc', 'cf', 'the'];
const gwords = s => { const o = []; for (const w of gnorm(s)) if (w !== 'ممتاز' && GDROP.indexOf(w) < 0 && o.indexOf(w) < 0) o.push(w); return o; };
const gsub = (a, b) => { if (!a.length || !b.length) return false; for (const w of a) if (b.indexOf(w) < 0) return false; return true; };
// The same name, end to end. Containment accepted Lajee Celtic for «سيلتك» and Sfk Prenaks Jablonec for
// «يابلونك»; a name that carries a word the source does not write is a map entry, not a rule.
const gclub = s => String(s || '').toLowerCase().split(/[^a-z0-9]+/).filter(w => w && GDROP.indexOf(w) < 0).join(' ');
const gnames = (a, b) => { const A = gwords(a), B = gwords(b);
  return A.length > 0 && A.length === B.length && gsub(A, B) && gsub(B, A); };
// Age and level are part of which team this is. Measured 2026-12-10 on the 82 clubs searched that day: four of
// them keep a youth, reserve or women's side of the right club, and «ألكمار» kept VV Alkmaar (female), Jong AZ
// and AZ U20 while the senior AZ Alkmaar never appeared in the search at all. «شباب» and «ناشئين» are not
// markers: الشباب and شباب الأردن are senior clubs.
const GLEVEL = [[/تحت\s*-?\s*(\d{2})/, m => 'u' + m[1]], [/سيدات|نسائي|نساء/, () => 'women'],
  [/رديف/, () => 'reserve'], [/\bu\s*-?\s*(1[3-9]|2[0-3])\b/i, m => 'u' + m[1]],
  [/\b(women'?s?|ladies)\b/i, () => 'women'], [/\b(jong|reserves?)\b/i, () => 'reserve'],
  [/\b(youth|academy)\b/i, () => 'youth'], [/\bII\b/, () => 'reserve'], [/\sB\s*$/, () => 'reserve'],
  [/\s(?:[2-9]|C|III)\s*$/, () => 'reserve'], [/\bXI\b/i, () => 'reserve']];
const glevel = s => { const t = String(s || ''); for (const [rx, tag] of GLEVEL) { const m = t.match(rx); if (m) return tag(m); } return null; };
const guard = (ourName, team) => {
  const tr = (((team || {}).fieldTranslations || {}).nameTranslation || {}).ar || '';
  const tl = glevel((team || {}).name) || glevel(tr);
  const ol = glevel(ourName);
  if (ol !== tl) return {ok: false, why: 'a different level: ours is ' + (ol || 'senior') + ', the source calls it ' + ((team || {}).name || '') + ' (' + (tl || 'senior') + ')', ar: tr || null};
  if (((team || {}).gender || '').toUpperCase() === 'F' && ol !== 'women') return {ok: false, why: 'the source marks this team female: ' + ((team || {}).name || ''), ar: tr || null};
  const tsport = (((team || {}).sport || {}).name || '').toLowerCase();
  if (tsport && tsport !== 'football' && (gsport(ourName) === null || gsport(ourName) === 'football')) return {ok: false, why: 'a different sport: the source says ' + ((team || {}).name || '') + ' is ' + tsport, ar: tr || null};
  if (!tr.trim()) return {ok: false, why: 'no arabic from the source', ar: null};
  // Sport and division are facts about the candidate, not about how close the name is.
  if (gsport(ourName) !== gsport(tr)) return {ok: false, why: 'a different sport: the source calls it ' + tr, ar: tr};
  if (!gsameDiv(ourName, tr)) return {ok: false, why: 'division differs: the source calls it ' + tr, ar: tr};
  const merged = gnorm(tr).map(w => gnearest(w, gnorm(ourName))).join(' ');
  if (gnames(ourName, merged)) {
    return {ok: true, why: 'the source calls it ' + tr, ar: tr};
  }
  return {ok: false, why: 'the source calls it ' + tr, ar: tr};
};

const teamCache = {}, tourCache = {}, compRefused = {};

async function teamInfo(name) {
  if (name in teamCache) return teamCache[name];
  // the alias only ADDS ids: a name pinned to a youth entity must still resolve its senior fixture
  const r = await get('/api/v1/search/teams?q=' + encodeURIComponent(name)); await sleep(180);
  const ts = ((r.j || {}).results || []).filter(x => x.type === 'team').map(x => x.entity);
  const kept = [], refused = [];
  for (const t of ts) { const g = guard(name, t);
    (g.ok ? kept : refused).push({id: t.id, name: t.name, ar: g.ar, why: g.why,
      sport: ((t.sport || {}).name || null), gender: (t.gender || null)}); }
  const aliasIds = ALIAS[name] || [];
  // Two different clubs answering to our name is an ambiguity to record, not a choice to make: the resolver used
  // to take the first two ids it kept, and «ليون» kept Olympique Lyonnais and Club León. The map decides, and the
  // witness for an entry is the fixture's own 365 page.
  const clubs = kept.map(t => gclub(t.name)).filter((v, i, a) => a.indexOf(v) === i);
  const ids = clubs.length > 1 ? [] : kept.map(t => t.id);
  for (const a of aliasIds) if (ids.indexOf(a) < 0) ids.push(a);
  // The ambiguity is carried on the row the same way a refusal is, so the map can be grown from evidence.
  teamCache[name] = {ids: ids, names: kept.map(t => t.name), refused: refused, searched: r.s === 200,
                     ambiguous: clubs.length > 1 ? clubs : null,
                     // kept.length, not clubs.length: three clubs called Bournemouth fold to one club key, so the
                     // ambiguity is three ids answering to our name, and the witness has to separate them.
                     ambig: kept.length > 1 ? kept : []};
  return teamCache[name];
}

async function pools(comp) {
  if (comp in tourCache) return tourCache[comp];
  const t = await get('/api/v1/search/all?q=' + encodeURIComponent(comp)); await sleep(180);
  // The same guard as the clubs, on the competition's own Arabic. «الدوري السوداني الممتاز» comes back as
  // «الدوري اليوناني الممتاز ستويكسي مان» (185) and «الدوري الروماني الممتاز» (152). A shared word is not enough
  // there either - «الدوري» and «ممتاز» sit in every league's name - so containment decides, and a tournament
  // that shares no name with ours is refused instead of poisoning every fixture in that competition at once.
  const allTours = ((t.j || {}).results || []).filter(x => x.type === 'uniqueTournament').map(x => x.entity);
  const tours = [], refusedComps = [];
  for (const tr of allTours) { const g = guard(comp, tr); (g.ok ? tours : refusedComps).push(g.ok ? tr : {id: tr.id, name: tr.name, ar: g.ar}); }
  compRefused[comp] = refusedComps;
  const out = [];
  for (const tr of tours.slice(0, 3)) {
    const s = await get('/api/v1/unique-tournament/' + tr.id + '/seasons'); await sleep(140);
    const seasons = ((s.j || {}).seasons || []);
    if (!seasons.length) continue;
    const n = await get('/api/v1/unique-tournament/' + tr.id + '/season/' + seasons[0].id + '/events/next/0'); await sleep(160);
    const evs = ((n.j || {}).events || []).map(e => ({id: e.id, start: e.startTimestamp, home: e.homeTeam.name, away: e.awayTeam.name, hid: e.homeTeam.id, aid: e.awayTeam.id}));
    out.push({tour: tr.name, tid: tr.id, evs: evs});
  }
  tourCache[comp] = out;
  return out;
}

const out = [];
for (const c of C) {
  const H = await teamInfo(c.h), A = await teamInfo(c.a);
  const ps = await pools(c.comp);
  const all = [];
  for (const p of ps) for (const e of p.evs) all.push(e);
  // the team route catches competitions whose Arabic name does not resolve to the right tournament
  for (const id of H.ids.concat(A.ids)) {
    const n = await get('/api/v1/team/' + id + '/events/next/0'); await sleep(140);
    for (const e of ((n.j || {}).events || [])) all.push({id: e.id, start: e.startTimestamp, home: e.homeTeam.name, away: e.awayTeam.name, hid: e.homeTeam.id, aid: e.awayTeam.id});
  }
  const seenIds = {};
  const uniq = [];
  for (const e of all) { if (!seenIds[e.id]) { seenIds[e.id] = 1; uniq.push(e); } }   // the same event arrives from both teams' lists
  const timeHits = uniq.filter(e => Math.abs(e.start - c.ko) <= 180);
  const byId = timeHits.filter(e => H.ids.indexOf(e.hid) >= 0 && A.ids.indexOf(e.aid) >= 0);
  const byName = timeHits.filter(e => H.names.some(n => nameHit(n, e.home)) && A.names.some(n => nameHit(n, e.away)));
  const row = {k: c.k, h: c.h, a: c.a, comp: c.comp, pools: ps.map(p => p.tour + ':' + p.evs.length), timeHits: timeHits.length};
  let pick = null;
  if (byId.length === 1) { pick = byId[0]; row.how = 'time+team-id'; }
  else if (byId.length > 1) { row.how = 'ambiguous-id:' + byId.length; }
  else if (byName.length === 1) { pick = byName[0]; row.how = 'time+name'; }
  else if (byName.length > 1) { row.how = 'ambiguous-name:' + byName.length; }
  else if (timeHits.length === 1) { row.how = 'time-only-refused'; row.time_only_ev = timeHits[0].id; }
  else { row.how = (H.ambiguous || A.ambiguous) ? 'two_candidates'
    : ((H.refused.length || A.refused.length) ? 'name-went-to-another-club'
    : ((H.searched && A.searched) ? 'searched-and-absent' : 'unreachable')); }
  row.refused_h = H.refused; row.refused_a = A.refused; row.searched = {h: H.searched, a: A.searched};
  // Per side, because one side can be answered and the other not. «Could not ask» and «the source has no such
  // club» are two different facts and only one of them may ever reach a screen as "the source does not have it".
  // The two words that overlap the published row (sofascore_overlay.row_state) use its vocabulary, so one fact has
  // one name from the search to the screen: unreachable / none_in_source. two_candidates and
  // name_went_to_another_club describe the search, not the fixture, and stay as they are.
  const stateOf = T => (!T.searched ? 'unreachable'
    : ((T.ambiguous && T.ambiguous.length) ? 'two_candidates'
    : (T.refused.length ? 'name_went_to_another_club' : 'none_in_source')));
  row.state_h = stateOf(H); row.state_a = stateOf(A);
  row.ambig_h = H.ambig || []; row.ambig_a = A.ambig || [];
  row.refused_comps = compRefused[c.comp] || [];
  if (pick) {
    row.ev = pick.id; row.evname = pick.home + ' - ' + pick.away;
    row.evhome = {id: pick.hid, name: pick.home}; row.evaway = {id: pick.aid, name: pick.away};
    const L = await get('/api/v1/event/' + pick.id + '/lineups'); await sleep(200);
    row.ls = L.s;
    const J = L.j || {};
    row.confirmed = J.confirmed === undefined ? null : J.confirmed;
    for (const s of ['home', 'away']) {
      const d = J[s] || {};
      const pl = (d.players || []).filter(p => !p.substitute);
      row[s] = {formation: d.formation || null, players: pl.map(p => ({
        id: (p.player || {}).id,
        ar: ((((p.player || {}).fieldTranslations || {}).nameTranslation) || {}).ar || null,
        name: (p.player || {}).name || null,
        num: p.jerseyNumber, pos: p.position}))};
    }
    row.has_xi = !!(row.home.players.length >= 11 || row.away.players.length >= 11);
  }
  out.push(row);
}
return JSON.stringify({read_at: new Date().toISOString(), rows: out});
"""


ALIAS_TABLE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    'data', 'competition_alias_table.json')


def scope_of(table_path=ALIAS_TABLE):
    """The competitions this lane is allowed to work on: the owner's own list, read from the file the app reads.

    "الـ34 هي النطاق، مش الدوري المصري والمغربي". «كأس العالم تحت 17 سنة» is on the list and
    gets checked; «الدوري السوداني الممتاز» is not and does not. The mapping is the table's own `maps_to`, so
    «الدوري المصري» counts as «دوري ORA» and «دوري الدرجة الثانية المصري» (maps_to null) stays out.
    """
    with open(table_path, encoding='utf-8') as fh:
        tab = json.load(fh)
    followed = set(tab.get('followed') or [])
    mapping = {}
    for v in tab.get('entries') or []:
        if v.get('centre_string'):
            mapping[v['centre_string']] = v.get('maps_to')
    return followed, mapping


def in_scope(comp, followed, mapping):
    """Is this competition one of the owner's?"""
    if not comp:
        return False
    target = mapping.get(comp, comp)
    return target is not None and target in followed


def main():
    # Owner 2026-12-09 18:13 Cairo (parent): the pass is limited to the two competitions it still has a chance in -
    # the Egyptian league and the Moroccan one - and must not spend requests on competitions the source has already
    # answered with a 404 for every fixture. `--only-comp` filters here, before any request is made.
    only = [c for i, a in enumerate(sys.argv) if a == '--only-comp' for c in [sys.argv[i + 1]]] if '--only-comp' in sys.argv else []
    # --scope-34 replaces the two-competition window: the owner's list is the scope, not the Egyptian and Moroccan
    # leagues. It is a flag rather than a default so an explicit --only-comp still wins when someone asks for it.
    followed, mapping = scope_of() if '--scope-34' in sys.argv else (None, None)
    lo = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=1)
    hi = lo + datetime.timedelta(hours=25)
    ds = json.load(open(DS))
    cands = []
    for f in ds.get('fixtures') or []:
        if (f.get('state') or '') in DEAD:
            continue
        ko = datetime.datetime.fromisoformat(f['kickoff_utc'].replace('Z', '+00:00'))
        if not (lo <= ko <= hi):
            continue
        # Owner 2026-12-09 14:12 Cairo: a side that came from the payload itself must not disqualify its fixture.
        # A payload produced with the old filter would silently remove a published XI: the overlay never carries a
        # side from an earlier build, so a fixture dropped here leaves the next build with nothing to apply and the
        # eleven it already published disappears while the match is still ahead. Do not simplify this back to
        # "any side with starters" - that is the bug, and it looks like a tidy-up.
        # The overlay never carries a side from an earlier build ("a side is never carried from an earlier build"),
        # so dropping the row here erases the eleven it already published: the two Egyptian fixtures had 11+11 at
        # 10:08, stopped being candidates, and the 12:10 payload came back with no XI at all. Only a side whose
        # starters did NOT come from sofascore means "the 365 source already has it".
        if any(((f.get(s) or {}).get('starters') and (f.get(s) or {}).get('source') != 'sofascore')
               for s in ('home', 'away')):
            continue
        if followed is not None and not in_scope(f.get('competition_ar'), followed, mapping):
            continue
        if only and (f.get('competition_ar') or '') not in only:
            continue
        cands.append({'k': f['match_key'], 'ko': int(ko.timestamp()),
                      'h': f.get('home_name_ar'), 'a': f.get('away_name_ar'),
                      'comp': f.get('competition_ar')})
    json.dump(cands, open(OUT_C, 'w'), ensure_ascii=False, indent=1)
    try:
        aliases = json.load(open(ALIASES))
    except Exception:
        aliases = {}
    js = JS.replace('__CANDS__', json.dumps(cands, ensure_ascii=False)).replace('__ALIAS__', json.dumps(aliases, ensure_ascii=False))
    open(OUT_JS, 'w').write(js)
    print('candidates: %d -> %s (%d bytes js)' % (len(cands), OUT_C, len(js)))
    for c in cands:
        print('  ', c['k'], '|', c['comp'], '|', c['h'], 'x', c['a'])
    return 0


if __name__ == '__main__':
    sys.exit(main())
