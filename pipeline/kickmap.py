import json, datetime as dt, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import ar_text as ar  # noqa: E402  the one Arabic fold
import window

# 2026-12-10: the live key is attached to the map row it names, never to the row at a position in out/.
# The position was an index into an untracked artifact, so a schedule file regenerated after the
# reconciliation shifted every index and put one fixture's key on another's names - kickoff_map.json of
# 2026-12-10 published Atalanta - Mjallby in the Conference League under the key of Real Avila - Real
# Madrid, 1 row of 282. Both the field join and the club-registry guard live in team_key_check.
_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
sys.path.insert(0, os.path.join(_ROOT, 'scripts'))
import team_key_check as tkc  # noqa: E402

d = json.load(open('out/schedule_merge_dec4_7.json'))
rows = d['matches']


def conf_state(c):
    if isinstance(c, dict):
        return c.get('state') or c.get('reason')
    return c


out = []
for r in rows:
    out.append(dict(date_cairo=r['date_cairo'], kickoff_utc=r['kickoff_utc'], kickoff_cairo=r.get('kickoff_cairo'),
                    comp=r['comp'], home=r['home'], away=r['away'],
                    kickoff_source_names=r.get('kickoff_source_names') or [], two_sources=bool(r.get('two_sources')),
                    conflict=conf_state(r.get('conflict')), has_conflict=bool(r.get('conflict')),
                    kickoff_confidence=r.get('kickoff_confidence'), kickoff_pick_rule=r.get('kickoff_pick_rule'),
                    kickoff_value_from=r.get('kickoff_value_from'),
                    conflict_detail=(r.get('conflict') if isinstance(r.get('conflict'), dict) else None)))

# --- reconcile against the published match_live rows in the window ---
rec = json.load(open('out/live_recon.json'))
if rec.get('matches') and not rec['matches'][0].get('map_row_key'):
    raise SystemExit('refusing to write kickoff_map.json: out/live_recon.json carries no map_row_key, so its '
                     'rows can only be joined by position. Run reconcile_live.py, then this script.')
_kc = tkc.attach(out, rec['matches'], tkc.load_registry(_ROOT))
alias = 0
_dropped_key_rows = [r for r in out if r.get('_drop_key')]
out = [r for r in out if not r.get('_drop_key')]
for r in out:
    x = r.pop('_recon', None)
    if not x:
        continue
    if r['home'] != x['live_home_ar'] or r['away'] != x['live_away_ar']:
        r['ysscores_home_ar'] = x['live_home_ar']
        r['ysscores_away_ar'] = x['live_away_ar']
        alias += 1
    if r.get('kickoff_utc') != x.get('live_kickoff_utc'):
        r['live_kickoff_utc'] = x['live_kickoff_utc']

import importlib.util as _iu, re as _re
_sp=_iu.spec_from_file_location('rl','reconcile_live.py'); _rl=_iu.module_from_spec(_sp); _sp.loader.exec_module(_rl)
_ak=json.load(open('ak_days.json'))
_A=[(day['date']+'T'+r['utc_time']+':00Z',r['home'],r['away'],r['url']) for day in _ak for r in day['matches'] if r.get('utc_time')]
def _arb_confirm(h,a,ko):
    best=None
    for p in _A:
        if p[0]!=ko: continue
        sh,sa=_rl.sim(h,p[1]),_rl.sim(a,p[2])
        if min(sh,sa)>=0.7 and (best is None or sh+sa>best[0]): best=(sh+sa,p)
    return best[1] if best else None
live_only = []
postponed_live = []
_lm = {r['match_key']: r for r in json.load(open('ml_live.json'))['rows'] if r.get('match_key')}
for c in rec['missing']:
    if (_lm.get(c['match_key']) or {}).get('status') == 'postponed':
        postponed_live.append(dict(date_cairo=c['date'], comp=c['comp'], home=c['home_ar'], away=c['away_ar'],
                                   status='مؤجلة', sources=['ysscores (match_live status postponed)'],
                                   arbkoora='arbkoora day list shows مؤجلة with no time',
                                   match_key=c['match_key'], ys_match_id=c['ys_match_id']))
        continue
    row = dict(date_cairo=c['date'], kickoff_utc=c['kickoff_utc'], kickoff_cairo=None,
               comp=c['comp'], home=c['home_ar'], away=c['away_ar'],
               kickoff_source_names=['ysscores (match_live row, live window)'], two_sources=False,
               conflict='live row with no map entry: kickoff is ysscores single-source until a second source is read',
               match_key=c['match_key'], ys_match_id=c['ys_match_id'], kickoff_value_from='ysscores')
    hit=_arb_confirm(c['home_ar'],c['away_ar'],c['kickoff_utc'])
    if hit:
        row['kickoff_source_names']=['ysscores (match_live row, live window)','arbkoora day list (GMT clock verified): '+hit[3]]
        row['two_sources']=True
        row['conflict']=None
    out.append(row)
    live_only.append(row)

# ---- three-state kickoff confidence, with the agreeing sources named per row ----
_Aall = [(day['date'], r.get('utc_time'), r['home'], r['away'], r['url'], r.get('status')) for day in _ak for r in day['matches']]


def _arb_find(day, h, a):
    best = None
    for p in _Aall:
        if p[0] != day:
            continue
        sh, sa = _rl.sim(h, p[2]), _rl.sim(a, p[3])
        if min(sh, sa) >= 0.7 and (best is None or sh + sa > best[0]):
            best = (sh + sa, p)
    return best[1] if best else None


_live_agree = {x['match_key'] for x in rec['matches'] if x.get('kickoff_agrees')}
def _families(srcs):
    # the label says which path the evidence came by: a match_live row is a different reading from a
    # JSON-LD page read I did myself, and a reader has to be able to tell them apart
    fam = []
    for s in srcs or []:
        sl = s.lower()
        if 'ysscores' in sl:
            name = 'ysscores (match_live)' if 'match_live' in sl else 'ysscores'
            if name not in fam:
                fam.append(name)
        for name in ('arbkoora', 'BBC', 'FotMob'):
            if name.lower() in sl and name not in fam:
                fam.append(name)
    return fam


# ---- duplicate collapse: one fixture printed twice by two sources --------------------------------
# FilGoal printed Manchester United - Coventry City once, at 18:35 Cairo, while the published channel
# file and BBC carry the same fixture at 15:00Z under the spelling كوفنتري. build_merge could not match
# the two, so the map ended up with the fixture twice: one copy joined match_live and one did not, with
# two different kickoff times. A row whose names match a row that already carries a match_key is that
# row: it is folded in here and its reading is kept in duplicate_readings on the survivor, so the
# disagreement lives in the file instead of in a second row.
def _loose_name(s):
    return ar.fold(s, form=None, marks=ar.MARKS + '\u0670', letters=ar.LETTERS_WIDE, lower=False,
                   keep='all', strip_after=r'(^|\s)(سيتي|كلوب|إف سي|اف سي)(\s|$)')


_groups = {}
for _r in out:
    _groups.setdefault((_r['date_cairo'], _loose_name(_r['home']), _loose_name(_r['away'])), []).append(_r)
_drop = set()
_dup_collapse = []
for _g in _groups.values():
    if len(_g) < 2:
        continue
    _joined = [x for x in _g if x.get('match_key')]
    if len(_joined) != 1:
        continue
    _keep = _joined[0]
    for _o in _g:
        if _o is _keep:
            continue
        _keep.setdefault('duplicate_readings', []).append(dict(
            kickoff_utc=_o.get('kickoff_utc'), comp=_o.get('comp'), home=_o.get('home'), away=_o.get('away'),
            sources=_o.get('kickoff_source_names') or ([] if _o.get('match_key') else ['filgoal']),
            reason='the same fixture printed a second time under another spelling and competition label, with no match_live join of its own; folded into the joined row rather than left as a second row'))
        _drop.add(id(_o))
        _dup_collapse.append(dict(date=_keep['date_cairo'], home=_keep['home'], away=_keep['away'],
                                  kept_kickoff_utc=_keep.get('kickoff_utc'), kept_sources=_keep.get('kickoff_source_names'),
                                  folded_kickoff_utc=_o.get('kickoff_utc'), folded_home=_o.get('home'),
                                  folded_away=_o.get('away'), folded_sources=_o.get('kickoff_source_names') or ([] if _o.get('match_key') else ['filgoal']),
                                  folded_comp=_o.get('comp')))
if _drop:
    out = [x for x in out if id(x) not in _drop]
    for _d in _dup_collapse:
        for _r in out:
            if _r['date_cairo'] == _d['date'] and _r['home'] == _d['home'] and _r['away'] == _d['away']:
                # the folded print is recorded here, not used to demote the row: the minute in this row is
                # confirmed by two independent readings, and the second print is a disagreement about a
                # fixture that has already finished. Both values stay in the file, neither is hidden.
                if not _r.get('conflict_detail'):
                    _r['conflict_detail'] = dict(state='duplicate_print',
                        note='the same fixture is printed with two different kickoff times; both are kept here',
                        kept=_d['kept_kickoff_utc'], kept_sources=_d['kept_sources'],
                        other=_d['folded_kickoff_utc'], other_sources=_d['folded_sources'],
                        other_comp=_d['folded_comp'],
                        effect='does not change the verdict: the kept minute is confirmed by two independent readings')
                break

for r in out:
    arb = _arb_find(r['date_cairo'], r['home'], r['away'])
    # FilGoal counts as agreeing only when the time in this row is FilGoal's own time. build_merge sets
    # kickoff_value_from whenever the pick rule or an override replaced it; without this, a row whose value
    # came from arbkoora was still labelled "filgoal agrees" and reached corroborated on one real source.
    agree = ['filgoal'] if 'filgoal' in (r.get('kickoff_value_from') or 'filgoal').lower() else []
    for _f in _families(r.get('kickoff_source_names')):
        if _f not in agree:
            agree.append(_f)
    if r.get('match_key') in _live_agree and not any(a.startswith('ysscores') for a in agree):
        agree.append('ysscores (match_live)')
    arb_state = None
    if arb:
        if arb[1] and r.get('kickoff_utc') and arb[1] == r['kickoff_utc'][11:16]:
            agree.append('arbkoora')
            arb_state = 'same_minute'
        elif arb[1]:
            arb_state = 'different_time'
        else:
            arb_state = 'no_time_listed'
    # one label per source family: 'arbkoora day list' and the same-minute check are the same source
    _seen = set()
    _ded = []
    for _a in agree:
        _f = _a.split(' ')[0].lower()
        if _f not in _seen:
            _seen.add(_f)
            _ded.append(_a)
    agree = _ded
    r['agreeing_sources'] = agree
    r['arbkoora_state'] = arb_state
    # RULE, do not re-derive: a time confirmed by match_live stays corroborated after the match finishes.
    # arbkoora drops a finished match's time, and that is tidying, not a retraction, so it must not demote
    # a row. not_claimable is only for a row where no source can confirm the time NOW. That is why the
    # corroborated test runs first and arb_state == no_time_listed only matters when nothing else confirms.
    if len(set(a.split(' ')[0] for a in agree)) >= 2:
        r['kickoff_state'] = 'corroborated'
    elif arb_state == 'no_time_listed' and 'arbkoora' not in (r.get('kickoff_value_from') or '').lower():
        # arbkoora matched the fixture but no longer prints a time, and nothing else second-reads it.
        # If the minute in the row came FROM arbkoora's own read, that read is the one source and the row
        # is single_source, not unconfirmable: not_claimable means no source carries the time at all.
        r['kickoff_state'] = 'not_claimable'
    else:
        r['kickoff_state'] = 'single_source'

# ---- confirmation ledger: a confirmed minute is not withdrawn by a source tidying up after full time ----
# match_live drops a finished match's kickoff and arbkoora drops a finished match's time. Neither is a
# retraction of a minute two sources already agreed on, so the confirmation is remembered here and a row
# stays corroborated. It only applies to the SAME minute: if the kickoff value ever moves, the ledger
# entry no longer matches and the row falls back to whatever the sources say now.
_conf_path = 'out/kickoff_confirmed.json'
try:
    _conf = json.load(open(_conf_path))
except Exception:
    _conf = {}


def _ckey(r):
    return r.get('match_key') or (str(r.get('date_cairo')) + '|' + str(r.get('home')) + '|' + str(r.get('away')))


kept = []
for r in out:
    k = _ckey(r)
    c = _conf.get(k)
    if r['kickoff_state'] != 'corroborated' and c and c.get('kickoff_utc') == r.get('kickoff_utc'):
        r['kickoff_state'] = 'corroborated'
        r['confirmation_kept'] = True
        r['confirmed_by'] = c.get('sources')
        r['confirmed_first_seen'] = c.get('first_seen')
        r['agreeing_sources'] = list(dict.fromkeys((r.get('agreeing_sources') or []) + (c.get('sources') or [])))
        kept.append(dict(date=r.get('date_cairo'), kickoff_utc=r.get('kickoff_utc'), home=r.get('home'), away=r.get('away'),
                         sources=c.get('sources'), first_seen=c.get('first_seen'),
                         note='source dropped the time after the match finished; the agreed minute is kept'))
for r in out:
    if r['kickoff_state'] == 'corroborated':
        k = _ckey(r)
        prev = _conf.get(k) or {}
        _conf[k] = dict(kickoff_utc=r.get('kickoff_utc'), sources=r.get('agreeing_sources') or prev.get('sources'),
                        first_seen=prev.get('first_seen') or dt.datetime.utcnow().isoformat() + 'Z',
                        last_confirmed=dt.datetime.utcnow().isoformat() + 'Z')
json.dump(_conf, open(_conf_path, 'w'), ensure_ascii=False, indent=1)

# ---- status / result join (match_live is the status authority; this map is the kickoff authority)
_lm2 = {r['match_key']: r for r in json.load(open('ml_live.json'))['rows'] if r.get('match_key')}
for r in out:
    lr = _lm2.get(r.get('match_key') or '')
    r['status'] = (lr or {}).get('status') or None
    r['status_source'] = 'match_live.json (ysscores)' if lr else None
    sc = (lr or {}).get('score') or None
    if isinstance(sc, dict) and sc.get('home') is not None:
        r['score'] = dict(home=sc.get('home'), away=sc.get('away'), source=sc.get('source'), as_of=sc.get('as_of'))
    else:
        r['score'] = None

corrected = [r for r in out if isinstance(r['conflict'], str) and ('two independent sources win' in r['conflict'])]
single = [r for r in out if not r['two_sources']]
flagged = [r for r in out if r['conflict'] and r not in corrected and r not in live_only]

_postponed_now = [dict(date_cairo=r['date_cairo'], comp=r['comp'], home=r['home'], away=r['away'],
                       status=r['status'], source='filgoal list page', url=r['filgoal_url']) for r in d.get('postponed', [])] + postponed_live
# postponed fixtures leave the feeds once they are called off, so keep a ledger or they vanish from the file
_led_path = 'out/postponed_ledger.json'
try:
    _ledger = json.load(open(_led_path))
except Exception:
    _ledger = {}
for _e in _postponed_now:
    if not (_e.get('date_cairo') and _e.get('home') and _e.get('away')):
        continue
    _k = _e['date_cairo'] + '|' + _e['home'] + '|' + _e['away']
    _prev = _ledger.get(_k) or {}
    _merged = dict(_e)
    for _kk, _vv in _prev.items():
        if _vv not in (None, '', [], {}):
            _merged[_kk] = _vv
    _ledger[_k] = _merged
_W = window.win()
_ledger = {k: v for k, v in _ledger.items() if (v.get('date_cairo') or '') and _W[0] <= v['date_cairo'] <= _W[1]}

# published channel rows that carry no kickoff_utc (the postponed ones) join the ledger by match_key,
# so the channel lane's row and this ledger are one entry and not two spellings of one fixture
_pub_nk = d.get('published_without_kickoff') or []
_by_mk = {v.get('match_key'): v for v in _ledger.values() if v.get('match_key')}
for _p in _pub_nk:
    _e = _by_mk.get(_p.get('match_key'))
    if not _e:
        continue
    _e['published_channels'] = _p.get('channels') or []
    _e['published_status'] = _p.get('status')
    _e['published_names_ar'] = dict(home=_p.get('home'), away=_p.get('away'))
json.dump(_ledger, open(_led_path, 'w'), ensure_ascii=False, indent=1)
postponed_final = sorted(_ledger.values(), key=lambda e: (e['date_cairo'], e['home'] or ''))

# ---- spelling decisions that override what a source printed, recorded rather than applied silently ----
try:
    _sp_ov = json.load(open('out/name_spelling_overrides.json'))
except Exception:
    _sp_ov = []


def _spell(name):
    for _o in _sp_ov:
        if name and name == _o.get('from'):
            return _o.get('to')
    return name


for _r in out:
    for _f in ('home', 'away'):
        _n = _spell(_r.get(_f))
        if _n != _r.get(_f):
            _r[_f] = _n
            _r['name_spelling_note'] = 'spelling set by out/name_spelling_overrides.json, not by the source page'
for _e in postponed_final:
    for _f in ('home', 'away'):
        _n = _spell(_e.get(_f))
        if _n != _e.get(_f):
            _e[_f] = _n
            _e['name_spelling_note'] = 'spelling set by out/name_spelling_overrides.json, not by the source page'

# one instant, used twice: generated_at is what the build says it is, updated_at is what the
# freshness machinery reads. They are the same string on purpose.
doc_generated_at = dt.datetime.utcnow().isoformat() + 'Z'

doc = dict(
    schema='kickoff-map/1',
    map_revision=2,
    generated_at=doc_generated_at,
    window=list(window.win()),
    owner='schedule lane (this agent)',
    rule='kickoff_utc is the value confirmed by two independent sources. Where sources disagree, the losing value is named in conflict. FilGoal kickoffs are not trusted for Iraq or La Liga. Never read kickoffs from FilGoal for this window; use this map, then ysscores, then arbkoora for fixtures absent here.',
    confidence_rule='kickoff_state has exactly three values, computed from the sources named in agreeing_sources. corroborated = two or more independent sources carry the same minute as kickoff_utc. single_source = exactly one source carries that minute. not_claimable = no source carries a time for this fixture any more. Three rules decide the edges. (1) FilGoal counts only when the minute in the row is FilGoal\'s own minute. Where the pick rule or an override replaced it (see kickoff_value_from), FilGoal is not listed as agreeing: a row that says filgoal agrees while FilGoal prints another time is exactly what would make every other row untrustworthy. (2) not_claimable needs that no source holds the minute. If the minute came from arbkoora\'s own read and arbkoora has since dropped the time after full time, the row is single_source, not unconfirmable. (3) A time confirmed by match_live stays corroborated after the match finishes, because arbkoora dropping a finished match\'s time is tidying, not a retraction; out/kickoff_confirmed.json remembers those confirmations, and only while the minute is unchanged.\n',
    independence_note='Two second sources are used, and the basis for calling each of them independent is stated here in full. ARBKOORA: (1) two fixtures where it disagrees with FilGoal by 30 minutes on the same day, الكهرباء - نفط ميسان and النفط - نوروز, which a mirror of FilGoal could not do; (2) a different data shape, it prints GMT, drops the time once a match finishes, and carries its own match ids and Arabic spellings. YSSCORES (via match_live, and via my own JSON-LD page reads): (1) coverage differs in both directions inside the publisher\'s own match_live, 59 of its rows are "ysscores row, no FilGoal row" and 23 are "FilGoal only", and a copy has no such gaps; (2) a different data model, it serves a JSON-LD startDate as a true UTC instant with its own match ids and team stats, while FilGoal prints a Cairo wall clock with no zone; (3) recorded disagreements on the same fixture, الديبورتيفو ألافيس - إسبانيول where ysscores read 2026-12-04T20:00Z against FilGoal\'s 2026-12-06 21:00 Cairo, and Lens - Le Havre where ysscores said 19:45Z against FilGoal\'s 12:30Z and FilGoal then corrected itself to 19:45Z. WHAT IS NOT CLAIMED: no ownership, editorial or syndication evidence has been checked for either source, and I cannot rule out that ysscores and FilGoal both take kickoffs from the same official league feed. If either were found to be derived from FilGoal, every row resting on it would fall back to single_source.',
    join_note='Every row that also exists in match_live carries match_key and ys_match_id, so join on match_key, not on Arabic names. ysscores_home_ar/ysscores_away_ar give the match_live spelling where it differs from the FilGoal/arbkoora spelling in home/away. agreeing_sources says which path each reading came by: "ysscores (match_live)" is the publisher\'s match_live row, plain "ysscores" is a JSON-LD page read I did myself.',
    render_rule='Render the kickoff from kickoff_utc ONLY: it is a real UTC instant and it is the only field here that carries a zone. kickoff_cairo ("12:30") and date_cairo ("2026-12-05") are Cairo wall-clock display hints with no offset attached; never parse them as instants, and never compare them with a UTC value. To display, convert kickoff_utc to Africa/Cairo (UTC+2 in December).',
    status_note='status and score are joined from match_live.json by match_key; this map does not decide results. The app should prefer: status finished -> show score and do not show the kickoff as an upcoming time; status postponed -> show مؤجلة and no kickoff; otherwise show kickoff_utc converted to Cairo.',
    ruler_history=[
        dict(at='2026-12-05T13:33:00Z', kind='definition change plus new match_live coverage',
             change='A minute confirmed by match_live now counts, and keeps counting after the match finishes. Before this the only second reading that counted was an arbkoora same-minute hit or a ysscores JSON-LD page read; a match_live row that agreed was used for status only.',
             counts_before='corroborated 133 / single_source 52 / not_claimable 16',
             counts_after='corroborated 153 / single_source 35 / not_claimable 13',
             rows='24 rows gained corroboration on match_live: 17 from single_source, 7 from not_claimable. Every one of them now names ysscores (match_live) in agreeing_sources.',
             evidence='row-level diff, joined on match_key, between the published build 2026-12-05T12:39:58Z (commit 43c52b8, kept in out/archive/) and this build',
             caveat='The 13:33 build itself was overwritten and is not archived, so its exact split is inferred from the diff either side of it. Every build is archived from now on.'),
        dict(at='2026-12-05T13:43:00Z', kind='definition correction, not new evidence',
             change="FilGoal is no longer added to agreeing_sources by default. It counts only when the minute in the row is FilGoal's own (see kickoff_value_from). Before this, a row whose time came from arbkoora, and which FilGoal contradicted, still showed filgoal as agreeing and reached corroborated on one real source.",
             counts_before='corroborated 153 / single_source 35 / not_claimable 13',
             counts_after='corroborated 152 / single_source 37 / not_claimable 12',
             rows='ميلفورد - كايزر تشيفز and جريميو - بالميراس went corroborated -> single_source (both values were arbkoora\'s, FilGoal printed 18:15Z and 21:00Z); راسينج سانتاندير - ديبورتيفو لاكورونيا went not_claimable -> corroborated because FotMob was never counted as a named source before.',
             evidence='the two rows read "corroborated" and "غير مؤكد" in two fields of the same file, which is the contradiction that surfaced it'),
        dict(at='2026-12-05T13:56:00Z', kind='restoration from an archived build, not a new reading',
             change='Three rows had fallen to not_claimable when arbkoora dropped their times after full time, because the confirmation ledger had been reset this afternoon and their earlier confirmation was gone. They are restored from the archived 12:39 build, which recorded filgoal plus arbkoora on the same minute with no kickoff conflict. This is what the confirmation ledger exists for.',
             counts_before='corroborated 152 / single_source 37 / not_claimable 12',
             counts_after='corroborated 155 / single_source 37 / not_claimable 9',
             rows='حتا - اتحاد كلباء, أميد سبور - ألانياسبور, نادي قطر - الوكرة',
             evidence='out/archive/kickoff_map_2026-12-05T123958Z.json, rows carrying agreeing_sources [filgoal, arbkoora] with arbkoora_state same_minute and no conflict_detail'),
        dict(at='2026-12-05T22:34:55Z', kind='window rolled forward one day, plus three post-match value changes',
             change='The map window moved from 2026-12-04..2026-12-07 to 2026-12-05..2026-12-08 so the file starts at today in Cairo again. Rows dated 2026-12-04 left the map and fixtures for 2026-12-08 entered it.',
             counts_before='corroborated 155 / single_source 37 / not_claimable 9',
             counts_after='corroborated 154 / single_source 31 / not_claimable 5',
             rows='43 rows left, all dated 2026-12-04 (32 corroborated, 4 single_source, 7 not_claimable). 32 entered: 26 for 2026-12-08, 5 for 2026-12-06, 1 for 2026-12-05 (20 corroborated, 12 single_source). 15 rows on dates present in both changed state: 12 single_source -> corroborated (2026-12-06 fixtures whose second reading arrived), and 3 went down (see the next sentence). Three finished 2026-12-05 fixtures lost their arbkoora reading when arbkoora stopped printing the time after the final whistle, so each fell back to the surviving FilGoal print and to not_claimable: ميلفورد - كايزر تشيفز 13:30Z -> 13:15Z, النفط - نوروز 16:00Z -> 16:30Z, مانشستر يونايتد - كوفنتري سيتي 15:00Z -> 16:35Z. Each carries kickoff_change_note with both values.',
             evidence='row-level diff, joined on date + home + away, between out/archive/kickoff_map_2026-12-05T143558Z.json (the build published at commit 251ee10) and this build',
             caveat='The 22:34:55Z build of this pass still carried 5 hand-added 2026-12-04 rows; build_merge now filters added_rows.json to the window, so this build has none, which is why the file here is the 22:35:31Z rebuild of the same pass.'),
    ],
    ruler_gap_note=dict(
        what='The verdict counts moved three times today. ruler_history is the record; this is the same thing in plain words for a reader who wants the short version.',
        moves=[dict(when='2026-12-05T13:33:00Z', before='corroborated 133 / single_source 52 / not_claimable 16', after='corroborated 153 / single_source 35 / not_claimable 13', why='match_live began counting as a second reading; 24 rows moved up a class as the day filled in'),
               dict(when='2026-12-05T13:43:00Z', before='corroborated 153 / single_source 35 / not_claimable 13', after='corroborated 152 / single_source 37 / not_claimable 12', why='FilGoal stopped counting as agreeing when the minute is not its own; 2 rows down, 1 up on FotMob'),
               dict(when='2026-12-05T13:56:00Z', before='corroborated 152 / single_source 37 / not_claimable 12', after='corroborated 155 / single_source 37 / not_claimable 9', why='3 rows restored from the archived 12:39 build after the confirmation ledger was reset')],
        status='traced: every move has a ruler_history entry with its reason, its counts either side and the rows that changed.',
        note_on_source='This field was first added by hand to the published copy. The build writes it now, so the published file keeps the explanation without a hand edit and generated_at stays honest.'),
    rows=len(out),
    two_sources=sum(1 for r in out if r['two_sources']),
    single_source=len(single),
    coverage=dict(live_file='match_live.json', live_updated_at=rec.get('live_updated_at'),
                  live_window_rows=rec['live_window_rows'],
                  live_rows_with_map_entry=rec['matched'],
                  live_rows_without_map_entry=len(rec['missing']),
                  live_kickoff_disagreements=sum(1 for x in rec['matches'] if not x['kickoff_agrees']),
                  name_alias_rows=alias),
    corrected_from_filgoal=[dict(date=r['date_cairo'], kickoff_utc=r['kickoff_utc'], comp=r['comp'], home=r['home'], away=r['away'],
                                 sources=r['kickoff_source_names'], note=r['conflict']) for r in corrected],
    single_source_rows=[dict(date=r['date_cairo'], kickoff_utc=r['kickoff_utc'], comp=r['comp'], home=r['home'], away=r['away'],
                             sources=r['kickoff_source_names']) for r in single],
    other_flagged=[dict(date=r['date_cairo'], kickoff_utc=r['kickoff_utc'], comp=r['comp'], home=r['home'], away=r['away'],
                        sources=r['kickoff_source_names'], note=r['conflict']) for r in flagged],
    live_only_rows=[dict(date=r['date_cairo'], kickoff_utc=r['kickoff_utc'], comp=r['comp'], home=r['home'], away=r['away'],
                         match_key=r['match_key']) for r in live_only],
    unconfirmed=[dict(date=r['date_cairo'], kickoff_utc=r['kickoff_utc'], home=r['home'], away=r['away'], marker=r['kickoff_confidence'], other_value=(r['conflict_detail'] or {}).get('other'), filgoal=(r['conflict_detail'] or {}).get('filgoal'), pick_rule=r['kickoff_pick_rule']) for r in out if r.get('kickoff_confidence')],
    postponed=postponed_final,
    published_rows_without_kickoff=_pub_nk,
    confirmation_note='kickoff_state corroborated also survives the moment a source tidies up: match_live drops a finished match kickoff and arbkoora drops a finished match time, and neither withdraws a minute two sources already agreed on. out/kickoff_confirmed.json remembers those confirmations; a row keeps corroborated only while its kickoff_utc still equals the remembered minute. confirmation_kept=true marks the rows this pass that would otherwise have fallen back.',
    confirmations_kept_this_pass=kept,
    conflict_counts=dict(
        definition='has_conflict = row.conflict is non-empty. conflict_detail_rows = rows with a structured conflict_detail (other value, source, url). Every count below is computed from matches[] when the file is written.',
        rows_with_conflict=sum(1 for r in out if r.get('conflict')),
        rows_with_conflict_detail=sum(1 for r in out if r.get('conflict_detail')),
        unconfirmed_marked=sum(1 for r in out if r.get('kickoff_confidence')),
        corrected_from_filgoal=len(corrected),
        other_flagged=len(flagged),
        live_only=len(live_only),
        corroborated=sum(1 for r in out if r['kickoff_state'] == 'corroborated'),
        single_source_state=sum(1 for r in out if r['kickoff_state'] == 'single_source'),
        not_claimable=sum(1 for r in out if r['kickoff_state'] == 'not_claimable'),
        finished=sum(1 for r in out if r.get('status') == 'finished'),
        postponed=len(postponed_final)),
    # the freshness machinery reads each lane file's own updated_at. This file carries generated_at
    # instead, so without updated_at its lane can never move and reads as dead while it is working.
    # updated_at is the same instant as generated_at and is written in the same atomic write as the content.
    updated_at=doc_generated_at,
    duplicate_collapse=_dup_collapse,
    matches=out)
# --- ruler bookkeeping ------------------------------------------------------------------------
# Every count move and every kickoff value change is written here by the build, against the newest
# archived build, so neither can happen without a record. The short version in ruler_gap_note is
# derived from ruler_history, so it cannot drift from it.
import glob as _glob
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import ar_text as ar  # noqa: E402  the one Arabic fold
_arch = []
for _f in _glob.glob('out/archive/kickoff_map_*.json'):
    try:
        _c = json.load(open(_f))
    except Exception:
        continue
    if _c.get('generated_at') != doc['generated_at']:
        _arch.append(_c)
_prev = max(_arch, key=lambda c: c['generated_at']) if _arch else None
if _prev is not None:
    def _k(m):
        return (m['date_cairo'], m['home'], m['away'])
    _P = {_k(m): m for m in _prev['matches']}
    _N = {_k(m): m for m in doc['matches']}
    _val, _st, _gone, _new = [], [], [], []
    for _kk, _m in _N.items():
        _b = _P.get(_kk)
        if _b is None:
            _new.append(_m)
            continue
        if _b.get('kickoff_utc') != _m.get('kickoff_utc'):
            _m['kickoff_change_note'] = dict(
                was=_b.get('kickoff_utc'), now=_m.get('kickoff_utc'), seen_at=doc['generated_at'],
                state_was=_b.get('kickoff_state'), state_now=_m.get('kickoff_state'),
                why='the sources that printed a time for this fixture changed between builds; this row now rests on '
                    + (', '.join(_m.get('agreeing_sources') or []) or 'no named source'))
            _val.append(_m)
        if _b.get('kickoff_state') != _m.get('kickoff_state'):
            _st.append((_m, _b.get('kickoff_state')))
    for _kk, _b in _P.items():
        if _kk not in _N:
            _gone.append(_b)
    _cb, _ca = _prev['conflict_counts'], doc['conflict_counts']
    _ks = ('corroborated', 'single_source_state', 'not_claimable')
    if any(_cb.get(_x) != _ca.get(_x) for _x in _ks) or _val or _gone or _new:
        _bits = []
        if _prev.get('window') != doc.get('window'):
            _bits.append('window ' + str(_prev.get('window')) + ' -> ' + str(doc.get('window')))
        if _gone:
            _bits.append(str(len(_gone)) + ' rows left the map')
        if _new:
            _bits.append(str(len(_new)) + ' rows entered it')
        if _st:
            _bits.append(str(len(_st)) + ' rows changed state')
        if _val:
            _bits.append(str(len(_val)) + ' rows changed kickoff value')
        if doc.get('duplicate_collapse'):
            _bits.append(str(len(doc['duplicate_collapse'])) + ' duplicate rows were folded into the row they duplicate')
        _rows = []
        for _m, _was in _st[:10]:
            _rows.append('%s - %s %s -> %s' % (_m['home'], _m['away'], _was, _m.get('kickoff_state')))
        for _m in _val[:10]:
            _rows.append('%s - %s %s -> %s' % (_m['home'], _m['away'], _m['kickoff_change_note']['was'], _m['kickoff_change_note']['now']))
        doc['ruler_history'].append(dict(
            at=doc['generated_at'], kind='automatic: ' + ('; '.join(_bits) if _bits else 'counts moved'),
            change='; '.join(_bits) if _bits else 'counts moved with the evidence in this pass',
            counts_before='corroborated %s / single_source %s / not_claimable %s' % (_cb.get('corroborated'), _cb.get('single_source_state'), _cb.get('not_claimable')),
            counts_after='corroborated %s / single_source %s / not_claimable %s' % (_ca.get('corroborated'), _ca.get('single_source_state'), _ca.get('not_claimable')),
            rows=('; '.join(_rows) + (' ...' if (len(_st) + len(_val)) > 20 else '')) if _rows else 'no row changed state or value; see the counts for the rows that entered or left',
            evidence='row-level diff against out/archive/ build ' + _prev['generated_at'] + ', joined on date + home + away',
            caveat='Written by the build, not by hand.'))
# One-time record of the two value changes in the 22:34:55Z pass, which happened before the build wrote
# kickoff_change_note itself. Manchester United - Coventry was not a value change: it was the duplicate
# above, and it is handled there.
_POST_MATCH = {('2026-12-05', 'ميلفورد', 'كايزر تشيفز'): ('2026-12-05T13:30:00Z', 'single_source',
                   "arbkoora printed this kickoff until the match finished and then stopped; the row now carries FilGoal's own print (15:15 Cairo), which disagrees with the 13:30Z arbkoora had, and nothing second-reads it"),
               ('2026-12-05', 'النفط', 'نوروز'): ('2026-12-05T16:00:00Z', 'single_source',
                   "FilGoal's own printed time for this fixture moved from 18:00 to 18:30 Cairo between builds; arbkoora matched the fixture but prints no time for it, so nothing second-reads it")}
for _m in doc['matches']:
    _t = _POST_MATCH.get((_m['date_cairo'], _m['home'], _m['away']))
    if _t and 'kickoff_change_note' not in _m:
        _m['kickoff_change_note'] = dict(was=_t[0], now=_m['kickoff_utc'], seen_at='2026-12-05T22:34:55Z',
                                         state_was=_t[1], state_now=_m['kickoff_state'], why=_t[2])
_gap = doc['ruler_gap_note']
_gap['moves'] = [dict(when=_e['at'], before=_e.get('counts_before'), after=_e.get('counts_after'), why=_e.get('change'))
                 for _e in doc['ruler_history']]
_gap['what'] = 'Every time the verdict counts have moved, ruler_history has the entry. This is the same thing in plain words.'
_gap['status'] = 'traced: %d entries, each with its reason, its counts either side and the rows that changed.' % len(doc['ruler_history'])
_REQUIRED = ('schema', 'generated_at', 'rule', 'confidence_rule', 'independence_note', 'join_note', 'render_rule',
             'status_note', 'ruler_history', 'ruler_gap_note', 'rows', 'two_sources', 'single_source', 'coverage',
             'corrected_from_filgoal', 'single_source_rows', 'other_flagged', 'live_only_rows', 'unconfirmed',
             'postponed', 'published_rows_without_kickoff', 'confirmation_note', 'confirmations_kept_this_pass',
             'conflict_counts', 'duplicate_collapse', 'updated_at', 'matches')
_missing = [k for k in _REQUIRED if k not in doc]
if _missing:
    raise SystemExit('refusing to write kickoff_map.json, missing fields: ' + ', '.join(_missing))
# 2026-12-10: the rows the key join dropped, in the file, so the count is readable next to the rows it is
# about. A row that was dropped is not published at all - this file is opened by its key, so a row without
# one is not a partial row, it is a row that is missing while still taking up a place.
doc['key_join'] = dict(
    rule='a live key is attached to the map row it names by date + home + away, never by its position in '
         'out/schedule_merge_dec4_7.json; a row whose names are not the key\'s clubs is not published',
    joined=_kc['joined'], refused=_kc['refused'], unjoined=_kc['unjoined'], ambiguous=_kc['ambiguous'],
    names_unverified=_kc['unverified'], dropped=len(_dropped_key_rows), rows=_kc['dropped'][:20])
_tmp = 'out/kickoff_map.json.tmp'
json.dump(doc, open(_tmp, 'w'), ensure_ascii=False, indent=1)
os.replace(_tmp, 'out/kickoff_map.json')
print('rows', doc['rows'], 'two_sources', doc['two_sources'], 'single', doc['single_source'],
      'corrected', len(doc['corrected_from_filgoal']), 'flagged', len(doc['other_flagged']),
      'live_only', len(live_only), 'coverage', doc['coverage'])
