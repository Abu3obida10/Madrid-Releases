"""A lane that runs green and writes nothing is invisible; this makes the freeze loud.

Owner 2026-12-13 (parent 20:44Z): measured on the served file, of 164 fixtures in expected_lineups.json not one was
read inside the three hours before its own kickoff, the median read was 90.6 hours early, and 35 were read after
their match had started. The file had not been written since 2026-12-12T22:57:57Z while refresh-lineups ran green
every few minutes: the lane could skip its build and still report success, and nothing anywhere said the output had
stopped moving.

The rule this guard applies is the one the repo already states for every other lane: the proof a writer is alive is
the file's own last change. A file older than the ceiling, while the centre holds a fixture whose kickoff is inside
the window, is a frozen lineup feed - a red run, not a quiet one.
"""
import argparse
import datetime as dt
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

MAX_AGE_HOURS = 3.0     # a predicted XI is re-read inside the near-kickoff window on every build; three hours of
                        # no write with a fixture in the window is a build that did not happen
WINDOW_HOURS = 6.0      # the window this guard judges: a fixture kicking off within six hours needs a sheet


def parse_utc(s):
    try:
        v = dt.datetime.fromisoformat(str(s).replace('Z', '+00:00'))
    except (TypeError, ValueError):
        return None
    return v if v.tzinfo else v.replace(tzinfo=dt.timezone.utc)


def fixtures_inside(centre, now, hours=WINDOW_HOURS):
    """The centre's fixtures whose kickoff is inside the next `hours`."""
    rows = (centre or {}).get('matches') or (centre or {}).get('rows') or []
    out = []
    for r in rows:
        ko = parse_utc((r or {}).get('kickoff_utc'))
        if ko is None:
            continue
        ahead = (ko - now).total_seconds() / 3600.0
        if 0 <= ahead <= hours:
            out.append({'match_key': r.get('match_key'), 'kickoff_utc': r.get('kickoff_utc'), 'ahead_h': ahead})
    return out


def verdict(doc, centre, now, max_age_hours=MAX_AGE_HOURS, window_hours=WINDOW_HOURS):
    """(frozen, why) - frozen means the file has stopped moving while a fixture needs it."""
    written = parse_utc((doc or {}).get('generated_at') or (doc or {}).get('updated_at'))
    if written is None:
        return True, 'expected_lineups.json carries no readable build clock, so nobody can say when it was read'
    age_h = (now - written).total_seconds() / 3600.0
    waiting = fixtures_inside(centre, now, window_hours)
    if not waiting:
        return False, 'no fixture inside the %.0f h window; age %.1f h is not a freeze' % (window_hours, age_h)
    if age_h > max_age_hours:
        return True, ('expected_lineups.json is %.1f h old (ceiling %.1f) while %d fixture(s) kick off inside %.0f h'
                      % (age_h, max_age_hours, len(waiting), window_hours))
    return False, ('expected_lineups.json is %.1f h old, %d fixture(s) inside %.0f h'
                   % (age_h, len(waiting), window_hours))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=ROOT)
    ap.add_argument('--max-age-hours', type=float, default=MAX_AGE_HOURS)
    ap.add_argument('--window-hours', type=float, default=WINDOW_HOURS)
    ap.add_argument('--now')
    a = ap.parse_args(argv)
    now = parse_utc(a.now) or dt.datetime.now(dt.timezone.utc)
    try:
        doc = json.load(open(os.path.join(a.root, 'expected_lineups.json'), encoding='utf8'))
    except Exception as e:  # noqa: BLE001 - an unreadable file is a freeze, not a pass
        print('lineups freeze: expected_lineups.json unreadable (%s)' % e)
        return 1
    try:
        centre = json.load(open(os.path.join(a.root, 'match_center.json'), encoding='utf8'))
    except Exception as e:  # noqa: BLE001
        print('lineups freeze: match_center.json unreadable (%s) - cannot judge, refusing to pass' % e)
        return 1
    frozen, why = verdict(doc, centre, now, a.max_age_hours, a.window_hours)
    print('lineups freeze: %s' % why)
    if frozen:
        print('FROZEN: the lineup feed has stopped moving while a fixture is waiting for it')
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
