#!/usr/bin/env python3
"""Refuse an expected_lineups.json build that carries fewer XIs than the one it would replace.

2026-12-08 (parent): refresh-lineups built this file every hour and never committed it, so the served copy stood at
the 2026-12-07 20:41Z merge. Committing the build is only safe when an empty or thinner build cannot replace a good
file (a run log read "standard lineups: 0" the same hour), so the commit is gated here.

A fixture "has an XI" when either side lists starters. The comparison is made on the fixtures still in the window:
a published fixture whose kickoff was more than 3 hours ago has rolled out and is exempt, and nothing else is.
  * the built file must have at least as many fixtures with an XI as the published file has in-window;
  * a published in-window fixture with an XI that is still in the built file must still have one.
Exit 0: commit the build. Exit 1: keep the published file, and say which fixtures and why.
Usage: guard_expected_lineups.py --built expected_lineups.json --published /tmp/published.json [--now ISO]
"""
import argparse
import re
import json
import sys
from difflib import SequenceMatcher
from datetime import datetime, timedelta, timezone

GRACE = timedelta(hours=3)
# 2026-12-10: the build can only write a row for a fixture match_center.json carries. A published fixture the centre
# no longer lists is not a row the build lost - it is a fixture that left the universe the build reads. The count is
# taken over the same three days the build covers, so a fall in it is the centre itself losing fixtures.
CENTRE_WINDOW = timedelta(hours=72)


def has_xi(fx):
    return any(len((fx.get(side) or {}).get('starters') or []) for side in ('home', 'away'))


def parse(ts):
    try:
        return datetime.fromisoformat(str(ts).replace('Z', '+00:00'))
    except (TypeError, ValueError):
        return None


def xi_sources(fx):
    return {str((fx.get(side) or {}).get('source')) for side in ('home', 'away')
            if len((fx.get(side) or {}).get('starters') or []) and (fx.get(side) or {}).get('source')}


def _page(side):
    """The source's own id for the game (gameId=...), so a changed locale or country in the URL is the same page."""
    u = str((side or {}).get('source_url') or '')
    m = re.search(r'[?&]gameId=(\d+)', u)
    return ('game:' + m.group(1)) if m else (u or None)


def same_match(a, b):
    """The same match under another key: same kickoff and either the same source page or both team names alike."""
    ka, kb = parse(a.get('kickoff_utc')), parse(b.get('kickoff_utc'))
    if ka is None or kb is None or ka != kb:
        return False
    ua = {_page(a.get(side)) for side in ('home', 'away')} - {None, ''}
    ub = {_page(b.get(side)) for side in ('home', 'away')} - {None, ''}
    if ua & ub:
        return True  # the very same page of the source: the same match, whatever the name or the key
    ha, hb, aa, ab = a.get('home_name_ar'), b.get('home_name_ar'), a.get('away_name_ar'), b.get('away_name_ar')
    return bool(ha and aa and hb and ab) and _near(ha, hb) and _near(aa, ab)


def _near(x, y):
    """The same club spelled the way the two writers spell it (لايبزج / لايبزيج): at least 0.85 alike, as the matcher requires."""
    return x == y or SequenceMatcher(None, str(x), str(y)).ratio() >= 0.85


def classify(x, built_by_key, built_xi_rows, built_sources):
    """Why a published in-window XI is, or is not, still carried by the build.

    kept                 the build has this key and it has an XI
    legacy_duplicate_key the key is gone from the build, but the same match (same kickoff, same two names) is
                         in the build under another key and has an XI: an old copy of a row that exists
    source_kind_differs  the XI came from a source that gave no XI in this build at all (a source this build did
                         not read), so "none" says nothing about it
    lost_from_source     everything else, a missing key included: the XI is gone and nothing explains it
    """
    k = x.get('match_key')
    row = built_by_key.get(k)
    if row is not None and has_xi(row):
        return 'kept'
    if row is None and any(same_match(x, y) for y in built_xi_rows):
        return 'legacy_duplicate_key'
    pub_src = xi_sources(x)
    # 2026-12-10: `built_sources` empty means this build read no source at all - a crashed reader, a cap hit
    # on the first page, a run that wrote no XI anywhere. Excluding every published XI as "a source this build did
    # not read" then leaves nothing to compare and the worst possible build passes. A build that read nothing cannot
    # explain anything away, so the exclusion needs a read behind it.
    if pub_src and built_sources and not (pub_src & built_sources):
        return 'source_kind_differs'
    return 'lost_from_source'


def centre_window(doc, now):
    """(keys, count) for match_center.json: every key it carries, and how many fixtures sit inside the build window.

    A key that is absent here is a fixture the build cannot emit whatever it does, so it is not a loss. The count is
    the centre's own coverage, and a count below the previous cycle's says the centre lost fixtures - which is the
    one case where a fixture leaving the universe is our problem rather than the source's.
    """
    keys, count = set(), 0
    for x in (doc or {}).get('matches') or []:
        if not isinstance(x, dict):
            continue
        if x.get('match_key'):
            keys.add(x.get('match_key'))
        at = parse(x.get('kickoff_utc') or x.get('kickoff'))
        if at is not None and now - GRACE <= at <= now + CENTRE_WINDOW:
            count += 1
    return keys, count


def lost_cause(row):
    """Why the build has no XI for a published fixture that had one.

    "The source gave nothing" and "this build never asked" look identical in the comparison - both are a row with
    no starters - and they have different fixes: the first is a source that changed, the second is a reader that ran
    out of budget (build_expected_lineups.py writes `state: not_read` past --limit with home and away set to None).
    The built row's own state is the only thing that tells them apart, so the verdict carries it.
    """
    if row is None:
        return 'no_row_in_build'
    state = str(row.get('state') or '')
    if state == 'not_read':
        return 'not_read_this_cycle'
    if state == 'read_error':
        return 'read_failed'
    if state == 'not_mapped':
        return 'never_resolved'
    # Parent 2026-12-13 04:11Z: a loss is allowed only when the evidence says there is nothing to lose. This used to
    # return `source_has_no_xi` for every other row, so a row that simply carried no state - never read, read by a
    # build that wrote nothing - was credited with the source's own answer and would have published as an explained
    # loss. The builder records the evidence on the row (`source_has_lineups` false when it read the page and found no
    # sheet); without it the cause is `no_evidence_recorded`, which is this build's gap and refuses the file.
    if row.get('source_has_lineups') is False:
        return 'source_has_no_xi'
    return 'no_evidence_recorded'


# Parent 2026-12-13 04:11Z: only the source's own answer is an explanation. `source_has_no_xi` means the sheet is
# not on the page any more, which is information rather than a defect. `read_failed` is our read failing,
# `never_resolved` is our mapping never finding the fixture, and `centre_has_it_build_lost_it` is the centre holding
# the row while this build dropped it - all three are ours, and all three still refuse the file.
EXPLAINED_LOSS = ('source_has_no_xi',)

RECORD_SCHEMA = 'lineup-build-verdict/1'


def stamp(now):
    """A UTC stamp the published file can carry: seconds, no microseconds, Z."""
    return now.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def write_record(path, record):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(record, f, ensure_ascii=False, indent=1)


def judge_detail(built, published, now, centre=None, centre_prev=None):
    """(ok, reasons, detail). Both arguments are the parsed documents.

    Published in-window XIs are sorted into classes; legacy_duplicate_key and source_kind_differs leave the
    comparison and are reported, and so does a row this build never read (not_read_this_cycle: unknown, not lost).
    Everything else must still have its XI. The count and the per-fixture rule are both taken over that one
    comparable set, so removing a row from one cannot leave it in the other.
    """
    b = {x.get('match_key'): x for x in (built or {}).get('fixtures') or [] if isinstance(x, dict)}
    built_xi_rows = [x for x in b.values() if has_xi(x)]
    built_sources = set()
    for x in built_xi_rows:
        built_sources |= xi_sources(x)
    comparable, excluded, unread, gone = [], [], [], []
    centre_keys, centre_count = centre_window(centre, now)
    centre_prev_count = centre_window(centre_prev, now)[1] if centre_prev is not None else None
    for x in (published or {}).get('fixtures') or []:
        if not isinstance(x, dict) or not has_xi(x):
            continue
        k = parse(x.get('kickoff_utc'))
        if k is not None and k < now - GRACE:
            continue
        # 2026-12-10: "the source gave nothing" and "this build never asked" are different facts and they
        # need different fixes. A row the build wrote with state=not_read (past --limit, home and away set to None)
        # is not a fixture that lost its XI, it is a fixture nobody looked at this cycle. Counting it as a loss makes
        # the guard freeze the file every day the reader runs out of pages. It is reported, and it is not compared.
        row = b.get(x.get('match_key'))
        if row is not None and str(row.get('state') or '') == 'not_read':
            unread.append({'match_key': x.get('match_key'), 'why': 'not_read_this_cycle'})
            continue
        if row is None and centre is not None and x.get('match_key') not in centre_keys:
            # 2026-12-10: the fixture is not in match_center.json at all, so no build could have written it. Recorded
            # and left out of the comparison; the centre-level count below is what catches the centre losing ground.
            gone.append({'match_key': x.get('match_key'), 'why': 'not_in_centre'})
            continue
        cls = classify(x, b, built_xi_rows, built_sources)
        if cls in ('legacy_duplicate_key', 'source_kind_differs'):
            excluded.append((x.get('match_key'), cls))
        else:
            comparable.append(x)
    reasons = []
    kept = sum(1 for x in comparable if x.get('match_key') in b and has_xi(b[x.get('match_key')]))
    if gone:
        print('guard: %d published fixtures are not in match_center at all; not compared' % len(gone))
    if centre_prev_count is not None and centre_count < centre_prev_count:
        reasons.append('match_center carries %d fixtures in the window, down from %d in the previous cycle: the '
                       'centre is losing fixtures' % (centre_count, centre_prev_count))
    # Parent 2026-12-13 04:11Z: a loss is allowed when the evidence says there is nothing to lose - the source
    # stopped publishing the sheet - and never when this build is the one that failed. `source_has_no_xi` is the
    # source's own answer; `read_failed`, `never_resolved` and `centre_has_it_build_lost_it` are ours, so they still
    # refuse the file, and every lost row is named with its cause either way.
    lost_preview = [{'match_key': x.get('match_key'),
                     'cause': lost_cause(b.get(x.get('match_key')))}
                    for x in comparable if not (x.get('match_key') in b and has_xi(b[x.get('match_key')]))]
    unexplained = [x for x in lost_preview if x['cause'] not in EXPLAINED_LOSS]
    if unexplained:
        reasons.append('built keeps %d of %d published fixtures with an XI still in the window, and %d of the %d '
                       'lost row(s) are this build\'s own failure: %s'
                       % (kept, len(comparable), len(unexplained), len(lost_preview),
                          ', '.join('%s=%s' % (x['match_key'], x['cause']) for x in unexplained[:6])))
        for x in unexplained:
            reasons.append('lost: %s (%s)' % (x['match_key'], x['cause']))
    elif lost_preview:
        print('guard: %d published XI(s) are gone because the source no longer lists them (%s); the newer file '
              'publishes and the losses are recorded' % (len(lost_preview), ', '.join(
                  '%s=%s' % (x['match_key'], x['cause']) for x in lost_preview[:6])))
    for k, cls in excluded:
        print('guard: not compared, %s: %s' % (cls, k))
    lost = []
    for x in comparable:
        k = x.get('match_key')
        if k in b and has_xi(b[k]):
            continue
        row = b.get(k)
        cause = lost_cause(row)
        if cause == 'no_row_in_build' and centre is not None:
            cause = 'centre_has_it_build_lost_it'
        lost.append({'match_key': k, 'why': classify(x, b, built_xi_rows, built_sources),
                     'state': (row or {}).get('state'), 'cause': cause})
    by_cause = {}
    for x in lost:
        by_cause[x['cause']] = by_cause.get(x['cause'], 0) + 1
    if unread:
        print('guard: %d published fixtures were not read this cycle; unknown, not lost' % len(unread))
    detail = {'kept': kept, 'expected': len(comparable), 'comparable': len(comparable),
              'not_read_this_cycle': len(unread), 'unread': unread,
              'not_in_centre': len(gone), 'not_in_centre_rows': gone[:50],
              'centre_in_window': centre_count, 'centre_in_window_prev': centre_prev_count,
              'lost': lost, 'lost_by_cause': by_cause,
              'excluded': [{'match_key': k, 'why': cls} for k, cls in excluded]}
    return (not reasons), reasons, detail


def judge(built, published, now):
    """(ok, reasons): the verdict the callers read; the counts behind it are in judge_detail."""
    ok, reasons, _ = judge_detail(built, published, now)
    return ok, reasons


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--built', required=True)
    ap.add_argument('--published', required=True)
    ap.add_argument('--now')
    ap.add_argument('--centre', help='match_center.json: the fixtures the build can write a row for')
    ap.add_argument('--centre-prev', dest='centre_prev',
                    help='the previous cycle\'s match_center.json, for the coverage count')
    ap.add_argument('--record', help='write the verdict here as JSON: the counts and the fixtures it lost, so a '
                                     'refusal is a fact a reader of the file can see, not a line in a run log')
    a = ap.parse_args()
    now = parse(a.now) if a.now else datetime.now(timezone.utc)

    def blind(msg):
        """Refuse because the coverage check cannot run, and leave the reason where a reader of the file sees it."""
        print('guard: ' + msg)
        if a.record:
            write_record(a.record, {'schema': RECORD_SCHEMA, 'ok': False, 'at': stamp(now), 'kept': 0,
                                    'expected': 0, 'comparable': 0, 'not_read_this_cycle': 0, 'lost': [],
                                    'lost_by_cause': {}, 'not_in_centre': 0, 'centre_in_window': None,
                                    'centre_in_window_prev': None, 'excluded': [], 'reasons': [msg]})
        return 1

    # 2026-12-10: the centre coverage count is the only thing that catches the centre itself losing fixtures, and it
    # needs yesterday's copy to compare against. Without that copy the guard still passes every fixture the centre no
    # longer carries, so a caller that forgot the flag got a green run over a blind check. A guard that checks nothing
    # says so and refuses, and the verdict goes into the record like every other refusal.
    if a.centre and not a.centre_prev:
        return blind('--centre was given without --centre-prev: the centre coverage count has nothing to compare '
                     'against, and a centre losing fixtures would read as a clean build')
    try:
        built = json.load(open(a.built, encoding='utf-8'))
    except (OSError, ValueError) as e:
        # 2026-12-17 (parent): the built file is this guard's input, and nothing is refused on a file it could not open.
        # 2026-12-18 (parent 08:38 Cairo): «أي حارس بيرجع 0 لما ميقدرش يقيس ... يتصلح لـ3 مع ::error::.» The record is
        # still written - it says what happened - and the exit code says NOT MEASURED instead of passing.
        print('::error::guard: built file unreadable (%s) - no row is judged this run' % e)
        if a.record:
            write_record(a.record, {'schema': RECORD_SCHEMA, 'ok': False, 'at': stamp(now), 'kept': 0,
                                    'expected': 0, 'comparable': 0, 'not_read_this_cycle': 0, 'lost': [],
                                    'lost_by_cause': {}, 'not_in_centre': 0, 'centre_in_window': None,
                                    'centre_in_window_prev': None, 'excluded': [],
                                    'reasons': ['built file unreadable: %s' % e]})
        return 3
    try:
        published = json.load(open(a.published, encoding='utf-8'))
    except (OSError, ValueError):
        published = {}  # nothing published yet: nothing to protect
    centre = None
    if a.centre:
        try:
            centre = json.load(open(a.centre, encoding='utf-8'))
        except (OSError, ValueError) as e:
            print('guard: centre unreadable (%s); every missing row counts as a loss' % e)
    centre_prev = None
    if a.centre_prev:
        try:
            centre_prev = json.load(open(a.centre_prev, encoding='utf-8'))
        except (OSError, ValueError) as e:
            # the same blindness by another route: the flag is there and the file it points at cannot be read
            return blind('--centre-prev could not be read (%s): the centre coverage count has nothing to compare '
                         'against, and a centre losing fixtures would read as a clean build' % e)
        if not (centre_prev or {}).get('matches'):
            # an empty previous centre is a read that produced nothing, not a centre that holds nothing. The workflow
            # writes `{}` when `git show HEAD:match_center.json` fails, and reading that as zero fixtures turned a
            # failed read into a green run: 88 is not less than 0, so the count said nothing.
            return blind('--centre-prev carries no matches: an empty previous centre is a failed read rather than a '
                         'centre with nothing in it, so the coverage count has nothing to compare against')
    ok, reasons, detail = judge_detail(built, published, now, centre=centre, centre_prev=centre_prev)
    for r in reasons[:10]:
        print('guard: ' + r)
    print('guard: expected_lineups %s' % ('passes' if ok else 'REFUSED, the published file stays'))
    if a.record:
        write_record(a.record, {'schema': RECORD_SCHEMA, 'ok': ok, 'at': stamp(now), 'kept': detail['kept'],
                                'expected': detail['expected'], 'comparable': detail['comparable'],
                                'not_read_this_cycle': detail['not_read_this_cycle'], 'lost': detail['lost'],
                                'lost_by_cause': detail['lost_by_cause'],
                                'not_in_centre': detail['not_in_centre'],
                                'centre_in_window': detail['centre_in_window'],
                                'centre_in_window_prev': detail['centre_in_window_prev'],
                                'excluded': detail['excluded'], 'reasons': reasons})
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
