#!/usr/bin/env python3
"""Mirror the live lane (Cloudflare worker live_ticks.json) into live_ticks.json and match_live.json.

Only status, minute, score and goals of match_live.json rows are written, and only for rows whose match_key the lane
carries. channel_ar, commentator_ar, stadium, referee and every other field are left exactly as they are.

The goals are here because the lane states them and nothing published them. On 2026-12-11 12:23Z Al-Qadsiah x Al-Fateh
was live at 1-1 with both goals in the lane's own events - minute, side, Arabic name, assist, photo - and the outer
card drew no scorers, because this file had no goals field for it to draw and no other writer put one there. The row
carries the list in the same shape match_details publishes, so a reader sees one shape for a goal wherever it is read,
and a row the lane gave no event list keeps no list rather than an empty one that reads as "no goals".
Rules (nothing guessed):
  - lane FT            -> status finished, minute null
  - lane LIVE / HT     -> status live, minute "43'" (HT -> "HT")
  - score written only when lane confidence is confirmed or single, and both goal counts are integers;
    disputed or none leaves the file's score as it was
  - a lane row marked stale keeps its score but gets score_is_current false
Usage: live_from_lane.py [--input FILE | --url URL] [--root DIR]
Exit 0 when the lane was read and published; 2 when the lane was paused or empty (a readable lane with nothing in
it - the paused snapshot is the published state); 3 when the lane could not be read at all. 2 does not cover an
unreadable lane: this sentence said it did, live-lane-mirror.yml believed it, and that is how a run that never
read the lane went green. scripts/mirror_exit.py owns what each code means for the run.
"""
import name_script
import player_names_rule as names_rule  # the name map, asked before a Latin name is published
import argparse, datetime as dt, io, json, os, re, subprocess, sys, time, urllib.request

from feed_stamp import save_feed
import team_name_unify
import lane_guard
import goal_name_sources  # second naming source: the centre row already in the tree
import row_change  # value change vs shape change, two different stamps
import score_source  # a score names its source, and a pre-seed marker goes when the row is fed
import score_corrections  # a documented correction is the only thing that may move a locked score
import live_scope  # match_live publishes the matches the app shows, and nothing else
import name_the_s365_id  # one place names the 365 match number, so the eight writers cannot disagree
import live_window  # the number that says a started fixture is over, read from the worker that owns it
from live_identity import rekey_rows, row_canon, row_ids, row_key, match_id_of_row
from live_job import tick_minute  # one reading of "the minute as a number", shared with the lane's own writer
import resolve_channel_ids as R
from net_url import quote_url  # noqa: E402

DEFAULT_URL = 'https://madrid-live.mostafahassan1582000.workers.dev/live_ticks.json'


GAME_URL = ('https://webws.365scores.com/web/game/?appTypeId=5&langId=1&timezoneName=Africa/Cairo'
            '&userCountryId=21&gameId=')
UA = {'User-Agent': 'MadridTV-personal-app (personal, polite)'}
MAX_DETAIL_FETCHES = 200

# A source says "no score" two ways: by printing nothing, and by printing -1. Neither is a goal count, and a
# postponement is not an FT. Owner 2026-12-07 (gate): a postponed Eredivisie fixture was mirrored as FT with
# home_goals -1 and away_goals -1, and match_live folded that -1 into its score, so any screen printing goals
# printed minus one. The lane is copied byte for byte here, so this is the last writer that can refuse it.
POSTPONED_WORDS = ('postponed', 'postponement', 'مؤجل', 'مؤجلة', 'تأجيل', 'تأجلت', 'تم التأجيل')
CANCELLED_WORDS = ('cancelled', 'canceled', 'abandoned', 'ملغاة', 'ملغي', 'ألغيت', 'إلغاء')


# Owner 2026-12-08 (parent): a served live file must not report an age it never measured. The worker's own
# serve-time stamper uses 300 s as the line between live and stale; this writer uses the same number so the two
# cannot disagree about the same document.
LANE_STALE_S = 300
# Owner 2026-12-17 (parent): the line that FAILS THE RUN is not the line the document calls itself live by.
# `LANE_STALE_S` is shared with the worker's serve-time stamper, and moving it would change what the served file says
# about itself on the screen - a claim, not a schedule. What fails the run is three missed polls: an ordinary delay
# passes, a lane that has actually stopped shows. One missed poll is not an outage, and a guard that fails a healthy
# run teaches people to walk past red - the disease this whole day is about.
LANE_POLL_CADENCE_S = 300   # the mirror's own cron, every five minutes
LANE_STALE_FAIL_S = 3 * LANE_POLL_CADENCE_S
# A live file whose rows did not change is still rewritten now and then, because a header left untouched for hours
# is the same lie in slower motion. Thirty minutes bounds it without turning an idle lane into a commit every run.
HEADER_MAX_DRIFT_S = 1800


def repair_minutes(rows):
    """Move a minute that is not a number into `minute_text`, where a display value belongs.

    2026-12-12 (owner): the served file carries 44 rows whose `minute` is the Arabic text «انتهت المباراة», left
    there by an older build and never rewritten because those fixtures are long finished. Refusing the write over
    them would stop the whole lane from publishing, so the row is corrected here instead: the text moves to
    `minute_text`, which is where it was always meant to be, and `minute` becomes the number or None. A row with no
    number keeps none - the text is not a minute and is not turned into one.
    """
    fixed = 0
    for row in rows or []:
        m = row.get('minute')
        if m is None or (isinstance(m, int) and not isinstance(m, bool)):
            continue
        text = str(m).strip()
        if text and not row.get('minute_text'):
            row['minute_text'] = text
        row['minute'] = tick_minute(m)
        fixed += 1
    if fixed:
        print('minute fields repaired: %d row(s) carried a value that is not a number in a number field' % fixed)
    return fixed


def check_minutes(rows):
    """Refuses the write when any row's `minute` is not a number, and says how many rows it walked.

    2026-12-12 (owner): the served file carried `"18'"` in `minute`, and the app reads that field with
    `toIntOrNull()`. The number was in the file, written in a shape nothing could read. A warning here would ship
    the same row again; the write stops instead, and the count is printed either way so a guard that walked
    nothing cannot read as a guard that passed.
    """
    seen = bad = numbers = none = 0
    for row in rows or []:
        seen += 1
        m = row.get('minute')
        if m is None:
            none += 1
        elif isinstance(m, bool) or not isinstance(m, int):
            bad += 1
            if bad <= 10:
                print('::error::minute is not a number on %s: %r' % (row.get('key') or row.get('id'), m))
        else:
            numbers += 1
    if bad:
        raise SystemExit('refused write: %d row(s) carry a minute that is not a number, of %d walked' % (bad, seen))
    print('minute fields: %d rows walked, %d carry a number, %d carry none' % (seen, numbers, none))
    return seen


def parse_utc(s):
    """An ISO instant from the lane, or None. The lane writes both '...Z' and '...123Z'."""
    if not s:
        return None
    try:
        d = dt.datetime.fromisoformat(str(s).replace('Z', '+00:00'))
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=dt.timezone.utc)
    return d


# Pipeline parent 2026-12-10: `paused` on the lane is the worker's `!st.active` - no match in play - which is a
# fact about the matches and already travels on the document as `paused`. Copying it into `lane_state` made a cycle
# that had just read the lane announce itself as stopped: the published live_ticks.json carried lane_state paused
# with generated_utc and served_at_utc the same second and age_s 0. A reader could not tell a working lane with
# nothing in play from a lane somebody turned off. `lane_state` now describes the cycle that wrote the file: live
# when it read and published, stale when the data it published is older than the worker's own line, unknown when
# there is no build time to measure - never paused, and never a word borrowed from another field.


def stamp_served(lane, now=None, state=None):
    """State the real write time and the real age of the data, on every write of live_ticks.json.

    Owner 2026-12-08 (parent): the served file carried generated_utc 2026-12-01T11:00:00.000Z, served_at_utc the
    same instant, age_s 0 and stale_ms 0, because this mirror republishes whatever document it read and never
    measured it. A file that reports its own age as zero while its data is seven days old is worse than one with
    no age at all: every reader that asks the file how fresh it is gets a false answer.

    generated_utc keeps the meaning it has for every other reader - when the lane built these bytes - so it is
    left exactly as the lane said. served_at_utc is when this write happened. age_s and stale_ms are measured
    between the two, and are null rather than 0 when the lane carries no build time. last_poll_utc is the lane's
    own poll time and is never moved to the write time: a write is not a poll.
    """
    now = now or dt.datetime.now(dt.timezone.utc)
    built = parse_utc(lane.get('generated_utc'))
    age = None if built is None else max(0, int(round((now - built).total_seconds())))
    lane['served_at_utc'] = now.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    lane['age_s'] = age
    lane['stale_ms'] = None if age is None else age * 1000
    # Owner 2026-12-17 (parent): the ceiling is measured on the POLL clock, not on `generated_utc`. Measured that
    # day: the served match_live.json carried generated_utc == last_read_utc == 23:01:13Z (correct), while the lane
    # document behind it carried generated_utc 2026-12-09T00:05:00Z - a build stamp nobody moved. A gate on the build
    # stamp would fail a correct file and pass a frozen one, depending on which of the two was lying that day. The
    # poll is the thing that has to happen every five minutes, so the poll is what the ceiling measures.
    _polled = parse_utc(lane.get('last_poll_utc'))
    lane['source_age_s'] = None if _polled is None else max(0, int(round((now - _polled).total_seconds())))
    _source_age = lane['source_age_s'] if lane['source_age_s'] is not None else age
    if state:
        # only the failed-read path passes this: the file must say it is old even when the age it can measure
        # looks young, because nothing was read this run.
        lane['lane_state'] = state
    elif _source_age is None:
        lane['lane_state'] = 'unknown'
    elif _source_age > LANE_STALE_S:
        lane['lane_state'] = 'stale'
    else:
        lane['lane_state'] = 'live'
    if _source_age is None or _source_age > LANE_STALE_S:
        print('lane document: %s old (last poll %s, built %s) - published as %s, and this run fails'
              % ('unknown age' if _source_age is None else '%d s' % _source_age, lane.get('last_poll_utc'),
                 lane.get('generated_utc'), lane['lane_state']))
    # Owner 2026-12-13 (parent): the header above answers "how old are these bytes", which is not the question the
    # screen asks. Measured 17:10Z-17:40Z: a challenge every five minutes and the first attempt after every pause
    # challenged again, four of twelve in-play rows 6 to 27 minutes old, and the file said `lane_state: live` with
    # `age_s: 4`. The two facts travel with the document now: whether the lane behind it could read at all, and
    # which in-play rows are past the app's own gate. Never measured as "not blocked" when /debug was not read.
    return lane


# The lane's own build stamp is a marker, not content: a poll that produced the same rows is not a change to the
# file, and treating it as one is what made an idle lane commit every five minutes. The rows are the body.
# The served header, the stamps and the guard list: everything on a lane file that describes the write rather than
# the rows. Taken from the one definition, so a field another reader counts as a write stamp cannot be counted as
# content here.
from stamp_fields import BODY_IGNORED_FIELDS as LANE_MARKER_FIELDS


# Owner 2026-12-09 (parent 00:16Z): the served row carried `stale: false` while the worker's own rule says true for
# the same row. `stale` is the one field on a live_ticks row that says "this number may be wrong", and it is read by
# the app and by this mirror (match_live's score_is_current = not stale), so a false there is a screen telling the
# reader a disputed score is settled. The rule below is the worker's own (worker/madrid-live.deployed: staleFlag),
# restated here and applied to every row this writer publishes, because the repo can recompute the field but cannot
# deploy the worker that writes it. A rule copied from the writer is still the writer's rule; nothing here decides
# what counts as stale.
STALE_STOP_WORDS = frozenset(['suspended', 'postponed', 'abandoned', 'cancelled', 'canceled', 'interrupted',
                              'متوقف', 'توقف', 'مؤجل', 'ملغي'])
IN_PLAY_STATUSES = ('LIVE', 'HT', '1H', '2H')


def row_has_read(row):
    """Whether this row carries a read at all: an instant, or the publisher's own count of seconds since one.

    One definition, shared by `stale_of_row`, `read_state_of_row` and `read_states`. Measured on the served file
    2026-12-17 (generated_utc 18:00:47.367Z, 436 rows): `read_at_utc` is present on 25 rows, `score_read_age_s` on
    435, and on only one row is neither there. Two readers of the same file disagreed about that: `row_read_age_s`
    counted the age as a read and `read_states` counted `read_at_utc` alone, so the counter published
    `never_read: 411` while the row beside it had been read twenty minutes earlier. A counter that counts a
    different thing from the rows it counts is the defect this file already has a word for.
    """
    age = row.get('score_read_age_s')
    if isinstance(age, (int, float)) and not isinstance(age, bool):
        return True
    for key in ('read_at_utc', 'ticks_read_at_utc', 'score_read_at_utc'):
        at = row.get(key)
        if isinstance(at, str) and at.strip():
            return True
    return False


def row_read_age_s(row, now=None):
    """How long ago this row's own data was read, in seconds, or None when the row carries no read at all.

    Owner 2026-12-11: the in-play branch below used to ask only for `source_quiet_s`, a field the worker does not
    write - it appears in 0 of 267 published rows and nowhere in worker/madrid-live.deployed - so `quiet_s` was
    always None and every in-play row came back `live_fresh` however long its source had been silent. The gate was
    measuring a value nothing publishes, which is the same failure as measuring the file's age: a green result that
    says nothing about the row.

    The row does carry its own read: `score_read_age_s` is the publisher's count of seconds since it last read this
    match, and `read_at_utc` is the instant that count starts from. Both are read here, in that order, because the
    age is the publisher's own number while the instant needs a clock on our side.
    """
    # 2026-12-17 (parent 20:31 EET): the freshest of the two, not the first one found. Measured on the served file:
    # 2026-12-17|17:30|ys:2529|ys:150414 carries score_read_at_utc 17:36:08Z with age 1479 s and its own read_at_utc
    # 17:56:30Z - a batch stamp 20 minutes older than the read the row itself records. Taking the age first made a
    # row read 4.3 minutes ago look quiet for 24.6, which is a flag on a match that was being read while the flag
    # said nobody was reading it. Two clocks on one row: the smaller age is the one the row can prove.
    ages = []
    age = row.get('score_read_age_s')
    if isinstance(age, (int, float)) and not isinstance(age, bool):
        ages.append(max(0, int(age)))
    at = row.get('read_at_utc')
    if isinstance(at, str) and at and now is not None:
        try:
            t = dt.datetime.fromisoformat(at.replace('Z', '+00:00'))
        except ValueError:
            t = None
        if t is not None:
            if t.tzinfo is None:
                t = t.replace(tzinfo=dt.timezone.utc)
            ages.append(max(0, int((now - t).total_seconds())))
    return min(ages) if ages else None


_MAX_KICK_MIN = None


def max_kick_minutes():
    """How long a started fixture can run, from the worker that owns the number (live_window reads it from /debug).

    Read once per process and kept: stale_of_row runs on every row of the file, and a network call per row is not a
    rule, it is a stall. The number's own docstring says which source it came from and labels the fallback.
    """
    global _MAX_KICK_MIN
    if _MAX_KICK_MIN is None:
        try:
            _MAX_KICK_MIN = live_window.read_max_kick_min()[0]
        except Exception:  # noqa: BLE001 - a number from nowhere is worse than the widest window
            # 2026-12-17 (parent 22:50 Cairo): no silent fallback number. The widest window keeps a row longer, which
            # is the safe direction, and it says so once instead of passing a narrow number off as the worker's.
            _MAX_KICK_MIN = live_window.WIDEST_MAX_KICK_MIN
            print('::warning::live window unavailable (%s) - using the widest window %d min'
                  % (type(_).__name__, _MAX_KICK_MIN))
    return _MAX_KICK_MIN


def read_at_of_row(row, now=None):
    """When this row's data was last read: its own instant, or `now` minus the age the publisher counted."""
    at = parse_utc(row.get('read_at_utc') or row.get('ticks_read_at_utc') or row.get('score_read_at_utc'))
    if at is not None:
        return at
    age = row_read_age_s(row, now)
    if age is None or now is None:
        return None
    return now - dt.timedelta(seconds=age)


def read_before_the_whistle(row, now=None):
    """A finished row whose last read is older than its own match could have been - never read after the end.

    2026-12-17 (parent 20:31 EET): "صف خلص وآخر قراية له من 11 يوم - ده العيب." Age alone is not the defect: a row
    for a fixture that has not started may be days old and is not stale for it. A finished row is different - the
    result has to be read once after the whistle and then it is closed. So the age is measured against the fixture's
    own kickoff (the key states it) plus the window the worker publishes for how long a started match can run.
    Returns the read instant when the read happened before that, None otherwise or when the row cannot be dated.
    """
    at = read_at_of_row(row, now)
    if at is None:
        return None
    kickoff = live_window.kickoff_from_key(str(row.get('match_key') or ''))
    if kickoff is None:
        return None
    if at < kickoff + dt.timedelta(minutes=max_kick_minutes()):
        return at
    return None


def stale_of_row(row, quiet_s=None, now=None):
    """(stale, reason) for one published live_ticks row, read from the row's own fields.

    A finished row is exposed when its own confidence marks the score disputed or when the source's word says the
    match stopped short; a row in play is exposed when its own data was last read more than three minutes ago; a row
    built as coverage 'score_only' carries a claim and no evidence, so it is exposed by construction. Everything else
    is settled and says so.

    The same branches as the worker's staleFlag(), measured 2026-12-18 01:01Z on 2026-12-17|18:00|ys:494050|ys:9867
    (Andorra x Tenerife, FT 1-1, shootout 1-3): the worker used to publish `stale: false, stale_reason: null` for a
    row whose own `confidence.score` is `disputed`, because its staleFlag() had no branch for a finished row at all -
    one expression, `(now-lastSeenAt) > 180e3 && status === 'LIVE'`. The branch was added to the worker on
    2026-12-18 (worker/madrid-live.deployed, the row's `stale`/`stale_reason`), so both routes now name the same
    row `ft_sources_disagree`. A docstring that claimed "same branches, same order, same reasons and same words"
    before the branch existed is what let the gate go blind to the difference: the gate reads the mirror, the
    screen reads the worker. A guard that compares the two routes and names any difference is still owed.
    """
    st = str(row.get('status') or '').upper()
    tx = str(row.get('status_text') or '').strip().lower()
    conf = str(((row.get('confidence') or {}).get('score')) or 'none').strip().lower()
    if st in IN_PLAY_STATUSES:
        # 2026-12-17 (parent 20:30 EET): a row in play is not stale for being one cycle old. The window was 180 s
        # against a lane that runs every few minutes, so 2026-12-17|17:30|ys:2529|ys:150414 flipped true with a
        # read 4.3 minutes old while the match was being played. It is READ_WINDOW_MIN now - the same window the
        # file already publishes in `read_states` - so one quiet cycle is not an exposure and a source that really
        # went silent still is.
        age = row_read_age_s(row, now)
        if age is None:
            age = quiet_s if isinstance(quiet_s, int) and not isinstance(quiet_s, bool) else None
        if not row_has_read(row) and age is None:
            # nothing was ever read and no caller measured a silence either: not "fresh", not "quiet"
            return False, 'never_read'
        q = age is not None and age > READ_WINDOW_MIN * 60
        return q, ('live_source_quiet' if q else 'live_fresh')
    if st == 'FT':
        if conf == 'disputed':
            return True, 'ft_sources_disagree'
        if tx in STALE_STOP_WORDS:
            return True, 'ft_stopped_short'
        if read_before_the_whistle(row, now):
            return True, 'finished_not_read_after_the_whistle'
        return False, 'ft_agreed'
    if not row_has_read(row):
        # a row nobody has read has nothing that can be stale, and it must not be published as settled either:
        # `read_state: never_read` is the word for it, and it is written on the row by normalise_lane_rows.
        return False, 'never_read'
    if str(row.get('coverage') or '') == 'score_only':
        # the row was read, and it still carries a claim with no page behind it: score_only is the source's word
        # for a score read off a scores feed rather than the match page.
        return True, 'score_only_claim'
    return False, 'not_played'


def mark_disputed_score(row):
    """Name a disputed score's disagreement and every source's number. Never chooses between two numbers.

    Owner 2026-12-09 (parent 00:16Z): "لو المصدرين متعارضين، النتيجة تطلع موسومة بالخلاف مع مصدر كل رقم — مش رقم
    واحد وخلاص." The number the row already carries is left exactly as it is; what changes is that the row stops
    being a bare number with a flag beside it and starts saying which source gave the number, what the raw field
    said, and which sources have no number at all. A row that says `disputed` and shows nothing else has told the
    reader not to trust the number and shipped it in the same breath.
    """
    conf = str(((row.get('confidence') or {}).get('score')) or '').strip().lower()
    if conf != 'disputed':
        return 0
    ev = [{'source': str(row.get('score_source') or 'unstated'),
           'home': row.get('home_goals'), 'away': row.get('away_goals'),
           'state': 'published',
           'note': 'the number this row publishes, from the source named here and nowhere else'}]
    folded = row.get('score_365_folded')
    if isinstance(folded, dict):
        ev.append({'source': '365scores', 'field': 'score_365_folded',
                   'home': folded.get('home'), 'away': folded.get('away'), 'state': 'raw_field',
                   'note': 'the source\'s own score field; it folds shootout kicks in, so it is not the match score'})
    covered = row.get('covered_by')
    if isinstance(covered, dict):
        for src, state in sorted(covered.items()):
            entry = {'source': src, 'state': str(state)}
            if str(state) == 'seen':
                entry['home'] = row.get('home_goals')
                entry['away'] = row.get('away_goals')
                entry['note'] = ('the number this row publishes is attributed to %s'
                                 % (row.get('score_source') or 'unstated'))
            else:
                entry['home'] = None
                entry['away'] = None
                entry['note'] = 'this source has no number on the row'
            ev.append(entry)
    row['score_state'] = 'disputed'
    row['score_evidence'] = ev
    return 1


def normalise_lane_rows(lane):
    """Make every row this writer publishes agree with its own fields. Returns (stale_rows, disputed_rows).

    Applied to the document before it is written, to all of its rows and not only the ones a gate named: a rule
    enforced on the row that failed is a rule that passes the same defect everywhere else.
    """
    if not isinstance(lane, dict):
        return 0, 0
    rows = lane.get('matches')
    if not isinstance(rows, dict):
        return 0, 0
    stale_rows = disputed = 0
    # the document's own clock: a row that carries an age and no instant can only be dated against this
    _now = parse_utc(lane.get('generated_utc'))
    for row in rows.values():
        if not isinstance(row, dict):
            continue
        was = row.get('stale')
        stale, reason = stale_of_row(row, row.get('source_quiet_s'), _now)
        # Owner 2026-12-09 (parent 00:16Z): the recomputation may add an exposure and may never remove one. A
        # finished row that already said stale:true keeps saying it - the file's own warning is not this pass's to
        # withdraw, and a row that has stopped being re-read is exactly the case the flag exists for. A row in play
        # is the exception: its source can come back, and there the recomputed answer governs, as it does in the
        # worker that writes it.
        if was is True and not stale and str(row.get('status') or '').upper() not in IN_PLAY_STATUSES:
            stale, reason = True, (row.get('stale_reason') or 'carried_exposure')
        row['stale'] = stale
        row['stale_reason'] = reason
        # 2026-12-17 (parent 20:30 EET): "الصف اللي مالوش قراية يتكتب عليه unread صريح، مش stale: false. الغياب مش
        # شهادة." A row nobody has read says so on the row itself and carries no freshness claim at all; the file's
        # counter and the row now use the same three words, from read_state_of_row.
        row['read_state'] = read_state_of_row(row)
        if reason == 'never_read':
            # no freshness claim either way, and the reason already says which fact this is
            row.pop('stale', None)
            stale = False
        # a verified score names the read it was checked against, so it cannot sit on a row with no read instant
        if row.get('score_verified') is True and not (row.get('read_at_utc') or row.get('ticks_read_at_utc')
                                                      or row.get('score_read_at_utc')):
            row['score_verified'] = False
            row['score_verified_refused'] = ('no read_at_utc on the row: a verified score has to name the read it '
                                             'was checked against, and an age with no instant cannot be checked')
        if stale:
            stale_rows += 1
        disputed += mark_disputed_score(row)
    return stale_rows, disputed


def lane_body(doc):
    if not isinstance(doc, dict):
        return doc
    return {k: v for k, v in doc.items() if k not in LANE_MARKER_FIELDS}


def shape_live_rows(live):
    """Add the state contract's fields to every match_live row (docs/state-contract.md Annex B)."""
    try:
        import published_state as P
    except ImportError:  # running from another cwd
        import sys as _sys
        _sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import published_state as P
    added = ('provenance_state', 'match_status', 'carried_from', 'reads', 'fields')
    count = 0
    for row in live.get('rows') or []:
        shaped = P.shape_row(row)
        for key in added:
            if key in shaped:
                row[key] = shaped[key]
        count += 1
    return count


# 2026-12-15 (parent 22:03 Cairo): the worker publishes this counter in /debug, and /debug is not what the app reads -
# the app reads live_ticks.json. A counter that exists only where nobody looks is the same as no counter: the whole
# point of `read_state` is that a row nobody has ever read stops looking like a quiet row. So the same three words are
# counted here, on the rows this file publishes, and written into the file beside them.
READ_WINDOW_MIN = 10
LIVE_CLAIMS = ('live', 'in_play', 'ht', '1h', '2h', 'et', 'p')
READ_STATE_RULE = (
    'never_read = no read on the row at all - no instant and no age; read = it carries one (an instant, or the '
    'publisher\'s own count of seconds since one); read_stale = it carries one older than READ_WINDOW_MIN (%d min) and '
    'was claiming LIVE or HT, so it was demoted for it. A finished row whose last read is old is `read`, not stale: '
    'it claims nothing current. no_instant counts rows that carry an age and no instant, so a read a reader cannot '
    'date is named instead of passing as a dated one. Counted on the rows this document publishes, from the same '
    'function that writes `read_state` on each row. should_have_been_read counts the rows that were owed a read '
    'and did not get one - a row in play past the window, a finished row never read after its own whistle, a '
    'score-only row still claiming a number - so the number answers "how many rows should have been read and were '
    'not" rather than "how many rows are old".'
    % READ_WINDOW_MIN)


def read_state_of_row(row, now=None):
    """'never_read' | 'read_stale' | 'read' for one row - the three words the file publishes, from one place."""
    if not row_has_read(row):
        return 'never_read'
    age = row_read_age_s(row, now)
    claims_live = str(row.get('status') or '').strip().lower() in LIVE_CLAIMS
    if age is not None and claims_live and age > READ_WINDOW_MIN * 60:
        return 'read_stale'
    return 'read'


def read_states(matches, now=None):
    """{at, counts:{read, read_stale, never_read, no_instant}, rule} for the rows this file publishes.

    2026-12-17 (parent 20:30 EET): the counts come from read_state_of_row, so the counter and the row cannot
    disagree again, and `no_instant` names the third fact the two old readers each half-saw: 410 of 436 served rows
    carried `score_read_age_s` and no `read_at_utc`, which is a read with no instant to check it against - not an
    unread row, and not a row a reader can date either.
    """
    now = now or dt.datetime.now(dt.timezone.utc)
    counts = {'read': 0, 'read_stale': 0, 'never_read': 0, 'no_instant': 0, 'should_have_been_read': 0}
    rows = list(matches.values()) if isinstance(matches, dict) else list(matches or [])
    for row in rows:
        if not isinstance(row, dict):
            continue
        counts[read_state_of_row(row, now)] += 1
        if stale_of_row(row, None, now)[0]:
            counts['should_have_been_read'] += 1
        raw = row.get('read_at_utc') or row.get('ticks_read_at_utc') or row.get('score_read_at_utc')
        if row_has_read(row) and not raw:
            counts['no_instant'] += 1
    return {'at': now.strftime('%Y-%m-%dT%H:%M:%S.%f')[:-3] + 'Z', 'counts': counts, 'rule': READ_STATE_RULE}


def source_degraded_from_origin(root):
    """`source_degraded` as origin/main carries it, or [] when git cannot answer.

    Owner 2026-12-16 20:41 (parent): the field is not measured on this path, and the file on disk cannot be trusted
    to still hold it - measured on run 4383, where the disk copy was empty while origin/main carried eleven rows and
    the content guard refused the push for removing them. The base the guard compares against is origin/main, so
    that is the copy to carry forward.
    """
    try:
        out = subprocess.run(['git', 'show', 'origin/main:live_ticks.json'], cwd=root,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return []
    if out.returncode != 0 or not out.stdout:
        return []
    try:
        doc = json.loads(out.stdout.decode('utf-8'))
    except ValueError:
        return []
    rows = doc.get('source_degraded') if isinstance(doc, dict) else None
    return rows if isinstance(rows, list) else []


def publish_lane(root, lane, now=None, state=None):
    """Write live_ticks.json with an honest header, and stay quiet when only the clock moved.

    The header is stamped on every write. A run whose rows are identical to the file's writes nothing while the
    stored header is still close enough to the truth (under HEADER_MAX_DRIFT_S) and still names the same state,
    so an idle lane does not commit every five minutes; it writes as soon as either would be wrong. Returns the
    same (changed, stamp) save_feed does, with (False, None) when the file was left alone.
    """
    p = os.path.join(root, 'live_ticks.json')
    prev = None
    try:
        with io.open(p, encoding='utf-8') as f:
            prev = json.load(f)
    except (IOError, OSError, ValueError):
        prev = None
    # Owner 2026-12-16 16:05Z, measured on run 49840276319 at 16:01:30Z: this path publishes the document it read
    # from the worker, and that document does not carry `source_degraded` - the previous file does. Writing the lane
    # over it removed the 11 rows origin/main carries, and the content guard refused the push for it on every cycle:
    #   live_ticks.json (rows:source_degraded): {'base_rows': 11, 'local_rows': 0, 'missing_rows': 11}
    # The same fix went into live_job.py first, which is the fallback; this is the writer that runs most of the day.
    # A field this path does not measure is carried forward, never emptied.
    # Owner 2026-12-16 20:41 (parent): the disk copy was empty on run 4383 even though origin/main carried the 11
    # rows, and the branch above did not fire - so the rows were lost with the file on disk still clean at the start
    # of the job. Read the list from origin/main when the disk copy has none, and say the number on every run,
    # including zero, so the next log names which source answered.
    _from = None
    if not lane.get('source_degraded'):
        if isinstance(prev, dict) and prev.get('source_degraded'):
            lane['source_degraded'] = prev['source_degraded']
            _from = 'the previous document'
        else:
            _base = source_degraded_from_origin(root)
            if _base:
                lane['source_degraded'] = _base
                _from = 'origin/main'
        print('source_degraded: preserved %d row(s) from %s (this path does not measure it)'
              % (len(lane.get('source_degraded') or []), _from or 'nowhere - both sources were empty'))
    else:
        _from = 'the lane itself'
        print('source_degraded: preserved %d row(s) the lane measured itself' % len(lane['source_degraded']))
    # Owner 2026-12-17 (parent): "صف محمول من غير مصدر مكتوب = صف مجهول المنشأ". The line above says in its own words
    # that this path does not measure the state - so the row has to say who measured it and why it is still here.
    # The count travels in the document; a row with no reason is a row nobody can explain, and the run is red for it.
    _carried = [r for r in (lane.get('source_degraded') or []) if isinstance(r, dict)]
    _no_reason = 0
    for _row in _carried:
        if not _row.get('carried_from'):
            _row['carried_from'] = _from or 'unknown: neither the previous document nor origin/main carried it'
        if not str(_row.get('carried_reason') or '').strip():
            _row['carried_reason'] = ('this writer reads the worker document, which does not carry source_degraded, '
                                      'so the row is republished as it was last measured')
        if not _row.get('carried_from') or not str(_row.get('carried_reason') or '').strip():
            _no_reason += 1
    lane['carried_rows'] = len(_carried)
    lane['carried_without_reason'] = _no_reason
    print('source_degraded: carried %d row(s) | %d without a written reason'
          % (lane['carried_rows'], _no_reason))
    # Owner 2026-12-09 (parent 05:25Z): two rules on the row, before this payload is allowed to replace the file.
    # b876363de replaced 31 rows the lane had written - 30 of them FT -> FT where only the provenance moved, and
    # one FT -> LIVE from a schedule-derived status that stayed on the screen for 176 minutes. scripts/lane_guard.py
    # owns the rules; every row they hold is printed here and carried in the document as `guard`.
    if isinstance(prev, dict) and isinstance(lane.get('matches'), dict):
        guarded, held = lane_guard.guard_map(prev.get('matches') or {}, lane['matches'])
        lane['matches'] = guarded
        if held:
            lane['guard'] = held[:50]
            print('row guard: %d row(s) held | %s' % (
                len(held), ', '.join('%s=%s' % (n['held'], n['key']) for n in held[:5])))
    # Owner 2026-12-09 (parent 00:16Z): the row's own fields decide its stale flag and its disagreement block,
    # before the document replaces the file. The worker's literal says stale:false on a row whose confidence says
    # disputed; this pass is what stops that literal reaching a screen.
    stale_rows, disputed = normalise_lane_rows(lane)
    if stale_rows or disputed:
        print('row honesty: %d stale row(s), %d disputed score(s) named'
              % (stale_rows, disputed))
    stamp_served(lane, now, state=state)
    # 2026-12-15 (parent 22:03 Cairo): the counter goes in the file the app reads, not only in /debug.
    _rs = read_states(lane.get('matches'), now)
    lane['read_states'] = _rs
    print('read states: %d read | %d read_stale | %d never_read (of %d published row(s))'
          % (_rs['counts']['read'], _rs['counts']['read_stale'], _rs['counts']['never_read'],
             sum(_rs['counts'].values())))
    # the counter carries the time it was counted at, so it must be compared by its counts and not by that stamp -
    # otherwise an idle lane rewrites the file every cycle, which is the thing the header drift rule exists to stop.
    def _body(doc):
        if not isinstance(doc, dict):
            return doc
        out = {k: v for k, v in doc.items() if k not in LANE_MARKER_FIELDS}
        rs = out.get('read_states')
        if isinstance(rs, dict):
            out['read_states'] = {'counts': rs.get('counts')}
        return out
    if isinstance(prev, dict) and _body(prev) == _body(lane):
        at = parse_utc(prev.get('served_at_utc'))
        drift = None if at is None else (now or dt.datetime.now(dt.timezone.utc)) - at
        if prev.get('lane_state') == lane.get('lane_state') and drift is not None \
                and drift.total_seconds() <= HEADER_MAX_DRIFT_S:
            return False, None
    return save_feed(p, lane)


def publish_stale_header(root, reason):
    """Republish the file already on disk with a measured age, after a read that failed."""
    p = os.path.join(root, 'live_ticks.json')
    try:
        with io.open(p, encoding='utf-8') as f:
            doc = json.load(f)
    except (IOError, OSError, ValueError):
        print('stale header: no published live_ticks.json to restamp (%s)' % reason)
        return None
    if not isinstance(doc, dict):
        print('stale header: published live_ticks.json is not an object (%s)' % reason)
        return None
    doc['served_from'] = 'repo'
    ch, stamp = publish_lane(root, doc, state='stale')
    print('stale header published (%s) | changed %s | marker %s' % (reason, ch, stamp))
    return stamp


def void_state(t):
    """postponed / cancelled when the lane's own status text says so, else None.

    The lane's `status` comes from the score field, which prints FT for a fixture that never kicked off; the
    status text beside it is the only place the postponement is said out loud.
    """
    text = str((t or {}).get('status_text') or '').strip().lower()
    for w in POSTPONED_WORDS:
        if w in text:
            return 'postponed'
    for w in CANCELLED_WORDS:
        if w in text:
            return 'cancelled'
    return None


# Owner 2026-12-07 (parent 20:43): the worker lane reports status 'delayed' with status_text 'Delayed' for nine
# fixtures, and this mirror had no mapping for the word, so the row lost its state altogether - status None. A
# fixture that is still going to be played, later than announced, is not a row that says nothing: the source said
# "delayed", and that is the statement the row has to carry. It maps to scheduled with the word kept on the row.
# resolve_status is deliberately untouched: that rule answers a different question (a kickoff that has passed with
# no result and no word from any source), and a status word the lane did state is not that case.
DELAYED_STATUSES = ('DELAYED', 'DELAY')


# Owner 2026-12-13 (parent): the worker stops calling a fixture delayed after 180 minutes and marks it unknown.
# This mirror kept writing `scheduled`/`delayed` for ever, so the worker received a lie and cleaned it up instead of
# receiving the truth - and one defence in front of a source that lies is the same row repaired 24 times a day.
DELAYED_MAX_MINUTES = 180
DELAYED_PASSED_REASON = ('the lane still reports the kick-off as delayed %d minutes after it was due, and a fixture '
                         'is not "about to start" three hours late: the row stops repeating the source word and says '
                         'the state is unknown' % DELAYED_MAX_MINUTES)


def delayed_window_passed(row, now_iso):
    """Whether a delayed row is past the window in which that word can still be true."""
    kickoff = parse_utc(row.get('kickoff_utc'))
    now = parse_utc(now_iso)
    if kickoff is None or now is None:
        return False
    return (now - kickoff) >= dt.timedelta(minutes=DELAYED_MAX_MINUTES)


def clear_status_fields(row):
    """Drop the descriptive fields a previous state wrote, at the moment the state changes.

    Owner 2026-12-13 (parent): `status_note`, `status_reason` and their kind describe a state; one that outlives it
    is a lie that arrives later. The row keeps no note it can no longer stand behind.
    """
    for field in ('status_note', 'status_reason'):
        row.pop(field, None)
    return row


def lane_status(st, row=None, now_iso=None):
    """(status, status_note) for a lane status word, or None when this mirror has no mapping for it."""
    if str(st or '').strip().upper() in DELAYED_STATUSES:
        if row is not None and delayed_window_passed(row, now_iso):
            return 'unknown', 'delayed_window_passed'
        return 'scheduled', 'delayed'
    return None


def goals(v):
    """A goal count, or None. -1 is the source's 'no score' and can never be a number of goals."""
    if isinstance(v, int) and not isinstance(v, bool) and v >= 0:
        return v
    return None


# The shape a goal is published in, taken from the per-match documents rather than invented here: minute, team,
# player_ar, player_photo, type, assist_ar, name_missing_reason, source_urls - plus state, only on a cancelled goal.
# 2026-12-12 (parent): state carried confirmed/unconfirmed for every goal and no screen read it; the cancelled
# marker is the one value a reader acts on, and name_missing_reason is now always present (null when named) so a
# reader never has to tell "no reason" from "the field was never written". A second shape for the same fact on a
# second screen is how two screens end up disagreeing about who scored.
GOALS_NO_EVENTS = 'the lane carried no events list for this fixture'


def normalise_goal_shape(live):
    """Make every published goal row carry the same keys, for rows written before this shape existed.

    Owner 2026-12-12 (parent): a goal row is one shape in both files. `state` is kept only on a cancelled goal,
    the one value a reader acts on; `name_missing_reason` is always present and null when nothing is missing, so
    a reader never has to tell "no reason" from "the field was never written". save_feed only writes when the
    body changed, so this pass is what makes the old rows conform: it changes them once, then reports 0.
    """
    changed = 0
    for row in (live.get('rows') or []):
        for g in (row.get('goals') or []):
            if not isinstance(g, dict):
                continue
            hit = False
            if 'state' in g and g.get('state') != 'cancelled':
                g.pop('state', None); hit = True
            if 'name_missing_reason' not in g:
                nm = g.get('player_ar')
                named = isinstance(nm, str) and nm.strip() and not nm.strip().startswith('\u0647\u062f\u0641')
                g['name_missing_reason'] = None if named else 'reason_not_recorded'
                hit = True
            if hit:
                changed += 1
    return changed


def lane_goals(t, home_ar=None, away_ar=None):
    """(goals, None) as this tick states them, or (None, why it states none).

    A goal needs a whole-number minute and a side, because a row in this list is placed on one of two teams at one
    instant; anything the lane carries without both is dropped here rather than published at minute 0 or on the wrong
    side. A name is copied when the lane has one. When it has none the row still says who scored, by the team: "هدف
    <team>" - a goal with no name at all reads as a broken screen, and a goal with the team's name reads as a source
    that has not named the scorer yet. The two are different things to the person reading it, and only one of them
    looks like a fault. The fallback keeps the field's own shape - one goal row has one key set, shared with the
    per-match documents - and carries its meaning in the text: it starts with "هدف", which no player name does.
    """
    ev = (t or {}).get('events')
    if not isinstance(ev, list):
        return None, GOALS_NO_EVENTS
    out = []
    for e in ev:
        if not isinstance(e, dict) or e.get('type') != 'goal':
            continue
        m, team = e.get('minute'), e.get('team')
        if not isinstance(m, int) or isinstance(m, bool) or team not in ('home', 'away'):
            continue
        nm = e.get('player_name') or e.get('player')
        asst = e.get('assist_name') or e.get('assist')
        nm = nm.strip() if isinstance(nm, str) and nm.strip() else None
        # owner rule 2026-12-11 (parent): no Latin name on the screen. The lane copies the name it was given, and
        # the source prints some of them in Latin - 420 of the 626 distinct scorer names on 2026-12-11 were a name
        # the map already holds in Arabic. Asking the map is not inventing: a name it does not hold stays exactly
        # as the lane printed it.
        if nm:
            nm = names_rule.arabic_from_map(nm) or nm
        if isinstance(asst, str) and asst.strip():
            asst = names_rule.arabic_from_map(asst.strip()) or asst
        team_ar = home_ar if team == 'home' else away_ar
        fallback = None if nm else (('هدف %s' % team_ar) if isinstance(team_ar, str) and team_ar.strip() else None)
        out.append({'minute': m, 'team': team,
                    'player_ar': nm or fallback,
                    'player_script': name_script.script_of(nm),
                    'assist_script': name_script.script_of(asst.strip() if isinstance(asst, str) else None),
                    'player_photo': (e.get('player_photo') or None) if isinstance(e.get('player_photo'), str) else None,
                    'type': 'goal',
                    'assist_ar': asst.strip() if isinstance(asst, str) and asst.strip() else None,
                    **({'state': 'cancelled'} if e.get('state') == 'cancelled' else {}),
                    'name_missing_reason': None if nm else (e.get('name_missing_reason') or 'reason_not_recorded'),
                    'source_urls': [],
                    'source': 'live-lane/' + str(t.get('status_source') or 'unstated')})
    return out, None


# Owner 2026-12-07 (parent): a shootout is a number a source publishes, never one this file computes. The lane's
# payload carries score_365_folded beside the match score, and subtracting one from the other published a 2-2
# shootout for a match LiveScore had already decided 4-3 - and the difference moved between two reads ten minutes
# apart, which is what makes any subtracted number unsafe.
SHOOTOUT_KEYS = ('shootout', 'shoot_out', 'penalties', 'pens')


def source_shootout(t):
    """(value, refusal) for a shootout the lane says a source published. Exactly one of the two is None.

    Only a dict with a whole-number pair and a non-empty source string is carried. Anything else - a bare pair, a
    string, a number, or a dict that cannot name who published the kicks - is refused and named, because a shootout
    that cannot say where it came from is the subtracted number this rule exists to keep off the screen.
    """
    for k in SHOOTOUT_KEYS:
        if k not in (t or {}):
            continue
        v = t.get(k)
        if v is None or v == {}:
            continue
        if not isinstance(v, dict):
            return None, '%s is not an object' % k
        h, a = v.get('home'), v.get('away')
        if not (isinstance(h, int) and not isinstance(h, bool) and isinstance(a, int) and not isinstance(a, bool)):
            return None, '%s has no whole-number pair' % k
        src = v.get('source') or t.get('shootout_source')
        if not (isinstance(src, str) and src.strip()):
            return None, '%s names no source' % k
        return {'home': h, 'away': a, 'source': src.strip()}, None
    return None, None


def derived_score(t, row):
    """The score this row would take if the lane printed it as folded minus a shootout, or None.

    Owner 2026-12-07 (parent): a match score must come from a field that does not contain the kicks. The lane
    counted the pen_shootout events it happened to catch, called that the shootout, and computed the score as
    score_365_folded minus it. On Italy U17 x Brazil U17 it caught four of ten kicks, so a 0-0 that went to kicks
    was published as 1-0 with a 2-2 shootout. Both numbers were wrong from the same subtraction, so the mirror
    refuses a score that equals the folded value minus a shootout it carries, and names the three numbers.
    """
    fold = (t or {}).get('score_365_folded')
    if not isinstance(fold, dict):
        return None
    fh, fa = fold.get('home'), fold.get('away')
    h, a = goals(t.get('home_goals')), goals(t.get('away_goals'))
    if not all(isinstance(v, int) and not isinstance(v, bool) for v in (fh, fa, h, a)):
        return None
    for k in SHOOTOUT_KEYS:
        shot = t.get(k)
        if not isinstance(shot, dict) or not shot:
            continue
        sh, sa = shot.get('home'), shot.get('away')
        if not all(isinstance(v, int) and not isinstance(v, bool) for v in (sh, sa)):
            continue
        if (fh - sh, fa - sa) == (h, a):
            return {'folded': {'home': fh, 'away': fa}, 'shootout': {'home': sh, 'away': sa},
                    'printed_as_score': {'home': h, 'away': a}}
    return None


def fold_disagreement(t, shot, row):
    """A folded number that disagrees with the published shootout is recorded, and the published one wins."""
    fold = (t or {}).get('score_365_folded')
    if not isinstance(fold, dict):
        return None
    fh, fa = fold.get('home'), fold.get('away')
    sh, sa = row.get('score_home'), row.get('score_away')
    if not all(isinstance(v, int) and not isinstance(v, bool) for v in (fh, fa, sh, sa)):
        return None
    computed = {'home': fh - sh, 'away': fa - sa}
    if computed == {'home': shot['home'], 'away': shot['away']}:
        return None
    return {'computed': computed, 'published': {'home': shot['home'], 'away': shot['away']},
            'note': ('the lane also carries score_365_folded, and folding it against the match score would give '
                     '%d-%d; the published shootout %d-%d is kept because a source published the kicks'
                     % (computed['home'], computed['away'], shot['home'], shot['away']))}


def translate_lane_keys(lane, root):
    """Give each live tick the centre's match_key, so the app can find the fixture it belongs to.

    Owner 2026-12-08 (parent): the app joins a tick to a centre row by exact string equality with that row's
    match_key (LiveMatch.kt rowToInfo -> key = match_key; MatchRepository ticks[it.key]). The lane keys its
    matches the way its source names them, so 152 of 175 keys matched no centre row and could never reach the
    screen. match_stats.json publishes the bridge in `key_map` (a retired or legacy key -> the centre's key);
    this applies it and changes nothing else. A key the map does not carry is published exactly as it arrived,
    so the worst case is today's behaviour, never a break.
    """
    try:
        with open(os.path.join(root, 'match_stats.json'), encoding='utf-8') as f:
            km = (json.load(f) or {}).get('key_map') or {}
    except Exception as e:
        print('live keys: key_map unreadable (%s) - every key published as it arrived' % e)
        return 0, 0, []
    # The centre's own bridge is the second source: 464 rows carry `legacy_keys`, and every key key_map lacks is
    # there. Both are the centre's published names for its own rows, so neither is a name match made here.
    try:
        with open(os.path.join(root, 'match_center.json'), encoding='utf-8') as f:
            legacy = {}
            for row in (json.load(f) or {}).get('matches') or []:
                for lk in row.get('legacy_keys') or []:
                    legacy.setdefault(lk, row.get('match_key'))
    except Exception as e:
        print('live keys: centre legacy_keys unreadable (%s) - key_map alone' % e)
        legacy = {}
    matches = lane.get('matches') or {}
    out, moved, missing = {}, 0, []
    for k, v in matches.items():
        target = km.get(k) or legacy.get(k)
        if target and target not in matches and target not in out:
            out[target] = v
            moved += 1
        else:
            out[k] = v
            if not target:
                missing.append(k)
    lane['matches'] = out
    return moved, len(out) - moved, missing


def sanitise_lane(lane):
    """Make -1 impossible in the file this mirrors, and stop calling a postponed match FT.

    Returns the number of values refused. The raw print is kept beside the null (`score_rejected`, and
    `source_printed` on the folded field) so nothing about the source's own output is lost.
    """
    refused = 0
    for m in (lane.get('matches') or {}).values():
        if not isinstance(m, dict):
            continue
        for f in ('home_goals', 'away_goals'):
            v = m.get(f)
            if isinstance(v, int) and not isinstance(v, bool) and v < 0:
                m[f] = None
                # the raw print is recorded as prose, never as a goal count: a field that looks like a score and
                # holds -1 is what the gate reads as a score of minus one, which is the defect this refuses
                m.setdefault('score_refused', []).append(f + ': source printed a negative goal count')
                refused += 1
        fold = m.get('score_365_folded')
        if isinstance(fold, dict):
            for f in ('home', 'away'):
                v = fold.get(f)
                if isinstance(v, int) and not isinstance(v, bool) and v < 0:
                    fold[f] = None
                    fold.setdefault('source_printed', {})[f] = v
                    refused += 1
            if fold.get('home') is None and fold.get('away') is None:
                fold['note'] = (fold.get('note') or 'source printed no score') + '; refused: no score carried'
            fold.pop('source_printed', None)
        st = void_state(m)
        if st:
            m.setdefault('status_read', m.get('status'))
            m['status'] = st.upper()
    return refused


def fetch_game(gid):
    req = urllib.request.Request(quote_url(GAME_URL + str(gid)), headers=UA)
    return json.loads(urllib.request.urlopen(req, timeout=15).read()).get('game') or {}


def member_names(game):
    out = {}
    stack = [game.get('members') or []]
    while stack:
        for x in stack.pop():
            if isinstance(x, list):
                stack.append(x)
            elif isinstance(x, dict) and x.get('id') is not None and x.get('name'):
                out[x['id']] = x['name']
    return out


def resolve_goal_names(lane, fetch=fetch_game, sleep=0.3):
    """Fill missing scorer/assist names on lane goal events from the 365scores game payload
    (event.playerId looked up in the payload's members list). Public endpoint, polite rate, capped per run.
    Only events whose name is missing are touched; an event is resolved only when exactly one 365 goal event
    matches its minute (or its position among same-minute goals). Returns number of events filled."""
    filled = fetched = 0
    budget_exhausted = no_game_id = ambiguous = source_has_no_name = fetch_failed = 0
    order = sorted((lane.get('matches') or {}).items(),
                   key=lambda kv: (kv[1].get('status') not in ('LIVE', 'HT'), kv[0]), reverse=False)
    # live matches first, then the rest newest key first
    order = [x for x in order if x[1].get('status') in ('LIVE', 'HT')] + sorted(
        [x for x in order if x[1].get('status') not in ('LIVE', 'HT')], key=lambda kv: kv[0], reverse=True)
    for _k, m in order:
        # A goal is a goal whatever its id looks like: the 365/ prefix was a guess about which events carry a game
        # id, and it left every other unnamed event untouched without saying so. An event with no game id at all is
        # recorded as that, not skipped.
        todo = [e for e in m.get('events') or []
                if e.get('type') == 'goal' and not e.get('player') and not e.get('player_name')
                and e.get('minute') is not None]
        if not todo:
            continue
        if fetched >= MAX_DETAIL_FETCHES:
            for e in todo:
                e.setdefault('name_missing_reason', 'fetch_budget_exhausted')
            budget_exhausted += len(todo)
            continue
        _gid = str(todo[0].get('id') or '')
        if '/' not in _gid:
            for e in todo:
                e.setdefault('name_missing_reason', 'no_game_id')
            no_game_id += len(todo)
            continue
        gid = _gid.split('/', 1)[1]
        try:
            game = fetch(gid)
            fetched += 1
            time.sleep(sleep) if sleep else None
        except Exception:
            for e in todo:
                e.setdefault('name_missing_reason', 'fetch_failed')
            fetch_failed += len(todo)
            continue
        names = member_names(game)
        goals = [x for x in game.get('events') or [] if (x.get('eventType') or {}).get('id') == 1]
        seen = {}
        for e in m.get('events') or []:
            if e.get('type') != 'goal' or e.get('minute') is None:
                continue
            k = int(e['minute'])
            idx = seen.get(k, 0); seen[k] = idx + 1
            if e not in todo:
                continue
            cands = [x for x in goals if int(x.get('gameTime') or -1) == k]
            if len(cands) == 1:
                c = cands[0]
            elif len(cands) > idx:
                c = cands[idx]
            else:
                e.setdefault('name_missing_reason', 'ambiguous_in_minute')
                ambiguous += 1
                continue
            nm = names.get(c.get('playerId'))
            if not nm:
                e.setdefault('name_missing_reason', 'source_has_no_name')
                source_has_no_name += 1
                continue
            e['player_name'] = nm
            e['player'] = nm
            asst = [names.get(i) for i in (c.get('extraPlayers') or []) if names.get(i)]
            e['assist_name'] = asst[0] if asst else None
            e['name_state'] = 'resolved'
            e['name_source'] = '365scores game members'
            filled += 1
    # The reasons are printed every run. A count with no reason was the whole problem with this function: 331 goals
    # published nameless and nothing anywhere said whether the source had no name, the fetch never ran, or the run
    # simply stopped asking.
    print('goal names: filled %d | not filled: ambiguous_in_minute %d, source_has_no_name %d, '
          'fetch_budget_exhausted %d, no_game_id %d, fetch_failed %d'
          % (filled, ambiguous, source_has_no_name, budget_exhausted, no_game_id, fetch_failed))
    return filled


def fill_goal_names_from_centre(live, centre_path=None):
    """Fill a goal event's missing player name from match_center.json, which already carries it.

    Owner 2026-12-13 (parent): this is the second half of `resolve_goal_names`. That one asks the live source and
    runs before the rows are merged into the file; this one runs after the merge, on the rows that ship, and asks
    the centre - the file that has the name for 337 of 373 finished matches. An event is filled only when exactly
    one centre goal sits at the same minute on the same side, so a name is never guessed between two goals in one
    minute. Everything it cannot fill carries a reason, because a name that is missing with no reason is
    indistinguishable from a pass that never ran - which is what 582 nameless goals with no reason turned out to be.
    """
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    path = centre_path or os.path.join(root, 'match_center.json')
    try:
        with open(path, encoding='utf-8') as fh:
            centre = (json.load(fh) or {}).get('matches') or []
    except (OSError, ValueError) as e:
        print('goal names from centre: match_center.json unreadable (%s) - nothing filled' % e)
        return 0
    bykey = {}
    for c in centre:
        if not isinstance(c, dict):
            continue
        for k in [c.get('match_key')] + list(c.get('legacy_keys') or []):
            if k:
                bykey.setdefault(str(k), c)
    looked = filled = no_centre = no_minute = no_goal = ambiguous = unnamed = 0
    for key, m in (live.get('matches') or {}).items():
        if not isinstance(m, dict):
            continue
        evs = [e for e in (m.get('events') or []) if isinstance(e, dict) and e.get('type') == 'goal'
               and not (e.get('player_name') or e.get('player'))]
        if not evs:
            continue
        looked += len(evs)
        c = bykey.get(str(key))
        if c is None:
            for e in evs:
                e.setdefault('name_missing_reason', 'match_not_in_centre')
            no_centre += len(evs)
            continue
        sc = c.get('scorers') or {}
        for e in evs:
            side, minute = e.get('team'), e.get('minute')
            if side not in ('home', 'away') or minute is None:
                e.setdefault('name_missing_reason', 'no_side_or_minute')
                no_minute += 1
                continue
            cands = [g for g in (sc.get(side) or [])
                     if isinstance(g, dict) and g.get('minute') is not None and int(g['minute']) == int(minute)]
            if not cands:
                e.setdefault('name_missing_reason', 'no_goal_at_that_minute_in_centre')
                no_goal += 1
                continue
            if len(cands) > 1:
                e.setdefault('name_missing_reason', 'ambiguous_in_minute_in_centre')
                ambiguous += 1
                continue
            nm = cands[0].get('player') or cands[0].get('player_name_ar')
            if not nm:
                e.setdefault('name_missing_reason', 'centre_goal_has_no_name')
                unnamed += 1
                continue
            e['player_name'] = nm
            e['player'] = nm
            if cands[0].get('photo'):
                e['player_photo'] = cands[0]['photo']
            e['name_state'] = 'resolved'
            e['name_source'] = 'match_center scorers'
            filled += 1
    print('goal names from centre: looked at %d unnamed goal(s) · filled %d · match not in centre %d · '
          'no side or minute %d · no goal at that minute %d · ambiguous in minute %d · centre goal has no name %d'
          % (looked, filled, no_centre, no_minute, no_goal, ambiguous, unnamed))
    return filled


def append_missing(live, lane, now_iso, channel_rows):
    """Append a row for a lane tick dated today or yesterday whose key the file does not already carry.

    Owner 2026-12-07 (parent, overriding the standing no-touch rule for this function only): apply_lane() only ever
    updated rows that were already in match_live.json, and nothing else in the tree appends one either - every other
    reference to the file is a reader. So a fixture that was not in the file's original population could never enter
    it: 2026-12-07 had seven ticks in live_ticks.json and zero rows here, and thirteen past fixtures had no live row
    at all. The centre moves a row only through this file, so those fixtures could not transition at all.

    The standing rule exists to stop a writer replacing a file it does not own; an append that skips a key already
    present does not replace anything, which is why it is allowed here. Additive only:
      - a key already in the file (as match_key or as rekeyed_from) is skipped and left exactly as it is
      - a tick the lane marks stale is never appended, because a stale tick appended as fresh is the defect we spent
        the day removing
      - a tick with no status appends a row with no status: an absent status is honest, a defaulted one is not
    Identity comes from the tick's own key (date|HH:MM|ys:home|ys:away) and its own seen_by 365 id, never from a name.
    """
    rows = live.setdefault('rows', [])
    have = set()
    for r in rows:
        for k in (r.get('match_key'), r.get('rekeyed_from')):
            if k:
                have.add(k)
    gen = str(lane.get('generated_utc') or now_iso)
    day = gen[:10]
    try:
        prev = (dt.date.fromisoformat(day) - dt.timedelta(days=1)).isoformat()
    except ValueError:
        prev = None
    ch_by_key, ch_by_ids = {}, {}
    for c in channel_rows or []:
        if c.get('match_key'):
            ch_by_key[c['match_key']] = c
        ids = re.findall(r'ys:(\d+)', str(c.get('canon') or ''))
        if len(ids) >= 2:
            ch_by_ids[(ids[0], ids[1])] = c
    added = skipped_stale = skipped_noname = 0
    for key, t in (lane.get('matches') or {}).items():
        key = str(key)
        # Owner 2026-12-07 (parent): the day was read off the key's prefix, and a postponed fixture is keyed
        # `postponed|ys:HOME|ys:AWAY` - which names no date, so a postponed row coming from the lane could never be
        # appended however well the lane knew it. The day is a fact on the row: the tick's own date first, then the
        # channel row's, and only then a prefix that actually looks like a date.
        d = str((t or {}).get('date') or '')[:10]
        if not _is_day(d):
            d = str((ch_by_key.get(key) or {}).get('date') or '')[:10]
        if not _is_day(d):
            head = key.split('|')[0]
            d = head if _is_day(head) else ''
        if d not in (day, prev) or key in have:
            continue
        if (t or {}).get('stale'):
            skipped_stale += 1
            continue
        parts = key.split('|')
        kick = '%sT%s:00Z' % (d, parts[1]) if len(parts) > 1 and re.match(r'^\d{2}:\d{2}$', parts[1]) else None
        ids = re.findall(r'ys:(\d+)', key)
        hid, aid = (ids[0] if len(ids) > 0 else None), (ids[1] if len(ids) > 1 else None)
        c = ch_by_key.get(key) or (ch_by_ids.get((hid, aid)) if hid and aid else None) or {}
        # a row this mirror cannot name is a blank card on a live screen, so it is not appended: the centre names
        # its own fixtures and a nameless row adds nothing it does not already have. Counted, never guessed.
        if not (c.get('home_name_ar') or c.get('home')) or not (c.get('away_name_ar') or c.get('away')):
            skipped_noname += 1
            continue
        # Owner 2026-12-07 19:56: this loop took the id out of a 365scores source ('365:<id>') and wrote it into
        # ys_match_id. Eight of the nine ids on appended rows return 404 on ysscores and one redirects to a Belgian
        # match, so the value was a 365scores id sitting in a field named after ys. The id is not guessed into a ys
        # id - we do not know one - and it is kept under the name of the source that gave it. A field named ys may
        # only hold an id that came from ys.
        source_match = None
        for s in (t or {}).get('seen_by') or []:
            src = str((s or {}).get('source') or '')
            if src.startswith('365:'):
                source_match = src.split(':', 1)[1]
                break
        row = {
            'match_key': key, 'date': d, 'kickoff_utc': kick,
            'home_ar': c.get('home_name_ar') or c.get('home'), 'away_ar': c.get('away_name_ar') or c.get('away'),
            'competition_ar': c.get('competition'),
            'stadium_ar': None, 'referee_ar': None, 'channel_ar': None, 'commentator_ar': None,
            'status': None, 'minute': None,
            'ys_home_team_id': int(hid) if hid else None, 'ys_away_team_id': int(aid) if aid else None,
            'ys_match_id': None,
            'source_match_id': source_match,
            'source_match_id_source': '365scores' if source_match else None,
            'read_at_utc': gen,
            'state': 'appended_by_mirror',
            'note': ('row appended by the mirror from a lane tick dated %s: match_live carried no row for this '
                     'fixture, so nothing about it could reach the centre. Names come from match_channels when it '
                     'names the same ids; status and score come from the tick and from nothing else.' % d),
        }
        # the lane can report a status word this mirror has no mapping for. The row keeps no status rather than a
        # guessed one, and the word the lane used is recorded on the row so the source's statement is not lost.
        _ls = (t or {}).get('status')
        if _ls and _ls not in ('FT', 'LIVE', 'HT', 'POSTPONED', 'CANCELLED') and not lane_status(_ls):
            row['note'] += (' The lane reports status %r for it, which this mirror has no mapping for, so the row '
                            'carries no status rather than a defaulted one.' % _ls)
        rows.append(row)
        have.add(key)
        added += 1
    if added or skipped_stale or skipped_noname:
        print('append: %d row(s) added from the lane | %d stale tick(s) not appended | %d unnamed tick(s) not appended'
              % (added, skipped_stale, skipped_noname))
    return added


def preseed_upcoming(live, now_iso, channel_rows, horizon_min=60, grace_min=15):
    """Append a row for a channel fixture that kicks off soon and that the file does not carry yet.

    Owner 2026-12-08 (parent 04:15Z): the route was only ever populated from lane ticks, so a fixture entered it
    after kickoff - measured on 2026-12-07 at commit level: the 19:45Z fixture was absent from match_live.json at
    19:46:27Z and present at 19:49:12Z; the 20:00Z fixture was absent at 20:01:12Z and present at 20:04:47Z. Until
    then the centre and the app both show not_started for a match that is in play, 4.2 and 4.8 minutes of it.

    A fixture inside the next hour is a fact on match_channels.json, not a guess. The row is appended with
    status not_started (owner 2026-12-08 12:56Z: a match that has not started is known, and `null` reads as "cannot
    tell" - the app looks status up in its enum and draws nothing for a value it was never taught), no score, names
    from the channel row, ids from its canon. Additive only, exactly like append_missing(): a key already present is
    skipped and nothing in the file is replaced. The grace window covers a fixture that kicked off minutes ago whose
    tick has not arrived, which is the same hole, and the first tick replaces not_started with what the source says.
    """
    rows = live.setdefault('rows', [])
    have = set()
    for r in rows:
        for k in (r.get('match_key'), r.get('rekeyed_from')):
            if k:
                have.add(k)
    try:
        now = dt.datetime.strptime(str(now_iso)[:19], '%Y-%m-%dT%H:%M:%S').replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return 0
    lo = now - dt.timedelta(minutes=grace_min)
    hi = now + dt.timedelta(minutes=horizon_min)
    added = skipped_noname = 0
    for c in channel_rows or []:
        key = c.get('match_key')
        if not key or key in have:
            continue
        try:
            kt = dt.datetime.strptime(str(c.get('kickoff_utc') or '')[:19], '%Y-%m-%dT%H:%M:%S').replace(tzinfo=dt.timezone.utc)
        except ValueError:
            continue
        if not (lo <= kt <= hi):
            continue
        if not (c.get('home_name_ar') or c.get('home')) or not (c.get('away_name_ar') or c.get('away')):
            skipped_noname += 1
            continue
        ids = re.findall(r'ys:(\d+)', str(c.get('canon') or ''))
        hid, aid = (ids[0] if len(ids) > 0 else None), (ids[1] if len(ids) > 1 else None)
        rows.append({
            'match_key': key, 'date': str(c.get('date') or '')[:10], 'kickoff_utc': str(c.get('kickoff_utc') or ''),
            'home_ar': c.get('home_name_ar') or c.get('home'), 'away_ar': c.get('away_name_ar') or c.get('away'),
            'competition_ar': c.get('competition'),
            'stadium_ar': None, 'referee_ar': None, 'channel_ar': None, 'commentator_ar': None,
            'status': 'not_started', 'minute': None,
            'ys_home_team_id': int(hid) if hid else None, 'ys_away_team_id': int(aid) if aid else None,
            'ys_match_id': None, 'source_match_id': None, 'source_match_id_source': None,
            'read_at_utc': str(now_iso),
            'state': 'preseeded_from_channels',
            'note': ('row pre-seeded from match_channels because the fixture kicks off within %d minutes and the file '
                     'carried no row for it; it carries not_started and no score, and the lane fills status, minute '
                     'and score from its first tick.' % horizon_min),
        })
        have.add(key)
        added += 1
    if added or skipped_noname:
        print('preseed: %d row(s) added for fixtures inside the next %d min | %d unnamed channel row(s) skipped'
              % (added, horizon_min, skipped_noname))
    return added


def _is_day(v):
    """True for a `YYYY-MM-DD` string. A match key's first part is a date only for a fixture that has one."""
    return bool(re.match(r'^\d{4}-\d{2}-\d{2}$', str(v or '')))


def row_content(row):
    """The row without the stamps that only say when it was looked at."""
    return lane_guard.strip_reads({'rows': [row]})['rows'][0]


def stamp_change(row, before_json, now_iso):
    """Stamp the kind of change this row went through, and return it.

    Owner 2026-12-12 (parent): `changed_at_utc` is read as "this row's data changed then", and it was
    also being stamped when only the set of fields moved - a deploy that adds a published field rewrites
    every row in the file. Measured on 2026-12-12: 288 stamped rows carried 19 distinct instants, and 223
    of them were two whole-file passes (14:17:01Z on 116 rows, 15:47:12Z on 107). A value move now stamps
    `changed_at_utc`; a field appearing or disappearing stamps `schema_changed_at_utc`; both stamp both.
    """
    after = row_content(row)
    try:
        before = json.loads(before_json) if before_json else {}
    except Exception:
        before = {}
    kind = row_change.change_kind(before, after)
    if not kind:
        return None
    if kind in (row_change.VALUE, row_change.BOTH):
        row['changed_at_utc'] = now_iso
    if kind in (row_change.SCHEMA, row_change.BOTH):
        row['schema_changed_at_utc'] = now_iso
    return kind


def touch_read(row, now_iso):
    """This row was read now. Only the lane's own score is re-stamped as_of: another source's read stays its own."""
    row['read_at_utc'] = now_iso
    s = row.get('score')
    if isinstance(s, dict) and str(s.get('source') or '').startswith('live-lane/'):
        s['as_of'] = now_iso
        row['score_as_of_utc'] = now_iso


_SCORE_CORRECTIONS = {}


def score_corrections_by_key(refresh=False):
    """({match_key: record}) from data/score_corrections.json, through the shared reader.

    Loaded once per process: the lane runs as a fresh process every cycle, so the cache is one file read per run. The
    records are the same ones the centre, the scorers and the events builder apply, because a builder that carried its
    own copy of the rule is how two files end up publishing two results for one match.
    """
    global _SCORE_CORRECTIONS
    if refresh or not _SCORE_CORRECTIONS:
        _SCORE_CORRECTIONS = score_corrections.load()
    return _SCORE_CORRECTIONS


def apply_a_documented_correction(row, corr):
    """Make a row with a documented correction say the same thing in every field. True when it changed the row.

    2026-12-17 (parent 21:27 EET): three shapes, and the first patch only handled the first:
      * the pair is wrong -> it is corrected;
      * the pair is right and score_final says something else (the four historical rows carried 0-1, 5-2, 0-2, 2-2)
        -> score_final is reconciled to the pair and what it said moves to score_superseded: a field named "final"
           may not say something the screen does not show;
      * the pair is right and score and score_final are absent altogether (امريكا x جاميكا: 4-0 with no score block)
        -> both are written from the correction, because a row that lost the fields is not a correct row.
    The old read time goes with it: score.as_of is the instant of the witness the correction names, not the read the
    wrong number came from.
    """
    ha = (corr['home'], corr['away'])
    changed = False
    _old_pair = (row.get('score_home'), row.get('score_away'))
    if _old_pair != ha:
        row['score_home'], row['score_away'] = ha
        changed = True
        if _old_pair[0] is not None or _old_pair[1] is not None:
            _old_block = row.get('score') if isinstance(row.get('score'), dict) else {}
            row['score_superseded'] = {'home': _old_pair[0], 'away': _old_pair[1],
                                       'source': _old_block.get('source'), 'at': _old_block.get('as_of'),
                                       'note': 'replaced by a documented correction in data/score_corrections.json'}
    score = dict(row['score']) if isinstance(row.get('score'), dict) else {}
    if (score.get('home'), score.get('away')) != ha:
        changed = True
    score['home'], score['away'] = ha
    if corr.get('source'):
        score['source'] = corr['source']
    if corr.get('read_at_utc'):
        score['as_of'] = corr['read_at_utc']
    score['verified_url'] = corr.get('source_url')
    score['verified_at'] = corr.get('read_at_utc')
    row['score'] = score
    row['score_source'] = score.get('source')
    row['score_verified'] = True
    held = row.get('score_final') if isinstance(row.get('score_final'), dict) else None
    finished = str(row.get('status') or '').strip().lower() in ('finished', 'ft', 'ended', 'aet', 'pen')
    if (held is not None or finished) and (held is None or (held.get('home'), held.get('away')) != ha):
        if held is not None:
            row['score_superseded'] = {'home': held.get('home'), 'away': held.get('away'),
                                       'source': held.get('source'), 'at': held.get('at'),
                                       'note': 'replaced by a documented correction in data/score_corrections.json'}
        row['score_final'] = {'home': ha[0], 'away': ha[1], 'source': score.get('source'),
                              'at': corr.get('read_at_utc'), 'corrected_from': corr.get('source_url')}
        changed = True
    return changed


def the_score_the_row_publishes(tick, h, a):
    """(home, away, fields) - `livescore` is the match score whenever the row carries it.

    Owner 2026-12-19 (parent 17:42 EET): Brentford x Newcastle published 1-5 while the lane's own row carried
    `livescore.score [1, 4]`, `home_goals 1`, `away_goals 4` and `score_conflict.derived {1, 5}` - the row knew the
    two numbers disagreed and published the derived one. `livescore` is the score whenever it is there;
    `score_365_folded*` is never a score, primary or fallback, and with no livescore the score stays as the lane
    gave it (null if it gave none) rather than borrowing a number so that a card looks full.
    """
    ls = tick.get('livescore') if isinstance(tick, dict) else None
    ls_score = ls.get('score') if isinstance(ls, dict) else None
    if not (isinstance(ls_score, (list, tuple)) and len(ls_score) == 2
            and all(isinstance(v, int) and not isinstance(v, bool) for v in ls_score)):
        return h, a, {}
    folded = tick.get('score_365_folded_not_the_match_score') or tick.get('score_365_folded')
    if (h, a) == (ls_score[0], ls_score[1]):
        return h, a, {'score_used': 'livescore'}
    return ls_score[0], ls_score[1], {
        'score_used': 'livescore',
        'score_fields_disagree': {
            'livescore': {'home': ls_score[0], 'away': ls_score[1]},
            'was_used': {'home': h, 'away': a},
            'folded': ({'home': folded.get('home'), 'away': folded.get('away')}
                       if isinstance(folded, dict) else None),
            'why': 'the row carried two numbers for one match score; livescore is the match score and the folded 365 '
                   'field is not, so livescore is what this row publishes'}}


def apply_lane(live, lane, now_iso, corrections=None):
    rows = live.get('rows', [])
    changed = 0
    lm = lane.get('matches', {})
    _corr_all = score_corrections_by_key() if corrections is None else corrections
    for row in rows:
        # a row moved to its channel key is still found by the key the lane knows it under
        t = lm.get(row.get('match_key')) or lm.get(row.get('rekeyed_from'))
        if not t:
            # 2026-12-17 (parent 21:03 EET): a documented correction is applied here, BEFORE the tick filter, because
            # the tick filter is what was eating it. `live_from_lane.py:1394` skipped every row the lane has no tick
            # for, and the five corrected fixtures are not in the 28 ticks at all - so the correction below at :1491
            # never ran for them, the patch looked dead, and the row kept the wrong number while the centre carried
            # the right one. A row with a correction is decided by that record; the lock still governs every row
            # without one.
            _corr_unticked = _corr_all.get(str(row.get('match_key') or '')) if _corr_all else None
            if _corr_unticked:
                _before_unticked = json.dumps(row_content(row), sort_keys=True)
                if apply_a_documented_correction(row, _corr_unticked):
                    if stamp_change(row, _before_unticked, now_iso):
                        changed += 1
            continue
        before = json.dumps(row_content(row), sort_keys=True)
        # read the shootout before the status chain and apply it after, because a decided shootout outranks
        # whatever word the lane's status still carries (it printed LIVE at 120' while the kicks were being taken)
        shot, refused = source_shootout(t)
        if refused:
            row['shootout_refused'] = ('refused a %s from the lane: %s. A shootout is carried only when the lane '
                                       'names the source that published the kicks, never when it is derived from '
                                       'another field.' % (refused.split()[0], refused))
            row.pop('shootout', None)
        st = t.get('status')
        if st in ('POSTPONED', 'CANCELLED'):
            # not FT and not live: the fixture did not happen as scheduled, so the row says that and keeps
            # no minute and no score from it
            row['status'], row['minute'] = st.lower(), None
            clear_status_fields(row)
            row['score_is_current'] = False
            if stamp_change(row, before, now_iso):
                changed += 1
            touch_read(row, now_iso)
            continue
        if st == 'FT':
            row['status'], row['minute'] = 'finished', None
            # Owner 2026-12-13 (parent): a descriptive field that outlives the state it describes is a lie that
            # arrives later. Measured on the served file: a finished row still carried `status_note: delayed`, so it
            # said two opposite things at once and a reader saw «متأجل» on a match that ended hours ago. The note and
            # the reason go in the same line the status changes, never in a later pass.
            clear_status_fields(row)
        elif st in ('LIVE', 'HT'):
            # 2026-12-12 (owner): `minute` is a number field and the app reads it with `toIntOrNull()`, so "18'"
            # read as null and the card lost its clock the moment the tick aged past its two-minute window. The
            # printed text is kept beside it in `minute_text`, which is where a display value belongs.
            was_ht = row.get('minute_text') == 'HT'
            row['status'] = 'live'
            if st == 'HT':
                row['minute'], row['minute_text'] = None, 'HT'
            else:
                row['minute'] = tick_minute(t.get('minute_text'))
                row['minute_text'] = t.get('minute_text')
            if st == 'HT' and not was_ht:
                # Owner 2026-12-07 (parent): the lane reports a status, not an event, so the end of the first half
                # has no event of its own and nothing could announce it. The mirror records the transition and says
                # it is derived: no source minute, no source text, so a reader cannot take it for something a source
                # reported. One marker per half-time, replaced rather than appended on a re-read.
                marks = [m for m in (row.get('derived_markers') or []) if m.get('type') != 'half_time']
                marks.append({'type': 'half_time', 'derived_from': 'status_change', 'source_status': 'HT',
                              'source_minute': None, 'source_text': None, 'observed_utc': now_iso,
                              'note': 'derived by this mirror from the lane status turning HT; the source reports a '
                                      'status, not an event'})
                row['derived_markers'] = marks
        elif lane_status(st, row, now_iso):
            # the lane said the kick-off is delayed: the fixture is scheduled and the source's own word is kept -
            # until the window in which "delayed" can still be true has passed, and then the row says it is unknown.
            _lane_status = lane_status(st, row, now_iso)
            row['status'], row['minute'] = _lane_status[0], None
            row['status_note'] = _lane_status[1]
            if _lane_status[1] == 'delayed_window_passed':
                row['status_reason'] = DELAYED_PASSED_REASON
            else:
                row.pop('status_reason', None)
            # a fixture that has not kicked off has no score to take: the lane prints 0-0 for it and that 0-0 is not
            # a result. It stops here rather than falling through to the score block below.
            if stamp_change(row, before, now_iso):
                changed += 1
            # read_at_utc is not touched here: a delayed tick means no match page was read for this fixture, and a
            # read time that moves without a read is the field describing something other than itself. The row keeps
            # its last real read, and stays null when it has never had one - absence is honest, a wrong instant is not.
            continue
        else:
            # a status this mirror has no mapping for still gets the shootout rule, and nothing else
            if shot:
                row['shootout'] = shot
                if shot['home'] != shot['away']:
                    row['status'], row['minute'] = 'finished', None
                if stamp_change(row, before, now_iso):
                    changed += 1
            touch_read(row, now_iso)
            continue
        conf = (t.get('confidence') or {}).get('score')
        h, a = goals(t.get('home_goals')), goals(t.get('away_goals'))
        # 2026-12-07 (owner via parent 19:05Z): the final score is written once and never replaced. A later read that
        # reports a different number is recorded on the row and ignored - a score that changes after the final whistle
        # cannot be checked by anyone looking at a card that already said something else.
        # Hand-applied 2026-12-07 against a667b908: the supplied patch was cut before that commit and its second hunk
        # no longer matched ('confidence': conf vs conf or 'none'). Same semantics, tests below prove both halves.
        _final_now = str(t.get('status') or '').upper() in ('FT', 'AET', 'AP', 'PEN', 'ENDED', 'WO', 'AWD')
        _held = row.get('score_final') if isinstance(row.get('score_final'), dict) else None
        # 2026-12-17 (parent 20:28 EET): a documented correction is the only thing that may move a locked score. The
        # lock below is what stops a later read replacing a final; it also stopped the one record that is allowed to,
        # so a correction applied on the centre came back wrong on the next cycle when this lane wrote the number it
        # had refused. The centre (build_match_center.py:3294 and :9300), the scorers and the events builder all read
        # data/score_corrections.json through scripts/score_corrections.py; this lane did not, and it is the lane whose
        # number those builders start from. The correction wins over the tick and over a held final, and what it
        # replaced stays on the row under score_superseded, exactly as the centre keeps it. With no correction for
        # this match, nothing here changes: the lock refuses a later read the way it always did.
        _corr = _corr_all.get(str(row.get('match_key') or '')) if _corr_all else None
        if _corr:
            # the correction decides this row; the lock below governs every row without one
            apply_a_documented_correction(row, _corr)
            _corr_ha = (_corr['home'], _corr['away'])
            if h is not None and a is not None and (h, a) != _corr_ha:
                row['score_final_refused'] = {'home': h, 'away': a, 'source': t.get('status_source'),
                                              'at': lane.get('generated_utc'),
                                              'note': 'the final score is recorded as %s-%s from %s and a read does '
                                                      'not replace it; data/score_corrections.json decides it'
                                                      % (_corr_ha[0], _corr_ha[1], _corr.get('source_url'))}
            h, a = _corr_ha
        elif _held and h is not None and a is not None and (_held.get('home'), _held.get('away')) != (h, a):
            row['score_final_refused'] = {'home': h, 'away': a, 'source': t.get('status_source'),
                                          'at': lane.get('generated_utc'),
                                          'note': 'the final score is recorded as %s-%s and is never replaced'
                                                  % (_held.get('home'), _held.get('away'))}
            h = a = None
        h, a, _score_fields = the_score_the_row_publishes(t, h, a)
        if _score_fields:
            row.update(_score_fields)
        der = derived_score(t, row)
        if der:
            # the score is a subtraction, not a score: nothing is written over what the row already carries, the
            # row is marked, and the number stays out of the file rather than arriving on a screen as confirmed
            row['score_refused_derived'] = dict(
                der, note=('refused a score that equals score_365_folded minus a shootout (%d-%d minus %d-%d). A '
                           'match score must come from a field that does not contain the kicks, and no value in '
                           'this row is derived from another one.'
                           % (der['folded']['home'], der['folded']['away'], der['shootout']['home'],
                              der['shootout']['away'])))
            row['score_is_current'] = False
        # Owner 2026-12-19 (parent 18:43 EET): Brentford x Newcastle kept publishing 1-5 on the centre while the lane's
        # own tick carried livescore [1, 4] - because the tick is `disputed` (its goal list derives 1-5 from a 1-4
        # source) and this branch refused every disputed row, so the row published no score at all and the centre kept
        # the older number. A dispute about the derived count is not a dispute about livescore: when the numbers came
        # from livescore they are published, and the row keeps `score_state: disputed` beside them.
        elif h is not None and a is not None and (conf != 'disputed' or _score_fields.get('score_used') == 'livescore'):
            # Owner 2026-12-07 (parent 20:52): a score the lane prints for a match that has started is that match's
            # score, whatever the corroboration label says. 'none' means the two sources did not agree on it, not that
            # the number is absent - and refusing it published live cards with no result, which is the complaint the
            # whole day was about. The label rides on the block, so a reader can see the basis; the source is the one
            # the lane names. Only a fixture that has not kicked off is refused a score, and that is handled above.
            row['score_home'], row['score_away'] = h, a
            row['score'] = {'home': h, 'away': a, 'source': 'live-lane/' + str(t.get('status_source') or 'unstated'),
                            'side_basis': 'match_key', 'as_of': t.get('minute_at') or lane.get('generated_utc'),
                            'confidence': conf or 'none', 'ticks_agree': None, 'verified_url': None,
                            'verified_at': None}
            # 2026-12-12 (parent): `score_source` was read by mark_disputed_score and written by nobody - measured
            # on the published file, 365 of 366 scored rows had it null. The block already names the source; the row
            # now carries the same name in the same breath.
            row['score_source'] = row['score']['source']
            if conf == 'disputed':
                row['score_state'] = 'disputed'
                row['score_disputed_but_published_from'] = 'livescore'
            row['score_as_of_utc'] = lane.get('generated_utc')
            row['score_is_current'] = not t.get('stale', False)
            if _corr:
                # the row's score names the page the corrected value was read from, not the file that carried the
                # decision: a block whose source and source_url name different sites is a block a reader cannot check
                row['score'].update({'source': _corr.get('source') or row['score']['source'],
                                     'verified_url': _corr.get('source_url'),
                                     'verified_at': _corr.get('read_at_utc')})
            if _final_now and not _held:
                row['score_final'] = {'home': h, 'away': a, 'source': t.get('status_source'),
                                      'at': lane.get('generated_utc')}
                if _corr:
                    row['score_final'].update({'source': _corr.get('source') or t.get('status_source'),
                                               'at': _corr.get('read_at_utc'),
                                               'corrected_from': _corr.get('source_url')})
        elif row.get('score_home') is not None:
            row['score_is_current'] = False
        if shot:
            row['shootout'] = shot
            dis = fold_disagreement(t, shot, row)
            if dis:
                row['shootout_disagreement'] = dis
            # the last kick decides the state: a shootout with a winner means finished, whatever the status says
            if shot['home'] != shot['away']:
                row['status'], row['minute'] = 'finished', None
        # The goals the lane states, in the shape the per-match documents publish. A tick that carries no events list
        # says so on the row instead of leaving an empty list, and does not erase a list an earlier tick gave: the lane
        # not saying is a gap in the lane, not a statement that the match has no goals.
        gs, gwhy = lane_goals(t, row.get('home_ar'), row.get('away_ar'))
        if gs is not None:
            row['goals'] = gs
            row.pop('goals_absent', None)
        else:
            # the lane saying nothing is recorded on the row either way: a row with no list has a gap, and a row
            # keeping an earlier list says on its face that the list is not from this tick.
            row['goals_absent'] = gwhy
        # Owner 2026-12-09 (parent 05:26Z): the row's read stamp and its content stamp are two different facts.
        # read_at_utc moves on every cycle for every row the lane carried - the row was looked at, whether or not
        # the numbers moved - and changed_at_utc is the only one that says the content changed. The file's
        # updated_at keeps its meaning (the content changed) because save_feed is given the body without the read
        # stamps; last_read_utc says the cycle ran.
        score_source.take_preseed_marker(row)
        if stamp_change(row, before, now_iso):
            changed += 1
        touch_read(row, now_iso)
    # One club, one name. The centre is the only source of a club name: a row that spells it another way takes the
    # centre's spelling when the two are the same words written twice. A name that adds or drops a word is a different
    # team (الأهلي / الأهلي المصري, مالي / مالي تحت 17) and is left exactly as it is.
    moved = unify_names(rows)
    if moved:
        changed += moved
    live['last_read_utc'] = now_iso
    if changed:
        live['updated_at'] = now_iso
    return changed


_CENTRE_NAMES = {}


def set_centre_names(centre_rows):
    """The centre's rows, by key, for the name check. main() loads the centre for the kickoff reconciliation and
    hands the same list here, so a mirror run reads it once."""
    global _CENTRE_NAMES
    _CENTRE_NAMES = {m.get('match_key'): m for m in (centre_rows or []) if m.get('match_key')}


def unify_names(rows):
    """Take the centre's spelling for each row's club names. Returns how many rows moved."""
    if not _CENTRE_NAMES:
        return 0
    n, _moved, _left = team_name_unify.unify_rows(rows, _CENTRE_NAMES)
    if _left:
        print('names: %d left alone because the two names differ by a word, not by spelling' % len(_left))
    return n


def _pair_of(row, fields):
    """(home, away) team ids from whichever field names this file uses, or None. 'ys:' is a spelling, not a team."""
    def bare(v):
        v = str(v or '').replace('ys:', '').strip()
        return v if v and v not in ('None', 'null') else None
    for a, b in fields:
        h, w = bare((row or {}).get(a)), bare((row or {}).get(b))
        if h and w:
            return (h, w)
    return None


def _correction_chain(row):
    """This row's kickoff history, oldest first.

    The field is kickoff_corrections and it is a list, because kickoff_corrected_from on the published wire is a bare
    string written by the contract lane (match_channels.json, match_stats.json: the time before the correction, with
    kickoff_corrected_source and kickoff_corrected_note beside it). The same name cannot hold a list for one lane and
    a string for another without the reader having to know which file it is looking at.

    A row written by the earlier build of this reconciliation carries a single object under the old name; it is read
    as a one-entry chain so the record it holds survives the rename instead of being replaced by the next correction.
    """
    cur = row.get('kickoff_corrections')
    if not cur:
        legacy = row.get('kickoff_corrected_from')
        if isinstance(legacy, dict):
            one = dict(legacy)
            one.setdefault('from_utc', one.get('kickoff_utc'))
            one.setdefault('from_key', one.get('match_key'))
            one.setdefault('to_utc', None)
            return [one]
        return []
    if isinstance(cur, dict):
        return [dict(cur)]
    return [dict(c) for c in cur if isinstance(c, dict)]


def _record_correction(row, from_full, to_full, from_key, to_key, at):
    """Append what the time was, what it became, when, and on whose word - and never the same change twice.

    Owner 2026-12-09 (parent 00:08): one value loses the lane's own reading as soon as the centre moves the fixture a
    second time, and the question asked a month later is when the time changed and who changed it, not what the last
    value was. So the row carries the whole chain, oldest first, and the first entry's from_utc is what the lane read.

    A run that finds the change it already recorded appends nothing: the lane re-reads its own time every tick, so a
    chain that grew on every run would be a log of the loop rather than a history of the fixture.
    """
    chain = _correction_chain(row)
    last = chain[-1] if chain else None
    same = (last is not None
            and str(last.get('from_utc') or '') == str(from_full or '')
            and str(last.get('to_utc') or '') == str(to_full or ''))
    if not same:
        chain.append({
            'from_utc': from_full or None,
            'to_utc': to_full,
            'from_key': from_key,
            'to_key': to_key,
            'source': 'match_center.json',
            'reason': 'the centre dates this fixture at %s under the key %s, so the kickoff follows the match it '
                      'belongs to' % (to_full, to_key),
            'at_utc': at,
        })
    row['kickoff_corrections'] = chain
    # 0014's shape under the contract lane's name: a dict there would make one field two types on one wire, so it
    # moves into the chain above. A string is the contract lane's own record and is left exactly as it is.
    if isinstance(row.get('kickoff_corrected_from'), dict):
        row.pop('kickoff_corrected_from', None)
    return not same


def reconcile_kickoffs(rows, centre_rows, at_utc=None):
    """A live row's kickoff has to agree with the match it is, and with the key it carries.

    Owner 2026-12-08 (parent, 17:00): rekey_rows moves a row onto the centre's key and changes nothing else, and the
    centre's key carries the centre's own HH:MM. Four rows on the published wire held a key that said one time and a
    kickoff that said another, in two different shapes:

      - a swapped pair. 80064834 and 19378686 carry the centre's keys already, and the kickoffs underneath them are
        each other's: the centre has al-oruba at 12:20 and al-jeel at 12:00, live held the opposite times.
      - a row the centre moved. 6844006 and 5868188 were read on 2026-12-05 under keys the centre no longer carries
        (12-15T17:00Z against 12-17T20:00Z, and 14:00Z against 15:15Z), so the key join cannot see them at all.

    So a row is matched to its centre fixture by key when that works, and otherwise by the two ys team ids, which is
    the identity both files carry. A pair the centre carries twice is left alone and counted: two legs of one tie are
    two fixtures, and picking one would put a score on the wrong match. A row whose pair the centre does not carry is
    left exactly as it is - inventing a time is how a kickoff becomes a guess.

    The centre's value is published and the lane's own value stays on the row in kickoff_corrections with the reason,
    and a moved fixture also records the key it was filed under before.
    """
    centre_by_key, centre_by_pair = {}, {}
    for r in centre_rows or []:
        r = r or {}
        k = r.get('match_key')
        if not k:
            continue
        kk_full = str(r.get('kickoff_utc') or '')
        kk = kk_full[:19]
        # the full string is kept: the centre prints the instant with its Z, and a correction that dropped it would
        # change the published shape of the field while claiming only to change the time.
        # Owner 2026-12-09 (parent 15:42): a centre row with no kickoff is a fixture the organiser has not announced,
        # and this loop used to drop it before the pair was built - so the 13 published NA-keyed fixtures joined no
        # lane row at all and a read for one of them had no correction path. The pair is the identity, so it is built
        # for every centre row with a key; the time is what `kk` gates, not the entry into the map.
        if kk:
            centre_by_key[k] = (k, kk_full)
        pair = _pair_of(r, (('home_team_id', 'away_team_id'),))
        if not pair:
            m = re.search(r'\|ys:([^|]+)\|ys:([^|]+)$', k)
            pair = (m.group(1), m.group(2)) if m else None
        if pair:
            centre_by_pair.setdefault(pair, []).append((k, kk_full))
    at = at_utc or dt.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')
    fixed = unjoined = ambiguous = unannounced = 0
    for row in rows or []:
        key = row.get('match_key')
        have_full = str(row.get('kickoff_utc') or '')
        have = have_full[:19]
        target = centre_by_key.get(key)
        if not target:
            pair = _pair_of(row, (('home_id', 'away_id'), ('ys_home_team_id', 'ys_away_team_id')))
            cands = centre_by_pair.get(pair) or [] if pair else []
            if len(cands) > 1:
                ambiguous += 1
                continue
            target = cands[0] if cands else None
        if not target:
            unjoined += 1
            continue
        want_key, want_ko = target
        if not want_ko:
            # The centre publishes no time for this fixture: the organiser has not announced it. The pair found the
            # fixture so the row is joined and not counted as unjoined, but no time is written from it - a lane read
            # cannot supply a kickoff nobody announced, and rekeying the row onto the centre's NA key would put a
            # time on a row whose key says there is none. A row that carries its own time is left exactly as it is
            # and counted: the two files disagree about whether the time is known, and neither value overwrites the
            # other.
            if have:
                unannounced += 1
            elif want_key != key:
                row.setdefault('rekeyed_from', key)
                row['match_key'] = want_key
                fixed += 1
            continue
        if have == want_ko[:19] and key == want_key:
            continue
        row['kickoff_utc'] = want_ko
        row['date'] = want_ko[:10]
        if want_key != key:
            row.setdefault('rekeyed_from', key)
            row['match_key'] = want_key
        _record_correction(row, have_full, want_ko, key if want_key != key else None, want_key, at)
        canon = str(row.get('canon') or '')
        if have and canon.startswith(have):
            # canon is built from the kickoff, so a stale one would keep asserting the time just corrected
            row['canon'] = want_ko[:19] + canon[len(have):]
        fixed += 1
    return fixed, unjoined, ambiguous, unannounced


def write_lane_counts(root, fixed, unjoined, ambiguous, unannounced):
    """The four kickoff counts go into state.json, not only into this run's log (owner 2026-12-09, 15:50).

    The log line in finish_rows printed only when a counter was non-zero, so a clean cycle said nothing anywhere and
    the number could not be read by anyone who did not happen to open that run's log. state.json is the file a reader
    opens: the counts live there under one named object, written on every run, zeros included, because zeros are the
    information that the reconciliation ran and had nothing to correct. make_state.py carries the object forward so a
    rebuild by another lane cannot drop it, and the object carries its own `run_at`, so a copy carried by a rebuild
    says when it was measured instead of passing for fresh.
    """
    path = os.path.join(root, 'state.json')
    try:
        doc = json.load(open(path, encoding='utf8'))
    except Exception as e:  # noqa: BLE001 - a run without state.json still measured; the log line is its record
        print('lane counts: state.json not readable (%s), the counts printed above are this run\'s only record' % e)
        return
    if not isinstance(doc, dict):
        print('lane counts: state.json is not an object, the counts printed above are this run\'s only record')
        return
    doc['lane'] = {'fixed': fixed, 'unjoined': unjoined, 'ambiguous': ambiguous, 'unannounced': unannounced,
                   'run_at': dt.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')}
    open(path, 'w', encoding='utf8').write(json.dumps(doc, ensure_ascii=False, indent=1) + '\n')


def finish_rows(live, root):
    """Identity, key shape, canon and channel ids for every row, the same steps for a normal run and a paused one."""
    no_id = 0
    feed_by = {}
    try:
        feed_by = {m.get('match_key'): m for m in json.load(open(os.path.join(root, 'match_channels.json'),
                                                                 encoding='utf8')).get('matches') or []}
    except Exception as e:
        print('feed unavailable for ids:', e)
    # owner 2026-12-07: every live row was keyed by the retired slug key while the centre is keyed by the ys pair, so
    # no live row joined the centre by its own key. The rows move to the channel row's current key here, in the writer,
    # and the retired key stays on the row as rekeyed_from. Only the key changes: no time, status, score, canon or id.
    try:
        _ch = list(json.load(open(os.path.join(root, 'match_channels.json'), encoding='utf8')).get('matches') or [])
    except Exception as e:
        print('feed unavailable for re-keying:', e)
        _ch = []
    moved, ambiguous, unjoinable, collisions = rekey_rows(live.get('rows') or [], _ch)
    if moved:
        print('rekey: %d row(s) moved to their channel key | %d ambiguous left | %d unjoinable left | %d collision(s)'
              % (len(moved), len(ambiguous), len(unjoinable), len(collisions)))
    # owner 2026-12-07 (parent): the key comes from the ids when the row has them. rekey_rows() above moves a row to
    # its channel row's key, and match_channels' keys are the name shape, so on its own it left every row joining the
    # centre only through legacy_keys. A row with both ids keys on them now; a row without keeps what it had.
    taken = {r.get('match_key') for r in live.get('rows') or []}
    keyed = keyed_collisions = 0
    for r in live.get('rows') or []:
        hid, aid = row_ids(r, feed_by.get(r.get('match_key')))
        r['home_id'], r['away_id'] = hid, aid
        new_key, _shape = row_key(r.get('date'), r.get('kickoff_utc'), hid, aid, r.get('match_key'))
        if new_key and new_key != r.get('match_key'):
            if new_key in taken:
                # two rows one key would make two fixtures one: leave both exactly as they are and count it
                keyed_collisions += 1
            else:
                taken.discard(r.get('match_key'))
                r.setdefault('rekeyed_from', r.get('match_key'))
                r['match_key'] = new_key
                taken.add(new_key)
                keyed += 1
        r['match_key_shape'] = 'ys' if (new_key and r.get('match_key') == new_key) else 'name'
        # a row that states a kickoff and carries both ids can name its own canon; an existing canon is never rewritten
        if not r.get('canon'):
            c = row_canon(r, hid, aid)
            if c:
                r['canon'] = c
        r['date'] = r.get('date') or (str(r.get('kickoff_utc') or '')[:10] or None)
        if not (r['home_id'] and r['away_id']):
            no_id += 1
    print('identity: rows with both ids %d | rows without %d'
          % (len(live.get('rows') or []) - no_id, no_id))
    print('key shape: %d row(s) keyed on their ys ids | %d collision(s) left on their name key'
          % (keyed, keyed_collisions))
    # owner 2026-12-07: the marker is derived from the content, never hand-set. A row or id change under an
    # unmoved stamp is invisible to a cache keyed on the stamp, and that has now cost us twice.
    # owner 2026-12-07 (parent): the live row carried channel_ar and no id, so the app could not draw a channel
    # logo for a match in progress. The id is resolved from the registry here, on every mirror run, and a name that
    # does not resolve keeps the reason on the row.
    # Owner 2026-12-08 (parent, 17:00): a row rekeyed onto the centre's key still carried the time its own lane read,
    # so key and kickoff contradicted each other on four rows. The key wins, the old value stays on the row, and a row
    # with no centre row to check against is counted rather than guessed at.
    try:
        _ce = list(json.load(open(os.path.join(root, 'match_center.json'), encoding='utf8')).get('matches') or [])
    except Exception as e:  # noqa: BLE001 - without the centre nothing is reconciled, and that is said out loud
        print('centre unavailable for kickoff reconciliation:', e)
        _ce = []
    set_centre_names(_ce)
    fixed, unjoined, ambiguous, unannounced = reconcile_kickoffs(live.get('rows') or [], _ce)
    # Owner 2026-12-09 (parent, 15:50): a count that only prints when it is not zero is a count nobody reads. The four
    # go into state.json on every run, before the print guard, so a clean cycle records its zeros as well.
    write_lane_counts(root, fixed, unjoined, ambiguous, unannounced)
    if fixed or unjoined or ambiguous or unannounced:
        print('kickoff: %d row(s) took the centre kickoff for the fixture they are | %d row(s) have no centre row | '
              '%d pair(s) the centre carries twice, left alone | %d row(s) keep their own time because the centre '
              'publishes none' % (fixed, unjoined, ambiguous, unannounced))
    R.add_channel_ids(live.get('rows') or [])
    _fixed, _refused = repair_ys_match_ids(live.get('rows') or [])
    if _fixed or _refused:
        print('ys_match_id: %d row(s) took the id from their own page | %d refused a team id and published it empty'
              % (_fixed, _refused))


def repair_ys_match_ids(rows):
    """Take the id from the row's own page when the field carries one of the fixture's team ids, or empty it.

    Owner 2026-12-09 (parent 14:54): this file is the writer that runs every five minutes, and it copied ys_match_id
    from the published file untouched - the guard in live_job.py and build_match_stats.py never saw the 69 rows they
    were written to catch. A number equal to one of the row's own team ids is not a match id; the row's url carries
    the real one on all 69, so it is read from there. A row whose url carries none is published with the field empty
    and the refused number kept under ys_match_id_rejected: empty is visible to the health check, a team id reads as
    correct and survives every check that only asks whether the field is filled.
    """
    fixed = refused = 0
    for r in rows or []:
        before = str(r.get('ys_match_id') or '')
        if not before:
            continue
        after = match_id_of_row(r)
        if str(after or '') == before:
            continue
        r['ys_match_id'] = after or None
        # 2026-12-17 (parent 11:45 Cairo): this is the one site of the nine that can empty the field - `after or None`
        # writes a null over a number the other sites had just set. stamp() skips a row with no ys_match_id, so a
        # re-read that returned nothing leaves s365_match_id holding the number that was already known.
        name_the_s365_id.stamp([r], default_source='live_from_lane')
        if after:
            fixed += 1
        else:
            refused += 1
            r['ys_match_id_rejected'] = before
    return fixed, refused


# Exit codes, in the numbers the owner fixed on 2026-12-08 12:35Z: 0 published, 2 the lane is paused or empty (a paused
# snapshot may have been published; that is a state, not an error, and the workflow accepts 2), 3 the lane could not be
# read at all (nothing was written, and the workflow rejects 3). They were both 2, so a step that accepted a paused run
# accepted a blind one.
RC_PAUSED = 2
RC_UNREADABLE = 3
# 2026-12-12 (parent): a row that carries a score and cannot name where the number came from is the same disease as
# a row that calls itself live on a week-old read. score_source.score_source_guard fails the run on this lane's rows.
RC_GUARD = 4
# Owner 2026-12-17 (parent): a lane document older than the ceiling used to be published with `lane_state: stale` and
# the run went green - "published as stale, not live" is a decision the code took alone, and nobody reviews a decision
# the code takes alone until the run is red. Measured 2026-12-17: `live-lane-mirror` ran every five minutes, passed
# #4531-#4535, and read a document with `generated_utc 2026-12-09T00:05:00Z` - eight days old. The file is still
# published with the truth in its header (a reader gets a measured age either way); the RUN fails, so the state has a
# name on a page somebody looks at.
RC_STALE_LANE = 5


UNFED_PRESEED_DROP_MIN = 30


def drop_unfed_preseed(live, now_iso, after_min=UNFED_PRESEED_DROP_MIN, lane=None, published_keys=None):
    """Remove a pre-seeded row that nothing has ever fed.

    Owner 2026-12-08 (parent 13:04Z): every row in a file named live must have a source feeding it. The five 11:00Z
    Iraqi fixtures were pre-seeded from match_channels, and the lane carries none of them at all - measured at 11:04Z,
    not one of the 175 tick rows mentioned any of their ten ids - so the served file showed matches in play with no
    score, no minute and a read time from before kickoff. A row that has been past its kickoff for after_min minutes
    and still carries no minute and no score is not being fed, and it is removed rather than left looking live. A row
    with any tick evidence stays, whatever its state: this drops silence, never data.
    """
    # Parent 2026-12-16 14:05 (Cairo): a reaper that cannot measure feeding must not report zero feeding.
    # Measured on origin/main: 2026-12-16|10:00|ys:4397|ys:194011 and 2026-12-16|10:00|ys:6582|ys:8699 were
    # preseeded_from_channels rows at 10:00Z with no minute and no score. A run at 12:04Z that read a lane
    # document from 08:19:59Z - 13,273 s old, and the run printed that it was stale - found no feeding in it and
    # dropped both at 124 minutes past kickoff against UNFED_PRESEED_DROP_MIN 30. The silence was in the document,
    # not in the rows: absence of measurement is not measurement of absence. A stale document may leave a row as
    # it is and may add one; it may not remove one.
    # The age is computed from generated_utc and never read from the document's own age_s: a published lane
    # document carries age_s and stale_ms from the moment it was written (the repo copy measured 71,000 ms while
    # the document was 13,000 s old), so reading them back is a stamp describing a moment that has passed.
    _age = None
    if lane is not None:
        _built = parse_utc(lane.get('generated_utc'))
        if _built is not None:
            try:
                _now_p = dt.datetime.strptime(str(now_iso)[:19], '%Y-%m-%dT%H:%M:%S').replace(tzinfo=dt.timezone.utc)
                _age = int((_now_p - _built).total_seconds())
            except (ValueError, TypeError):
                _age = None
    if _age is None or _age > LANE_STALE_S:
        print('unfed preseed: could not measure feeding - the lane document is %s, so silence in it is not '
              'evidence that a row went unfed; no row dropped'
              % ('of unknown age' if _age is None else '%d s old' % _age))
        return 0
    try:
        now = dt.datetime.strptime(str(now_iso)[:19], '%Y-%m-%dT%H:%M:%S').replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return 0
    # Parent 2026-12-16 14:47 (Cairo): a row that was already published is not this run's to remove. The content
    # guard refuses any build that deletes a published row, and it is right: a row with no new reading stays as it
    # is instead of disappearing. Measured on run 49799837491 at 12:46Z: the reaper removed the two 10:00Z preseeded
    # rows a fresh lane never fed, the guard refused the commit with missing_rows 2, and the lane could not publish
    # at all - two rules fighting and the screen getting nothing. The reaper keeps its original job: a row this run
    # preseeded and nothing fed is not published in the first place.
    _published = set(published_keys or ())
    keep, dropped, kept_published = [], [], 0
    for r in live.get('rows') or []:
        if r.get('state') != 'preseeded_from_channels':
            keep.append(r)
            continue
        if r.get('match_key') in _published:
            keep.append(r)
            kept_published += 1
            continue
        fed = (r.get('minute') not in (None, '') or r.get('score_home') is not None
               or r.get('score_away') is not None or r.get('status') in ('live', 'finished', 'HT', 'postponed'))
        try:
            ko = dt.datetime.strptime(str(r.get('kickoff_utc') or '')[:19], '%Y-%m-%dT%H:%M:%S').replace(tzinfo=dt.timezone.utc)
        except ValueError:
            keep.append(r)
            continue
        if fed or (now - ko).total_seconds() < after_min * 60:
            keep.append(r)
        else:
            dropped.append(r.get('match_key'))
    if kept_published:
        print('preseed: %d published row(s) left as they are - a row already in the file is not removed for being '
              'unfed' % kept_published)
    if dropped:
        live['rows'] = keep
        print('preseed: %d row(s) dropped, past kickoff %d min with nothing ever fed them: %s'
              % (len(dropped), after_min, ', '.join(str(k) for k in dropped[:6])))
    return len(dropped)



# 2026-12-12 (owner via parent): how fresh the rows in the file actually are, and which of them claim to be current
# anyway. `updated_at` says when the file was written; a reader takes it as "everything here is this fresh", and it is
# not - on 2026-12-12 the file was stamped 07:03Z while 171 of its 531 rows had not been read for more than a day and
# 121 for seven days. A stamp that says "today" over a week-old row is worse than the stale row itself: a stale
# number invites a check, a false stamp stops one. Two facts, two fields - `read_at_utc` on the row is when that row
# was last read, and `rows_read_at_range` on the file is the oldest and newest of them.
# Owner 2026-12-14 (parent 12:26 Cairo): a file called live that calls itself fresh for 24 hours is the defect, not a
# safety margin. The line between live and not live is 60 minutes - the same hour the worker's own live claim uses -
# and `stale_after_h` stays published for readers that already read it, at the same 60 minutes.
FRESH_STALE_AFTER_MIN = 60
FRESH_STALE_AFTER_H = FRESH_STALE_AFTER_MIN / 60.0
NOT_AVAILABLE_AR = 'مش متاحة'
FRESH_UPCOMING = ('scheduled', 'not_started', 'notstarted', 'pre_match', 'upcoming')
# The two words a row is sorted by before the 60-minute rule can mean anything: a live window has a clock, a result
# has a date. Neither list is a source's vocabulary - they are the words this repo already publishes in `status`.
LIVE_WORDS = ('LIVE', 'HT', '1H', '2H', 'ET', 'P', 'LIVE_1H', 'LIVE_2H')
FINISHED_WORDS = ('FT', 'AET', 'PEN', 'FINISHED', 'AWARDED', 'ABANDONED', 'CANCELLED', 'POSTPONED')


def _fresh_parse(value):
    if not value or not isinstance(value, str):
        return None
    try:
        return dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
    except Exception:
        return None


def read_at_range(rows, now_iso, stale_after_h=FRESH_STALE_AFTER_H):
    """{'oldest_utc','newest_utc','rows_over_stale_after','rows_without_read','stale_after_h'}."""
    now = _fresh_parse(now_iso)
    oldest = newest = None
    over = without = 0
    for r in rows or []:
        t = _fresh_parse((r or {}).get('read_at_utc'))
        if t is None:
            without += 1
            continue
        if oldest is None or t < oldest:
            oldest = t
        if newest is None or t > newest:
            newest = t
        if now is not None and (now - t).total_seconds() > stale_after_h * 3600:
            over += 1
    return {
        'oldest_utc': oldest.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ') if oldest else None,
        'newest_utc': newest.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ') if newest else None,
        'rows_over_stale_after': over,
        'rows_without_read': without,
        'stale_after_h': stale_after_h,
    }


def mark_freshness(row, now_iso, stale_after_h=FRESH_STALE_AFTER_H):
    """Mark one row that claims to be live or upcoming on a read too old to claim it.

    Two separate marks, two separate faults: `read_stale` is "nobody has looked at this row since", `kickoff_passed`
    is "this row still calls a match upcoming whose kickoff is in the past". Returns the marks it set.
    """
    now = _fresh_parse(now_iso)
    if now is None:
        return []
    marks = []
    t = _fresh_parse(row.get('read_at_utc'))
    if t is None or (now - t).total_seconds() > stale_after_h * 3600:
        row['read_stale'] = True
        marks.append('read_stale')
    else:
        row.pop('read_stale', None)
    ko = _fresh_parse(row.get('kickoff_utc'))
    if ko is not None and str(row.get('status') or '').lower() in FRESH_UPCOMING and ko < now:
        row['kickoff_passed'] = True
        marks.append('kickoff_passed')
    else:
        row.pop('kickoff_passed', None)
    return marks



def _live_window(row, now):
    """Is this row a match that should be being played right now, and is that why a reader expects a current number?

    Owner 2026-12-14 (parent 12:27 Cairo): the 60-minute rule is not a rule about every row. A finished match's score
    is a historical fact and its age is part of it; a row inside a live window is a claim that something is happening
    now, and that claim expires in an hour. One threshold over every row would either age out history or keep calling
    a silent live row current.
    """
    if now is None:
        return False
    st = str(row.get('status') or row.get('match_status') or '').strip().upper()
    if st in FINISHED_WORDS:
        return False
    if st in LIVE_WORDS:
        return True
    ko = _fresh_parse(row.get('kickoff_utc'))
    return ko is not None and ko <= now


def availability_for(row, now):
    """The one place a row's availability is decided: a live window expires in 60 minutes, a result does not.

    Owner 2026-12-14 (parent 12:56 Cairo): the live row the worker serves comes from a tick, so the tick carries this
    field and the worker only inherits it. One place computes it - here - and everything else copies.
    """
    if not isinstance(row, dict):
        return {'state': 'not_available', 'ar': NOT_AVAILABLE_AR, 'reason': 'not_a_row', 'read_age_min': None}
    t = _fresh_parse(row.get('read_at_utc'))
    age_min = None if (t is None or now is None) else int((now - t).total_seconds() // 60)
    if _live_window(row, now):
        if age_min is None:
            return {'state': 'not_available', 'ar': NOT_AVAILABLE_AR, 'reason': 'no_read_clock', 'read_age_min': None}
        if age_min > FRESH_STALE_AFTER_MIN:
            return {'state': 'not_available', 'ar': NOT_AVAILABLE_AR,
                    'reason': 'no_read_in_%d_min' % FRESH_STALE_AFTER_MIN, 'read_age_min': age_min}
        return {'state': 'live', 'ar': 'متاحة', 'reason': None, 'read_age_min': age_min}
    st = str(row.get('status') or row.get('match_status') or '').strip().upper()
    if st in FINISHED_WORDS:
        return {'state': 'finished', 'ar': 'نتيجة نهائية', 'reason': None,
                'read_age_min': age_min, 'as_of': row.get('score_as_of_utc')}
    return {'state': 'upcoming', 'ar': 'لسه ما بدأتش', 'reason': None, 'read_age_min': age_min}


def stamp_tick_availability(lane, now_iso):
    """The same field on the tick rows, because the worker's live row comes from a tick and only inherits it."""
    now = _fresh_parse(now_iso)
    rows = (lane or {}).get('matches')
    seq = rows.values() if isinstance(rows, dict) else (rows if isinstance(rows, list) else [])
    for row in seq:
        if isinstance(row, dict):
            row['availability'] = availability_for(row, now)
    return lane


def age_a_delayed_row_past_its_window(live, now_iso):
    """A delayed row's word expires on the clock, not on the next read.

    Owner 2026-12-19 (parent 16:34 Cairo). Measured on the served `match_live.json` at 14:20Z: five rows last read
    at 12:31Z still said `scheduled` / `delayed` 199 minutes after their kickoff, past the 180-minute window in which
    that word can be true. The window was only ever tested inside `apply_lane`, on a row being read, and those rows
    had stopped being read - so a reader saw the state at 12:31Z beside a file stamped 14:20Z. A row that is not
    being read still ages: this pass advances it, says the value came from the file's clock and not from a source,
    and counts what it moved.
    """
    now = _fresh_parse(now_iso)
    aged = []
    for r in (live.get('rows') or []):
        if not isinstance(r, dict):
            continue
        if str(r.get('status') or '') != 'scheduled' or str(r.get('status_note') or '') != 'delayed':
            continue
        if not delayed_window_passed(r, now_iso):
            continue
        ko = _fresh_parse(r.get('kickoff_utc'))
        if ko is None or now is None:
            continue
        passed_min = int((now - ko).total_seconds() // 60)
        read_at = r.get('read_at_utc')
        before = json.dumps(row_content(r), sort_keys=True)
        r['status'] = 'unknown'
        r['minute'] = None
        r['minute_text'] = None
        r['status_note'] = 'delayed_window_passed'
        r['status_reason'] = DELAYED_PASSED_REASON
        marks = [m for m in (r.get('derived_markers') or []) if m.get('type') != 'delayed_window_passed']
        marks.append({'type': 'delayed_window_passed', 'derived_from': 'file_clock',
                      'source_status': 'DELAYED', 'source_minute': None, 'source_text': None,
                      'observed_utc': now_iso,
                      'note': ('derived by this mirror from the file clock: the row was last read at %s, %d minutes '
                               'after its kickoff, and no read since has contradicted the delayed word'
                               % (read_at, passed_min))})
        r['derived_markers'] = marks
        stamp_change(r, before, now_iso)
        aged.append({'match_key': r.get('match_key'), 'kickoff_utc': r.get('kickoff_utc'),
                     'read_at_utc': read_at, 'passed_min': passed_min, 'at_utc': now_iso})
    live['rows_aged_past_the_delayed_window'] = len(aged)
    if aged:
        print('aged %d delayed row(s) past the %d-minute window: %s'
              % (len(aged), DELAYED_MAX_MINUTES, ', '.join(str(a['match_key']) for a in aged[:5])))
    return live


def stamp_availability(live, now_iso):
    """Write `data_as_of` and one availability per row: a live window expires in 60 minutes, a result does not.

    Measured 2026-12-14 10:26Z on the served match_live.json: 436 rows, 383 carrying a read clock, 382 of those 383
    read more than 60 minutes before the serve; the newest read was 02:29:42Z and the document carried no `data_as_of`
    at all. What it did carry was `source_read_ok` - "the last attempt to read the source succeeded" - and a
    `stale_after_h` of 24, so nothing in it could tell a reader which numbers were current and which were history.
    """
    now = _fresh_parse(now_iso)
    # Owner 2026-12-19 (parent 16:34 Cairo): before anything is measured, the rows that stopped being read are
    # brought up to the file's own clock. A state that is only corrected at read time is a state that freezes
    # when the reads stop, and this stamp is the one place every path writes.
    age_a_delayed_row_past_its_window(live, now_iso)
    rows = live.get('rows') or []
    newest = None
    for r in rows:
        t = _fresh_parse((r or {}).get('read_at_utc'))
        if t is not None and (newest is None or t > newest):
            newest = t
    counts = {'live': 0, 'not_available': 0, 'finished': 0, 'upcoming': 0}
    for r in rows:
        r['availability'] = availability_for(r, now)
        counts[r['availability']['state']] = counts.get(r['availability']['state'], 0) + 1
    live['data_as_of'] = newest.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ') if newest else None
    live['data_age_s'] = None if (newest is None or now is None) else int((now - newest).total_seconds())
    live['stale_after_min'] = FRESH_STALE_AFTER_MIN
    # Owner 2026-12-14 (parent 12:50 Cairo): rows_read_at_range is written on the normal path only, so a paused run
    # left stale_after_h at 24 beside a stale_after_min of 60 - two limits in one file, which is the same disease as a
    # report that counts one thing and judges another. It is recomputed here, beside the stamp that replaces it.
    live['rows_read_at_range'] = read_at_range(rows, now_iso)
    live['rows_live'] = counts['live']
    live['rows_not_available'] = counts['not_available']
    live['rows_finished'] = counts['finished']
    live['rows_upcoming'] = counts['upcoming']
    print('availability: %d live | %d not available | %d finished | %d upcoming | data_as_of %s'
          % (counts['live'], counts['not_available'], counts['finished'], counts['upcoming'], live['data_as_of']))
    return live


def _repo_root():
    """The tree this script lives in - where the published files are when a scratch root has no copy of them."""
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


COMMENTATOR_FILL = os.path.join('pipeline', 'commentator_fill.json')


def apply_the_commentator_names_the_fill_file_carries(live, root=None):
    """Put the commentator names the fill file carries onto the live rows, and count what changed.

    Owner 2026-12-18 (parent 09:13 EET). The commentator lane used to merge `commentator_ar` into `match_live.json`
    itself and commit the file, so a document this lane rebuilds every few minutes was published by a lane that never
    rebuilt it: on origin/main the file read `23:01:16Z` for ten hours while `live_ticks.json` was minutes old, and
    the screen showed a stale score as if it were live.

    The name still has to reach the row, so it comes from the file that lane owns: `pipeline/commentator_fill.json`
    rows carry `match_key`, `commentator_ar` and `state`. Only an `announced` row with a name is applied, and only
    when the row does not already carry that name - so a cycle that reads the same fill writes nothing.
    """
    root = root or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(root, COMMENTATOR_FILL)
    try:
        with open(path, encoding='utf-8') as fh:
            fills = (json.load(fh) or {}).get('rows') or []
    except (OSError, ValueError):
        return 0
    wanted = {}
    for row in fills:
        if not isinstance(row, dict):
            continue
        name = str(row.get('commentator_ar') or '').strip()
        key = str(row.get('match_key') or '')
        if not name or not key:
            continue
        if str(row.get('state') or row.get('commentator_state') or '') not in ('announced', ''):
            continue
        wanted[key] = name
    changed = 0
    for row in (live.get('rows') or []):
        name = wanted.get(str(row.get('match_key') or ''))
        if name and row.get('commentator_ar') != name:
            row['commentator_ar'] = name
            row['commentator_source'] = 'commentator_fill.json'
            changed += 1
    return changed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--input'); ap.add_argument('--url', default=DEFAULT_URL)
    ap.add_argument('--root', default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    a = ap.parse_args()
    try:
        if a.input:
            raw = open(a.input, 'rb').read()
        else:
            req = urllib.request.Request(quote_url(a.url), headers={'User-Agent': 'MadridTV-personal-app'})
            raw = urllib.request.urlopen(req, timeout=30).read()
        lane = json.loads(raw)
    except Exception as e:
        # Owner 2026-12-08 (parent): a failed read used to leave the published file exactly as it was, so the served
        # document froze with whatever header it already had - a week-old file that still said age_s 0 and live. A
        # run that cannot read the lane republishes the file it has with a measured age and lane_state stale, and
        # still exits 3 so the run itself fails: the header tells the truth and the failure still shows.
        publish_stale_header(a.root, 'lane unreadable: %s' % e)
        print('lane unreadable:', e); return RC_UNREADABLE
    # Owner 2026-12-08 (parent): the sanitiser runs once, here, in front of both publish paths. It used to sit
    # after the paused branch, so a paused run published the raw lane and a source's -1 goal reached the served
    # file - the one thing this function exists to make impossible. One call, moved earlier, not a second copy
    # inside the branch: two publish paths are why the hole existed, and two sanitisers would keep it.
    refused = sanitise_lane(lane)
    moved_keys, kept_keys, missing_keys = translate_lane_keys(lane, a.root)
    if moved_keys or missing_keys:
        print('live keys: %d translated through key_map, %d published as they were (%d not in the map)'
              % (moved_keys, kept_keys, len(missing_keys)))
    if refused:
        print('refused %d negative goal value(s) at the writer' % refused)
    if lane.get('paused') or not lane.get('matches'):
        # Owner 2026-12-08 (parent): a paused lane used to leave the previous snapshot on disk untouched, and that
        # snapshot kept its own paused=false and age_s=1 from the last tick. So the served file said the lane was
        # running while it had been standing still since 23:13Z, and anything reading the file's own fields believed
        # it. The paused path now publishes a paused snapshot: paused=true, stamped now, the rows carried as they
        # are. match_live.json is not touched on this path - three other lanes write it and it is not this file's.
        if lane.get('matches'):
            lane['paused'] = True
            # 2026-12-13 (parent 03:53Z): one shape for the app's clock. The milliseconds were this lane's own
            # choice, and a reader that parses ISO does not need them; `check_generated_utc.py` now refuses the
            # long form, so a second writer cannot reintroduce it.
            lane['generated_utc'] = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
            stamp_tick_availability(lane, dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'))
            ch2, stamp2 = publish_lane(a.root, lane)
            print('lane paused: live_ticks published as paused with %d row(s) carried | changed %s | marker %s'
                  % (len(lane.get('matches') or {}), ch2, stamp2))
        else:
            print('lane paused or empty, files untouched')
        # Owner 2026-12-08 (parent 12:24Z): this branch returned before preseed_upcoming, so while nothing was in
        # play no row was ever added for a fixture about to kick off, and the row only appeared after the lane's
        # first tick: the 11:00Z Iraqi fixtures were absent at 10:23Z, 37 minutes before kickoff, and the four
        # Egyptian matches of the day were not in the file at all. Pre-seeding is additive and needs no tick, so it
        # runs here too. Nothing else in match_live.json changes on this path, and nothing is written when no
        # fixture is inside the hour.
        try:
            # Owner 2026-12-13 (parent 04:52): on this path `a.root` is a scratch directory the lane was given, and it
            # holds no feed - so every paused run raised FileNotFoundError here and the preseed below never ran. The
            # night is mostly paused hours, which is exactly when an upcoming fixture needs seeding, and that is why the
            # 06:00 fixture was never put in the file while nothing was live. The feed lives in the repo; a scratch root
            # that has no copy of it is not a reason to skip the work.
            _p = os.path.join(a.root, 'match_live.json')
            _owns_file = os.path.exists(_p)
            if not _owns_file:
                _p = os.path.join(_repo_root(), 'match_live.json')
            _live = json.load(open(_p, encoding='utf8'))
            _chp = os.path.join(a.root, 'match_channels.json')
            if not os.path.exists(_chp):
                _chp = os.path.join(_repo_root(), 'match_channels.json')
            _ch = list(json.load(open(_chp, encoding='utf8')).get('matches') or [])
            _now = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
            # Parent 2026-12-16 15:27 (Cairo): this call is the paused path, and it was the one still removing
            # published rows. Measured on run 49806361735 at 13:20:50Z: "preseed: 2 row(s) dropped ... 2026-12-16
            # 10:00 ys:6582 ys:8699, 2026-12-16 10:00 ys:4397 ys:194011" came from here while the main path below
            # printed "could not measure feeding ... no row dropped". The night is mostly paused hours, so the one
            # path that runs most of the day was the one still deleting.
            _published_before = {r.get('match_key') for r in (_live.get('rows') or [])}
            _added = preseed_upcoming(_live, _now, _ch)
            _dropped = drop_unfed_preseed(_live, _now, lane=lane, published_keys=_published_before)
            _reshaped = normalise_goal_shape(_live)
            # Owner 2026-12-14 (parent 12:34 Cairo): this branch returned before stamp_availability ever ran, so on a
            # day with nothing in play match_live.json was never re-stamped - data_as_of absent, no availability on a
            # row, stale_after_h still the 24 hours it was published with, after two lane runs (measured 10:41Z on
            # origin/main: 411 rows, rows_live absent, stale_after_h 24). A paused lane is exactly when a reader most
            # needs to be told the file is old.
            # It only writes when the stamp actually changes, and only to a file this root owns: a scratch root with no
            # copy of the feed is not the publisher, and re-stamping the repo's file from it is how a test run wrote a
            # published feed (caught by tests.test_live_ticks_stamp).
            _stamp_fields = ('data_as_of', 'rows_live', 'rows_not_available', 'rows_finished', 'rows_upcoming',
                             'stale_after_min')
            _before_stamp = tuple(_live.get(f) for f in _stamp_fields)
            stamp_availability(_live, _now)
            _restamped = tuple(_live.get(f) for f in _stamp_fields) != _before_stamp
            if _restamped and not _owns_file:
                print('paused: the stamp is out of date and this root has no copy of match_live.json - not writing the '
                      'repo file from here')
                _restamped = False
            # 2026-12-18 (parent 09:27 EET): a paused cycle used to write only when a row was added, dropped,
            # reshaped or a stamp moved - so on a quiet morning with nothing near kickoff the file was never written
            # at all, and the served `match_live.json` read 23:01:16Z at 07:27Z while this lane had run every five
            # minutes and succeeded. The file the app shows as live looked dead. A paused cycle now always writes
            # the read clock (`read_at`), so `last_read_at` moves and a reader can tell "looked, nothing changed"
            # from "nobody looked", and it carries the commentator names from `pipeline/commentator_fill.json` the
            # same way the live path does. The marker still only moves when the rows move.
            # 2026-12-18 (parent 09:56 EET): the paused path returns before `drop_out_of_scope` is ever reached, so
            # the nine rows that said `scheduled` 717 minutes after their kickoff were never re-evaluated here -
            # this is the branch that runs on a quiet morning. Same rule, same record.
            _win_paused, _win_src_paused = live_window.read_max_kick_min()
            _never_started = live_scope.drop_rows_that_never_started(_live, _now, _win_paused)
            if _never_started:
                print('paused: %d row(s) dropped because their kickoff passed more than %s minute(s) ago and they '
                      'still said they had not started' % (len(_never_started), _win_paused))
            _names_paused = apply_the_commentator_names_the_fill_file_carries(_live, a.root)
            if _added or _dropped or _reshaped or _restamped or _owns_file:
                if _added or _dropped:
                    finish_rows(_live, a.root)
                _live['updated_at'] = _now
                chp, stp = save_feed(_p, _live, content=lane_guard.strip_reads, read_at=_now)
                print('paused: match_live preseeded | reshaped %d | names %d | changed %s | marker %s'
                      % (_reshaped, _names_paused, chp, stp))
        except Exception as e:
            print('paused: preseed skipped:', e)
        return RC_PAUSED
    if not a.input:
        try:
            nf = resolve_goal_names(lane)
            print('scorer names filled:', nf)
        except Exception as e:
            print('name resolve skipped:', e)
        # Owner 2026-12-12 (parent): 62 of 803 goals were published as "هدف <team>" because the
        # 365 payload had no name for them. match_center.json is already in the tree and carries
        # scorers from another source, so it is asked next - strictly, same side and a minute
        # within goal_name_sources.CENTRE_MINUTE_TOLERANCE, never by position alone. A goal it
        # cannot name keeps the team fallback; that is a source limit, and it is counted, not hidden.
        try:
            _centre = json.load(open(os.path.join(a.root, 'match_center.json'), encoding='utf8'))
        except Exception as _ce:
            _centre = None
            print('match_center unavailable for scorer names:', _ce)
        nc = goal_name_sources.fill_from_match_centre(
            lane, _centre, arabic=names_rule.arabic_from_map) if _centre else 0
        print('scorer names filled from match_center:', nc)
        if nf or nc:
            raw = json.dumps(lane, ensure_ascii=False).encode('utf8')
    now = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    p = os.path.join(a.root, 'match_live.json')
    live = json.load(open(p, encoding='utf8'))
    # what the file held before this run touched it, for the net before the write
    _was_in_file = [dict(r) for r in (live.get('rows') or [])]
    try:
        _chrows = list(json.load(open(os.path.join(a.root, 'match_channels.json'), encoding='utf8')).get('matches') or [])
    except Exception as e:
        print('match_channels unavailable for appends:', e)
        _chrows = []
    # appends run before apply_lane so a freshly appended row takes its status, minute and score from the same tick
    # through the same mapping every existing row uses: there is no second copy of that mapping here
    _published_before = {r.get('match_key') for r in (live.get('rows') or [])}
    append_missing(live, lane, now, _chrows)
    preseed_upcoming(live, now, _chrows)
    n = apply_lane(live, lane, now)
    drop_unfed_preseed(live, now, lane=lane, published_keys=_published_before)
    # Owner 2026-12-13 (parent): `resolve_goal_names` above asks the 365scores game payload, and it runs on the
    # lane payload before append_missing and apply_lane put rows into the file - so a goal whose name arrives after
    # that point is never asked about again, and stays `name_state: pending` for good. Measured that night: 582 of
    # 926 goal events carried no name across 190 matches, every one of them in a match already at FT, and not one
    # carried a `name_missing_reason` - which is how a reader knows the resolver never looked. The centre carries the
    # name for 337 of 373 finished matches, so the second pass asks the file the app already trusts.
    fill_goal_names_from_centre(live)
    drop_unfed_preseed(live, now, lane=lane, published_keys=_published_before)
    # 2026-12-06 (parent 04:10Z): a row's identity is (date, home_id, away_id), not match_key. The app joins
    # the live lane onto a card by that triple, and match_live's keys are a different string shape from
    # match_channels' (slug|slug vs hash|hash): 0 of 284 keys are shared, so a key join finds nothing at all.
    # The ys ids are already on the row; publish them under the names the app uses. Never invent one - a row
    # without an id keeps null and is counted, because a guessed identity is worse than none.
    finish_rows(live, a.root)
    print('goal shape: %d row(s) normalised' % normalise_goal_shape(live))
    # the read range is published beside the stamp, and a row that still calls itself live or upcoming on a stale
    # read is marked - the stamp keeps its own meaning and stops speaking for rows it knows nothing about.
    _fresh = 0
    for _r in (live.get('rows') or []):
        if mark_freshness(_r, now):
            _fresh += 1
    live['rows_read_at_range'] = read_at_range(live.get('rows') or [], now)
    print('freshness: %d row(s) marked stale or kickoff-passed | oldest read %s'
          % (_fresh, (live['rows_read_at_range'] or {}).get('oldest_utc')))
    # docs/state-contract.md Annex B: the same shape match_center gets, added beside the fields the app reads and
    # moving none of them. `state` keeps its literal value for the same reason: the app compares it.
    _shaped = shape_live_rows(live)
    print('state contract: %d match_live row(s) carry provenance_state, match_status and fields{}' % _shaped)
    # the rows already published keep the marker and the null field they were written with; both are corrected on
    # the whole file before the guard reads it, so the first run after this lands is clean rather than red.
    _filled, _unexplained = score_source.backfill_score_source(live)
    _swept = score_source.sweep_preseed(live)
    # 2026-12-12 (parent): the rule is checked on the file, not on the path that wrote it - a row that is not
    # `sourced` publishes no score, so a writer that sets one and forgets the state is caught by the same measure.
    _scored_unread = score_source.scores_without_a_read(live)
    live['rows_scored_without_a_read'] = len(_scored_unread)
    print('rows carrying a score without a source read: %d' % len(_scored_unread))
    if _filled or _swept:
        print('score source: %d row(s) named the source their own score block carried | %d pre-seed marker(s) cleared'
              % (_filled, _swept))
    live['score_source_unexplained'] = _unexplained
    # 2026-12-17 (parent 20:43 EET): a scored row with no page says so before the guard reads it. The marker is
    # written by the build, so a row that can never have a page still publishes; the guard then holds the invariant
    # that no scored row goes out with neither.
    _marked_unproven = score_source.mark_unproven_scores(live)
    if _marked_unproven:
        print('score source: %d scored row(s) carry no page and now say score_unproven' % _marked_unproven)
    _own, _other, _unknown, _unpaged = score_source.score_source_guard(live)
    live['score_source_unowned'] = _other
    live['score_source_unknown'] = len(_unknown)
    live['score_source_unpaged'] = len(_unpaged)
    if _unknown:
        # reported, not fatal: a name outside the declared lanes is a question about the record, not about the number
        print('GUARD (report only): %d row(s) name a source outside the declared lanes: %s'
              % (len(_unknown), ', '.join('%s=%s' % (k, v) for k, v in _unknown[:5])))
    if _own or _unpaged:
        if _own:
            print('GUARD: %d row(s) carry a score this lane wrote and no score_source: %s'
                  % (len(_own), ', '.join(str(k) for k in _own[:5])))
        if _unpaged:
            print('GUARD: %d row(s) carry a score and no page to check it on, and do not say score_unproven: %s'
                  % (len(_unpaged), ', '.join(str(k) for k in _unpaged[:5])))
        return RC_GUARD
    print('score source: every scored row names a source and carries a page or says score_unproven | %d by another '
          'lane | %d unexplained' % (_other, _unexplained))
    # 2026-12-12 (parent): the scope filter sits on the writer. A row outside match_center is a read that reaches
    # nobody - the app reads the centre, the worker reads the centre, and the pin exists for rows that are on screen.
    try:
        _centre_rows = list(json.load(open(os.path.join(a.root, 'match_center.json'), encoding='utf8')).get('matches') or [])
    except Exception as _cs:
        _centre_rows = []
        print('scope filter skipped, match_center unreadable:', _cs)
    # 2026-12-15 (parent 16:45 Cairo): the keys this run actually read. A published row outside them is carried, not
    # dropped - the content guard refused the mirror's commit six times for deleting two finished fixtures the run
    # never looked at (2026-12-15|12:20|ys:1017726|ys:1017737 and 2026-12-15|12:30|ys:582823|ys:150413).
    _read_keys = set((lane.get('matches') or {}).keys())
    # 2026-12-15 (parent 21:29 Cairo): the window that says a started fixture is over, read from the worker that
    # owns it. The source is written beside the number, and on every kept row, so a fallback never reads as a value
    # the worker published.
    _window_min, _window_source = live_window.read_max_kick_min()
    print('window: %s min from %s' % (_window_min, _window_source))
    live['window_min'] = _window_min
    live['window_source'] = _window_source
    _scope = live_scope.drop_out_of_scope(live, _centre_rows, now, read_keys=_read_keys,
                                          window_min=_window_min, window_source=_window_source)
    if _scope is None:
        print('scope filter skipped: match_center carried no keys, the file is published as it was')
    else:
        # Owner 2026-12-13 (parent 04:46): three counts, not one. `kept_in_scope` is what the centre lists,
        # `kept_upcoming` is a fixture that has not started and kicks off inside the week, `dropped` is neither. The
        # single number this used to publish could not say which rule kept a row, and the rule that was missing kept
        # 78 not_started rows - including the 06:00 fixture the app was about to show - out of the file entirely.
        _kept_in, _kept_up, _kept_unread, _kept_window, _dropped = _scope
        if live.get('rows_dropped_never_started'):
            print('scope: %d row(s) dropped because their kickoff passed more than %s minute(s) ago and they still said '
                  'they had not started' % (live['rows_dropped_never_started'], _window_min))
        live['rows_kept_in_scope'] = _kept_in
        live['rows_kept_upcoming'] = _kept_up
        live['rows_kept_unread'] = _kept_unread
        live['rows_kept_in_window'] = _kept_window
        live['rows_dropped_out_of_scope'] = _dropped
        print('scope: %d row(s) kept (in match_center) | %d kept (not started, inside the week) | '
              '%d kept (started, inside the %s min window) | %d dropped (none of the three)'
              % (_kept_in, _kept_up, _kept_window, _window_min, _dropped))
    # 2026-12-12 (parent): the counter above ran before the scope drop, so it described rows that are not in the
    # published file - 329 against the 254 the same predicate finds on the 362 published rows. A number that
    # describes rows nobody can see is worse than a wrong number. It is measured here, on what is published.
    live['rows_scored_without_a_read'] = len(score_source.scores_without_a_read(live))
    live['rows_scored_state_not_sourced'] = len(score_source.scored_rows_whose_state_is_not_sourced(live))
    print('scored rows naming no source: %d of %d published | scored rows whose score_source_state is not sourced: '
          '%d (that field is not published, so this is every scored row)'
          % (live['rows_scored_without_a_read'], len(live.get('rows') or []),
             live['rows_scored_state_not_sourced']))
    repair_minutes(live.get('rows') or [])
    check_minutes(live.get('rows') or [])
    # Owner 2026-12-13 (parent 04:46, step 3): this lane writes the whole file over the base, so any rule that removes
    # a row removes it from the source for good - and the next cycle reads the file it has just thinned. The scope rule
    # is fixed above, but a future rule could do the same thing silently, so the last step before the write is a net:
    # a row that has not started and kicks off inside the week is never absent from what this lane publishes. If one is
    # missing it goes back, and the count is published so a restore is visible rather than a quiet repair.
    _had = {r.get('match_key'): r for r in (live.get('rows') or [])}
    _before_keys = set(_had)
    _missing_upcoming = [r for r in _was_in_file if r.get('match_key') not in _before_keys
                         and (r.get('match_key') in live_scope._kickoff_within([r], now))]
    if _missing_upcoming:
        live.setdefault('rows', []).extend(_missing_upcoming)
        live['rows_restored_upcoming'] = len(_missing_upcoming)
        print('net: %d upcoming row(s) a rule removed were put back before the write' % len(_missing_upcoming))
    # Owner 2026-12-14 (parent 12:26 Cairo): the last thing before the write, so a row that reached the file by any
    # path carries an availability measured from its own read clock, and the header carries the newest read it holds.
    stamp_availability(live, now)
    # 2026-12-18 (parent 09:13 EET): `match_live.json` was frozen at 23:01:16Z for ten hours because the commentator
    # lane committed the file - it merged `commentator_ar` into the rows and pushed a copy of a document it never
    # rebuilt, which overwrote this lane's fresher one. The commentator lane stops publishing it (measured on
    # origin/main: its commit 18bb0a4c at 06:27:51Z is the last one that touched the file, and the score, minute and
    # status in it were ten hours old). This lane is the writer, so it applies the names from the record that lane
    # does publish - `pipeline/commentator_fill.json`, one row per fixture with `commentator_ar` and its state.
    # Idempotent: a name already on the row is not written again, so a cycle that reads the same fill changes nothing.
    _names = apply_the_commentator_names_the_fill_file_carries(live, a.root)
    if _names:
        print('commentator names from the fill file: %d row(s) took the name' % _names)
    # 2026-12-18 (parent 09:27 EET): the served file read `generated_utc`/`last_read_utc` 23:01:16Z at 07:27Z - ten
    # hours old on a morning with no fixture in play - because this lane read its source every cycle and published
    # the same bytes: `save_feed` moves the marker only when the content changes, and a quiet morning changes
    # nothing. `read_at` is the field that separates the two facts: `last_read_at` says the lane looked, the marker
    # says the rows moved. Without it a cycle that found nothing and a lane that died publish identical bytes, and a
    # file the app shows as live cannot be told from a dead one.
    ch, stamp = save_feed(p, live, content=lane_guard.strip_reads, read_at=now)
    print('match_live changed:', ch, '| marker', stamp)
    # always the sanitised document, never the lane's raw bytes: -1 must not reach a served file. The served
    # header is stamped here, at the one place both publish paths reach, so a document that came from a repo copy
    # cannot keep claiming the age the copy was written with.
    stamp_tick_availability(lane, dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'))
    ch2, stamp2 = publish_lane(a.root, lane)
    print('live_ticks changed:', ch2, '| marker', stamp2)
    print('rows changed:', n, 'lane generated', lane.get('generated_utc'))
    # the document is written first, with its measured age in the header, so the failure never costs the file its
    # truth. Then the run fails: a lane that reads an eight-day-old document and says so in a log line is the state
    # this code shipped for a day and a half without anyone noticing.
    _age = lane.get('source_age_s')
    if _age is not None and _age > LANE_STALE_FAIL_S:
        print('::error::the lane document was last polled %s s ago (last_poll_utc %s, ceiling %d s = %d missed '
              'polls): published with that header, and this run fails - publishing as stale and continuing is how a '
              'green lane served an eight-day-old document for 33 hours'
              % (_age, lane.get('last_poll_utc'), LANE_STALE_FAIL_S, LANE_STALE_FAIL_S // LANE_POLL_CADENCE_S))
        return RC_STALE_LANE
    if lane.get('carried_without_reason'):
        print('::error::%d carried row(s) name no source or no reason: a carried row nobody can explain is a row '
              'from nowhere' % lane['carried_without_reason'])
        return RC_GUARD
    return 0


if __name__ == '__main__':
    sys.exit(main())
