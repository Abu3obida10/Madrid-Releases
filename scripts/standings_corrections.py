"""Evidence for retiring the ten reviewed Libya standings diagnostics, not standings data."""
from collections import Counter
import datetime as dt
import json
from urllib.parse import parse_qs, urlsplit

import declared_drops

COMP = 'الدوري الليبي'
GROUP = 'المجموعة ب'
TEAM = '8317'
GOAL_FIELDS = {
    'goals_for', 'goals_against', 'difference', 'all_tables_goals_for',
    'all_tables_goals_against', 'balances_across_tables', 'why',
}
POINT_FIELDS = {'points_unexplained', 'points_unexplained_gap', 'points_unexplained_note'}


def _groups(rec):
    tables = rec.get('tables') or []
    by_name = {t.get('name_ar'): t for t in tables}
    return by_name if len(by_name) == len(tables) else {}


def _ids(group):
    return Counter(str(r.get('source_competitor_id') or '') for r in group.get('rows') or [])


def _sums(groups):
    rows = [r for g in groups for r in g.get('rows') or []]
    values = [(r.get('goals_for'), r.get('goals_against')) for r in rows]
    if not rows or any(type(v) is not int or v < 0 for pair in values for v in pair):
        return None
    return tuple(sum(pair[i] for pair in values) for i in (0, 1))


def _instant(value):
    try:
        if not isinstance(value, str) or not value.endswith('Z'):
            return None
        return dt.datetime.fromisoformat(value[:-1] + '+00:00')
    except ValueError:
        return None


def verified_corrections(before, after):
    """Generate corrections only when the named source proves the exact original errors resolved."""
    old = (before.get('competitions') or {}).get(COMP) or {}
    new = (after.get('competitions') or {}).get(COMP) or {}
    source = new.get('source_url') or ''
    url = urlsplit(source)
    if (str(old.get('competition_id')) != '559' or str(new.get('competition_id')) != '559'
            or url.scheme != 'https' or url.netloc != 'webws.365scores.com' or url.path != '/web/standings/'
            or parse_qs(url.query).get('competitions') != ['559']):
        return []
    old_at, new_at = _instant(old.get('fetched_at')), _instant(new.get('fetched_at'))
    published = new.get('published_table') or {}
    if (not old_at or not new_at or new_at <= old_at or published.get('published_from') != 'source_response'
            or published.get('read_at') != new.get('fetched_at') or published.get('source_url') != source):
        return []
    og, ng = _groups(old), _groups(new)
    if set(og) != set(ng) or GROUP not in og:
        return []
    for name in og:
        ids = _ids(og[name])
        if not ids or '' in ids or any(n != 1 for n in ids.values()) or ids != _ids(ng[name]):
            return []
    ob, nb = og[GROUP], ng[GROUP]
    older, newer = _sums([ob]), _sums([nb])
    old_all, new_all = _sums(og.values()), _sums(ng.values())
    if older != (97, 107) or old_all != (203, 213) or not newer or newer[0] != newer[1]:
        return []
    if not new_all or new_all[0] != new_all[1] or 'goals_unbalanced' in nb:
        return []
    flags = ob.get('goals_unbalanced') or {}
    if (set(flags) != GOAL_FIELDS or tuple(flags.get(k) for k in ('goals_for', 'goals_against')) != older
            or flags.get('difference') != -10 or flags.get('balances_across_tables') is not False
            or tuple(flags.get(k) for k in ('all_tables_goals_for', 'all_tables_goals_against')) != old_all):
        return []
    old_team = next((r for r in ob['rows'] if str(r.get('source_competitor_id')) == TEAM), {})
    new_team = next((r for r in nb['rows'] if str(r.get('source_competitor_id')) == TEAM), {})
    if (tuple(old_team.get(k) for k in ('won', 'drawn', 'points')) != (2, 1, 8)
            or old_team.get('points_unexplained') is not True or old_team.get('points_unexplained_gap') != -1
            or any(k in new_team for k in POINT_FIELDS)):
        return []
    won, drawn, points = (new_team.get(k) for k in ('won', 'drawn', 'points'))
    if any(type(x) is not int or x < 0 for x in (won, drawn, points)) or 3 * won + drawn != points:
        return []
    previous = declared_drops.leaves(before, standings_ids=True)
    current = declared_drops.leaves(after, standings_ids=True)
    prefix = 'competitions/%s/tables/name_ar=%s' % (COMP, GROUP)
    goal = {'group_goals_for': newer[0], 'group_goals_against': newer[1],
            'all_goals_for': new_all[0], 'all_goals_against': new_all[1]}
    point = {'won': won, 'drawn': drawn, 'points': points, 'expected_points': 3 * won + drawn}
    named = [(prefix + '/goals_unbalanced/' + k, goal, 'the same group and full competition now balance')
             for k in GOAL_FIELDS]
    named += [(prefix + '/rows/source_competitor_id=' + TEAM + '/' + k, point,
               'this team now has the points its wins and draws imply') for k in POINT_FIELDS]
    if any(path not in previous or path in current for path, _, _ in named):
        return []
    return [{'kind': 'corrected', 'path': path, 'old_value': previous[path], 'new_value': None,
             'replacement_measurement': measurement, 'source': source, 'read_at': new['fetched_at'],
             'reason': reason} for path, measurement, reason in sorted(named)]


if __name__ == '__main__':
    import sys
    if len(sys.argv) != 3:
        raise SystemExit('usage: standings_corrections.py PUBLISHED_JSON CANDIDATE_JSON')
    with open(sys.argv[1], encoding='utf-8') as old_file, open(sys.argv[2], encoding='utf-8') as new_file:
        print(json.dumps(verified_corrections(json.load(old_file), json.load(new_file)), ensure_ascii=False, indent=2))
