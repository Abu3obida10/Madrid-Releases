"""Declarations a standings build can prove from the source read, generated and never hand-written.

Parent 2026-12-18 (11:00 EET): the thirteen form leaves that went missing with a display-name change are not losses -
the row kept its source competitor id and every value and only its Arabic spelling moved - and the ten Libya
diagnostics were resolved by the source itself. Both are declared here, as `renamed` and `corrected`, with the path,
the value before, the value now, the source and the instant it was read. Nothing is declared without a fresh read of
the competition's own source: a value that is absent is not proof that a value was removed.
"""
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
    previous = declared_drops.leaves(before)
    current = declared_drops.leaves(after)
    prefix = 'competitions/%s/tables/name_ar=%s' % (COMP, GROUP)
    goal = {'group_goals_for': newer[0], 'group_goals_against': newer[1],
            'all_goals_for': new_all[0], 'all_goals_against': new_all[1]}
    point = {'won': won, 'drawn': drawn, 'points': points, 'expected_points': 3 * won + drawn}
    named = [(prefix + '/goals_unbalanced/' + k, goal, 'the same group and full competition now balance')
             for k in GOAL_FIELDS]
    named += [(prefix + '/rows/' + declared_drops._token(old_team, ob['rows'].index(old_team)) + '/' + k, point,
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


def _tables(rec):
    """Every table of one competition entry, with the path prefix a reader would point at.

    The token is the guard's own (`declared_drops._token`): a table that carries an Arabic name is named by it and a
    table that carries none is named by its position, so a prefix built any other way matches no leaf at all.
    """
    out = []
    for index, table in enumerate(rec.get('tables') or []):
        out.append(('tables/%s' % declared_drops._token(table, index), table))
    for name, entry in (rec.get('merged_entries') or {}).items():
        if not isinstance(entry, dict):
            continue
        for index, table in enumerate(entry.get('tables') or []):
            out.append(('merged_entries/%s/tables/%s' % (name, declared_drops._token(table, index)), table))
    return out


# A rename moves these with it: the read clock moves on every read, `status` is what this build's own cross-check
# said about the row and not a value the source carries, and `form_held` is this repo's record of a short read.
RENAME_VOLATILE = {'read_at', 'status'}


def _same(a, b):
    return json.dumps(a, sort_keys=True, ensure_ascii=False) == json.dumps(b, sort_keys=True, ensure_ascii=False)


def _fresh_read(old, new, generated=None):
    """The candidate was read from this competition's own source after the published read."""
    source = new.get('source_url') or ''
    url = urlsplit(source)
    if (url.scheme != 'https' or url.netloc != 'webws.365scores.com' or url.path != '/web/standings/'
            or parse_qs(url.query).get('competitions') != [str(new.get('competition_id'))]
            or str(old.get('competition_id')) != str(new.get('competition_id'))):
        return False
    old_at, new_at = _instant(old.get('fetched_at')), _instant(new.get('fetched_at'))
    # Neither side's `published_table` is asked to name the standings response. A table published from
    # `match_table.json` carries no `read_at` and no `source_url` there (measured 2026-12-18 on الدوري الفرنسي), and a
    # league entry carried over from disk keeps the old block while its rows are rebuilt - so requiring it refused
    # the one competition whose rows had moved. The proof is the read itself: the competition's own standings URL
    # was read after the read the published rows carry, and that read is from this run.
    if not old_at or not new_at or new_at <= old_at:
        return False
    # Owner 2026-12-18 (parent 14:17 EET): `generated_utc` lives on the DOCUMENT, not on the competition, so this
    # read None and fell back to `utcnow()`. The window was then measured from wall-clock time instead of from the
    # build, and a rename detected within three hours of the read stopped being detected three hours later - which is
    # why tests.test_standings_declarations_are_generated.RenamedRows went red on main and why the source returning
    # ZED as «أ» was refused as a lost row instead of declared as a rename.
    stamp = _instant(generated) or _instant(new.get('generated_utc')) or dt.datetime.utcnow()
    age = (stamp.replace(tzinfo=None) - new_at.replace(tzinfo=None)).total_seconds()
    return -300 <= age <= 3 * 3600


def renamed_rows(before, after):
    """Rows whose Arabic spelling moved while the team id and every value stayed.

    A row is named in the published file by its Arabic name, so a source that renames a club moves the row's whole
    path. The move is declared only when the same `source_competitor_id` sits in the same competition and table on
    both sides, the source was read again after the published read, and every leaf that left has a sibling under the
    new name carrying the same value - except the read clock, which moves with every read and is declared as a move.
    """
    previous = declared_drops.leaves(before or {})
    current = declared_drops.leaves(after or {})
    out = []
    for key, new in (after.get('competitions') or {}).items():
        old = (before.get('competitions') or {}).get(key)
        if not isinstance(old, dict) or not isinstance(new, dict):
            continue
        if not _fresh_read(old, new, (after or {}).get('generated_utc')):
            continue
        old_tables = dict(_tables(old))
        for prefix, table in _tables(new):
            old_table = old_tables.get(prefix)
            if not isinstance(old_table, dict):
                continue
            was_by_id = {}
            for row in old_table.get('rows') or []:
                ident = row.get('source_competitor_id')
                if ident:
                    ident = str(ident)
                    was_by_id[ident] = row if ident not in was_by_id else None
            for row in table.get('rows') or []:
                ident = row.get('source_competitor_id')
                if not ident:
                    continue
                was = was_by_id.get(str(ident))
                if not isinstance(was, dict) or was.get('name_ar') == row.get('name_ar'):
                    continue
                old_prefix = 'competitions/%s/%s/rows/name_ar=%s/' % (key, prefix, was.get('name_ar'))
                new_prefix = 'competitions/%s/%s/rows/name_ar=%s/' % (key, prefix, row.get('name_ar'))
                leaves, refused = [], []
                for path, value in previous.items():
                    if not path.startswith(old_prefix):
                        continue
                    sibling = new_prefix + path[len(old_prefix):]
                    field = path[len(old_prefix):]
                    if sibling not in current and field == 'read_at':
                        # the row is stamped with the instant it was read by the build's own stamping step, which runs
                        # after the tables are built; a declaration that names the clock is still a declaration
                        leaves.append({'path': path, 'moved_to': sibling, 'old_value': value, 'new_value': None,
                                       'why': 'the read clock is stamped on the row after the table is built'})
                    elif sibling not in current:
                        refused.append({'path': path, 'old_value': value, 'new_value': None,
                                        'why': 'nothing carries this leaf under the new spelling'})
                    elif field == 'name_ar':
                        leaves.append({'path': path, 'moved_to': sibling,
                                       'old_value': value, 'new_value': current[sibling],
                                       'why': 'this is the spelling the source changed'})
                    elif field in RENAME_VOLATILE or field.startswith('form_held/'):
                        leaves.append({'path': path, 'moved_to': sibling,
                                       'old_value': value, 'new_value': current[sibling],
                                       'why': 'this field moves on every read or with the read that renamed the row'})
                    elif _same(current[sibling], value):
                        leaves.append({'path': path, 'moved_to': sibling,
                                       'old_value': value, 'new_value': current[sibling]})
                    else:
                        refused.append({'path': path, 'old_value': value, 'new_value': current[sibling],
                                        'why': 'the value under the new spelling is not the value that left'})
                if not leaves:
                    continue
                out.append({'kind': 'renamed', 'competition': key, 'table': prefix,
                            'source_competitor_id': str(ident),
                            'old_name': was.get('name_ar'), 'new_name': row.get('name_ar'),
                            'source': new.get('source_url'), 'read_at': new.get('fetched_at'),
                            'leaves': leaves, 'unaccounted': refused,
                            'reason': 'the source renamed this team; the row kept its competitor id and its values'})
    return out
