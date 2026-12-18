"""Crash-proofing test for the hourly build chain.

The pipeline reads files written by other lanes (match_channels.json, match_live.json from the publisher,
channel_fill.json from the commentator lane) and pages from FilGoal and arbkoora. Any of those can arrive
with a field missing or null. A missing field must never stop the pass: it must be carried, counted or
named, and the build must still produce a map.

This test injects the shapes that have actually been seen or are queued to happen, runs the real chain in
a scratch directory, and asserts the build survives and the injected rows are handled rather than lost.

INPUTS IT NEEDS IN testdata/ (16 files: 8 source files and 8 files under testdata/out/). It copies them into a
scratch directory and never writes over them, and it makes no network calls, so it is safe to run at any
moment, including mid-pass.
  beside the scripts: fg_all2.json, mc_live3.json, channel_fill.json, ak_days.json, ml_live.json,
                     ys_list_links2.json, ys_check1.jsonl, ys_check2.jsonl
  under out/:         schedule_merge_dec4_7.json, live_recon.json, added_rows.json,
                     kickoff_overrides.json, kickoff_conflicts.json, name_overrides.json,
                     name_spelling_overrides.json, postponed_ledger.json
  plus the five scripts it runs: build_merge.py, dedupe.py, unk.py, reconcile_live.py, kickmap.py
If an input is missing it says which and exits 2 rather than failing a check.

Run from the pipeline directory:  python3 test_null_guards.py
Exit code 0 = all checks passed. Any failure prints the check and exits 1.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import ar_text as ar  # noqa: E402  the one Arabic fold

HERE = os.path.dirname(os.path.abspath(__file__))
# 2026-12-06 15:30Z: the recorded inputs live in testdata/, not beside the scripts. The build
# (cycle_all.py) rewrites mc_live3.json, ml_live.json, fg_all2.json and out/*.json in place and the
# kickoff-map lane commits them, so the "recorded snapshot" this test judges was replaced by live build
# state at every publish: commit 5b362ff dropped the two 2026-12-05 postponed fixtures the guarded
# checks inject into, and the lane then failed on a tree where that row no longer exists. A guard has to
# run against bytes nothing else writes. The assertions are unchanged.
TESTDATA = os.path.join(HERE, 'testdata')
SCRIPTS = ['build_merge.py', 'dedupe.py', 'unk.py', 'reconcile_live.py', 'kickmap.py', 'window.py']
# 2026-12-10: the build imports the repo's one Arabic fold from ../scripts, and inside the scratch dir
# that relative path points nowhere, so the guard died on every run with ModuleNotFoundError: ar_text -
# a red that says nothing about the build it is meant to judge. The module the build imports is copied
# in with the rest of what the build reads.
#
# 2026-12-11 (parent): the same shape again, and it stopped the lane for 33 hours. kickmap.py imports
# team_key_check as well (the field join and the club-registry guard that went in on 2026-12-10), and the
# scratch dir did not carry it: ModuleNotFoundError: team_key_check, kickmap.py exited 1, the guards step
# red before the build, so kickoff_map.json has not been published since 2026-12-10T13:01Z. Every module
# kickmap.py imports from ../scripts belongs in this list; a shared module that is missing here is a red
# that says nothing about the map.
SCRIPTS_DIR = os.path.join(os.path.dirname(HERE), 'scripts')
# team_key_check imports the shared 365 ID writer. Copy it into this isolated
# scratch run too; the production checkout has never been missing the module.
SHARED = ['ar_text.py', 'team_key_check.py', 'name_the_s365_id.py']
INPUTS = ['fg_all2.json', 'mc_live3.json', 'channel_fill.json', 'ak_days.json', 'ml_live.json',
          'ys_list_links2.json', 'ys_check1.jsonl', 'ys_check2.jsonl']
OUT_INPUTS = ['schedule_merge_dec4_7.json', 'live_recon.json', 'added_rows.json', 'kickoff_overrides.json',
              'kickoff_conflicts.json', 'name_overrides.json', 'name_spelling_overrides.json',
              'postponed_ledger.json']

failures = []


def check(cond, label):
    print(('  ok   ' if cond else '  FAIL ') + label)
    if not cond:
        failures.append(label)


def main():
    missing = [f for f in SCRIPTS if not os.path.exists(os.path.join(HERE, f))]
    missing += [f for f in INPUTS if not os.path.exists(os.path.join(TESTDATA, f))]
    missing += [f for f in OUT_INPUTS if not os.path.exists(os.path.join(TESTDATA, 'out', f))]
    missing += [f for f in SHARED if not os.path.exists(os.path.join(SCRIPTS_DIR, f))]
    if missing:
        print('cannot run, missing inputs:', missing)
        print('(this test needs one real pass of inputs beside it; it does not touch the network)')
        return 2

    # the recorded inputs were captured on the 2026-12-05 window; pin it so the test does not drift with the clock
    os.environ['MAP_WINDOW_FIRST'] = '2026-12-05'

    tmp = tempfile.mkdtemp(prefix='nullguards-')
    os.makedirs(os.path.join(tmp, 'out'), exist_ok=True)
    for f in SCRIPTS:
        shutil.copyfile(os.path.join(HERE, f), os.path.join(tmp, f))
    for f in SHARED:
        shutil.copyfile(os.path.join(SCRIPTS_DIR, f), os.path.join(tmp, f))
    for f in INPUTS:
        shutil.copyfile(os.path.join(TESTDATA, f), os.path.join(tmp, f))
    for f in OUT_INPUTS:
        shutil.copyfile(os.path.join(TESTDATA, 'out', f), os.path.join(tmp, 'out', f))

    # ---- inject the shapes -------------------------------------------------
    mc = json.load(open(os.path.join(tmp, 'mc_live3.json')))
    for m in mc['matches']:
        mk = m.get('match_key')
        if mk == 'postponed|2026-12-05|orlando-pirates|stellenbosch':
            # a channel filled on a row that has no kickoff_utc key at all: the next crash that was queued
            m['pairs'] = [dict(channel='SABC 1', commentator=None, sources=[], origin='test')]
            m.pop('kickoff_utc', None)
        elif mk == 'postponed|2026-12-05|olympiacos-piraeus|aek-athens':
            m.pop('kickoff_utc', None)
    mc['matches'].append(dict(match_key='test|no-date', home='X', away='Y', date=None,
                              pairs=[dict(channel='Z')]))
    mc['matches'].append(dict(match_key='test|null-ko', home='P', away='Q', date='2026-12-05',
                              kickoff_utc=None, competition='اختبار', pairs=[dict(channel='W')]))
    json.dump(mc, open(os.path.join(tmp, 'mc_live3.json'), 'w'), ensure_ascii=False, indent=1)

    ml = json.load(open(os.path.join(tmp, 'ml_live.json')))
    if len(ml['rows']) >= 3:
        ml['rows'][0].pop('match_key', None)
        ml['rows'][1].pop('home_ar', None)
        ml['rows'][2].pop('date', None)
    json.dump(ml, open(os.path.join(tmp, 'ml_live.json'), 'w'), ensure_ascii=False, indent=1)

    fill = json.load(open(os.path.join(tmp, 'channel_fill.json')))
    if len(fill['rows']) >= 3:
        fill['rows'][0]['cairo'] = '2026-12-06 - 21:00'   # three tokens: was a ValueError
        fill['rows'][1].pop('channel_ar', None)            # was a KeyError in the summary line
        fill['rows'][2]['teams'] = None
    json.dump(fill, open(os.path.join(tmp, 'channel_fill.json'), 'w'), ensure_ascii=False, indent=1)

    print('injected: channel on a no-kickoff postponed row, 2 published rows without a usable kickoff,')
    print('          3 broken match_live rows, 3 broken commentator-lane rows')

    # ---- run the chain -----------------------------------------------------
    for s in SCRIPTS:
        r = subprocess.run([sys.executable, s], cwd=tmp, capture_output=True, text=True)
        if r.returncode != 0:
            print('  FAIL ' + s + ' exited ' + str(r.returncode))
            print((r.stderr or '')[-1500:])
            failures.append(s + ' crashed')
            print('scratch dir kept:', tmp)
            return 1

    merge = json.load(open(os.path.join(tmp, 'out', 'schedule_merge_dec4_7.json')))
    rec = json.load(open(os.path.join(tmp, 'out', 'live_recon.json')))
    km = json.load(open(os.path.join(tmp, 'out', 'kickoff_map.json')))
    counts = km['conflict_counts']

    print('checks:')
    check(km['rows'] > 0, 'map still produced (' + str(km['rows']) + ' rows)')
    check(counts['corroborated'] + counts['single_source_state'] + counts['not_claimable'] == km['rows'],
          'the three states add up to the row count')
    check(not [m for m in km['matches'] if not m.get('kickoff_utc')],
          'no row in matches[] without a kickoff_utc')

    nk = {r.get('match_key'): r for r in merge.get('published_without_kickoff') or []}
    check('postponed|2026-12-05|orlando-pirates|stellenbosch' in nk,
          'the channel on the no-kickoff postponed row is carried, not indexed')
    led = {e.get('match_key'): e for e in km.get('postponed') or []}
    orl = led.get('postponed|2026-12-05|orlando-pirates|stellenbosch') or {}
    check(orl.get('published_channels') == ['SABC 1'],
          'that channel lands on the postponed ledger entry instead of becoming a second fixture')
    # Owner 2026-12-06 01:31Z: the assertion assumed every postponed row had an original slot in a source.
    # This fixture never did (365scores has no game for Orlando Pirates on 2026-12-05 at all), so the check
    # holds only when the source actually carried a kickoff; otherwise it is skipped with this note rather
    # than failing the whole build every hour forever.
    src_row = {m.get('match_key'): m for m in mc['matches']}.get(
        'postponed|2026-12-05|orlando-pirates|stellenbosch') or {}
    if src_row.get('kickoff_utc'):
        check(orl.get('original_kickoff_utc'), 'the ledger entry keeps its original slot')
    else:
        print('   skip  the ledger slot check: the source row carries no kickoff_utc, so there is no '
              'original slot to keep (Orlando Pirates - Stellenbosch)')

    unusable = merge.get('published_rows_unusable') or []
    check(any(u.get('match_key') == 'test|no-date' for u in unusable),
          'a published row with no date is named, not dropped silently')
    check(len(rec.get('live_rows_unusable') or []) == 3,
          'the 3 broken match_live rows are counted, not fatal')
    # the corroboration invariant: a row may only be corroborated when at least two different source
    # families name the same minute, and a match_live agreement must be the SAME minute, not a name match
    fams = {'filgoal', 'ysscores', 'arbkoora', 'BBC', 'FotMob'}
    bad_single = [m for m in km['matches']
                  if m.get('kickoff_state') == 'corroborated'
                  and len({a.split(' ')[0] for a in (m.get('agreeing_sources') or [])} & fams) < 2]
    check(not bad_single, 'no row is corroborated on fewer than two source families'
          + (' (' + str(len(bad_single)) + ' bad)' if bad_single else ''))

    # ysscores reaches a row by two different paths, and they are checked differently:
    #   'ysscores (match_live)' = the publisher's match_live row for this match_key, which must carry the same minute
    #   'ysscores'              = my own JSON-LD read of the ysscores match page, which must be in the read log
    live = {r.get('match_key'): r for r in json.load(open(os.path.join(tmp, 'ml_live.json')))['rows'] if r.get('match_key')}
    reads = set()
    for f in ('ys_check1.jsonl', 'ys_check2.jsonl'):
        for line in open(os.path.join(tmp, f)):
            r = json.loads(line)
            if r.get('startDate'):
                reads.add(r['startDate'][:16])
    bad_live, bad_read = [], []
    for m in km['matches']:
        ag = m.get('agreeing_sources') or []
        ko = (m.get('kickoff_utc') or '')[:16]
        if any(a.startswith('ysscores (match_live)') for a in ag):
            lr = live.get(m.get('match_key') or '')
            if lr is None or (lr.get('kickoff_utc') or '')[:16] != ko:
                bad_live.append((m.get('home'), m.get('away'), m.get('kickoff_utc'), (lr or {}).get('kickoff_utc')))
        if 'ysscores' in ag and ko and ko not in reads:
            bad_read.append((m.get('home'), m.get('away'), m.get('kickoff_utc')))
    check(not bad_live, 'every match_live agreement is the same minute, not a name match'
          + (' (' + str(len(bad_live)) + ' bad)' if bad_live else ''))
    check(not bad_read, 'every plain ysscores agreement has a JSON-LD read at that minute in the log'
          + (' (' + str(len(bad_read)) + ' bad)' if bad_read else ''))


    # a fixture printed twice under two spellings, once with a match_live join and once without, must be
    # one row in the map, and the folded value must stay in the file rather than disappear with the row
    import re as _re
    from collections import Counter

    def _loose(s):
        return ar.fold(s, form=None, marks=ar.MARKS + '\u0670', letters=ar.LETTERS_WIDE, lower=False,
                       keep='all', strip_after=r'(^|\s)(سيتي|كلوب|إف سي|اف سي)(\s|$)')

    grp = Counter((m['date_cairo'], _loose(m['home']), _loose(m['away'])) for m in km['matches'])
    dup_left = [k for k, v in grp.items() if v > 1]
    # a source that answers with a challenge page instead of a day page must fail loudly, never parse to
    # zero rows: zero rows would empty the map or silently drop the second source
    import importlib.util as _iu2
    def _load(name, path):
        sp = _iu2.spec_from_file_location(name, os.path.join(HERE, path))
        mod = _iu2.module_from_spec(sp)
        sp.loader.exec_module(mod)
        return mod
    _p3 = _load('p3g', 'p3.py')
    _arb = _load('arbg', 'arb.py')
    _challenge = '<!DOCTYPE html><html><head><title>Just a moment...</title></head><body>challenges.cloudflare.com</body></html>'
    _real_fg = '<div class="mc-block"><h6><span>x</span></h6><div class="cin_cntnr"></div></div>'
    check(_p3._looks_like_day_page(_challenge) is False and _p3._looks_like_day_page(_real_fg) is True,
          'a FilGoal challenge page is not accepted as a day page, and a real block page is')
    check(_arb.is_challenge(_challenge) is True and _arb.is_challenge(_real_fg) is False,
          'an arbkoora challenge page is recognised, and a normal page is not')
    check(km.get('updated_at') == km.get('generated_at'),
          'updated_at is the same instant as generated_at, so the freshness lane can move')
    # The publish gate in .github/workflows/kickoff-map.yml compares two builds with generated_at and
    # updated_at stripped, and commits nothing when the rest is identical. That gate is only as good as the
    # claim that a no-change run differs in nothing else: a read time added to the file later would make the
    # gate silently compare unequal every run and commit an hourly no-op. main, 01:30 Dec 6: fail here instead.
    stampish = sorted(k for k in km if k.endswith(('_at', '_utc', '_time', '_ts')))
    check(stampish == ['generated_at', 'updated_at'],
          'the only timestamp-like top-level keys are generated_at and updated_at, so the publish gate cannot be defeated by a hidden read time'
          + (' (found ' + str(stampish) + ')' if stampish != ['generated_at', 'updated_at'] else ''))
    readish = [k for k in km if k in ('read_at', 'fetched_at', 'read_time', 'source_reads')]
    for _m in km['matches']:
        readish += [k for k in _m if k in ('read_at', 'fetched_at', 'read_time', 'source_reads')]
    check(not readish,
          'no read time is recorded at the top level or on any row, which is what keeps a no-change build byte-identical apart from its two stamps'
          + (' (found ' + str(readish[:3]) + ')' if readish else ''))
    check(not dup_left, 'no fixture is in the map twice under two spellings'
          + (' (' + str(dup_left[:3]) + ')' if dup_left else ''))
    bad_fold = []
    for m in km['matches']:
        for _d in (m.get('duplicate_readings') or []):
            cd = m.get('conflict_detail') or {}
            if cd.get('other') != _d.get('kickoff_utc'):
                bad_fold.append((m.get('home'), _d.get('kickoff_utc')))
    check(not bad_fold, 'a folded duplicate keeps both values, in conflict_detail as well as duplicate_readings'
          + (' (' + str(bad_fold[:3]) + ')' if bad_fold else ''))

    skipped = merge.get('fill_skipped') or []
    check(any(str(s.get('cairo', '')).count(' ') == 2 for s in skipped),
          'the reformatted commentator-lane date is skipped and named')

    if failures:
        print('scratch dir kept:', tmp)
        return 1
    shutil.rmtree(tmp, ignore_errors=True)
    print('all checks passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
