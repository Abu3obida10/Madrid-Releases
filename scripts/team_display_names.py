"""The name a card shows when two clubs would show the same one.

Owner 2026-12-08 (parent): ten names on the served centre were each printed by more than one team id -
النصر on four ids, الشباب on three - so a card that says النصر does not say which club it means. The
qualifier was already recorded in team_country.json, read from the club's own page (h1 "name - country"),
for 15 of those 23 ids, and nothing that prints a name read that file, so the qualifier never reached the
screen. This module is that reader. The information was never missing; the read was.

The rule (owner 2026-12-08): a name two ids share is not a name, so a qualified form wins over the bare one.
Two ways to get it, in this order:
  1. the recorded club name, when the club's own page prints one that differs from the bare name
     (الشباب -> الشباب العُماني);
  2. generated from the country the same page states, when the page prints the bare name
     (الهلال -> الهلال السوداني). Owner 2026-12-08: a bare page is not a reason to stay bare - the country
     is known, and the qualifier is built from it.
A country with no adjective in NISBA is left bare and reported in the file, never guessed at. The call runs
last, after name_corrections and team_names, because it reads the name those two decided.
"""
import json
import os
import re
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PATH = os.path.join(ROOT, 'team_country.json')

# country as team_country.json writes it -> the adjective that qualifies a club name. The adjective form is the
# one the table itself already uses where a page was qualified (النصر الكويتي, الشباب العُماني), so a generated
# qualifier reads like a recorded one. A country that is not here is reported, not guessed.
NISBA = {
    'مصر': 'المصري',
    'السعودية': 'السعودي',
    'الكويت': 'الكويتي',
    'الإمارات': 'الإماراتي',
    'سلطنة عمان': 'العُماني',
    'عمان': 'العُماني',
    'الأردن': 'الأردني',
    'العراق': 'العراقي',
    'السودان': 'السوداني',
    'قطر': 'القطري',
    'البحرين': 'البحريني',
    'سوريا': 'السوري',
    'لبنان': 'اللبناني',
    'فلسطين': 'الفلسطيني',
    'اليمن': 'اليمني',
    'ليبيا': 'الليبي',
    'تونس': 'التونسي',
    'الجزائر': 'الجزائري',
    'المغرب': 'المغربي',
}

SIDES = (('home_team_id', 'home_ar'), ('away_team_id', 'away_ar'))


def fold(s):
    """The comparison form: the same folds the two name tables use, so a spelling difference is not a collision."""
    s = unicodedata.normalize('NFKC', s or '').strip()
    s = re.sub(r'[\u0640\u064b-\u065f]', '', s)
    s = s.replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا').replace('ى', 'ي').replace('ة', 'ه')
    return re.sub(r'\s+', ' ', s)


def bare(tid):
    """The id as team_country.json keys it: the centre carries `ys:101745`, the table carries `101745`."""
    tid = str(tid or '')
    return tid[3:] if tid.startswith('ys:') else tid


def load(path=None):
    """The country table, keyed by team id. Its header keys never match an id, so they are ignored by the caller."""
    path = path or PATH
    try:
        with open(path, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(doc, dict):
        return {}
    # the ids live under `teams`; the header keys (count, rule, generated_at) are not ids and must not be read as one
    for key in ('teams', 'map', 'countries'):
        if isinstance(doc.get(key), dict):
            return doc[key]
    return {k: v for k, v in doc.items() if isinstance(v, dict)}


def _names(rows):
    """{team id: {name: count}} over the rows, keyed on the id and never on the name."""
    seen = {}
    for r in rows or []:
        for idf, nmf in SIDES:
            tid, nm = bare(r.get(idf)), r.get(nmf)
            if tid and isinstance(nm, str) and nm:
                seen.setdefault(tid, {})
                seen[tid][nm] = seen[tid].get(nm, 0) + 1
    return seen


def plan(rows, table=None):
    """(qualified, unresolved, conflicts): what each id that shares its name should print instead.

    A name is shared when two ids print it. An id that prints more than one name is team_names' defect, not
    this one, so the name it prints most often is the one qualified here.
    """
    table = load() if table is None else table
    seen = _names(rows)
    by_name = {}
    for tid, names in seen.items():
        for nm in names:
            by_name.setdefault(fold(nm), set()).add(tid)
    shared = set()
    for ids in by_name.values():
        if len(ids) > 1:
            shared |= ids
    qualified, unresolved = {}, {}
    for tid in sorted(shared):
        cur = max(seen[tid].items(), key=lambda kv: (kv[1], len(kv[0])))[0]
        entry = table.get(tid)
        entry = entry if isinstance(entry, dict) else {}
        club = (entry.get('club') or '').strip()
        country = (entry.get('country') or '').strip()
        if club and fold(club) != fold(cur):
            qualified[tid] = (club, 'the club page prints this qualified name (%s)' % country
                              if country else 'the club page prints this qualified name')
        elif country in NISBA:
            qualified[tid] = (cur + ' ' + NISBA[country],
                              'generated from the country the club page states (%s)' % country)
        else:
            unresolved[tid] = {'name': cur, 'club': club, 'country': country,
                               'why': 'no qualified club name and no adjective for this country'}
    # a qualifier that still leaves two ids on one name is reported, never published as if it settled it
    after = {}
    for tid in shared:
        nm = qualified[tid][0] if tid in qualified else unresolved[tid]['name']
        after.setdefault(fold(nm), set()).add(tid)
    conflicts = [{'name': nm, 'ids': sorted(ids)} for nm, ids in sorted(after.items())
                 if nm and len(ids) > 1]
    return qualified, unresolved, conflicts


def apply(rows, table=None):
    """Write the qualified name on every row whose team shares its name. Returns the report the file carries."""
    qualified, unresolved, conflicts = plan(rows, table)
    changed = 0
    for r in rows or []:
        for idf, nmf in SIDES:
            tid = bare(r.get(idf))
            if tid not in qualified:
                continue
            new, why = qualified[tid]
            cur = r.get(nmf)
            if not cur or cur == new:
                continue
            r[nmf + '_qualified_from'] = cur
            r[nmf + '_qualified_reason'] = why
            r[nmf] = new
            notes = r.get('name_correction_notes')
            if not isinstance(notes, list):
                notes = []
                r['name_correction_notes'] = notes
            notes.append({'field': nmf, 'from': cur, 'to': new, 'method': 'country_qualifier',
                          'note': why + '; more than one team id prints this name'})
            changed += 1
    return {'shared_ids': len(qualified) + len(unresolved), 'qualified': len(qualified),
            'changed': changed,
            'unresolved': [dict(team_id=k, **v) for k, v in sorted(unresolved.items())],
            'conflicts': conflicts}
