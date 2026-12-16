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
LIVE_STATES = ('live', 'ht', 'in_play', 'playing')


def _now():
    return dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def load_rows(root):
    for name, keys in (('match_live.json', ('rows',)), ('live_ticks.json', ('matches',))):
        p = os.path.join(root, name)
        if not os.path.exists(p):
            continue
        try:
            doc = json.load(open(p, encoding='utf8'))
        except (OSError, ValueError):
            continue
        for k in keys:
            v = doc.get(k)
            if isinstance(v, list) and v:
                return v
            if isinstance(v, dict) and v:
                return [dict(payload or {}, match_key=payload.get('match_key') or key)
                        for key, payload in v.items()]
    return []


def in_play(row):
    return str(row.get('status') or '').strip().lower() in LIVE_STATES


def line_for(row, ts):
    return {'ts': ts,
            'match_key': row.get('match_key'),
            'home': row.get('home_ar') or row.get('home'),
            'away': row.get('away_ar') or row.get('away'),
            'minute': row.get('minute'),
            'status': row.get('status'),
            'score_home': row.get('score_home'),
            'score_away': row.get('score_away'),
            'score_source': row.get('score_source')}


def already_seen(path, match_key, minute):
    if not os.path.exists(path):
        return False
    try:
        with open(path, encoding='utf8') as fh:
            for raw in fh:
                try:
                    rec = json.loads(raw)
                except ValueError:
                    continue
                if rec.get('match_key') == match_key and rec.get('minute') == minute:
                    return True
    except OSError:
        return False
    return False


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=ROOT)
    ap.add_argument('--now', default=None)
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args(argv)

    ts = a.now or _now()
    rows = [r for r in load_rows(a.root) if isinstance(r, dict)]
    live = [r for r in rows if in_play(r)]
    if not live:
        print('live history: 0 row(s) in play - nothing to record')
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
        for r in live:
            if already_seen(path, r.get('match_key'), r.get('minute')):
                skipped += 1
                continue
            rec = line_for(r, ts)
            if fh is not None:
                fh.write(json.dumps(rec, ensure_ascii=False) + '\n')
            written += 1
    finally:
        if fh is not None:
            fh.close()
    print('live history: %d row(s) in play | %d line(s) written to %s | %d already recorded at this minute'
          % (len(live), written, os.path.relpath(path, a.root), skipped))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
