#!/usr/bin/env python3
"""Keep one line per in-play match per minute, so a wrong score can be diagnosed after the fact.

Parent 2026-12-16 15:43 (Cairo): "مفيش تاريخ هي الإجابة". Measured that afternoon: match_live.json carries a final
score and a read clock, live_ticks.json carries the current state only, and neither keeps what the score was at
14:35. So the question "did the live count add a goal, or did the settlement?" cannot be answered after the match,
and every wrong score becomes the same investigation from the beginning.

Four rows were confirmed wrong against the 365 page with kickoff-aware matching (2026-12-10|17:45|ys:9752|ys:7758
product 0-1 vs source 2-0, and three with one extra goal at home). Without a history the cause of each is
unrecoverable.

What this writes: live_history/YYYY-MM-DD.jsonl, one JSON object per line:
  ts, match_key, home, away, minute, status, score_home, score_away, score_source
A row is appended once per (match_key, minute): a lane that runs twice inside the same minute does not write twice,
and a row that has not moved does not fill the file with identical lines. The last line before the final score is
what the settlement has to agree with.

Usage: record_live_history.py [--root DIR] [--now ISO] [--dry-run]
Exit: 0 always when it wrote or found nothing to write - this recorder must never stop the lane that carries it.
"""
import argparse
import datetime as dt
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# The lane's own vocabulary, not a guess at it: live_lane_guard.py decides in play from
# ('LIVE', 'HT', 'live', 'ht', 'live_et', 'live_pens') and the extra time states were missing here.
LIVE_STATES = ('live', 'ht', 'in_play', 'playing', 'live_et', 'live_pens')

# Owner 2026-12-19 20:16 Cairo: «قايمة الحالات مقفولة. القيمة اللي مش في القايمة بتتحوّل أو بتتسجّل كـUNKNOWN مع
# الأصل — عمرها ما بتدخل الملف كحالة خامسة.» Measured tonight in live_history/2026-12-19.jsonl: the window after
# 16:00Z carried `scheduled` (lowercase, status_text null) on one line beside `NS` - the second spelling of one
# state, which is the defect this file was already fixed for once (2026-12-16: `status: live` lowercase while the
# tick carried LIVE). The status now leaves this file in one of five words or as UNKNOWN with the raw value beside it.
STATUS_WORDS = {
    'live': 'LIVE', 'in_play': 'LIVE', 'playing': 'LIVE', 'live_et': 'LIVE', 'live_pens': 'LIVE',
    'ht': 'HT', 'half_time': 'HT', 'halftime': 'HT',
    'ft': 'FT', 'finished': 'FT', 'full_time': 'FT',
    'ns': 'NS', 'not_started': 'NS', 'notstarted': 'NS', 'scheduled': 'NS', 'not_started_yet': 'NS',
    'delayed': 'DELAYED', 'postponed': 'DELAYED',
}


def status_word(raw):
    """(status, raw_if_it_changed). A word not in STATUS_WORDS becomes UNKNOWN and keeps what it was."""
    if raw is None:
        return None, None
    text = str(raw).strip()
    if not text:
        return None, None
    word = STATUS_WORDS.get(text.lower())
    if word is None:
        return 'UNKNOWN', text
    return word, (None if word == text else text)


def _now():
    return dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def load_rows(root):
    """Every row the lane wrote, from every file - not the first file that happens to have rows.

    Owner 2026-12-16 14:00Z, measured: the mirror's guard printed "in play by status: 2026-12-16|14:30|ys:177356|...,
    14:45|..., 15:00|..., 14:30|..." and this recorder printed "0 row(s) in play - nothing to record" in the same run.
    The four live rows were in live_ticks.json; match_live.json has 406 rows of its own, so the first non-empty list
    won and the ticks file was never opened. A recorder that reads one file answers a question about the other one.
    """
    out = []
    # 2026-12-17 (parent 22:10 Cairo): measured on live_history/2026-12-16.jsonl - 157 lines, every one of them
    # `status: live` lowercase, while live_ticks.json for the same fixtures carried FT 25 / LIVE 14 / DELAYED 9.
    # This loop read match_live.json first, and main() keeps the FIRST row per match_key, so the lane's own
    # status never reached the file. The tick is the live source; it is read first and it wins.
    for name, keys in (('live_ticks.json', ('matches',)), ('match_live.json', ('rows',))):
        p = os.path.join(root, name)
        if not os.path.exists(p):
            continue
        try:
            doc = json.load(open(p, encoding='utf8'))
        except (OSError, ValueError):
            continue
        for k in keys:
            v = doc.get(k)
            if isinstance(v, list):
                out.extend(r for r in v if isinstance(r, dict))
            elif isinstance(v, dict):
                out.extend(dict(payload or {}, match_key=payload.get('match_key') or key)
                           for key, payload in v.items() if isinstance(payload, dict))
    return out


def _tick_keys(root):
    """The match keys live_ticks.json carries, or None when the file is absent or cannot be read.

    Owner 2026-12-18 (parent 08:38 Cairo): this returned an empty set for both, and main() only filtered when the set
    was non-empty - so "no ticks" read as "do not filter" and a `match_live.json` row was written with its own word
    (`finished`) into a file whose every other line carries the tick's (`FT`). Two vocabularies in one file is the
    thing the 2026-12-17 23:20 comment says this file must not have. `None` is a different answer from `set()`: a
    file with no ticks carries no status to record, and an unreadable file is a fact to print.
    """
    p = os.path.join(root, 'live_ticks.json')
    if not os.path.exists(p):
        return None
    try:
        doc = json.load(open(p, encoding='utf8'))
    except (OSError, ValueError):
        return None
    m = doc.get('matches')
    if isinstance(m, dict):
        return set(str(k) for k in m)
    return set()

def _first(row, *names):
    """The first of `names` the row actually carries a value under. A key present but None is not a value."""
    for n in names:
        v = row.get(n)
        if v is not None:
            return v
    return None


def in_play(row):
    return str(row.get('status') or '').strip().lower() in LIVE_STATES


def last_minutes(path):
    """match_key -> the highest minute this history already carries for it.

    Owner 2026-12-19 20:16 Cairo: «الدقيقة عمرها ما تنزل.» Measured tonight on live_history/2026-12-19.jsonl:
    `2026-12-19|16:00|ys:101667|ys:165110` went HT at minute 45 and came back LIVE at minute 1, and two more rows
    came back at 45 with status_text Live. A minute that drops is worse than a minute that stands still: the screen
    tells the owner "minute 1" during a second half.
    """
    out = {}
    if not os.path.exists(path):
        return out
    try:
        with open(path, encoding='utf8') as fh:
            for raw in fh:
                try:
                    rec = json.loads(raw)
                except ValueError:
                    continue
                m = rec.get('minute')
                if not isinstance(m, int):
                    continue
                k = rec.get('match_key')
                if k and (k not in out or m > out[k]):
                    out[k] = m
    except OSError:
        return {}
    return out


def line_for(row, ts, prev_minute=None):
    _status = status_word(row.get('status'))
    _minute = row.get('minute')
    _rejected = _kept = None
    _stale = False
    if isinstance(_minute, int) and isinstance(prev_minute, int):
        if _minute < prev_minute:
            _rejected, _kept, _minute = _minute, prev_minute, prev_minute
        elif _minute == prev_minute:
            _stale = True
    return {'ts': ts,
            'match_key': row.get('match_key'),
            'home': row.get('home_ar') or row.get('home'),
            'away': row.get('away_ar') or row.get('away'),
            'minute': _minute,
            # a minute the source walked backwards is refused, and the line says which number was refused and which
            # was kept; a minute that stands still says so, so "45 because the second half has not started" can be
            # told from "45 because nothing was read".
            **({'minute_rejected': _rejected, 'minute_kept': _kept} if _rejected is not None else {}),
            **({'minute_stale': True} if _stale else {}),
            'status': _status[0],
            'status_text': row.get('status_text'),
            # a value that is not one of the five words is recorded as UNKNOWN and keeps what it was, so the
            # next reader can see what arrived instead of a new state appearing in the file.
            **({'status_text_raw': _status[1]} if _status[1] is not None else {}),
            # Owner 2026-12-18 00:27 EET (parent): this read `score_home`/`score_away` and the lane's own tick
            # carries `home_goals`/`away_goals`, so every line written from a tick had a null score while the tick
            # beside it carried the number - measured on one commit (8603ad9): the 21:08:18Z history snapshot had
            # 10/10 LIVE rows with no score, and live_ticks.generated_utc 21:08:17Z in the same commit had 10/10
            # numeric scores on the same keys. 306 of the day's 788 lines were null for that reason alone.
            'score_home': _first(row, 'score_home', 'home_goals'),
            'score_away': _first(row, 'score_away', 'away_goals'),
            'score_source': _first(row, 'score_source', 'score_state'),
            # a line with no score says why instead of carrying a silent null: a reader can tell "the lane said
            # nothing" from "the lane said zero", and the second one is a fact about the match.
            'score_absent': (None if _first(row, 'score_home', 'home_goals', 'score_away', 'away_goals') is not None
                             else 'no score in the row: looked for score_home/home_goals and score_away/away_goals')}


def already_seen(path, match_key, minute, status=None):
    if not os.path.exists(path):
        return False
    try:
        with open(path, encoding='utf8') as fh:
            for raw in fh:
                try:
                    rec = json.loads(raw)
                except ValueError:
                    continue
                # the status is part of the key: a match at the same minute that moves HT -> LIVE is a change
                # worth a line, and deduping on the minute alone would swallow it.
                if (rec.get('match_key') == match_key and rec.get('minute') == minute
                        and (status is None or rec.get('status') == status)):
                    return True
    except OSError as e:
        # Owner 2026-12-17 (parent): `False` here means "not seen before", so a history this run cannot read turned
        # every row into a new one and wrote it twice - a duplicated line is permanent, because the next read sees both.
        # The answer is True: the row is skipped for this cycle rather than duplicated. One lost minute is recoverable;
        # a history that records every minute twice is not.
        print('WARN live history: cannot read %s (%s) - this row is skipped rather than written twice' % (path, e))
        return True
    return False


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=ROOT)
    ap.add_argument('--now', default=None)
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args(argv)

    ts = a.now or _now()
    rows = [r for r in load_rows(a.root) if isinstance(r, dict)]
    # 2026-12-17 (parent 22:10 Cairo): the file is a record of what the lane said, so it records the lane's own
    # state and not a filter of it. An in-play filter here is how a file of 157 lines came to hold one state: a
    # match that reached FT was dropped before it could be written, and a reader measuring HT from this file would
    # conclude HT never happens. Every row with a status is recorded, and the in-play count is still printed.
    live = {}
    for r in rows:
        if str(r.get('status') or '').strip():
            live.setdefault(r.get('match_key'), r)
    # 2026-12-17 (parent 23:20 Cairo): the file's status is the tick's status, so a line is written for a match the
    # tick carries. Recording a match_live row the tick does not carry put a second vocabulary in the same file
    # (`finished`, `not_started` beside `FT`, `LIVE`), and a reader comparing the two would be comparing words.
    tick_keys = _tick_keys(a.root)
    if tick_keys is None:
        print('live history: no readable live_ticks.json - a line whose status no tick agrees with is the defect this '
              'file was fixed for, so nothing is recorded this cycle')
        return 0
    live = dict((k, r) for k, r in live.items() if k in tick_keys)
    live = list(live.values())
    if not live:
        # a number measured on an empty window is not zero: zero means "measured and found none", and this means
        # "there was nothing to measure".
        print('live history: not_measured - 0 row(s) in play, so nothing was recorded and nothing was measured')
        return 0

    day = ts[:10]
    out_dir = os.path.join(a.root, 'live_history')
    path = os.path.join(out_dir, '%s.jsonl' % day)
    written = skipped = 0
    if not a.dry_run:
        os.makedirs(out_dir, exist_ok=True)
        fh = open(path, 'a', encoding='utf8')
    else:
        fh = None
    try:
        prev = last_minutes(path)
        for r in live:
            if already_seen(path, r.get('match_key'), r.get('minute'), r.get('status')):
                skipped += 1
                continue
            rec = line_for(r, ts, prev.get(r.get('match_key')))
            if fh is not None:
                fh.write(json.dumps(rec, ensure_ascii=False) + '\n')
            written += 1
    finally:
        if fh is not None:
            fh.close()
    print('live history: %d row(s) in play | %d line(s) written to %s | %d already recorded at this minute'
          % (sum(1 for r in live if in_play(r)), written, os.path.relpath(path, a.root), skipped))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
