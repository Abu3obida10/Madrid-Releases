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
    # 2026-12-15 (parent, this lane): the age is absolute, and the window is an alarm on top of it, not a
    # condition on it. Measured on the failing run of 2026-12-15T20:54Z: the feed was 20.4 h old and this guard
    # said "no fixture inside the 6 h window; age 20.4 h is not a freeze" - so a feed frozen for a whole day read
    # green for as long as no kickoff was imminent, which is most of the day. A writer that has not written in
    # three hours has stopped, whether or not anyone is waiting for its next line.
    if age_h > max_age_hours:
        if waiting:
            return True, ('expected_lineups.json is %.1f h old (ceiling %.1f) while %d fixture(s) kick off inside '
                          '%.0f h' % (age_h, max_age_hours, len(waiting), window_hours))
        return True, ('expected_lineups.json is %.1f h old (ceiling %.1f) and no fixture kicks off inside %.0f h: '
                      'a feed nobody is waiting on is still a feed that stopped moving'
                      % (age_h, max_age_hours, window_hours))
    return False, ('expected_lineups.json is %.1f h old, %d fixture(s) inside %.0f h'
                   % (age_h, len(waiting), window_hours))


STATE_PATH = os.path.join('health', 'lineups_freeze.json')


def load_state(path):
    try:
        with open(path, encoding='utf8') as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        print("WARN guard_lineups_are_not_frozen: an input could not be read; nothing measured here, and the run continues")
        return {}


def next_state(prev, frozen, now, why, doc_age_h, waiting, published_at):
    """The record this run leaves behind: when the freeze opened, when it was last seen, and when it ended.

    Owner 2026-12-13 (parent 20:50Z): a guard that is red for a week is a guard people learn to ignore. The red line
    has to say how long, so `first_frozen_at` is carried from the previous record for as long as the freeze stands
    and is only cleared by a run that passes - which then records when the feed came back and how long the whole
    episode lasted. Two runs in the same minute must leave `first_frozen_at` where it was: the field is the start of
    an episode, not the time of the last look.
    """
    prev = prev or {}
    first = prev.get('first_frozen_at') if prev.get('first_frozen_at') else None
    if frozen:
        return {
            'first_frozen_at': first or now.isoformat(),
            'last_checked_at': now.isoformat(),
            'feed_age_hours': None if doc_age_h is None else round(doc_age_h, 2),
            'ceiling_hours': MAX_AGE_HOURS,
            'waiting_fixtures': waiting,
            'last_published_at': published_at,
            'last_recovered_at': prev.get('last_recovered_at'),
            'frozen_for_hours': None,
            'why': why,
        }
    out = {
        'first_frozen_at': None,
        'last_checked_at': now.isoformat(),
        'feed_age_hours': None if doc_age_h is None else round(doc_age_h, 2),
        'ceiling_hours': MAX_AGE_HOURS,
        'waiting_fixtures': waiting,
        'last_published_at': published_at,
        'last_recovered_at': prev.get('last_recovered_at'),
        'frozen_for_hours': None,
        'why': why,
    }
    if prev.get('first_frozen_at'):
        # the freeze ended on this run: record when, and how long the whole episode stood
        out['last_recovered_at'] = now.isoformat()
        try:
            began = dt.datetime.fromisoformat(prev['first_frozen_at'])
            if began.tzinfo is None:
                began = began.replace(tzinfo=dt.timezone.utc)
            out['frozen_for_hours'] = round((now - began).total_seconds() / 3600.0, 2)
        except (TypeError, ValueError):
            out['frozen_for_hours'] = None
    return out


def write_state(path, state):
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf8') as fh:
        json.dump(state, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write('\n')
    os.replace(tmp, path)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=ROOT)
    ap.add_argument('--max-age-hours', type=float, default=MAX_AGE_HOURS)
    ap.add_argument('--window-hours', type=float, default=WINDOW_HOURS)
    ap.add_argument('--now')
    ap.add_argument('--state', default=STATE_PATH, help='the run record, in health/ and not in the served root')
    ap.add_argument('--no-write', action='store_true')
    a = ap.parse_args(argv)
    now = parse_utc(a.now) or dt.datetime.now(dt.timezone.utc)
    try:
        doc = json.load(open(os.path.join(a.root, 'expected_lineups.json'), encoding='utf8'))
    except Exception as e:  # noqa: BLE001 - an unreadable file is a freeze, not a pass
        print("WARN guard_lineups_are_not_frozen: an input could not be read; nothing measured here, and the run continues")
        print('lineups freeze: expected_lineups.json unreadable (%s)' % e)
        return 1
    try:
        centre = json.load(open(os.path.join(a.root, 'match_center.json'), encoding='utf8'))
    except Exception as e:  # noqa: BLE001
        print("WARN guard_lineups_are_not_frozen: an input could not be read; nothing measured here, and the run continues")
        print('lineups freeze: match_center.json unreadable (%s) - cannot judge, refusing to pass' % e)
        return 1
    frozen, why = verdict(doc, centre, now, a.max_age_hours, a.window_hours)
    written = parse_utc((doc or {}).get('generated_at') or (doc or {}).get('updated_at'))
    age_h = None if written is None else (now - written).total_seconds() / 3600.0
    waiting = len(fixtures_inside(centre, now, a.window_hours))
    published = (doc or {}).get('updated_at') or (doc or {}).get('generated_at')
    state_path = a.state if os.path.isabs(a.state) else os.path.join(a.root, a.state)
    prev = load_state(state_path)
    state = next_state(prev, frozen, now, why, age_h, waiting, published)
    if not a.no_write:
        write_state(state_path, state)
    if frozen:
        # the red line carries the four numbers: how old the feed is, the ceiling it passed, how many fixtures are
        # waiting on it, and how long it has been frozen - the last one is the difference between a red that is news
        # and a red nobody reads any more.
        began = parse_utc(state.get('first_frozen_at'))
        for_h = 'unknown' if began is None else '%.1f h' % ((now - began).total_seconds() / 3600.0)
        print('FROZEN: feed %.1f h old (ceiling %.1f), %d fixture(s) waiting, frozen for %s'
              % (age_h if age_h is not None else -1, a.max_age_hours, waiting, for_h))
        return 1
    print('lineups freeze: %s' % why)
    if state.get('last_recovered_at') and prev.get('first_frozen_at'):
        print('RECOVERED: the feed moved again; the freeze lasted %s h' % state.get('frozen_for_hours'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
