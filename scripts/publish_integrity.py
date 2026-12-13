#!/usr/bin/env python3
"""Read every published file the worker serves, from the outside, and fail when one is damaged.

Why this exists (parent 2026-12-07 07:0xZ): at 06:54Z the pipeline published a 165-row match_center.json (407
the run before) and a match_stats.json that was not valid JSON. Both were valid commits pushed by lanes that
believed they had published what they built. Nothing looked at the served files as a whole, so the damage was
found twenty minutes later by a second lane, not by a check.

This is that check, and it is deliberately outside the lanes: it asks the worker for the list it serves, fetches
each file, parses it, counts its rows, and compares the count with the previous day. It fails on
  - a file that does not parse,
  - a file that lost more than --max-drop of its rows,
  - a file that was served yesterday and is not served now.

usage: publish_integrity.py [--base URL] [--state health/publish_integrity.json] [--max-drop 0.25] [--no-write]

Notes from the 2026-12-08 04:19Z survey (parent 2026-12-08 06:23Z). This checker reads what is served. It cannot
see why a served file stopped turning over, and three shapes were found that it will never catch on its own:

  - ys_365_crosswalk.json has a builder, scripts/build_ys_365_crosswalk.py, that no workflow runs. The file is
    still served and still parses, so this checker passes it forever while nothing in CI can rebuild it.
  - refresh-team-numbers.yml stages only match_team_numbers.json and state.json. Whatever else that lane's steps
    compute never reaches a commit: the workflow is green and the file it looks like it owns does not move.
  - frequencies.json is written outside CI (its commits are authored channels-worker), and
    refresh-channels-frequencies.yml stages channels_frequencies.json and pipeline/kingofsat_channels.json, never
    frequencies.json. The workflow runs and never touches the file it appears to own.

A file whose writer runs green and produces nothing is invisible here: the bytes are valid, so a parse and a
row-count check pass. Catching that needs each served file's age against its own cadence, which is what
madrid-centre-dispatch /watch reports per file since 2026-12-08T04:20Z.
"""
import argparse
import datetime
import hashlib
import json
import os
import sys
import time
import urllib.request
from net_url import quote_url  # a url that carries text is quoted before it reaches the network
from archived_files import ARCHIVED as ARCHIVED_FILES  # the files that have no writer a workflow runs

DEFAULT_BASE = 'https://madrid-live.mostafahassan1582000.workers.dev'
ROW_KEYS = ('matches', 'rows', 'items', 'files', 'events', 'data', 'competitions', 'teams', 'fixtures')

# The manifest's own words for a file the worker reads off the committed tree on every request. Those bytes are the
# checkout in front of us, so this lane never has to ask the worker for them.
REPO_SERVED = ('repo', 'repo-fresh', 'repo-passthrough')

# 2026-12-10: files deliberately taken out of serving. A file that leaves the worker's list on purpose is not a
# disappearance, and a check that goes red for a decision somebody made is a check that gets switched off. One entry
# today: combined_match_table.json moved from the repo root to data/ because the root pass-through stamped a
# hand-built copy from 2026-12-07 with the request clock, and no launcher reads it. The decision and its evidence are
# in scripts/served_readers_evidence.json.
REMOVED_FROM_SERVING = {'combined_match_table.json', 'ys_cards.json', 'live_news.json'}
# 2026-12-13 (parent 20:42Z): the worker hides two more names by decision (`__LV_HIDDEN` in
# worker/madrid-live.deployed): ys_cards.json has no reader in the app - the name appears only in doc comments in
# Published.kt, never as a load() or a URL - and live_news.json had no reader and no writer. Both were in the old
# reference as served, so every run since they were hidden counted two disappearances, refused to overwrite the
# reference, and the reference went 85 hours stale: a checker that could never have an opinion about today. A file
# taken out of serving on purpose is not a disappearance - the same rule that already covered
# combined_match_table.json - and tests/test_a_hidden_file_is_not_a_vanished_file.py fails if the worker hides a
# name this set does not carry.

# 2026-12-10: a file whose bytes never change is the shape this checker could not see. Every verdict above asks
# whether a file is valid and whether it lost rows; a lane that runs green and writes nothing, or a file with no
# writer at all, passes all of them. The proof a writer is alive is the file's own last change, so each run records
# when the bytes last moved (compared against the hash the previous run stored) and reports a file that has not
# moved in STALL_HOURS. Nothing here reads a workflow: a workflow is how a script gets scheduled, not what makes it
# a writer, and the cadence a file has actually kept is the only cadence worth measuring it against.
#
# This is reported, not failed. A finished season and a static map are legitimately frozen, and a lane that stops
# on them stops for a fact that is not a defect. The 27 served files with no writer that runs are recorded with
# their reasons in scripts/archived_files.py and are not measured here: they are the answer, not the question.
STALL_HOURS = 24.0

# files whose rows state a kickoff that also lives inside their own match_key. Measured on the served files: all
# three contradictions are in match_channels.json and none in match_center.json, so a rule on the centre alone
# would have reported zero and looked like a pass.
KEY_TIME_FILES = {'match_center.json', 'match_channels.json'}

# files that publish the team ids their name table cannot decide
MISSING_NAME_FILES = {'match_center.json'}


def missing_name_problems(doc):
    """Team ids the centre carries with no decided name in data/team_names.json.

    Owner 2026-12-08 (parent): `apply` reports the gap and never fills it, because the name is decided by a rule and
    by a person, not by whichever spelling a team printed the first time it appeared. A printed warning is not a
    guard, so a served file carrying an undecided id fails the run here, by name.
    """
    return [(m.get('team_id'), m.get('field'), m.get('name')) for m in (doc.get('team_names_missing') or [])]


def key_time_problems(doc):
    """Rows whose stated kickoff contradicts the time in their own match_key.

    Owner 2026-12-08 (parent): the centre writes `kickoff_utc` and its `match_key` carries the same time, and
    nothing compared the two, so a row could say 09-12 while its key said 10-12 - and every name-based join and
    every "today's fixtures" count follows one of the two. Measured on the served centre: three rows.
    A row that states no kickoff is not a contradiction: it is saying it does not know yet, which the key already
    encodes as NA, and a key that is not a dated key (postponed) has no time to compare.
    """
    out = []
    for r in (doc.get('matches') or []):
        parts = str(r.get('match_key') or '').split('|')
        if len(parts) != 4 or parts[1] in ('', 'NA'):
            continue
        ko = str(r.get('kickoff_utc') or '')
        if not ko:
            continue
        if (ko[:10], ko[11:16]) != (parts[0], parts[1]):
            out.append((r.get('match_key'), ko, r.get('home_ar') or r.get('home_name_ar'),
                        r.get('away_ar') or r.get('away_name_ar')))
    return out


def fetch(url, timeout=45):
    # The worker serves some files with cache-control max-age=60 through a passthrough that has been seen twenty
    # minutes stale, so ask the edge not to reuse a copy and add a cache buster of our own.
    req = urllib.request.Request(quote_url(url), headers={
        'User-Agent': 'MadridTV-personal-app',
        'Cache-Control': 'no-cache',
        'Pragma': 'no-cache',
    })
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def rows_of(doc):
    if isinstance(doc, list):
        return len(doc)
    if isinstance(doc, dict):
        for k in ROW_KEYS:
            v = doc.get(k)
            if isinstance(v, list):
                return len(v)
        return len(doc)
    return None


# Owner 2026-12-09 (parent): "العدد مش مقياس ... vanished بس هو اللي يبقى أحمر: الماتش لسه في match_center ومفيش له
# صف." A row count that falls is not a loss on its own. match_scorers.json fell 623 -> 429 on 2026-12-08 and nothing
# was lost: 188 of the 259 keys that went are the same matches under their ys: keys, the other 71 aged out of the
# centre, and 65 matches came in. What is a loss is a match the centre still carries, finished, with a score, and no
# row anywhere. That number is 0 of 400 finished matches today, and it is the one this lane is red for.
CENTRE_PROJECTIONS = ('match_scorers.json',)

# Owner 2026-12-09 (parent): "لو المرجع عمره أكبر من ٢٦ ساعة، الحارس يبقى أحمر ويقول المرجع قديم." The reference is
# written by the daily lane (publish-integrity.yml, 03:20Z) and the 30-minute lane runs --no-write. It went 35 hours
# without being written, so every run compared today against a state older than a day and then reported on it.
REFERENCE_MAX_AGE_H = 26


def row_list(doc):
    """The rows a file carries, whatever it calls them."""
    if isinstance(doc, list):
        return doc
    if isinstance(doc, dict):
        for k in ROW_KEYS:
            v = doc.get(k)
            if isinstance(v, list):
                return v
    return []


def unserved_finished(centre, keys):
    """Finished matches the centre carries that no row of this file carries.

    A file that projects the centre match by match has to carry one row per finished match. A row missing there is a
    match whose goals the app cannot show, and no amount of re-keying explains it.
    """
    rows = centre.get('matches') if isinstance(centre, dict) else centre
    out = []
    for m in rows or []:
        if not isinstance(m, dict) or m.get('status') != 'finished':
            continue
        score = m.get('score')
        if not isinstance(score, dict) or score.get('home') is None or score.get('away') is None:
            continue
        if m.get('match_key') not in keys:
            out.append(m.get('match_key'))
    return out


# On 2026-12-08 the collapse to one row per fixture
# took 19 chalked-off goals (type `disallowed`) out of match_scorers.json over 17 matches, and this lane stayed green:
# every count it looked at counted goals, and a goal that was chalked off is not one. The entries are back today
# because the collapse now carries them over from every copy of a fixture, but nothing stopped the next commit from
# dropping them again. This is the check that does. A chalked-off goal published for a match that is still published,
# and gone from the next file, is a loss whatever the row count says.
CHALKED_OFF_FILES = ('match_scorers.json',)
SCORING_TYPES = ('normal', 'penalty', 'own')


def chalked_off_counts(doc, key_index=None):
    """{match_key: chalked-off entries} for a scorers file, every key it carries, zeros included.

    The zeros are load-bearing: a match still published whose chalked-off goals all disappeared has to come back as
    0 and not as a missing key, or the one loss this guard exists for would be the one it cannot see.

    key_index maps every key form the centre knows to the centre's own match_key, and it is not optional in practice:
    on 2026-12-08 the rows that lost their chalked-off goals were re-keyed from team slugs to ys ids in the same
    commit, so a comparison by raw key would have skipped all 229 of them as matches that left the file. Two rows
    that land on one canonical key are summed, which is what a file that still carries a duplicate row looks like.
    """
    key_index = key_index or {}
    out = {}
    for r in row_list(doc):
        if not isinstance(r, dict) or not r.get('match_key'):
            continue
        key = key_index.get(str(r['match_key']), str(r['match_key']))
        n = sum(1 for e in (r.get('scorers') or [])
                if isinstance(e, dict) and str(e.get('type') or 'normal') not in SCORING_TYPES)
        out[key] = out.get(key, 0) + n
    return out


def centre_key_index(centre):
    """Every key form the centre knows for a fixture -> the centre's own match_key. Empty when there is no centre.

    Same shape build_match_scorers.centre_key_index() builds, read from the centre this lane already loads. It is
    what lets a guard compare a fixture with itself across a re-key instead of calling it two different matches.
    """
    rows = centre.get('matches') if isinstance(centre, dict) else centre
    idx = {}
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        canon = r.get('match_key')
        if not canon:
            continue
        for k in [canon] + list(r.get('legacy_keys') or []):
            if k:
                idx.setdefault(k, canon)
    return idx


def chalked_off_entries_dropped(before, after, held=None):
    """Chalked-off goals that were published for a match still published, and are not there any more.

    before and after are {match_key: count}. A match that left the file altogether is not a drop here - that is what
    `unserved_finished` is for, and ageing out of the centre is not a loss - so only keys on both sides are compared.

    `held` is the set of matches whose row now publishes no list at all and says why on itself (needs_review,
    incomplete, not_parsed). An empty list there is a decision the file records, not a goal that vanished without a
    trace, and a guard that fired on it would fire on routine holding and be ignored when it mattered. The 17 matches
    of 2026-12-08 were all `parsed` with a list when they lost their chalked-off goals, so they stay caught.
    Returns [(match_key, was, now)].
    """
    held = held or set()
    out = []
    for key in sorted(before or {}):
        was = (before or {}).get(key) or 0
        if key not in (after or {}) or key in held:
            continue
        now = (after or {}).get(key) or 0
        if now < was:
            out.append((key, was, now))
    return out


def held_keys(doc, key_index=None):
    """Matches whose row publishes no list and says why: a list withheld on purpose is not a lost goal."""
    key_index = key_index or {}
    out = set()
    for r in row_list(doc):
        if not isinstance(r, dict) or not r.get('match_key'):
            continue
        if str(r.get('scorers_state') or '') in ('needs_review', 'incomplete', 'not_parsed'):
            out.add(key_index.get(str(r['match_key']), str(r['match_key'])))
    return out


def age_hours(stamp):
    """How old a recorded stamp is, in hours. None when the stamp cannot be read."""
    try:
        when = datetime.datetime.strptime(stamp, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=datetime.timezone.utc)
    except Exception:
        return None
    return (datetime.datetime.now(datetime.timezone.utc) - when).total_seconds() / 3600.0


def state_path(path, failed):
    """Where this run's record goes.

    Owner 2026-12-08 (parent): a failing run wrote the counts it had just judged, and only then returned 1. So the
    drop it had just found became the reference the next run measured against - the guard cleared its own doubt,
    and a file that lost a quarter of its rows twice running passed the second time. A failed run now writes
    beside the reference: health/publish_integrity.json keeps the last state that passed, and the failure keeps
    its own file so the counts that failed are still readable.
    """
    return path + '.failed.json' if failed else path


def write_state(path, doc, failed):
    out = state_path(path, failed)
    os.makedirs(os.path.dirname(out) or '.', exist_ok=True)
    with open(out, 'w', encoding='utf-8') as fh:
        json.dump(doc, fh, indent=1, sort_keys=True)
    return out


def stalled_files(now):
    """[(file, hours)] for served files whose bytes have not moved in longer than STALL_HOURS, longest first.

    Archived files are left out: their reason for not moving is already recorded, and reporting it every run would
    bury the one file whose writer broke today. A file with no readable moved_at is left out too - this reports
    what it measured, and an unreadable stamp is not a measurement.
    """
    out = []
    for name, rec in (now or {}).items():
        if name in ARCHIVED_FILES:
            continue
        age = age_hours((rec or {}).get('moved_at'))
        if age is not None and age > STALL_HOURS:
            out.append((name, age))
    return sorted(out, key=lambda pair: -pair[1])


def moved_at(known, sha, stamp):
    """When this file's bytes last changed, as far as this checker can see.

    The previous run stored the sha256 it read. Same hash now means the bytes did not move, so the stored
    moved_at stands; a different hash means they moved this run, so it is now. A file seen for the first time has
    no comparison behind it, and claiming it moved today would be a claim this run cannot support.
    """
    was = known.get('sha256')
    if not was or was != sha:
        return stamp
    return known.get('moved_at') or stamp


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', default=DEFAULT_BASE)
    ap.add_argument('--state', default='health/publish_integrity.json')
    ap.add_argument('--max-drop', type=float, default=0.25)
    ap.add_argument('--no-write', action='store_true')
    a = ap.parse_args()

    listing = json.loads(fetch(a.base + '/v1/files'))
    manifest_rows = {r['file']: r for r in (listing.get('files') or []) if isinstance(r, dict) and r.get('file')}
    served = sorted(manifest_rows)
    prev, prev_stamp = {}, None
    if os.path.exists(a.state):
        try:
            _doc = json.load(open(a.state)) or {}
            prev = _doc.get('files') or {}
            prev_stamp = _doc.get('checked_at')
        except Exception as e:
            print('publish_integrity: cannot read %s: %s (treating this as the first run)' % (a.state, e))
    prev_age = age_hours(prev_stamp) if prev_stamp else None
    # A reference older than the limit says nothing about today. It is not a pass and it is not a drop: it is a lane
    # that could not compare, and a lane that could not compare is red.
    stale = prev_age if (prev_age is not None and prev_age > REFERENCE_MAX_AGE_H) else None
    centre = None
    if os.path.exists('match_center.json'):
        try:
            centre = json.load(open('match_center.json', encoding='utf-8'))
        except Exception:
            centre = None

    now, bad, fell, gone, key_time, no_name, vanished = {}, [], [], [], [], [], []
    chalked = []
    fetched = 0
    stamp = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    for name in served:
        row = manifest_rows.get(name) or {}
        known = prev.get(name) or {}
        # Owner 2026-12-09 (parent): this lane asked /v1/file/<name> for every served file on every push to main,
        # and main takes a push every three minutes - ~90 requests a push, about 23,000 of the worker's 25,680
        # requests in one morning, spent proving that files nobody touched still hold the rows they held. Two facts
        # already in hand make the fetch unnecessary. A file the worker serves from the repo is read by the worker
        # off the committed tree, so the checkout in front of us is the bytes it serves. A file it serves from KV
        # carries the sha256 it published, and when that hash is the one recorded last run nothing changed and the
        # counts already recorded are the counts. Anything else is fetched, so an unknown shape is still asked.
        raw = None
        if row.get('served') in REPO_SERVED and os.path.exists(name):
            with open(name, 'rb') as fh:
                raw = fh.read()
        elif (str(row.get('sha256') or '').strip().lower()
              and str(row.get('sha256') or '').strip().lower() == str(known.get('sha256') or '').strip().lower()):
            now[name] = known
            continue
        if raw is None:
            url = '%s/v1/file/%s?cb=%d' % (a.base, name, int(time.time()))
            try:
                raw = fetch(url)
                fetched += 1
            except Exception as e:
                bad.append((name, 'fetch failed: %s' % str(e)[:60]))
                continue
        sha = hashlib.sha256(raw).hexdigest()
        try:
            doc = json.loads(raw)
        except Exception as e:
            bad.append((name, 'not valid JSON: %s' % str(e)[:60]))
            now[name] = {'rows': None, 'bytes': len(raw), 'sha256': sha}
            continue
        rows = rows_of(doc)
        now[name] = {'rows': rows, 'bytes': len(raw), 'sha256': sha,
                        'moved_at': moved_at(known, sha, stamp)}
        if name in KEY_TIME_FILES:
            key_time.extend((name,) + p for p in key_time_problems(doc))
        if name in MISSING_NAME_FILES:
            no_name.extend((name,) + p for p in missing_name_problems(doc))
        old = (prev.get(name) or {}).get('rows')
        if isinstance(rows, int) and isinstance(old, int) and old > 0 and rows < old * (1.0 - a.max_drop):
            # Reported, not judged: re-keying and ageing out both move this number without losing a row.
            fell.append((name, old, rows))
        if name in CENTRE_PROJECTIONS and centre is not None:
            keys = {r.get('match_key') for r in row_list(doc) if isinstance(r, dict) and r.get('match_key')}
            lost = unserved_finished(centre, keys)
            now[name]['vanished'] = len(lost)
            was = (prev.get(name) or {}).get('vanished')
            if isinstance(was, int) and len(lost) > was:
                vanished.extend((name, k) for k in lost)
        if name in CHALKED_OFF_FILES:
            index = centre_key_index(centre)
            counts = chalked_off_counts(doc, index)
            # only the matches that carry one are recorded: a key that stops carrying them has to be compared
            # against its own count, and a key that left the file is not this guard's business.
            now[name]['chalked_off'] = {k: v for k, v in counts.items() if v}
            was_chalked = (prev.get(name) or {}).get('chalked_off') or {}
            if was_chalked:
                chalked.extend((name,) + p
                               for p in chalked_off_entries_dropped(was_chalked, counts, held_keys(doc, index)))
    stalled = stalled_files(now)

    for name in prev:
        if name not in now and name not in REMOVED_FROM_SERVING:
            gone.append(name)

    print('publish_integrity %s: served %d files, parsed %d, %d damaged, %d vanished, %d chalked-off drop(s), '
          '%d row count(s) fell, %d no longer served, %d request(s) to the worker'
          % (stamp, len(served), len(served) - len(bad), len(bad), len(vanished), len(chalked), len(fell), len(gone),
             1 + fetched))
    for name, why in bad:
        print('  DAMAGED  %-28s %s' % (name, why))
    if stale is not None:
        print('  STALE    %-28s the reference was written %s, %.1fh ago (limit %dh) - this run compared today '
              'against an old state and has no opinion on today' % (a.state, prev_stamp, stale, REFERENCE_MAX_AGE_H))
    for name, key in vanished:
        print('  VANISHED %-28s %s is finished in match_center and no row carries it' % (name, key))
    for name, key, was, now_n in chalked:
        print('  CHALKED-OFF %-25s %s published %d chalked-off goal(s) last run and %d now'
              % (name, key, was, now_n))
    for name, old, new in fell:
        print('  ROWS FELL %-28s %d -> %d rows (re-keyed or aged out, not a loss on its own)' % (name, old, new))
    for name in gone:
        print('  GONE     %-28s served yesterday, not today' % name)
    for name, age in stalled:
        print('  STALLED  %-28s bytes unchanged for %.1fh (limit %gh) - the writer is not running, or there is none'
              % (name, age, STALL_HOURS))
    if ARCHIVED_FILES:
        print('  NO WRITER %-27s %d served file(s) have no writer that runs; each is recorded with its reason in '
              'scripts/archived_files.py' % ('', len(ARCHIVED_FILES)))
    for name, key, ko, home, away in key_time:
        print('  KICKOFF  %-28s %s says %s, its own key says %s (%s - %s)'
              % (name, key, ko or 'none', '|'.join(key.split('|')[:2]), home, away))

    for name, tid, field, nm in no_name:
        print('  NO-NAME  %-28s team %s has no decided name (row says %s in %s)' % (name, tid, nm, field))

    # A stale reference is not doubt about the files, it is doubt about the reference, and the cure for it is a fresh
    # one. Two daily runs of this lane failed on a row count that had only been re-keyed, and because a failing run
    # never writes the reference, every later run compared against the same old state and failed the same way. A run
    # whose only problem is a stale reference is still red - it had no opinion on today - but it writes what it
    # measured, so the next run has something current to compare against. A run that found a problem in the files
    # still does not overwrite the reference: that is the doubt it must not clear for itself.
    file_problems = bool(bad or vanished or gone or key_time or no_name or chalked)
    failed = file_problems or stale is not None
    if not a.no_write:
        written = write_state(a.state,
                              {'checked_at': stamp, 'base': a.base, 'max_drop': a.max_drop, 'files': now,
                               'writer_stalled': [{'file': n, 'hours': round(h, 1)} for n, h in stalled]},
                              file_problems)
        if file_problems:
            note = (' - this run found a problem in the files, so the reference it compares against is still the '
                    'last run that passed')
        elif stale is not None:
            note = ' - the reference was stale and this run refreshed it; the next run can judge today'
        else:
            note = ''
        print('publish_integrity: wrote %s%s' % (written, note))

    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
