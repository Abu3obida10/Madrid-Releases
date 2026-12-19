"""match_live publishes the matches the app shows, and nothing else.

Owner 2026-12-12 (parent): match_live carried 98 rows for 2026-12-12 and only 35 of them are in match_center, the
file the app actually reads. Measured before this landed: the app never reads match_live (MatchRepository.kt calls
it "deprecated; not touched"), the worker never reads it, and the only reader is the pin, which exists to put a
score on a row that is on screen. A row outside the centre therefore spent a read and reached nobody, and four of
them - matches finished on 365 hours earlier - still said not_started, which is what anyone opening the file saw.
The scope filter belongs on the writer: a row outside the scope is not written at all, and the count is published.
"""


def _kickoff_within(rows, now_utc, days=7):
    """The keys of rows that have not started and kick off inside the next `days` days."""
    import datetime as _dt
    try:
        now = _dt.datetime.strptime(now_utc, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=_dt.timezone.utc)
    except (TypeError, ValueError):
        now = _dt.datetime.now(_dt.timezone.utc)
    end = now + _dt.timedelta(days=days)
    out = set()
    for r in rows or []:
        if (r.get('status') or '') != 'not_started':
            continue
        raw = r.get('kickoff_utc') or ''
        try:
            ko = _dt.datetime.strptime(str(raw)[:19], '%Y-%m-%dT%H:%M:%S').replace(tzinfo=_dt.timezone.utc)
        except ValueError:
            continue
        if now <= ko <= end:
            out.add(r.get('match_key'))
    return out


def drop_rows_that_never_started(live, now_utc, window_min):
    """Drop a row whose kickoff passed the window and whose status still says it has not started.

    Owner 2026-12-18 (parent 09:56 EET). Nine rows in the served `match_live.json` read `status: scheduled` with
    `status_note: delayed`, kickoff 2026-12-17T20:00Z, 717 minutes old, `read_at_utc` frozen at 18:24-18:27Z - while
    the centre carried all nine as `finished` with a score. The window rule spoke only about the rows a run read, and
    these had left the read window hours earlier, so nothing re-evaluated them: the app showed nine finished matches
    as "still to come", with no score.

    A row that has not kicked off yet is not this rule's business, and neither is a finished one. The keys, the
    status and the age travel with the drop, because a count with no keys is a number a reader cannot check.
    """
    if window_min is None:
        return []
    import live_window as _lw
    kept, dropped = [], []
    for r in (live.get('rows') or []):
        age = _lw.kickoff_age_min(r, now_utc)
        status = str((r or {}).get('status') or '').strip().lower()
        note = str((r or {}).get('status_note') or '').strip().lower()
        never_started = status in ('scheduled', 'delayed', 'not_started', '')
        # Owner 2026-12-19 (parent 16:34 Cairo): a delayed row that stopped being read is aged to `unknown` at 180
        # minutes by `live_from_lane.age_a_delayed_row_past_its_window`, which runs after this drop and before this
        # window could ever see it still saying `scheduled`. It is the same row this rule exists for - no source, no
        # result, past its window - so the aged state is named here instead of letting the row live in the file for
        # ever. A row that is `unknown` for any other reason (no page was reachable) is not this rule's business.
        aged_past_the_delayed_window = status == 'unknown' and note == 'delayed_window_passed'
        if age is not None and age > window_min and (never_started or aged_past_the_delayed_window):
            dropped.append({'match_key': (r or {}).get('match_key'), 'status': status, 'status_note': note or None,
                            'age_min': round(age, 1), 'dropped_at': now_utc,
                            'why': 'its kickoff passed more than %s minute(s) ago and the row still says it has not '
                                   'started' % window_min})
            continue
        kept.append(r)
    if dropped:
        live['rows'] = kept
    # Owner 2026-12-18 (parent 10:40 EET): the record is a LEDGER, not a per-cycle counter. A key that appears only in
    # the cycle that dropped it is gone by the time anyone asks why a row disappeared - and a count that returns to
    # zero when nothing was dropped reads as "no row was ever removed". So the last 50 drops are carried forward,
    # each with the age, the reason and when it was dropped, and the number beside them is the size of that ledger.
    ledger = [e for e in (live.get('rows_dropped_never_started_keys') or []) if isinstance(e, dict)]
    seen = {e.get('match_key') for e in dropped}
    ledger = [e for e in ledger if e.get('match_key') not in seen] + dropped
    if ledger:
        live['rows_dropped_never_started_keys'] = ledger[-50:]
        live['rows_dropped_never_started'] = len(live['rows_dropped_never_started_keys'])
    live['rows_dropped_never_started_this_cycle'] = len(dropped)
    return dropped


def drop_out_of_scope(live, centre_rows, now_utc=None, read_keys=None, window_min=None, window_source=None):
    """Keep a row that is in the centre, that has not started and kicks off inside the next week, that this run
    never read, or that started less than `window_min` minutes ago.

    Returns (kept_in_scope, kept_upcoming, kept_unread, kept_in_window, dropped), or None when the scope is unknown.

    2026-12-15 (parent 21:26 Cairo): a started row had no rule that kept it. `19:00|ys:101628|ys:101629` was 28
    minutes past kickoff, the run read it, the centre did not list it and it had started - so all three older rules
    dropped it, the content guard refused the push for deleting a row that is a match on a screen, and the lane
    failed again. The window is the number that says a started fixture is over, read from the worker that owns it
    (`live_window.read_max_kick_min`), and the row carries it as `window_min` + `window_source` so a fallback is
    visible on the row instead of looking like a number the worker published.

    2026-12-15 (parent 16:45 Cairo): a row this run never read is carried, whatever the scope says. The content guard
    refused the mirror's commit six times over exactly this: the rebuild held 194 rows against origin/main's 196 and
    named the two it would delete - 2026-12-15|12:20|ys:1017726|ys:1017737 and 2026-12-15|12:30|ys:582823|ys:150413 -
    both of them finished fixtures the centre no longer lists. A run that never looked at a row has no standing to
    drop it; the scope rule speaks about the rows this run read.

    An empty or unreadable centre returns None and the caller leaves the file exactly as it was: a filter that
    cannot tell what is in scope must not empty the file.

    Owner 2026-12-13 (parent 04:46): the filter used to keep only what the centre listed, on the stated belief that
    "the app reads the centre, the worker reads the centre". That belief stopped being true when the worker began
    reading match_live as a source - so the filter was deleting exactly the rows the worker needed. Measured: the file
    went 462 rows to 384 in one cycle, all 78 of them `not_started`, and with them the Yokohama x Nagasaki fixture at
    06:00 that the app was about to show. The centre does not have to list every upcoming fixture for the live lane to
    track it; an upcoming fixture inside the week is in scope by being upcoming.

    The three counts are returned and published separately, because one number that merges "in the centre" with
    "upcoming" cannot say which rule kept a row - the same defect as any count that merges two things.
    """
    keys = {m.get('match_key') for m in (centre_rows or []) if m.get('match_key')}
    if not keys:
        return None
    rows = live.get('rows') or []
    upcoming = _kickoff_within(rows, now_utc or _now())
    read = set(read_keys) if read_keys is not None else None
    kept, kept_upcoming, kept_unread, kept_in_window = [], 0, 0, 0
    import live_window as _lw
    # 2026-12-18 (parent 09:56 EET): a row that never started had no rule that ever looked at it again - the window
    # below only speaks about the rows a run READ. The rule lives in `drop_rows_that_never_started` so the paused
    # path, which returns before this function is reached, applies the same one.
    out_of_window = drop_rows_that_never_started(live, now_utc or _now(), window_min)
    rows = live.get('rows') or []
    for r in rows:
        k = r.get('match_key')
        if read is not None and k not in read:
            kept.append(r)
            kept_unread += 1
        elif k in keys:
            kept.append(r)
        elif k in upcoming:
            kept.append(r)
            kept_upcoming += 1
        elif window_min is not None and _lw.in_window(r, now_utc or _now(), window_min):
            kept.append(r)
            kept_in_window += 1
    if window_min is not None:
        for r in kept:
            r['window_min'] = window_min
            r['window_source'] = window_source or 'unknown'
    live['rows'] = kept
    return (len(kept) - kept_upcoming - kept_unread - kept_in_window, kept_upcoming, kept_unread, kept_in_window,
            len(rows) - len(kept))


def _now():
    import datetime as _dt
    return _dt.datetime.now(_dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
