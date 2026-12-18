#!/usr/bin/env python3
"""Decide whether the live lane is standing still while a match is in play.

Owner 2026-12-08 (parent): the mirror's guard read `last_poll_utc` and `age_s` out of live_ticks.json itself. On
2026-12-08 the served file had not been rewritten since 23:13Z and still carried `paused: false`, `age_s: 1` and
`last_poll_utc: 23:13:45Z`, so the guard read the file's own opinion of itself and went green for five hours. A file
grading its own freshness is worse than no check.

The rule here, in one line: **the age is measured from when the file was last written, never from a field inside it.**
The write time is the commit time of the file in git, or its mtime when this run changed it - both are facts about the
write, and neither can be set by the document.

Owner 2026-12-08 (parent 13:27Z), two changes after the 429 outage:
  * a file older than the tolerance is a dead lane whether or not a match is in play. The lane writes every few
    seconds; "nothing is live" was being read as "everything is fine", which is how five runs that never read the lane
    went green.
  * a fresh checkout sets every mtime to now, so an unmodified file's age comes from its commit, not its mtime. The
    old code took the smaller of the two, which made any file read as seconds old on a runner.

Exit 0 when the lane is moving, 1 when it is not.
"""
import datetime as dt
import json
import os
import subprocess
import sys

# 900 s, not 300: the lane writes every ~5 s and its own runs are 3-5 minutes apart, so a quarter of an hour with
# no write is a lane that has stopped, and anything shorter would fire on a slow runner rather than a dead lane.
TOLERANCE_S = 900
# fields inside live_ticks.json that describe the lane. They are reported for a human, and they are never the age:
# the file cannot be its own clock.
# 2026-12-11 (parent): this is NOT a second copy of the stamp vocabulary and must not be unified into one. It names
# the fields inside live_ticks.json that describe the lane rather than the rows - the age it measured, the staleness
# it saw, its own poll clock - and they are printed for a human at the bottom of this check and used for nothing. The
# stamp vocabulary answers "did the body change"; this answers "what did the lane say about itself". It is a tuple of
# instants, so the shape test in tests/test_one_stamp_one_definition.py sees a stamp list; it is exempted there by
# name with this reason.
REPORTED_ONLY = ('age_s', 'stale_ms', 'last_poll_utc', 'generated_utc')


def age_seconds(path, now=None):
    """Seconds since the file last changed: its commit time, or its mtime when this run changed it.

    Owner 2026-12-08 (parent 13:27Z): a fresh checkout stamps every file with the current time, so an mtime-based age
    reads a file that has not been written since 11:07Z as seconds old. Taking the smaller of mtime and commit made
    that certain. The commit is the write time unless the working tree differs from HEAD, which is exactly the case
    where this run wrote the file and the mtime is the truth.
    """
    now = now or dt.datetime.now(dt.timezone.utc)
    try:
        mtime = dt.datetime.fromtimestamp(os.path.getmtime(path), dt.timezone.utc)
    except OSError:
        return None
    base = os.path.basename(path)
    here = os.path.dirname(os.path.abspath(path))
    changed = True
    try:
        diff = subprocess.run(['git', 'diff', '--quiet', 'HEAD', '--', base], cwd=here,
                              capture_output=True, text=True, timeout=20)
        changed = diff.returncode != 0
    except Exception:
        changed = True  # cannot tell whether this run wrote it: the mtime is the only evidence there is
    if changed:
        return (now - mtime).total_seconds()
    try:
        out = subprocess.run(['git', 'log', '-1', '--format=%cI', '--', base], cwd=here,
                             capture_output=True, text=True, timeout=20)
        if out.returncode == 0 and out.stdout.strip():
            return (now - dt.datetime.fromisoformat(out.stdout.strip())).total_seconds()
    except Exception:
        pass
    return (now - mtime).total_seconds()


def verdict(age_s, in_play, tolerance=TOLERANCE_S):
    """(ok, message). A file that has stopped moving is a dead lane whether or not a match is in play.

    Owner 2026-12-08 (parent 13:27Z): `in_play` used to decide the verdict, and a quiet afternoon with a dead lane
    therefore passed. The lane writes every few seconds on its own schedule; a match being live raises the stakes but
    it is not what makes the file move, so it can only make the message louder, never the verdict greener.
    """
    if age_s is None:
        return False, 'live_ticks.json has no readable write time, so this run cannot say whether it is moving'
    if age_s > tolerance:
        return False, ('live_ticks.json has not been written for %.0f s (tolerance %d s)%s'
                       % (age_s, tolerance,
                          ' and a match is in play' if in_play else '; no match is in play, which is not a reason for '
                          'the lane to stand still'))
    return True, ('live_ticks.json was written %.0f s ago%s'
                  % (age_s, ' and a match is in play' if in_play else ''))


LIVE_STATUSES = ('LIVE', 'HT', 'live', 'ht', 'live_et', 'live_pens')
OVER_STATUSES = ('finished', 'FT', 'ft', 'postponed', 'cancelled', 'canceled', 'abandoned')
# A row is in play if its kickoff is inside this window around now and the row is not over: 150 minutes back for a
# match being played, and 120 minutes ahead because a lane that has stopped writing that close to a kickoff is a lane
# that will miss the match (owner 2026-12-08 12:35Z, case A: a four-hour-old file with a kickoff 30 minutes away is red).
PLAY_WINDOW_MIN = 150
KICKOFF_SOON_MIN = 120


def _started_and_not_over(m, now):
    """True for a row whose kickoff is inside the play window (behind) or the kickoff window (ahead), not over.

    Owner 2026-12-08 (parent 12:35Z): in_play() asked only the row's status. A preseeded row has no status and the
    centre carries no LIVE row until the lane ticks, so with the lane standing still the guard saw nothing in play
    and passed four hours of silence. A kickoff is a fact about the fixture, not the file's opinion of itself.
    """
    st = str(m.get('status') or '')
    if st in OVER_STATUSES:
        return False
    try:
        k = dt.datetime.fromisoformat(str(m.get('kickoff_utc') or '').replace('Z', '+00:00'))
    except ValueError:
        return False
    if k.tzinfo is None:
        return False
    delta = (now - k).total_seconds()
    return -KICKOFF_SOON_MIN * 60 <= delta < PLAY_WINDOW_MIN * 60


def in_play(root, now=None):
    """The match keys whose own status says a match is being played right now.

    Owner 2026-12-08 (parent): the first version of this guard asked the file's `paused` flag whether a match was in
    play, which is the same mistake one level up - `paused: false` is a field the document writes about itself, and a
    five-hour-old snapshot carries it forever. A quiet Tuesday morning then reads as "a match is in play" and the
    guard cries wolf. In play is decided by a row's status, or by a kickoff that has passed with the match not over, never by the document's own flags.
    """
    now = now or dt.datetime.now(dt.timezone.utc)
    keys = []
    for name in ('match_center.json', 'live_ticks.json', 'match_live.json'):
        try:
            with open(os.path.join(root, name), encoding='utf8') as f:
                doc = json.load(f)
        except (OSError, ValueError):
            continue
        rows = doc.get('matches') or doc.get('rows') or {}
        items = [(r.get('match_key'), r) for r in rows] if isinstance(rows, list) else list(rows.items())
        for k, m in items:
            if not isinstance(m, dict):
                continue
            key = k or m.get('match_key')
            if (str(m.get('status') or '') in LIVE_STATUSES or _started_and_not_over(m, now)) and key not in keys:
                keys.append(key)
    return keys


CARD_TYPES = ('yellow_card', 'red_card')
SUB_TYPE = 'substitution'


def a_list_with_no_reader_is_still_the_same_fact(doc):
    """Rows carrying `cards`/`subs` arrays must carry the same events inside `events`.

    Pipeline parent 2026-12-11. The app reads cards and substitutions out of `events` (`LiveMatch.kt:708` and
    `:717`); the separate `cards`/`subs` arrays have no reader at all. Measured on the served live_ticks.json
    (267 matches): 9 rows carried a `cards` array and all 9 also carried the card events, 103 carried `subs` and
    all 103 also carried the substitutions - so the screen was whole by a coincidence of the writer, not by a rule.
    If the worker ever leaves only the arrays, the screen loses them silently and nothing fails. This is the
    assertion that makes today's coincidence tomorrow's contract: a row may carry the array only if the events
    carry the same facts.

    Returns (rows_checked, [(key, field, why)]).
    """
    checked, bad = 0, []
    for key, row in ((doc or {}).get('matches') or {}).items():
        if not isinstance(row, dict):
            continue
        events = [e for e in (row.get('events') or []) if isinstance(e, dict)]
        types = [str(e.get('type') or '') for e in events]
        if row.get('cards'):
            checked += 1
            if not any(t in CARD_TYPES for t in types):
                bad.append((key, 'cards', '%d card(s) in the array and no card event in `events`'
                            % len(row.get('cards') or [])))
        if row.get('subs'):
            checked += 1
            if SUB_TYPE not in types:
                bad.append((key, 'subs', '%d substitution(s) in the array and no substitution event in `events`'
                            % len(row.get('subs') or [])))
    return checked, bad


def main(argv=None):
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(root, 'live_ticks.json')
    doc = {}
    try:
        with open(path, encoding='utf8') as f:
            doc = json.load(f)
    except (OSError, ValueError) as e:
        # 2026-12-18 (parent 08:38 Cairo): «أي حارس بيرجع 0 لما ميقدرش يقيس (قراية فشلت، ملف مش موجود،
        # API 403). كل واحد منهم يتصلح لـ3 مع ::error::.» The 2026-12-17 note here said the opposite - unreadable
        # warns and returns 0 - and a green that measured nothing is what that produced. 3 is "not measured":
        # neither a pass nor a finding.
        print('::error::live_lane_guard cannot read live_ticks.json (%s) - no tick is judged this run' % e)
        return 3
    playing = in_play(root)
    ok, msg = verdict(age_seconds(path), bool(playing))
    if playing:
        print('  in play by status: %s' % ', '.join(str(k) for k in playing[:6]))
    print('%s: %s' % ('live-lane' if ok else '::error::live-lane', msg))
    print('  reported, not used: %s' % ', '.join('%s=%s' % (k, doc.get(k)) for k in REPORTED_ONLY if k in doc))
    # Pipeline parent 2026-12-11: the cards/subs arrays have no reader, so the screen only has them because the
    # writer also puts the same facts in `events`. A row that carries one without the other is the screen losing
    # them, silently, on the day the writer changes - so it fails here first.
    checked, missing = a_list_with_no_reader_is_still_the_same_fact(doc)
    if missing:
        print('::error::live-lane: %d row(s) carry a cards/subs array that `events` does not repeat - the app reads '
              'events, so the screen would lose them' % len(missing))
        for key, field, why in missing[:10]:
            print('  %s %s: %s' % (key, field, why))
        if len(missing) > 10:
            print('  ... %d more' % (len(missing) - 10))
        ok = False
    else:
        print('  cards/subs arrays: %d row-field(s) checked, every one also in `events`' % checked)
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
