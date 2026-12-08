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

SIDES = (('home_team_id', 'home_ar'), ('away_team_id', 'away_ar'),
         # the live lane keys the same two names on home_id/away_id, so one module serves both files
         ('home_id', 'home_ar'), ('away_id', 'away_ar'))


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


def _scan(rows):
    """({team id: {name: count}}, {team id: the bare name it was qualified from}).

    The marker is what makes the call idempotent: a row already qualified carries `home_ar_qualified_from`, and a
    second run must read that as the bare name it started from instead of qualifying «النصر السعودي» into
    «النصر السعودي السعودي».
    """
    seen, markers = {}, {}
    for r in rows or []:
        for idf, nmf in SIDES:
            tid = bare(r.get(idf))
            if not tid:
                continue
            nm = r.get(nmf)
            if isinstance(nm, str) and nm:
                seen.setdefault(tid, {})
                seen[tid][nm] = seen[tid].get(nm, 0) + 1
            was = r.get(nmf + '_qualified_from')
            if isinstance(was, str) and was:
                markers.setdefault(tid, was)
    return seen, markers


def shared_ids(rows):
    """The ids that print a name another id also prints, decided once on the whole feed.

    A lane file shows a slice of the fixtures: `match_live.json` can carry only the Omani الشباب and not the Saudi
    one, so a collision computed inside that file finds nothing and the card says `الشباب` in one file and
    `الشباب السعودي` in the other. The set is decided on the centre and handed to every other lane.

    A qualified row carries the bare name it came from, and that name is what collided; without reading it a
    centre that has already been qualified reports no shared names at all, which is the self-reflection that made
    `team_names_qualified.shared_ids` read 0 in the build after the first one.
    """
    seen, markers = _scan(rows)
    by_name = {}
    for tid, counts in seen.items():
        spellings = list(counts)
        if tid in markers:
            spellings.append(markers[tid])
        for nm in spellings:
            by_name.setdefault(fold(nm), set()).add(tid)
    shared = set()
    for ids in by_name.values():
        if len(ids) > 1:
            shared |= ids
    return shared


def plan(rows, table=None, shared=None, stats=None):
    """(qualified, unresolved, conflicts): what each id that shares its name should print instead.

    The target is always built from the bare name - the marker when the row was already qualified, the row's own
    name when it was not - so running this twice on the same rows writes nothing the second time.
    """
    table = load() if table is None else table
    seen, markers = _scan(rows)
    if shared is None:
        shared = shared_ids(rows)
    here = shared & set(seen)
    qualified, unresolved = {}, {}
    already_present = []
    for tid in sorted(here):
        cur = max(seen[tid].items(), key=lambda kv: (kv[1], len(kv[0])))[0]
        base = markers.get(tid) or cur
        entry = table.get(tid)
        entry = entry if isinstance(entry, dict) else {}
        club = (entry.get('club') or '').strip()
        country = (entry.get('country') or '').strip()
        if club and fold(club) != fold(base):
            qualified[tid] = (club, 'the club page prints this qualified name (%s)' % country
                              if country else 'the club page prints this qualified name')
        elif country in NISBA and fold(NISBA[country]) and fold(base).endswith(fold(NISBA[country])):
            # The name already carries the qualifier - «النصر العماني» with Oman's adjective appended again is
            # «النصر العماني العُماني», and the second copy is this builder's, not the source's (owner 2026-12-09).
            # Counted rather than silently skipped: a number that grows later means the names coming in already
            # carry their country, not that this function is wrong.
            qualified[tid] = (base, 'the name already carries the qualifier (%s), so nothing was appended'
                              % NISBA[country])
            already_present.append(tid)
        elif country in NISBA:
            qualified[tid] = ((base + ' ' + NISBA[country]).strip(),
                              'generated from the country the club page states (%s)' % country)
        else:
            unresolved[tid] = {'name': cur, 'club': club, 'country': country,
                               'why': 'no qualified club name and no adjective for this country'}
    # a qualifier that still leaves two ids on one name is reported, never published as if it settled it
    after = {}
    for tid in here:
        nm = qualified[tid][0] if tid in qualified else unresolved[tid]['name']
        after.setdefault(fold(nm), set()).add(tid)
    conflicts = [{'name': nm, 'ids': sorted(ids)} for nm, ids in sorted(after.items())
                 if nm and len(ids) > 1]
    if stats is not None:
        stats['qualifier_already_present'] = len(already_present)
        stats['qualifier_already_present_ids'] = sorted(already_present)
    return qualified, unresolved, conflicts


def apply(rows, table=None, shared=None):
    """Write the qualified name on every row whose team shares its name. Returns the report the file carries."""
    stats = {}
    qualified, unresolved, conflicts = plan(rows, table, shared, stats)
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
            'qualifier_already_present': stats.get('qualifier_already_present', 0),
            'qualifier_already_present_ids': stats.get('qualifier_already_present_ids', []),
            'unresolved': [dict(team_id=k, **v) for k, v in sorted(unresolved.items())],
            'conflicts': conflicts}
