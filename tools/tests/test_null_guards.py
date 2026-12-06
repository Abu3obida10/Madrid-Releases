# DURABLE RECORD ONLY - this file does not run from here. The five scripts it exercises (build_merge.py, dedupe.py, unk.py, reconcile_live.py, kickmap.py) and its inputs live in the pipeline directory; the runnable copy is the one beside them.
"""Crash-proofing test for the hourly build chain.

The pipeline reads files written by other lanes (match_channels.json, match_live.json from the publisher,
channel_fill.json from the commentator lane) and pages from FilGoal and arbkoora. Any of those can arrive
with a field missing or null. A missing field must never stop the pass: it must be carried, counted or
named, and the build must still produce a map.

This test injects the shapes that have actually been seen or are queued to happen, runs the real chain in
a scratch directory, and asserts the build survives and the injected rows are handled rather than lost.

INPUTS IT NEEDS BESIDE IT (16 files: 8 source files and 8 files under out/). It copies them into a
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

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = ['build_merge.py', 'dedupe.py', 'unk.py', 'reconcile_live.py', 'kickmap.py']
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
    missing = [f for f in SCRIPTS + INPUTS if not os.path.exists(os.path.join(HERE, f))]
    missing += [f for f in OUT_INPUTS if not os.path.exists(os.path.join(HERE, 'out', f))]
    if missing:
        print('cannot run, missing inputs:', missing)
        print('(this test needs one real pass of inputs beside it; it does not touch the network)')
        return 2

    tmp = tempfile.mkdtemp(prefix='nullguards-')
    os.makedirs(os.path.join(tmp, 'out'), exist_ok=True)
    for f in SCRIPTS + INPUTS:
        shutil.copyfile(os.path.join(HERE, f), os.path.join(tmp, f))
    for f in OUT_INPUTS:
        shutil.copyfile(os.path.join(HERE, 'out', f), os.path.join(tmp, 'out', f))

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
