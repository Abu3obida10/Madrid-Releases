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
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold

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

# The age marker on a youth fixture. Owner 2026-12-10 (recorded on the todo): the marker is derived from the
# fixture's competition and is never stored in the team's identity - a stored name cannot say both a youth and a
# senior competition, and rewriting the identity would corrupt what the resolver matches sources on. So
# crests_by_id.json and team_names.json keep saying إيطاليا, and the marker is written here, on the display name of
# a row whose competition is كأس العالم تحت 17 سنة. The bare name a row came from stays recoverable: the row keeps
# `<side>_ar_age_marker` and the from/to pair in name_correction_notes.
# Measured on the served centre 2026-12-12T16:31:45Z: 32 rows in كأس العالم تحت 17 سنة, 9 carrying the marker on
# both sides, 16 on one side and 7 on neither - 30 of the 64 team names bare, on a file where the same competition
# printed إسبانيا تحت 17 on one row and إسبانيا on another.
AGE_GROUP = re.compile(r'تحت\s*([0-9٠-٩]+)')
AR_DIGITS = str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789')


def age_marker(text):
    """'تحت 17' when the text names an age group, None otherwise. Reads the digits in either spelling."""
    m = AGE_GROUP.search(str(text or ''))
    if not m:
        return None
    return 'تحت %s' % m.group(1).translate(AR_DIGITS)


def fold(s):
    return ar.fold(s, marks=ar.MARKS_FULL, lower=False, keep='all')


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
            # «النصر العماني العُماني», and the second copy is this builder's, not the source's.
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
    # The age marker runs after the collision qualifier, because it reads the name that qualifier just decided and
    # appends to it: a youth team that also shares its name prints «إيطاليا تحت 17», not «إيطاليا» twice over.
    # A name that already carries the marker is left alone, so a second run on the same rows writes nothing and a
    # source that publishes the marker keeps its own spelling of the digits.
    marked = 0
    marked_rows = 0
    for r in rows or []:
        marker = age_marker(r.get('competition_ar'))
        if not marker:
            continue
        here_marked = 0
        for idf, nmf in SIDES:
            cur = r.get(nmf)
            if not isinstance(cur, str) or not cur.strip():
                continue
            if age_marker(cur) == marker:
                continue
            new = (cur.rstrip() + ' ' + marker).strip()
            r[nmf] = new
            r[nmf + '_age_marker'] = marker
            notes = r.get('name_correction_notes')
            if not isinstance(notes, list):
                notes = []
                r['name_correction_notes'] = notes
            notes.append({'field': nmf, 'from': cur, 'to': new, 'method': 'age_category_marker',
                          'note': 'the fixture is in %s, so the card prints the age group; the marker is derived '
                                  'from the competition and is not stored in the team name' % marker})
            marked += 1
            here_marked += 1
        if here_marked:
            marked_rows += 1
    return {'shared_ids': len(qualified) + len(unresolved), 'qualified': len(qualified),
            'changed': changed,
            'age_marked': marked,
            'age_marked_rows': marked_rows,
            'qualifier_already_present': stats.get('qualifier_already_present', 0),
            'qualifier_already_present_ids': stats.get('qualifier_already_present_ids', []),
            'unresolved': [dict(team_id=k, **v) for k, v in sorted(unresolved.items())],
            'conflicts': conflicts}
