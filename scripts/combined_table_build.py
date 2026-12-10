# -*- coding: utf-8 -*-
"""Assemble the combined match table: fixture + Arabic channel + commentator + frequency.

Identity      : match_center.match_key, resolved to the channel file through legacy_keys.
Channel/comm. : match_channels.json pairs, each with its own recorded sources.
Frequency     : match_satellite_verified.json, one row per channel per transponder.
Verification  : every frequency re-checked against a recorded transponder line in
                channels_frequencies.json (satellite, position, frequency, polarity, SR, FEC, sources).
Duplicates    : one row per match per channel_id, the specific entry wins, a generic entry is only
                a fallback. A duplicate is refused and named in gate.failures, never displayed.

Every gap is a state string, never a blank, a null or a dash.

Registry vocabulary 2026-12-07: `broadcaster_confirmed` (a line the broadcaster itself published) is stronger
evidence than `recorded`, and reading only ('recorded', 'confirmed') sent it down the single_source branch and
took seven verified frequencies out of coverage - a byte-identical dataset that looked like it had regressed.
The statuses that let a frequency render now live in one constant, FREQ_OK, and a status this table does not
know surfaces as `unrecognised_line_status` by name rather than moving a count. `--self-test` asserts that
without touching a file, and tests/test_combined_table_build.py runs it on every build.

Paths: the five inputs are read from the repo root and both tables are written to data/. Neither depends on the
shell's working directory any more, and nothing is read from or written to /downloads. COMBINED_INPUT_DIR and
COMBINED_OUT_DIR point them elsewhere when a run needs to.

2026-12-10 (parent): the two output tables moved from the repo root to data/. Nothing in the launcher reads them,
no workflow runs this builder, and the worker serves every root *.json it finds on a pass-through that stamps the
request clock, so a root copy of a file built by hand on 2026-12-07 was being served as if it had just been
published. Out of the root, the worker stops serving it and the audit tools that do read it keep working.
"""
import json, os, re, sys, unicodedata, collections, datetime
import competition_display  # one name per competition, one owner for the rule
from freq_sources import source_names
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold

# The repo root is where this file lives, one level up: the five inputs are read from there and the two tables are
# written into data/. Neither depends on the shell's working directory any more (it used to break the moment the
# script ran from anywhere but the repo root), and both can be pointed elsewhere with an environment variable
# rather than by editing an absolute path.
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INPUT_DIR = os.environ.get('COMBINED_INPUT_DIR') or ROOT
OUT_DIR = os.environ.get('COMBINED_OUT_DIR') or os.path.join(ROOT, 'data')


def _in(name):
    return os.path.join(INPUT_DIR, name)


def _out(name):
    return os.path.join(OUT_DIR, name)


# One competition, two labels. The centre publishes the same Championship under two phrasings
# ('دوري الدرجة الأولى الإنجليزي' on 4-6 Dec, 'الدوري الإنجليزي | الدرجة الأولى' on 8-9 Dec), and the same
# Botola once with its sponsor name ('البطولة المغربية الاحترافية إنوي') and once without. Both pairs were
# checked on the fixtures themselves: the English pair holds the same Championship clubs (Sheffield United,
# West Brom, Norwich, Burnley, Preston), and نهضة بركان v الجيش الملكي appears under both Moroccan labels.
# The canonical field exists so coverage is counted once per competition; the centre's own label is kept
# untouched beside it, because this table never rewrites an upstream value.
# Deliberately NOT collapsed: 'الدوري السعودي' vs 'دوري الدرجة الأولى السعودي' (Pro League vs First Division),
# 'دوري أبطال آسيا للنخبة' vs 'دوري أبطال آسيا 2', 'الدوري المصري' vs 'دوري الدرجة الثانية المصري'.
COMPETITION_CANON = dict(competition_display.DISPLAY_AR)
COMPETITION_CANON.update({
    'البطولة المغربية الاحترافية إنوي': 'الدوري المغربي',
    'دوري البطولة الإنجليزية': 'دوري الدرجة الأولى الإنجليزي',
})


def competition_canonical(label):
    return COMPETITION_CANON.get(label or '', label)


def nk(s):
    s = ar.fold(s, marks=ar.MARKS_WIDE, letters=ar.LETTERS_WIDE, keep='all')
    return re.sub(r'[^a-z0-9\u0621-\u064a]+', '', s.replace('bein sports', 'bein'))


READ = re.compile(r'\(read|read 20')


NOT_A_NAME = {'غير مدرج', 'غير معروف', 'غير متاح', 'غير محدد', 'لا يوجد', '-', '—', '--', '?'}


def name_or_state(value):
    """A listing that prints a state where a name belongs ('غير مدرج') is a state, never a string.

    Owner rule 2026-12-07: a card that prints غير مدرج under the score is worse than a card with
    nothing there. The string is dropped, the row carries commentator_state 'not_listed', and the
    reason is recorded instead of the string.
    """
    if value is None:
        return None, None
    s = str(value).strip()
    if not s or s in NOT_A_NAME or len(s) < 2:
        return None, 'not_listed'
    return s, None


def read_marker(p):
    if p.get('read_time') or p.get('checked_at'):
        return 'read'
    if any(READ.search(s or '') for s in source_names(p)):
        return 'read'
    return 'no_read_marker'


# A broadcaster family is not a channel. nk() folds the alef forms (إ -> ا), so the normalised Arabic
# spelling is 'بيانسبورت'; the un-normalised spelling is kept beside it so a later change to nk cannot
# silently stop matching the family and let «بي إن سبورت» become a channel again.
GENERIC = {nk('بي إن سبورت'), 'بيإنسبورت', 'mbc', 'bein'}


# Every name that can reach the screen is Arabic: a channel takes its name from the
# registry, and a platform takes its name here. A label with no entry is recorded in flags.platform_ar_missing
# rather than rendering in Latin, so the gap is named instead of shown.
PLATFORM_AR = {
    'beIN': 'بي إن سبورت',
    'MBC': 'إم بي سي',
    'شاهد': 'شاهد',
    'Starz Play': 'ستارزبلاي',
    'StarzPlay': 'ستارزبلاي',
    'Shasha': 'شاشا',
    'STC': 'إس تي سي تي في',
    'stc tv': 'إس تي سي تي في',
    'Apple TV': 'أبل تي في',
    'Thmanyah': 'ثمانية',
    'TIME Sport': 'تايم سبورت',
    'Abu Dhabi Sports': 'أبو ظبي الرياضية',
    'Dubai Sports': 'دبي الرياضية',
    'Sharjah Sports': 'الشارقة الرياضية',
    'Iraqiya Sports': 'الرياضية العراقية',
    'يوتيوب': 'يوتيوب',
}
PLATFORM_AR_MISSING = set()


def resolve(row):
    k = row['match_key']
    if k in mc:
        return k, 'direct'
    for l in (row.get('legacy_keys') or []):
        if l in mc:
            return l, 'legacy_key'
    for l in (row.get('legacy_keys') or []):
        if l in alias2mc:
            return alias2mc[l], 'alias_of_legacy'
    return None, 'none'


# The registry's line-status vocabulary grew on 2026-12-07: 'broadcaster_confirmed' is a line the
# broadcaster itself published (alkassseven, 26.0E 10770 H, 3 sources) and is stronger evidence than
# 'recorded', not weaker. Reading only ('recorded', 'confirmed') sent it down the single_source branch and
# took seven verified frequencies with it, which read as coverage falling when nothing in the data had moved.
LINE_OK = {'recorded', 'confirmed', 'broadcaster_confirmed'}
# Statuses that are a recorded demotion of the line: the line exists but may not render as verified.
LINE_DEMOTED = {'single_source', 'contradicted_by_listing', 'unconfirmed_alt_candidate'}
# The two states that let a frequency render. Coverage counts a fixture as having a frequency only on
# these, so a state outside this tuple can never quietly raise or lower a count.
FREQ_OK = ('verified', 'verified_single_source')


def verify(cid, freq, pol, sr, fec, registry=None):
    c = (cf if registry is None else registry).get(cid)
    if not c:
        return {'status': 'channel_not_in_registry', 'sources': [], 'sources_count': 0}
    lines = [l for l in (c.get('satellites') or [])
             if l.get('frequency') == freq and (l.get('polarity') or '').upper() == (pol or '').upper()]
    if not lines:
        return {'status': 'no_line_at_this_frequency', 'sources': [], 'sources_count': 0}
    l = lines[0]
    src = l.get('sources') or []
    if not src:
        return {'status': 'no_recorded_source', 'sources': [], 'sources_count': 0}
    st = l.get('status') or 'recorded'
    if st not in LINE_OK:
        # A status this table does not know is named, never folded into a demotion it may not be: a new
        # value in the registry must surface as its own state so coverage cannot move silently.
        if st not in LINE_DEMOTED:
            return {'status': 'unrecognised_line_status', 'sources': src, 'sources_count': len(src),
                    'line_status': st}
        return {'status': 'single_source_line', 'sources': src, 'sources_count': len(src),
                'line_status': st}
    if l.get('symbol_rate') != sr or (l.get('fec') or '') != (fec or ''):
        return {'status': 'line_disagrees', 'sources': src, 'sources_count': len(src),
                'line': {'symbol_rate': l.get('symbol_rate'), 'fec': l.get('fec')}}
    # verified_in_round was copied from the line while status was computed from the source
    # count, so a single-source line could read as verified on the card. One verdict now decides both: the flag is true
    # only where the status is verified, which already means two or more independent sources agreed.
    status = 'verified' if len(src) >= 2 else 'verified_single_source'
    return {'status': status, 'sources': src, 'sources_count': len(src), 'verified_in_round': status == 'verified'}


def self_test():
    """The registry's status vocabulary is the input that moves coverage; test it without touching a file.

    Run: python3 combined_table_build.py --self-test
    """
    def ch(status, sources, freq=10770, pol='H', sr=27500, fec='3/4'):
        line = {'frequency': freq, 'polarity': pol, 'symbol_rate': sr, 'fec': fec,
                'status': status, 'sources': sources}
        return {'satellites': [line]}

    reg = {
        'two_sources':      ch('recorded', ['a', 'b']),
        'broadcaster':      ch('broadcaster_confirmed', ['alkass.net', 'reference.org', 'tarddat.com']),
        'demoted':          ch('single_source', ['a']),
        'contradicted':     ch('contradicted_by_listing', ['a']),
        'unknown_status':   ch('operator_attested', ['a', 'b']),
        'no_source':        ch('recorded', []),
        'other_frequency':  ch('recorded', ['a', 'b'], freq=12000),
    }
    cases = [
        ('two sources on a recorded line render as verified', 'two_sources', 'verified'),
        ('broadcaster_confirmed renders as verified, never single_source', 'broadcaster', 'verified'),
        ('single_source is a demotion', 'demoted', 'single_source_line'),
        ('contradicted_by_listing is a demotion', 'contradicted', 'single_source_line'),
        ('an unknown status surfaces by name', 'unknown_status', 'unrecognised_line_status'),
        ('a line with no source does not render', 'no_source', 'no_recorded_source'),
        ('a missing frequency does not borrow another line', 'other_frequency', 'no_line_at_this_frequency'),
        ('a channel absent from the registry is named', 'absent_channel', 'channel_not_in_registry'),
    ]
    bad = 0
    for label, cid, want in cases:
        got = verify(cid, 10770, 'H', 27500, '3/4', registry=reg)['status']
        ok = got == want
        bad += 0 if ok else 1
        print('%s  %-58s %s' % ('PASS' if ok else 'FAIL', label, got if ok else 'got %r want %r' % (got, want)))
    invariants = [
        ('no state outside FREQ_OK can raise a count', 'unrecognised_line_status' not in FREQ_OK),
        ('single_source_line does not render', 'single_source_line' not in FREQ_OK),
        ('a demoted line keeps its raw status for the report',
         verify('demoted', 10770, 'H', 27500, '3/4', registry=reg).get('line_status') == 'single_source'),
        ('an unknown line keeps its raw status for the report',
         verify('unknown_status', 10770, 'H', 27500, '3/4', registry=reg).get('line_status') == 'operator_attested'),
    ]
    for label, ok in invariants:
        bad += 0 if ok else 1
        print('%s  %s' % ('PASS' if ok else 'FAIL', label))
    print('%d failed' % bad)
    return 1 if bad else 0


if '--self-test' in sys.argv:
    sys.exit(self_test())


# ---------------- inputs: read after the self-test gate, so --self-test touches no file ----------------
cen = json.load(open(_in('match_center.json'), encoding='utf-8'))
mcdoc = json.load(open(_in('match_channels.json'), encoding='utf-8'))
msvdoc = json.load(open(_in('match_satellite_verified.json'), encoding='utf-8'))
cfdoc = json.load(open(_in('channels_frequencies.json'), encoding='utf-8'))
try:
    livedoc = json.load(open(_in('match_live.json'), encoding='utf-8'))
except Exception:
    livedoc = {'rows': []}
live_by_key = {}
for _lv in livedoc.get('rows') or []:
    if _lv.get('match_key'):
        live_by_key.setdefault(_lv['match_key'], _lv)

mc = {m['match_key']: m for m in mcdoc['matches']}
msv = {m['match_key']: m for m in msvdoc['matches']}
cf = {c['channel_id']: c for c in cfdoc['channels']}
alias2mc = {}
for k, m in mc.items():
    for l in (m.get('legacy_keys') or []):
        alias2mc.setdefault(l, k)


def bc_freq_state(b):
    if not b.get('channel'):
        # no channel on the row (a commentator-only entry on a family_only row): there is nothing to
        # look up a transponder for, and counting it as no_registry_line would overstate the registry gap
        return 'no_channel'
    sts = [f['verification']['status'] for f in b['frequencies']]
    if 'verified' in sts:
        return 'verified'
    if 'verified_single_source' in sts:
        return 'verified_single_source'
    if 'single_source_line' in sts:
        return 'single_source_line'
    if 'unrecognised_line_status' in sts:
        return 'unrecognised_line_status'
    if b.get('channel_kind') == 'app' or b.get('access') == 'app':
        return 'app_only'
    if b.get('role') == 'unresolved_channel_name':
        return 'channel_number_unpublished'
    if b.get('satellite_layer') == 'no_row_in_layer':
        return 'not_in_satellite_layer'
    return 'no_registry_line'


out = []
res = collections.Counter()
cov = collections.Counter()
flags = collections.Counter()
cstate = collections.Counter()
fstate = collections.Counter()
gate_dups = []
gate_fallbacks = []

for row in cen['matches']:
    key = row['match_key']
    ck, how = resolve(row)
    res[how] += 1
    m = mc.get(ck) if ck else None
    s = msv.get(ck) if ck else None
    pairs = (m.get('pairs') or []) if m else []
    srows = (s.get('broadcasts') or []) if s else []
    byname = collections.defaultdict(list)
    for r in srows:
        byname[nk(r.get('channel'))].append(r)
    used = set()
    bcs = []

    def mkfreq(r):
        centre = r.get('frequency_centre_mhz')
        if centre is None:
            centre = r['frequency_mhz']
        v = verify(r.get('channel_id'), centre, r.get('polarity'),
                   r.get('symbol_rate'), r.get('fec'))
        return {'satellite': r.get('satellite'), 'position': r.get('position'),
                'frequency_mhz': r['frequency_mhz'], 'frequency_centre_mhz': centre,
                'frequency_tune_mhz': r.get('frequency_tune_mhz') or r['frequency_mhz'],
                'polarity': r.get('polarity'),
                'symbol_rate': r.get('symbol_rate'), 'fec': r.get('fec'),
                'system': r.get('system'), 'encryption': r.get('encryption'),
                'channel_id': r.get('channel_id'), 'channel_id_source': r.get('channel_id_source'),
                'verification': v}

    record_only = []
    for p in pairs:
        if p.get('card_line') is False:
            # The publisher marks a pair card_line:false when it is provenance, not a card line (the
            # شاشا alternative on فيورنتينا v كالياري). It stays in the record and never renders.
            record_only.append({'channel': p.get('channel'), 'channel_id': p.get('channel_id'),
                                'commentator_ar': p.get('commentator'),
                                'sources': p.get('sources'),
                                'role': p.get('role') or 'alternative',
                                'single_source': p.get('single_source'),
                                'why': p.get('why')})
            continue
        k2 = nk(p.get('channel'))
        cands = byname.get(k2) or []
        if not cands and p.get('channel_id'):
            cands = [r for r in srows if r.get('channel_id') == p.get('channel_id')]
        freqs = []
        acc = ev = None
        for r in cands:
            if id(r) in used:
                continue
            used.add(id(r))
            acc = r.get('access') or acc
            ev = r.get('access_evidence') or ev
            if r.get('frequency_mhz'):
                freqs.append(mkfreq(r))
        role = 'platform'
        if (not freqs and acc == 'unknown' and nk(p.get('channel')) in GENERIC
                and p.get('channel_id') not in cf):
            role = 'unresolved_channel_name'
        named, nstate = name_or_state(p.get('commentator'))
        resolved_ids = [f['channel_id'] for f in freqs if f.get('channel_id')]
        display_id = resolved_ids[0] if resolved_ids else p.get('channel_id')
        reg = cf.get(display_id or '') or {}
        cstate_row = nstate or ('confirmed' if named else (
            'platform_only' if (reg.get('app_only') and reg.get('platform')) else 'not_published'))
        bcs.append({
            'role': role, 'platform': p.get('platform'), 'channel': p.get('channel'),
            'channel_id': display_id, 'channel_lane_id': p.get('channel_id'),
            'channel_kind': p.get('channel_kind'),
            'broadcast_scope': p.get('broadcast_scope'), 'region': p.get('region'),
            'commentator_ar': named,
            'commentator_state': cstate_row,
            'commentator_sources': p.get('sources') if named else None,
            'commentator_note': ('the listing printed a state where a name belongs; the string is dropped and the state recorded' if nstate else None),
            'alternative_channel': p.get('alternative_channel'),
            'alternative_channel_id': p.get('alternative_channel_id'),
            'alternative_single_source': p.get('alternative_single_source'),
            'alternative_sources': p.get('alternative_sources'),
            'alternative_note': p.get('alternative_note'),
            'exclusivity_evidence': p.get('exclusivity_evidence'),
            'source_label': p.get('source_label'), 'read_evidence': read_marker(p),
            'access': acc or ('satellite' if freqs else None), 'access_evidence': ev,
            'satellite_layer': 'row' if (acc or freqs) else 'no_row_in_layer',
            'frequencies': freqs})

    ro_ids = {x['channel_id'] for x in record_only if x.get('channel_id')}
    for r in srows:
        if r.get('channel_id') in ro_ids:
            # the publisher demoted this channel to provenance on this fixture (card_line:false), so the
            # satellite lane cannot put it back on the card
            continue
        if id(r) in used:
            continue
        used.add(id(r))
        freqs = [mkfreq(r)] if r.get('frequency_mhz') else []
        role = 'platform'
        if (not freqs and r.get('access') == 'unknown' and nk(r.get('channel')) in GENERIC
                and r.get('channel_id') not in cf):
            role = 'unresolved_channel_name'
        named, nstate = name_or_state(r.get('commentator_ar'))
        reg = cf.get(r.get('channel_id') or '') or {}
        cstate_row = nstate or ('confirmed' if named else (
            'platform_only' if (reg.get('app_only') and reg.get('platform')) else 'not_published'))
        bcs.append({
            'role': role, 'platform': None, 'channel': r.get('channel'),
            'channel_id': r.get('channel_id'), 'channel_kind': None,
            'broadcast_scope': None, 'region': None,
            'commentator_ar': named,
            'commentator_state': cstate_row,
            'commentator_sources': None,
            'source_label': r.get('channel_id_source'), 'read_evidence': None,
            'access': r.get('access'),
            'access_evidence': r.get('access_evidence'), 'satellite_layer': 'row',
            'frequencies': freqs, 'only_in_satellite_layer': True})

    src = 'channels_lane' if pairs else ('satellite_lane' if srows else 'centre_only')
    if not pairs and not srows and row.get('channel_ar'):
        named, nstate = name_or_state(row.get('commentator_ar'))
        bcs.append({
            'role': 'platform', 'platform': None, 'channel': row.get('channel_ar'),
            'channel_id': None, 'channel_kind': None, 'broadcast_scope': row.get('broadcast_scope'),
            'region': None, 'commentator_ar': named,
            'commentator_state': nstate or ('confirmed' if named else 'not_published'),
            'commentator_sources': None, 'access': None, 'source_label': 'match_center.json',
            'read_evidence': 'no_read_marker',
            'access_evidence': 'centre row only: no row in the channel lane and none in the satellite lane',
            'satellite_layer': 'no_row_in_layer', 'frequencies': []})
        src = 'centre_only'

    # The channel lane carries a row-level commentator_ar beside the pairs, and the centre renders it.
    # Where no pair names a commentator, the row field is the only value there is; dropping it made the
    # table disagree with the served centre on seven fixtures.
    if m:
        row_comm, row_comm_state = name_or_state(m.get('commentator_ar'))
        if row_comm and bcs and not any(b.get('commentator_ar') for b in bcs):
            bcs[0]['commentator_ar'] = row_comm
            bcs[0]['commentator_state'] = 'confirmed'
            bcs[0]['commentator_sources'] = ['match_channels.json row field commentator_ar']

    # The served centre takes a channel or a commentator from the live lane when the channel lane is
    # silent (build_match_center.py:517). The table previews the card, so it reads the same second source
    # and records which lane supplied the value. Rule written down here once, on purpose.
    lv = live_by_key.get(ck) or live_by_key.get(key)
    if lv:
        lv_ch, _ = name_or_state(lv.get('channel_ar'))
        lv_co, _ = name_or_state(lv.get('commentator_ar'))
        if lv_ch and nk(lv_ch) in GENERIC:
            lv_ch = None
        if not bcs and (lv_ch or lv_co):
            bcs.append({
                'role': 'platform', 'platform': None, 'channel': lv_ch, 'channel_id': None,
                'channel_lane_id': None, 'channel_kind': None, 'broadcast_scope': None, 'region': None,
                'commentator_ar': lv_co,
                'commentator_state': 'confirmed' if lv_co else 'not_published',
                'commentator_sources': ['match_live.json (served live lane)'] if lv_co else None,
                'source_label': 'match_live.json', 'read_evidence': 'live_lane',
                'access': None, 'access_evidence': 'match_live.json row: the live lane names it, the channel lane does not',
                'satellite_layer': None, 'frequencies': [], 'live_lane': True})
        elif bcs and lv_co and not any(b.get('commentator_ar') for b in bcs):
            bcs[0]['commentator_ar'] = lv_co
            bcs[0]['commentator_state'] = 'confirmed'
            bcs[0]['commentator_sources'] = ['match_live.json (served live lane)']
            bcs[0]['live_lane_commentator'] = True

    # ---------------- broadcaster family is a state, not a value ----------------
    # A source that names the broadcaster family («بي إن سبورت») has not named a channel. Owner rule
    # 2026-12-07: the family is a state, never a value, so a family name can never render on a card
    # next to a specific channel row. It is kept as a lead with its source and never becomes a row.
    family_leads = []
    if bcs:
        _keep = []
        for b in bcs:
            if nk(b.get('channel') or '') in GENERIC:
                family_leads.append({
                    'family': b.get('channel'), 'channel_id': b.get('channel_id'),
                    'source_label': b.get('source_label'),
                    'commentator_ar': b.get('commentator_ar'),
                    'note': ('the source names the broadcaster family, not a channel: recorded as a lead, '
                             'never rendered')})
            else:
                _keep.append(b)
        bcs = _keep

    # family_only constrains the channel, not the commentator. A commentator is a fact
    # about the match, so a named one is shown even when the only channel claim was a broadcaster family.
    if not bcs:
        _fam_co = next((x.get('commentator_ar') for x in family_leads if x.get('commentator_ar')), None)
        if _fam_co:
            bcs.append({
                'role': 'commentator_only', 'platform': None, 'channel': None, 'channel_id': None,
                'channel_lane_id': None, 'channel_kind': None, 'broadcast_scope': None, 'region': None,
                'commentator_ar': _fam_co, 'commentator_state': 'confirmed',
                'commentator_sources': sorted({str(x.get('source_label')) for x in family_leads
                                               if x.get('source_label')}),
                'source_label': 'family_only row', 'read_evidence': 'no_read_marker',
                'access': None,
                'access_evidence': 'no channel: the only channel claim was a broadcaster family',
                'satellite_layer': None, 'frequencies': [], 'family_only_commentator': True})

    # The served centre takes a channel's Arabic name from the registry on every build (repo f9bc843), so
    # the same channel_id reads «بي إن سبورت 1» there and «beIN SPORTS 1» here. One row, two spellings: the
    # card is built from one of them. This table shows the registry name for the same id, and keeps the
    # lane's own listing label beside it so nothing upstream is lost.
    for b in bcs:
        reg_name = (cf.get(b.get('channel_id') or '') or {}).get('channel_ar')
        if reg_name and reg_name != b.get('channel'):
            b['channel_listing_label'] = b.get('channel')
            b['channel'] = reg_name

    # A platform label and an alternative channel reach the screen too, so they get the same treatment as the
    # channel: an Arabic name for display, the lane's own string kept beside it as provenance.
    for b in bcs:
        alt_id = b.get('alternative_channel_id')
        alt_ar = (cf.get(alt_id) or {}).get('channel_ar') if alt_id else None
        if alt_ar and alt_ar != b.get('alternative_channel'):
            b['alternative_channel_listing_label'] = b.get('alternative_channel')
            b['alternative_channel'] = alt_ar
        plat = b.get('platform')
        if plat:
            b['platform_ar'] = PLATFORM_AR.get(plat, plat)
            if plat not in PLATFORM_AR:
                PLATFORM_AR_MISSING.add(plat)
    for lead in family_leads:
        fam = lead.get('family') or ''
        if fam:
            lead['family_ar'] = PLATFORM_AR.get(fam, fam)
            if fam not in PLATFORM_AR and not re.search('[\u0621-\u064a]', fam):
                PLATFORM_AR_MISSING.add(fam)

    # ---------------- duplicate gate ----------------
    def regname(b):
        c = cf.get(b.get('channel_id') or '')
        if c:
            return nk(c.get('channel_ar') or '')
        return nk(b.get('channel') or '')

    def score(b):
        return (len(b['frequencies']), bool(b['commentator_ar']),
                1 if b.get('channel_kind') == 'tv' else 0,
                len((cf.get(b.get('channel_id') or '') or {}).get('satellites') or []),
                1 if b.get('satellite_layer') == 'row' else 0,
                1 if b.get('channel_id') else 0)

    rendered = [b for b in bcs if b.get('channel')]
    rest = [b for b in bcs if not b.get('channel')]
    groups = collections.OrderedDict()
    for b in rendered:
        cid = b.get('channel_id')
        groups.setdefault(('id', cid) if cid else ('name', nk(b.get('channel'))), []).append(b)

    kept = []
    for gk, rows in groups.items():
        rows.sort(key=score, reverse=True)
        keep = rows[0]
        if len(rows) > 1:
            dropped = []
            for r in rows[1:]:
                dropped.append({'channel': r.get('channel'), 'channel_id': r.get('channel_id'),
                                'source_label': r.get('source_label'),
                                'channel_kind': r.get('channel_kind'),
                                'frequencies': len(r['frequencies'])})
                have = {(f['frequency_mhz'], f['polarity'], f['channel_id']) for f in keep['frequencies']}
                for f in r['frequencies']:
                    kk = (f['frequency_mhz'], f['polarity'], f['channel_id'])
                    if kk not in have:
                        keep['frequencies'].append(f)
                        have.add(kk)
                if r.get('commentator_ar') and not keep.get('commentator_ar'):
                    keep['commentator_ar'] = r['commentator_ar']
                    keep['commentator_state'] = 'confirmed'
                    keep['commentator_sources'] = r.get('commentator_sources')
            keep['deduped_from'] = dropped
            gate_dups.append({
                'class': 'same_channel_twice',
                'match_key': key, 'date': row.get('date'),
                'home_ar': row.get('home_ar'), 'away_ar': row.get('away_ar'),
                'channel_id': gk[1] if gk[0] == 'id' else None,
                'kept': {'channel': keep.get('channel'), 'channel_id': keep.get('channel_id'),
                         'source_label': keep.get('source_label'),
                         'frequencies': len(keep['frequencies'])},
                'dropped': dropped})
        kept.append(keep)

    names = {id(b): regname(b) for b in kept}

    # two rows whose registry name is the same channel but whose ids differ: a hard duplicate
    byreg = collections.defaultdict(set)
    for b in kept:
        byreg[names[id(b)]].add(b.get('channel_id'))
    for nm, ids in byreg.items():
        if len(ids) > 1:
            gate_dups.append({
                'class': 'same_registry_name_two_ids',
                'match_key': key, 'date': row.get('date'),
                'home_ar': row.get('home_ar'), 'away_ar': row.get('away_ar'),
                'registry_name': nm, 'channel_ids': sorted(str(x) for x in ids),
                'rows': [{'channel': b.get('channel'), 'channel_id': b.get('channel_id')}
                         for b in kept if names[id(b)] == nm]})

    final = []
    for b in kept:
        c = cf.get(b.get('channel_id') or '')
        generic = ((bool(c) and not (c.get('satellites') or []) and not c.get('platform'))
                   or (not c and not b.get('channel_id') and not b.get('platform')))
        nm = names[id(b)]
        if generic and any(id(o) != id(b) and names[id(o)] != nm and names[id(o)].startswith(nm)
                           for o in kept):
            gate_fallbacks.append({
                'class': 'generic_fallback_next_to_specific',
                'match_key': key, 'date': row.get('date'),
                'home_ar': row.get('home_ar'), 'away_ar': row.get('away_ar'),
                'refused': {'channel': b.get('channel'), 'channel_id': b.get('channel_id'),
                            'source_label': b.get('source_label')},
                'specific_rows': [{'channel': o.get('channel'), 'channel_id': o.get('channel_id')}
                                  for o in kept if names[id(o)].startswith(nm) and names[id(o)] != nm]})
            continue
        final.append(b)
    bcs = final + rest

    for b in bcs:
        b['frequency_state'] = bc_freq_state(b)
        fstate[b['frequency_state']] += 1
        if b['role'] == 'unresolved_channel_name':
            b['channel_state'] = 'channel_number_unpublished'
        elif b.get('channel'):
            b['channel_state'] = 'present'
        else:
            b['channel_state'] = 'no_channel'

    plats = [b for b in bcs if b['role'] == 'platform' and b.get('channel')]
    has_chan = bool(plats)
    named_any = any(b['commentator_state'] == 'confirmed' for b in bcs)
    if named_any:
        row_c = 'confirmed'
    elif not has_chan:
        row_c = 'no_channel'
    elif all(b['commentator_state'] == 'platform_only' for b in plats):
        row_c = 'platform_only'
    elif any(b['commentator_state'] == 'unread' for b in plats) and not any(
            b['commentator_state'] == 'not_published' for b in plats):
        row_c = 'unread'
    else:
        row_c = 'not_published'
    cstate[row_c] += 1

    if has_chan:
        row_ch = 'present'
    elif family_leads:
        row_ch = 'family_only'
    elif not pairs and not srows:
        row_ch = 'no_channel_not_read'
    else:
        row_ch = 'no_channel_read'

    fstates = [b['frequency_state'] for b in plats]
    if 'verified' in fstates:
        row_f = 'verified'
    elif 'verified_single_source' in fstates:
        row_f = 'verified_single_source'
    elif 'single_source_line' in fstates:
        row_f = 'single_source_line'
    elif 'unrecognised_line_status' in fstates:
        row_f = 'unrecognised_line_status'
    elif not has_chan:
        row_f = 'no_channel'
    elif all(x == 'app_only' for x in fstates):
        row_f = 'app_only'
    elif 'not_in_satellite_layer' in fstates:
        row_f = 'not_in_satellite_layer'
    elif 'channel_number_unpublished' in fstates:
        row_f = 'channel_number_unpublished'
    else:
        row_f = 'no_registry_line'

    if any(b.get('channel_kind') == 'app' and b['frequencies'] for b in bcs):
        flags['app_kind_with_frequency'] += 1
    if any(b.get('satellite_layer') == 'no_row_in_layer' for b in plats):
        flags['channel_missing_from_satellite_layer'] += 1
    if any(b.get('deduped_from') for b in bcs):
        flags['duplicate_rows_refused'] += 1
    if any(b['commentator_state'] == 'platform_only' for b in plats):
        flags['platform_only_feed'] += 1

    freq_ok = row_f in FREQ_OK
    n = sum([has_chan, named_any, freq_ok])
    label = {3: 'all_three', 2: 'two', 1: 'one', 0: 'none'}[n]
    cov[label] += 1
    if label == 'all_three' and row_f != 'verified':
        cov['all_three_on_a_single_source_line'] += 1

    ko = row.get('kickoff_utc')
    # A fixture with no announced kickoff is a named state upstream (match_center carries
    # kickoff_time_unknown), never a blank: the card renders «الوقت لم يعلن» from this field.
    kick_state = 'not_announced' if (row.get('kickoff_time_unknown') or not ko) else 'announced'
    cairo = None
    if ko:
        dt = datetime.datetime.fromisoformat(ko.replace('Z', '+00:00'))
        cairo = (dt + datetime.timedelta(hours=2)).strftime('%Y-%m-%d %H:%M')

    out.append({
        'match_key': key, 'channel_key': ck, 'key_resolved_by': how,
        'alias_keys': (row.get('legacy_keys') or [])[:6],
        'date': row.get('date'), 'kickoff_cairo': cairo, 'kickoff_utc': ko,
        'kickoff_state': kick_state,
        'competition_ar': row.get('competition_ar'),
        'competition_canonical_ar': competition_canonical(row.get('competition_ar')),
        'home_ar': row.get('home_ar'), 'away_ar': row.get('away_ar'),
        # Filled in the post-pass below, once every row exists: a competition-level fact cannot be
        # decided one row at a time. The lane's own value is kept beside it, never overwritten.
        'channel_state': None,
        'channel_state_reason': None,
        'channel_checked_at': None,
        'channel_state_upstream': ((m or {}).get('channel_state') or row.get('channel_state')),
        'channel_record_only': record_only,
        'channel_family_leads': family_leads,
        'commentator_state': row_c, 'frequency_state': row_f,
        'data_source': src, 'coverage': label,
        'states': {'channel': row_ch, 'commentator': row_c, 'frequency': row_f},
        'broadcasts': bcs})

# ---------------- channel status: four states at the row ----------------
# The lane's own vocabulary could not tell "nobody shows this match" from "nobody has
# said yet": `not_yet` was the catch-all, the documented `none` was never written, and `expected` was a guess
# about which clubs are interesting (it landed on exactly the fifteen fixtures involving Real Madrid or
# Manchester United). The four states below are derived from evidence the table already holds, and every row
# carries its reason. `expected` is gone.
try:
    _checkdoc = json.load(open(_in('data/channel_check_log.json'), encoding='utf-8'))
except Exception:
    _checkdoc = {'checks': []}
CHECK_LOG = {c['match_key']: c for c in (_checkdoc.get('checks') or []) if c.get('match_key')}

TODAY = datetime.date.today().isoformat()

# A competition we do not carry is a fact about the competition, written once and inherited by its fixtures.
# Evidence: no fixture in it carries a channel in any lane we read, and at least one of its fixtures has
# already been played - a competition whose fixtures are all still ahead is not "not carried", it is pending.
_comp = collections.defaultdict(lambda: {'fixtures': 0, 'with_channel': 0, 'past': 0})
for _r in out:
    _c = _comp[_r['competition_canonical_ar']]
    _c['fixtures'] += 1
    if any(b.get('channel') for b in _r['broadcasts']):
        _c['with_channel'] += 1
    if (_r.get('date') or '') < TODAY:
        _c['past'] += 1
NOT_CARRIED = {c: v for c, v in _comp.items() if v['with_channel'] == 0 and v['past'] > 0}


def channel_status(r):
    """announced | not_yet_published | none_available | not_checked, plus family_only, plus the reason."""
    if r.get('channel_state_upstream') == 'family_only' or r.get('channel_family_leads'):
        return 'family_only', 'family_only_no_channel', None
    if any(b.get('channel') for b in r['broadcasts']):
        return 'announced', None, None
    if r['competition_canonical_ar'] in NOT_CARRIED:
        return 'none_available', 'competition_not_carried', None
    if (r.get('date') or '') >= TODAY:
        return 'not_yet_published', None, None
    chk = CHECK_LOG.get(r['match_key'])
    if chk and chk.get('result') == 'no_broadcast':
        return 'none_available', 'source_checked_no_broadcast', chk.get('checked_at')
    return 'not_checked', None, None


for _r in out:
    _st, _reason, _at = channel_status(_r)
    _r['channel_state'] = _st
    _r['channel_state_reason'] = _reason
    _r['channel_checked_at'] = _at
    _r['states']['channel'] = _st

cstate4 = collections.Counter(r['channel_state'] for r in out)
cov_doc = {
    'schema': 1,
    'generated_at': None,  # filled from doc once the doc exists
    'rule': ('A competition is not carried in the lanes we read when none of its fixtures carries a channel '
             'and at least one of them has already been played. The fact belongs to the competition; every '
             'fixture in it inherits channel_state none_available with reason competition_not_carried. '
             'Regenerated with the table so the two cannot drift.'),
    'competitions': [{'competition_canonical_ar': c, 'fixtures': v['fixtures'],
                      'fixtures_with_a_channel': 0, 'reason': 'competition_not_carried'}
                     for c, v in sorted(NOT_CARRIED.items(), key=lambda x: -x[1]['fixtures'])],
    # The other side of the same distinction, kept in the file and not only in the code: a competition with no
    # channel on any fixture whose fixtures are all still ahead is pending, not uncarried. "Nobody carries the
    # Iraqi first division" and "nobody has announced the Iraqi first division yet" are different claims.
    'pending_competitions': [{'competition_canonical_ar': c, 'fixtures': v['fixtures'],
                              'fixtures_with_a_channel': 0, 'reason': 'coverage_not_announced_yet'}
                             for c, v in sorted(_comp.items(), key=lambda x: -x[1]['fixtures'])
                             if v['with_channel'] == 0 and v['past'] == 0],
}

# ---------------- supplement: fixtures the served fixture table does not carry ----------------
try:
    supdoc = json.load(open(_in('combined_table_supplement.json'), encoding='utf-8'))
except Exception:
    supdoc = {'fixtures': []}
sup_rows = supdoc.get('fixtures') or []
for srow in sup_rows:
    out.append({
        'match_key': srow['match_key'], 'channel_key': None, 'key_resolved_by': 'supplement',
        'alias_keys': [], 'date': srow['date'], 'kickoff_cairo': srow['kickoff_cairo'],
        'kickoff_utc': srow['kickoff_utc'],
        'kickoff_state': 'announced' if srow.get('kickoff_utc') else 'not_announced',
        'competition_ar': srow['competition_ar'],
        'competition_canonical_ar': competition_canonical(srow['competition_ar']),
        'home_ar': srow['home_ar'], 'away_ar': srow['away_ar'],
        'channel_state': None, 'commentator_state': 'no_channel', 'frequency_state': 'no_channel',
        'data_source': 'supplement', 'coverage': 'none',
        'states': {'channel': 'no_channel_not_read', 'commentator': 'no_channel', 'frequency': 'no_channel'},
        'supplement_sources': srow.get('sources'), 'broadcasts': []})
    cov['none'] += 1
    cstate['no_channel'] += 1
    res['supplement'] += 1

doc = {
    'schema': 'combined-match-table/3',
    'generated_at': datetime.datetime.now().astimezone().isoformat(timespec='seconds'),
    'one_row_per': 'every fixture in match_center.json (the app fixture list)',
    'join_rule': ('fixture identity = match_center.match_key; channel/commentator from match_channels.json '
                  'resolved match_key -> row legacy_keys -> channel-layer alias; frequency from '
                  'match_satellite_verified.json matched per broadcast on channel identity; every frequency '
                  're-checked against a recorded transponder line in channels_frequencies.json '
                  '(satellite, position, frequency, polarity, symbol rate, FEC, recorded sources).'),
    'no_blank_rule': ('every field that can be unknown carries a state string. An empty string, a null and the '
                      'word غير معروف are never the only way to say "we do not know".'),
    'gate': {
        'rule': ('one row per match per channel_id. The specific entry wins; a generic entry is only a fallback. '
                 'A duplicate is refused, not displayed, and named here with the match and both rows.'),
        'status': 'fail' if (gate_dups or gate_fallbacks) else 'pass',
        'duplicate_groups_refused': len(gate_dups),
        'generic_fallbacks_refused': len(gate_fallbacks),
        'failures': gate_dups + gate_fallbacks},
    'states': {
        'commentator': {
            'confirmed': 'a source names a commentator; commentator_sources lists them',
            'not_published': 'the channel lane has a row for this fixture and none of its sources names one',
            'platform_only': 'the channel is a streaming platform with no commentary announcement to read',
            'not_listed': 'the listing printed a state where a name belongs (غير مدرج), so the name is absent and the state is recorded instead',
            'unread': 'no channel-lane row exists for this fixture, so nothing was read for it',
            'no_channel': 'no channel is published, so there is nothing to announce'},
        'frequency': {
            'verified': 'at least one recorded transponder line with 2+ sources',
            'verified_single_source': 'a recorded transponder line with exactly 1 source',
            'single_source_line': 'the registry line itself is status single_source',
            'app_only': 'the platform has no satellite feed by design',
            'no_registry_line': 'a tv channel with no line in the registry',
            'not_in_satellite_layer': 'the channel lane names it and the satellite layer has no row for it',
            'channel_number_unpublished': 'a channel named without its number, so no transponder can be looked up',
            'no_channel': 'no channel published'},
        'channel': {
            'announced': 'a source names a channel for this fixture',
            'not_yet_published': 'nobody has announced coverage yet and the fixture has not started',
            'none_available': 'no channel is available for this fixture; channel_state_reason says whether the competition is not carried at all or the page was read and had none',
            'not_checked': 'nobody has looked at this fixture yet, so nothing is known either way',
            'family_only': 'a source names the broadcaster family and no channel, so no channel renders and the family is kept as a lead; it constrains the channel only, so a commentator named alongside it is still shown'}},
    'channel_state_reasons': {
        'competition_not_carried': 'no fixture in this competition carries a channel in any lane we read, and at least one of its fixtures has been played. Written once per competition in data/competition_coverage.json; every fixture in it inherits none_available',
        'source_checked_no_broadcast': 'the page was read for this fixture and carried no channel. channel_checked_at is when it was read; an empty row that has been checked is not the same as an empty row that has not',
        'family_only_no_channel': 'the only coverage claim was a broadcaster family, not a channel'},
    'channel_state_upstream': "the channel lane's own value (announced | not_yet | expected), kept verbatim beside the four states so nothing upstream is lost. expected is never a state of this table: it was a guess about which clubs are interesting, and it landed on exactly the fifteen fixtures involving Real Madrid or Manchester United",
    'sources': {
        'fixtures': 'match_center.json @ %s' % cen.get('updated_at'),
        'channels': 'match_channels.json @ %s' % mcdoc.get('updated_at'),
        'live': 'match_live.json @ %s' % livedoc.get('updated_at'),
        'satellite': 'match_satellite_verified.json @ %s' % msvdoc.get('generated_at'),
        'frequencies': 'channels_frequencies.json @ %s' % cfdoc.get('updated_at')},
    'supplement': {'count': len(sup_rows),
                   'rule': ('fixtures absent from match_center.json but listed by two live sources, '
                            'added so the card exists. No channel is claimed: no page names one for the fixture.'),
                   'fixtures': [{'match_key': x['match_key'], 'home_ar': x['home_ar'], 'away_ar': x['away_ar'],
                                 'kickoff_cairo': x['kickoff_cairo'], 'sources': x.get('sources')} for x in sup_rows]},
    'resolution_counts': dict(res),
    'coverage_counts': dict(cov),
    'commentator_state_counts': dict(cstate),
    'channel_state_counts': dict(cstate4),
    'frequency_state_counts': dict(fstate),
    'flags': dict(flags, platform_ar_missing=sorted(PLATFORM_AR_MISSING)),
    'matches': out}

json.dump(doc, open(_out('combined_match_table.json'), 'w', encoding='utf-8'),
          ensure_ascii=False, indent=1)

# ---------------- family_only rows, in the repo so the centre build can apply the judgement ----------------
fam_rows = [m for m in out if m['states']['channel'] == 'family_only']
fam_doc = {
    'schema': 'family-only-rows/1',
    'generated_at': datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=2))).isoformat(timespec='seconds'),
    'source_table': 'combined_match_table.json - same run, same keys, regenerated with it so the two cannot drift',
    'rule': ('A source names the broadcaster family and no channel (owner rule 2026-12-07). family_only constrains '
             'the channel only: the card renders no channel for these rows, and a commentator named alongside the '
             'family is still shown, because a commentator is a fact about the match and not about the channel. The '
             'family stays as a lead with the source that named it, so a later source that names a real channel '
             'promotes the row without anyone re-reading the fixture, and a card that later wants «على قنوات بي إن '
             'سبورت» has the data without re-deriving it. The family is never written into channel_ar.'),
    'count': len(fam_rows),
    'rows': [{'match_key': m['match_key'], 'date': m['date'], 'kickoff_cairo': m['kickoff_cairo'],
              'competition_ar': m['competition_ar'], 'home_ar': m['home_ar'], 'away_ar': m['away_ar'],
              'channel_state': 'family_only',
              'family_lead': m.get('channel_family_leads') or [],
              'evidence': sorted({str(x.get('source_label')) for x in (m.get('channel_family_leads') or [])})}
             for m in fam_rows]}
def _write_if_changed(path, doc):
    # The repo copy is a committed file: rewrite it only when the rows or the rule change, so a
    # regenerated timestamp cannot leave the tree dirty on every cycle.
    try:
        old = json.load(open(path, encoding='utf-8'))
        # Compare the whole document except its stamp. Keying on 'rows' alone silently skipped the
        # competition file, which has no rows field, so a regenerated list never reached the repo.
        if ({k: v for k, v in old.items() if k != 'generated_at'}
                == {k: v for k, v in doc.items() if k != 'generated_at'}):
            return
    except Exception:
        pass
    try:
        json.dump(doc, open(path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    except Exception as _e:
        print('family_only write failed for %s: %s' % (path, _e))


_write_if_changed(_out('family_only_rows.json'), fam_doc)

# ---------------- the competitions we do not carry, written once each ----------------
cov_doc['generated_at'] = doc['generated_at']
# A repo data file, written where it is read from, not where the table goes: it is the competition-level
# record the builder itself consumes next run, and it belongs beside channel_check_log.json.
_write_if_changed(_in('data/competition_coverage.json'), cov_doc)
print('competitions not carried: %d (fixtures inheriting none_available: %d)'
      % (len(NOT_CARRIED), sum(v['fixtures'] for v in NOT_CARRIED.values())))
_write_if_changed(os.path.join(ROOT, 'data', 'family_only_rows.json'), fam_doc)
print('family_only rows: %d' % len(fam_rows))
print(json.dumps({'resolution': dict(res), 'coverage': dict(cov), 'channel_state': dict(cstate4),
                  'commentator': dict(cstate), 'broadcast_frequency': dict(fstate),
                  'flags': dict(flags),
                  'gate': {'status': doc['gate']['status'],
                           'duplicates': len(gate_dups),
                           'fallbacks': len(gate_fallbacks)}}, indent=1, ensure_ascii=False))
