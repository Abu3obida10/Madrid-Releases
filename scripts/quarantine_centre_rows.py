"""Hold a failing centre row back on its own, so one bad row never stops the file.

Owner 2026-12-09 (parent 10:22). On 2026-12-07 one row failed the status vocabulary test and the centre published
nothing for 24 minutes; on 2026-12-08 one row failed the channel-shape test and it stood still from 22:22Z. Both times
494 good rows waited behind one. This is now the only road for a row that breaks a per-row rule:

  * the rules are scripts/centre_row_checks.py and they return the failing rows as data; nothing here reads a test's
    printed output;
  * a failing row keeps the state it was last PUBLISHED in (the row in HEAD:match_center.json for the same key); the
    rest of the file publishes;
  * a failing row with no published state, or whose published state breaks the same rule, is not published at all
    and is named - it never gets an invented status;
  * data/quarantine.json records, per row, the test, the state the build wanted to publish, the evidence that was
    missing, when it was first seen and for how many runs;
  * the budget is TWO rows and SIX hours. Past either the run fails out loud, so a source that is wrong everywhere
    still stops the lane and a single bad row does not.

Run it between the build and the publish tests:
    python3 scripts/build_match_center.py
    python3 scripts/quarantine_centre_rows.py
The whole-file tests (tests.test_center_status_vocabulary, tests.test_center_channel_shape) still run after it and
now prove the file that is about to publish is clean. Exit 0 within budget; exit 1 past it or on an unreadable file.
"""
import copy
import re
import datetime as dt
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import centre_row_checks as checks  # noqa: E402
import kickoff_policy  # noqa: E402
import live_window  # noqa: E402

CENTER = os.path.join(ROOT, 'match_center.json')
CHANNELS = os.path.join(ROOT, 'match_channels.json')
STATE = os.path.join(ROOT, 'data', 'quarantine.json')
HISTORY = os.path.join(ROOT, 'data', 'quarantine_history.json')
# 2026-12-17 (parent 22:50 Cairo): a row leaves only when its own fixture is past the guard's window, measured with the
# guard's own number. The margin is 0 on purpose: the owner's closing number is "0 rows in `cleared` older than the
# window", and a margin leaves rows the number forbids - measured 23:13Z, `2026-12-17|17:30|ys:2529|ys:150414` sat at
# 223 minutes with a 210 window. The guard measures its own clock a few seconds AFTER this script does, so its age is
# the larger of the two and its verdict agrees with the prune at the exact boundary.
PRUNE_MARGIN_MIN = 0
MAX_ROWS = 2
MAX_HOURS = 6
HELD_PUBLISHED = 'published_state_kept'
HELD_UNPUBLISHED = 'not_published'


def _parse(ts):
    return dt.datetime.strptime(ts, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc)


def _iso(now):
    return now.strftime('%Y-%m-%dT%H:%M:%SZ')


def _recount(doc):
    """Make every counter describe the rows that are actually in the document.

    The build counts its rows before this runs, so a held-back row left counts naming a row the file does not
    carry: 1064 in a document of 1063. A count is a claim about the file it sits in, so it is recomputed here on
    the rows that survived, and nowhere else - the build keeps counting what it built.
    """
    rows = doc.get('matches') or []
    if isinstance(doc.get('kickoff_origins'), dict):
        doc['kickoff_origins'] = kickoff_policy.origin_counts(rows)
    ff = doc.get('follow_filter')
    if isinstance(ff, dict) and isinstance(ff.get('counts'), dict):
        reasons = {}
        followed = 0
        unclassified = 0
        for r in rows:
            reason = r.get('follow_reason') or 'unclassified'
            reasons[reason] = reasons.get(reason, 0) + 1
            if r.get('followed'):
                followed += 1
            elif reason == 'unclassified':
                unclassified += 1
        reasons.setdefault('unclassified', 0)
        ff['counts'] = {'rows': len(rows), 'followed': followed,
                        'not_followed': len(rows) - followed - unclassified,
                        'unclassified': unclassified, 'reasons': reasons}


FIELD_ONLY = frozenset((checks.LATIN_CHANNEL, checks.PLATFORM_LABEL))
# the platform, not a channel: the card prints the channel, so a row whose `channel_alt` holds this is the one thing
# that is wrong with it.
PLATFORM_NAME = 'ثمانية'


def _fill_the_field(row, row_failures, src, family):
    """The row with its channel field filled or marked, when that is all it is missing; None when it is more.

    Blocking belongs to a field, not to a row. A match disappears from the screen and the reader does not conclude
    "the channel is unknown" - they conclude "this match does not exist". A channel name that our lane holds is a
    legitimate source for the channel column: the row publishes with it and channel_source names the lane. A name
    only in Latin letters cannot fill an Arabic field, so that row publishes with the field empty and carries the
    name it does have in channel_name_unresolved. channel_state is left exactly as the centre wrote it - the lane
    having a name does not make the source have announced one.
    """
    tests = {f['test'] for f in row_failures}
    if not tests or not tests.issubset(FIELD_ONLY | {checks.EMPTY_CHANNEL}):
        return None
    fixed = copy.deepcopy(row)
    if checks.EMPTY_CHANNEL in tests:
        known = str((src.get(row.get('match_key')) or {}).get('channel') or '').strip()
        if not known:
            return None
        if re.search(r'[A-Za-z]', known):
            fixed['channel_ar'] = None
            fixed['channel_name_unresolved'] = known
        else:
            fixed['channel_ar'] = known
            fixed['channel_name_unresolved'] = None
        fixed['channel_source'] = 'match_channels'
    elif checks.PLATFORM_LABEL in tests and checks.LATIN_CHANNEL not in tests:
        # Owner 2026-12-18 (parent 03:08): the platform label is the defect, not the row's channel. Measured on the
        # published centre at 00:43:22Z: three rows (2026-12-04|12:40|ys:1699505|ys:1523706, 2026-12-05|12:15|
        # ys:582749|ys:177356, 2026-12-05|14:40|ys:582739|ys:101911) carry `channel_alt: "ثمانية"` beside a correct
        # `channel_ar: "ثمانية 1"`/`"ثمانية 2"`, and this branch emptied BOTH fields - so a row that knew its channel
        # published with no channel and `channel_state: announced`, the one state the centre refuses to write. The
        # offending field is dropped, the name the card reads stays.
        if str(row.get('channel_alt') or '').strip() == PLATFORM_NAME:
            fixed['channel_alt'] = None
        else:
            fixed['channel_ar'] = None
            fixed['channel_name_unresolved'] = str(row.get('channel_ar') or '').strip() or None
        fixed['channel_source'] = 'match_channels'
    else:
        wanted = str(row.get('channel_ar') or row.get('channel_alt') or '').strip()
        fixed['channel_ar'] = None
        fixed['channel_alt'] = None
        fixed['channel_name_unresolved'] = wanted
        fixed['channel_source'] = 'match_channels'
    if checks.row_failures_of(fixed, src, family):
        return None
    return fixed


RELEASED_BECAUSE = ("no row check fails for this row now, so it needed no fill from match_channels; the record "
                    "stays here so the file never loses a row")


def _age_min(match_key, now):
    """Minutes since the kickoff this row's own key states, or None when the key carries no readable time."""
    at = live_window.kickoff_from_key(match_key)
    return None if at is None else (now - at).total_seconds() / 60.0


def _keep_the_rows_that_left(this_run, old_cleared, kept_rows, now, window_min=None):
    """Every row this file has ever named stays named: a row that no longer needs the fill is marked released.

    Owner 2026-12-17 (parent 22:46 Cairo): `cleared` was rebuilt from scratch each run, so a row the build had
    started getting right simply dropped out of it - and `data/quarantine.json` is a published file, so the content
    guard read that as a row leaving a list of matches and refused the centre lane on nine runs (#3696-#3709,
    `content guard: REFUSED - 2 removal(s) that no 'removed:' line declares`). Nothing was lost: both rows were
    still in match_center.json with their channel and no failing check. The row keeps its place here and says why
    it stopped needing the fill, so the record is the reason instead of a deletion, and no commit has to declare a
    removal that never happened.
    """
    out = []
    for c in this_run:
        old = old_cleared.get(c.get('match_key')) or {}
        c = dict(c)
        c['state'] = 'cleared_this_run'
        c['filled_at'] = _iso(now) if old.get('state') == 'released' else (old.get('filled_at') or _iso(now))
        c.pop('released_at', None)
        c.pop('released_because', None)
        c.pop('published_channel_ar', None)
        out.append(c)
    this_run_keys = {c.get('match_key') for c in this_run}
    for key, old in old_cleared.items():
        if key in this_run_keys:
            continue
        c = dict(old)
        if c.get('state') != 'released':
            c['state'] = 'released'
            c['released_at'] = _iso(now)
            c['released_because'] = RELEASED_BECAUSE
            row = kept_rows.get(key) or {}
            c['published_channel_ar'] = row.get('channel_ar') or row.get('channel_alt')
        out.append(c)
    # 2026-12-17 (parent 22:50 Cairo): "نضّف الـreleased - بس الصف يخرج بس لما مباراته تعدّي نافذة الحارس بنفس قياسه".
    # The window is the guard's own number, read from the same place the guard reads it, plus a margin; anything that
    # leaves is written to data/quarantine_history.json first, so the file never loses a row without a record of it.
    # 2026-12-17 (parent 22:50 Cairo): "cleared فيه 0 صف عمره أكبر من النافذة". A row is pruned whatever its state -
    # a row cleared again this run is still a row whose fixture is long over, and leaving it in `cleared` is what makes
    # the list carry 10 rows from 2026-12-04 while the window says none of them may be there. Its clear is recorded in
    # history once, and the served row still says `channel_name_unresolved`, so nothing is lost by not repeating it.
    counts = {'cleared_this_run': sum(1 for c in out if c.get('state') == 'cleared_this_run'),
              'released': sum(1 for c in out if c.get('state') == 'released')}
    pruned = []
    if window_min is not None:
        kept_out = []
        for c in out:
            age = _age_min(c.get('match_key'), now)
            if age is not None and age >= window_min + PRUNE_MARGIN_MIN:
                c = dict(c)
                c['pruned_at'] = _iso(now)
                c['pruned_because'] = ("its fixture is %d min past kickoff, past the guard's %d min window, so the "
                                       "row may leave the file" % (int(age), window_min))
                c['window_min'] = window_min
                pruned.append(c)
                continue
            kept_out.append(c)
        out = kept_out
    # 2026-12-18 (parent 18:54 EET): the last net. Run 50338551235 built a `cleared` of 1 row and the file that
    # reached the push carried 0, so the content guard refused it with
    # `data/quarantine.json (rows:cleared): base_rows 2, local_rows 0, missing 2` - and the centre, already 57 minutes
    # old, stayed unpublished while six fixtures were in play. Whatever emptied the list, the rule this file already
    # states is the one that must hold at the end: a row leaves only when its own fixture is past the guard's window.
    # So a row that was published and is now missing comes back as `released`, unless the window says it may go.
    present = {c.get('match_key') for c in out}
    for key, old_row in (old_cleared or {}).items():
        if key in present:
            continue
        age = _age_min(key, now)
        if window_min is not None and age is not None and age >= window_min + PRUNE_MARGIN_MIN:
            continue
        back = dict(old_row)
        back['state'] = 'released'
        back.setdefault('released_at', _iso(now))
        back.setdefault('released_because', RELEASED_BECAUSE)
        back['restored_because'] = ('it was published and this build had dropped it while its fixture is still '
                                    'inside the %s min window' % window_min)
        out.append(back)
        print('centre quarantine: %s was published and this build dropped it - put back as released (%s min from '
              'kickoff, window %s)' % (key, age, window_min))
    out.sort(key=lambda c: c.get('match_key') or '')
    return out, pruned, counts


def quarantine(doc, prev_doc, channels_doc, family, old_state, now, window_min=None, window_source=None,
               window_reason=None):
    """Return (doc, state). No I/O, so the decision is testable on documents.

    `doc` is the built file, `prev_doc` the one last published (or None), `old_state` the committed
    data/quarantine.json (or None). The returned doc has every failing row replaced by its published self or removed.
    """
    doc = copy.deepcopy(doc)
    src = checks.channel_index(channels_doc)
    failures = {}
    for r in doc.get('matches') or []:
        for f in checks.row_failures_of(r, src, family):
            failures.setdefault(f['match_key'], []).append(f)
    prev_rows = {}
    for r in (prev_doc or {}).get('matches') or []:
        prev_rows.setdefault(r.get('match_key'), r)
    before = {r.get('match_key'): r for r in (old_state or {}).get('rows') or []}
    old_cleared = {c.get('match_key'): c for c in (old_state or {}).get('cleared') or [] if isinstance(c, dict)}
    kept, rows, cleared = [], [], []
    for r in doc.get('matches') or []:
        key = r.get('match_key')
        if key not in failures:
            kept.append(r)
            continue
        fixed = _fill_the_field(r, failures[key], src, family)
        if fixed is not None:
            kept.append(fixed)
            cleared.append({'match_key': key, 'field': 'channel_ar',
                            'value': fixed.get('channel_ar') or fixed.get('channel_name_unresolved'),
                            'filled_from': 'match_channels',
                            'writer': r.get('channel_provenance') or None})
            continue
        prev = prev_rows.get(key)
        usable = prev is not None and not checks.row_failures_of(prev, src, family)
        if usable:
            kept.append(copy.deepcopy(prev))
        old = before.get(key) or {}
        rows.append({'match_key': key,
                     'tests': sorted({f['test'] for f in failures[key]}),
                     'wanted': {f['test']: f['wanted'] for f in failures[key]},
                     'missing_evidence': sorted({f['missing_evidence'] for f in failures[key]}),
                     'held': HELD_PUBLISHED if usable else HELD_UNPUBLISHED,
                     'first_seen': old.get('first_seen') or _iso(now),
                     'count': int(old.get('count') or 0) + 1})
    cleared, pruned, clear_counts = _keep_the_rows_that_left(cleared, old_cleared,
                                                            {r.get('match_key'): r for r in kept}, now, window_min)
    doc['matches'] = kept
    _recount(doc)
    rows.sort(key=lambda x: x['match_key'] or '')
    over = [r['match_key'] for r in rows
            if (now - _parse(r['first_seen'])).total_seconds() > MAX_HOURS * 3600]
    field_only = [r['match_key'] for r in rows if set(r['tests']).issubset(FIELD_ONLY | {checks.EMPTY_CHANNEL})]
    # 2026-12-17 (parent 23:39 Cairo): "ضيف cleared_max_age_min و cleared_max_age_key وقت الكتابة ... عشان بعد ساعة
    # كل رقم بيتغيّر من غير ما حد يعمل حاجة." The age of the oldest row still in `cleared`, measured with the same
    # clock and the same window the prune used, so the number a reader sees is the number this build produced and it
    # does not move while the file sits there.
    _ages = [(c.get('match_key'), _age_min(c.get('match_key'), now)) for c in cleared]
    _ages = [(k, a) for k, a in _ages if a is not None]
    _oldest = max(_ages, key=lambda x: x[1]) if _ages else (None, None)
    state = {'schema': 1, 'max_rows': MAX_ROWS, 'max_hours': MAX_HOURS, 'cleared': cleared,
             'cleared_this_run': clear_counts['cleared_this_run'],
             'released': clear_counts['released'],
             'cleared_max_age_min': None if _oldest[1] is None else int(_oldest[1]),
             'cleared_max_age_key': _oldest[0],
             'window_min': window_min, 'window_source': window_source, 'pruned': pruned,
             'held_for_a_field': field_only,
             'held_back': len(rows), 'not_published': sum(1 for r in rows if r['held'] == HELD_UNPUBLISHED),
             'over_budget': len(rows) > MAX_ROWS or bool(over), 'rows_over_hours': over, 'rows': rows}
    if window_reason:
        state['window_reason'] = window_reason
    return doc, state


def _published_doc():
    p = subprocess.run(['git', 'show', 'HEAD:match_center.json'], cwd=ROOT, capture_output=True, text=True)
    if p.returncode != 0:
        return None
    try:
        return json.loads(p.stdout)
    except ValueError:
        return None


def _load(path):
    try:
        with open(path, encoding='utf-8') as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def write_state(state):
    """Only touch the file when it says something different, so a clean file never churns a commit."""
    old = _load(STATE)
    cmp_new = dict(state)
    if old == cmp_new:
        return
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE, 'w', encoding='utf-8') as fh:
        json.dump(state, fh, ensure_ascii=False, indent=1)
        fh.write('\n')


def write_history(entries):
    """Record every row that left the file - the row, when, and why - before it is gone. Returns how many were new."""
    if not entries:
        return 0
    doc = _load(HISTORY) or {}
    rows = [r for r in doc.get('rows') or [] if isinstance(r, dict)]
    have = {r.get('match_key') for r in rows}
    added = 0
    for e in entries:
        if e.get('match_key') in have:
            continue
        rows.append(e)
        have.add(e.get('match_key'))
        added += 1
    if not added:
        return 0
    rows.sort(key=lambda r: r.get('match_key') or '')
    doc = {'schema': 1, 'rows_left': len(rows), 'rows': rows}
    os.makedirs(os.path.dirname(HISTORY), exist_ok=True)
    with open(HISTORY, 'w', encoding='utf-8') as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
        fh.write('\n')
    return added


def main():
    doc, channels = _load(CENTER), _load(CHANNELS)
    if not isinstance(doc, dict) or channels is None:
        print('::error::centre quarantine: match_center.json or match_channels.json is unreadable - stopping')
        return 1
    now = dt.datetime.now(dt.timezone.utc)
    window_min, window_source = live_window.read_max_kick_min()
    window_reason = None if window_source == 'debug' else (live_window.LAST_READ or {}).get('reason')
    print('centre quarantine: window %d min from %s%s'
          % (window_min, window_source, '' if not window_reason else ' - ' + window_reason))
    new_doc, state = quarantine(doc, _published_doc(), channels, checks.load_family_keys(), _load(STATE), now,
                                window_min=window_min, window_source=window_source, window_reason=window_reason)
    pruned = state.pop('pruned', [])
    write_state(state)
    print('centre quarantine: cleared %d row(s), oldest %s min (%s), window %d min from %s%s'
          % (len(state.get('cleared') or []),
             'none' if state.get('cleared_max_age_min') is None else state['cleared_max_age_min'],
             state.get('cleared_max_age_key') or 'no row',
             window_min, window_source, '' if not window_reason else ' - ' + window_reason))
    if pruned:
        added = write_history(pruned)
        print('centre quarantine: %d row(s) left the file, past the %d min window, recorded in '
              'data/quarantine_history.json (%d new)' % (len(pruned), window_min, added))
    for r in state['rows']:
        print('::warning::centre row held back: %s tests=%s %s first_seen=%s count=%d'
              % (r['match_key'], ','.join(r['tests']), r['held'], r['first_seen'], r['count']))
    print('centre quarantine: %d row(s) held back (%d not published), budget %d rows / %d hours'
          % (state['held_back'], state['not_published'], MAX_ROWS, MAX_HOURS))
    if state['over_budget']:
        print('::error::centre quarantine over budget: %d row(s) held (max %d), rows past %d hours: %s'
              % (state['held_back'], MAX_ROWS, MAX_HOURS, state['rows_over_hours'] or 'none'))
        return 1
    # A field-only repair (a Latin channel name cleared, a platform label dropped) leaves `held_back` at 0, so
    # this used to compute the repaired document and throw it away: the run then died at the channel-shape test on
    # the very row the quarantine had just fixed, and the centre stopped publishing at 17:33Z on 2026-12-09 for
    # that reason. Anything the quarantine changed has to be saved, held rows or cleared fields.
    if state['held_back'] or state.get('cleared'):
        import feed_stamp
        feed_stamp.save_feed(CENTER, new_doc)
    return 0


if __name__ == '__main__':
    sys.exit(main())
