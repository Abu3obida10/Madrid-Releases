"""A row that carries a score must be able to say where the number came from.

Owner 2026-12-12 (parent): `state` was written once by preseed_upcoming and never removed, so 36 rows still said
`preseeded_from_channels` while carrying a finished status and a score from live-lane/365scores, and `score_source`
was read by mark_disputed_score and written by nobody - 365 of 366 scored rows had it null. A field written once
and never cleared describes the past, not the row: it is an archive, and nothing tells the two apart until someone
reads it as state.
"""

SEEDED = 'preseeded_from_channels'
LIVE_LANE = 'live-lane/'
# 2026-12-12 (parent): "another lane" used to mean "anything that is not live-lane/*", so a row whose source nobody
# declared passed as if it belonged to a lane we know. The lanes that write a score are named here, and a source
# outside this list fails the run instead of borrowing their credibility. '365_score' is the older spelling of
# live-lane/365scores; it is accepted because one published row still carries it, not because it is a second lane.
# 2026-12-17 (parent 20:43 EET): livescore_tr is a real source and a lane this file had never declared. The name
# list is a record of who writes a score, not a test of whether a number can be checked - that is the page, below.
KNOWN_LANES = ('ysscores', 'filgoal', 'cafonline', '365_score', 'livescore_tr')


def take_preseed_marker(row):
    """Clear the pre-seed marker once the row has been fed. Returns True when it cleared one."""
    if row.get('state') != SEEDED:
        return False
    fed = (row.get('score_home') is not None or row.get('score_away') is not None
           or str(row.get('status') or '') in ('live', 'finished', 'HT'))
    if not fed:
        return False
    row.pop('state', None)
    # 2026-12-12 (parent): the marker is not the only thing a seeded row carries. Clearing it alone left a score that
    # was never read for this fixture looking like an ordinary one - the row stopped saying "seeded" and kept the
    # number. A row whose score has no page behind it carries no score: null, and the screen prints nothing, because a
    # wrong number on the home screen costs more than a missing one.
    sc = row.get('score') if isinstance(row.get('score'), dict) else None
    if sc and not sc.get('verified_url'):
        sc['home'] = None
        sc['away'] = None
        sc['cleared'] = 'the row was seeded from channels and no page was read for this fixture'
        row['score_home'] = None
        row['score_away'] = None
    return True


def scores_without_a_read(live):
    """Rows carrying a score and naming no source for it.

    Owner 2026-12-12: this counted `score_source_state`, a field the published file does not carry on a single row -
    so `'' != 'sourced'` was true for every scored row and the counter reported 329 of 362 rows as scored without a
    read. Every one of them had `read_at_utc` after kickoff and named a real source (`live-lane/365scores`,
    `ysscores`). A counter that measures a label while claiming to measure a read is worse than no counter.

    The field that is published is `score_source`. A row with a score and no source named is the thing the rule is
    about: a number on the screen nobody can trace.
    """
    bad = []
    for r in (live.get('rows') or []):
        if not isinstance(r, dict):
            continue
        sc = r.get('score') if isinstance(r.get('score'), dict) else {}
        if sc.get('home') is None and sc.get('away') is None:
            continue
        src = str(r.get('score_source') or '').strip().lower()
        if src in ('', 'none'):
            bad.append(r.get('match_key') or r.get('ys_match_id'))
    return bad


def scored_rows_whose_state_is_not_sourced(live):
    """The counter above, measured the way it was before 2026-12-12: a scored row whose `score_source_state` is not
    `sourced`. The field is absent from the published file, so this reports every scored row. It is kept as a named
    diagnostic, not as the measure - it says what the old number was and why it was wrong."""
    bad = []
    for r in (live.get('rows') or []):
        if not isinstance(r, dict):
            continue
        sc = r.get('score') if isinstance(r.get('score'), dict) else {}
        if sc.get('home') is None and sc.get('away') is None:
            continue
        if str(r.get('score_source_state') or '') != 'sourced':
            bad.append(r.get('match_key') or r.get('ys_match_id'))
    return bad


def sweep_preseed(live):
    """Clear the marker on every fed row in the file, not only the ones this run carried.

    The rows already published when this landed are days old and will never see another tick; leaving them seeded
    would mean the marker outlives every chance of it being cleared.
    """
    return sum(1 for r in (live.get('rows') or []) if take_preseed_marker(r))


def backfill_score_source(live):
    """Name the source on every scored row, from the source its own score block already carries.

    (filled, unexplained): `filled` rows had a score block that named a source and a null field beside it;
    `unexplained` rows carry a score whose block names no source at all - a gap this cannot close by copying.
    """
    filled = unexplained = 0
    for r in live.get('rows') or []:
        block = r.get('score') if isinstance(r.get('score'), dict) else {}
        scored = block.get('home') is not None or block.get('away') is not None
        if not scored:
            continue
        src = str(block.get('source') or '')
        if not r.get('score_source') and src:
            r['score_source'] = src
            filled += 1
        if not r.get('score_source'):
            unexplained += 1
    return filled, unexplained


def score_page(row):
    """The page a row's score can be checked on, or None."""
    sc = row.get('score') if isinstance(row.get('score'), dict) else {}
    for v in (sc.get('verified_url'), row.get('score_read_url'), row.get('source_url'), sc.get('source_url')):
        if isinstance(v, str) and v.strip():
            return v.strip()
    return None


def mark_unproven_scores(live):
    """Write score_unproven on every scored row that carries no page. Returns how many it marked.

    Owner 2026-12-17 20:43 EET: "الحارس يرفض السكور اللي مالوش score_read_url - مش اللي اسمه غريب. الصف بلا صفحة =
    مش متحقق، وده اللي يتوقف عليه الرن." The marker is what lets such a row publish at all: the number stays and the
    row says out loud that no page was read for it, which is the state the app can show.
    """
    n = 0
    for r in (live.get('rows') or []):
        if not isinstance(r, dict):
            continue
        sc = r.get('score') if isinstance(r.get('score'), dict) else {}
        if sc.get('home') is None and sc.get('away') is None:
            continue
        if score_page(r) or r.get('score_unproven'):
            continue
        r['score_unproven'] = ('no page was read for this score: the row carries a number and neither a source_url '
                               'nor a score_read_url')
        r['score_verified'] = False
        n += 1
    return n


def score_source_guard(live):
    """(own, other, unknown, unpaged) over every row that carries a score.

    own     - this lane wrote the number and the row names no source: fails the run.
    other   - a declared lane wrote it: counted, because this lane cannot vouch for a source it never read.
    unknown - the row names a source outside KNOWN_LANES: reported and counted, and it does NOT fail the run. A name
              is not evidence either way - it is not proof of integrity and it is not proof of a defect. Measured
              2026-12-17: this list stopped the live lane on 2026-12-16|20:00|ys:9875|ys:8535 for naming
              `livescore_tr`, a real source, while the thing that was actually wrong with the row was that it carried
              a score and no page.
    unpaged - the row carries a number and no page to check it on (no source_url, no score_read_url, no
              score.verified_url) and does not say score_unproven: fails the run. That is the defect the name list
              was standing in for.
    A row that still says it was pre-seeded while carrying a this-lane score is an `own` failure too.
    """
    own, other, unknown, unpaged = [], 0, [], []
    for r in live.get('rows') or []:
        block = r.get('score') if isinstance(r.get('score'), dict) else {}
        if block.get('home') is None and block.get('away') is None:
            continue
        key = r.get('match_key')
        src = str(block.get('source') or '')
        effective = str(r.get('score_source') or src)
        if not effective:
            unknown.append((key, 'no source named'))
        elif effective.startswith(LIVE_LANE):
            if not r.get('score_source'):
                own.append(key)
        elif effective in KNOWN_LANES:
            other += 1
        else:
            unknown.append((key, effective))
        if not score_page(r) and not r.get('score_unproven'):
            unpaged.append(key)
        if str(r.get('state') or '').startswith('preseeded') and src.startswith(LIVE_LANE) and key not in own:
            own.append(key)
    return own, other, unknown, unpaged
