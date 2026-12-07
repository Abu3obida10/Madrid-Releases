"""One place that decides a match_live row's identity: (home_id, away_id).

Owner 2026-12-07: match_live.json has two writers - live_from_lane.py every five minutes and live_job.py hourly,
which rebuilds every row from match_channels.json - and only the first derived home_id/away_id at all. So an id
fill lived on one writer's rows and vanished on the other's rebuild, which is how the app's detail screens went
back to empty after a repair. Both writers call row_ids() now, so the fill sits where the rows are built.

The rule never changes: an id comes from data that already names the club, and a row with no such data keeps
None and is counted. A guessed identity is worse than none.
"""
import re

_YS = re.compile(r'ys:(\d+)')
_HASH = re.compile(r'\|([xh][0-9a-f]{6})\|([xh][0-9a-f]{6})')


def _ys(value):
    if value in (None, '', 0, '0', 'None'):
        return None
    s = str(value)
    m = _YS.search(s)
    if m:
        return 'ys:%s' % m.group(1)
    return 'ys:%s' % s if s.isdigit() else None


def row_ids(row, feed_row=None):
    """(home_id, away_id) for a match_live row, from the row itself and then from its match_channels row."""
    h, a = _ys((row or {}).get('ys_home_team_id')), _ys((row or {}).get('ys_away_team_id'))
    if h and a:
        return h, a
    src = feed_row or {}
    fh, fa = _ys(src.get('ys_home_team_id')), _ys(src.get('ys_away_team_id'))
    if fh and fa:
        return fh, fa
    m = _YS.findall(str(src.get('canon') or ''))
    if len(m) >= 2:
        return 'ys:%s' % m[0], 'ys:%s' % m[1]
    m = _HASH.search(str(src.get('match_key') or ''))
    if m:
        return 'x%s' % m.group(1)[1:], 'x%s' % m.group(2)[1:]
    return h, a
