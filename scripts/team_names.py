"""One Arabic name per team id, decided once and written down with the rule that decided it.

Owner 2026-12-08 (parent): 61 team ids printed more than one Arabic name across the two files, 51 of them split
inside the centre alone, so the card could say `مان يونايتد` on one fixture and `مانشستر يونايتد` on the next. The
fixture-level guard could not see any of it, because each fixture only ever shows one of the two.

The decision is taken ONCE per id and stored in `data/team_names.json`; it is never recomputed from the counts on
a later build. Owner 2026-12-08: "لو الاسم بيتحسب كل دورة من العدّادات، اسم ممكن يقلب بكرة لمجرد إن ماتشين
زادوا" - a name that flips because two fixtures were added is the moving-window defect again. A new id gets the
rule applied once and its decision written down the same way.

The rules, in order:
  0. written     a decision already in `data/team_names.json` wins over everything and is never recomputed.
  1. orthography the same name written two ways - hamza (أ/ا), ta marbuta (ة/ه), alef maqsura (ى/ي), spaces.
                 One deterministic rule, not a row per name. The marked form wins: أ over ا, ة over ه, ى over ي.
                 Read BEFORE any count: when every spelling folds to the same word, the count is only saying how
                 many desks typed it that way, and a majority of a misspelling is still a misspelling.
  2. the drawn surface  a name is the one the screen prints, and where the two drawn surfaces disagree the
                 STANDINGS TABLE wins, because that is the surface where the name sits next to a number. The card
                 is not the authority for a spelling the table states.
  3. nothing else  a correction belongs in `data/team_names.json`, not in a pass that runs after it. Two files that
                 each decide a name take turns overwriting each other, and whichever runs last wins silently - so
                 `data/name_corrections.json` no longer carries rows for a club this file decides (النادي الإفريقي
                 was removed from it on 2026-12-11 for exactly that reason).
A count is not a vote. A name that changes because a club played more fixtures this week is a name nobody can
trust, and it would move on its own with nothing on the screen to explain it.
Every row records `method` and `evidence`, so the reason survives the people who took it.
Known gap: `decide()` still ranks by count for a new id, because the spellings arrive merged from both lanes and the
per-lane split has not landed. Until it does, a new id is written into the table by hand with `method: "centre"`,
which is what rules 0 and 2 mean in practice.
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
PATH = os.path.join(ROOT, 'data', 'team_names.json')

# `source` is the strongest one: the upstream source prints one name and the centre printed another, so the centre
# is the one that moves. Measured on 16 ids: the lineups shard (built straight from 365scores) and
# the centre disagreed, and the shard was the one that matched the source every time it was checked.
# `category` exists because a name can lose a real fact: the source printed `اليابان تحت 17` and the centre printed
# `اليابان` for the same id, so unifying on the centre would claim the senior side played a youth fixture. Owner
# 2026-12-08: the name that keeps the category is the right one and the evidence says the centre dropped it.
# How a name was decided. `owner` is the one method no rule can reach: a name the rules would leave alone and a
# person changed anyway - «بودو/جليمت» with a slash inside a club name (2026-12-11), where no source prints
# «بودو غليمت» and the count agrees with the slash. Recorded as its own method so the table never has to file a
# person's decision under a rule that did not take it.
METHODS = ('majority', 'orthography', 'longer', 'category', 'source', 'centre', 'owner')


def fold(s):
    return ar.fold(s, marks=ar.MARKS_FULL, keep=r'\s+')


def _marked(s):
    """How many of the marked forms the spelling carries: أ/إ/آ, ة, ى. A higher count is the fuller spelling."""
    return sum(1 for ch in s if ch in 'أإآةى')


# The three ids the centre printed two ways, decided 2026-12-08. They are
# decided by the longer name, even where the counts would have called it a majority: a short
# name is the ambiguous one (باريس is Paris FC as easily as Paris Saint-Germain).
OWNER_PINNED = {'9847', '8611', '9789'}
# بايرتس / بيراتس is how the name is transliterated, not how it is spelled - the rule must not
# claim it settled that. It is decided here so the row is one name, and the row says the choice still needs a person.
OWNER_UNDECIDED = {'7866'}


def decide(spellings, tid=None, centre_name=None):
    """(name, method, evidence) for one team id, from {spelling: count}, and the shape the centre prints.

    rule 2 said the centre settles two genuinely different names, and the code ranked
    them by count instead. A count is how many desks typed it, and the centre is the surface the app draws, so a
    spelling that is not an orthography variant of the other one is decided by the centre, not by the majority.
    """
    counts = {k: v for k, v in (spellings or {}).items() if k}
    if len(counts) < 2:
        return None
    if tid and str(tid) in OWNER_UNDECIDED:
        winner = sorted(counts, key=lambda n: (-len(n), -_marked(n), n))[0]
        return winner, 'longer', 'needs an owner decision - transliteration, not orthography'
    if tid and str(tid) in OWNER_PINNED:
        winner = sorted(counts, key=lambda n: (-len(n), -_marked(n), n))[0]
        return winner, 'longer', 'owner 2026-12-08: the centre prints it two ways'
    # the orthography rule reads before the count. One word spelled two ways is decided
    # by which spelling is written correctly, not by how many desks typed it the other way - otherwise a new source
    # that misspells a hamza often enough takes the name, and the table is clean only until that day.
    if len({fold(n) for n in counts}) == 1:
        winner = sorted(counts, key=lambda n: (-_marked(n), -len(n), n))[0]
        return winner, 'orthography', 'orthography'
    if centre_name:
        # genuinely different names: the shape the centre prints wins, and the count never sees them
        for n in counts:
            if n == centre_name or (fold(n) == fold(centre_name)):
                return n, 'centre', 'the centre prints %s' % centre_name
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    top, second = ranked[0], ranked[1]
    if top[1] > second[1]:
        return top[0], 'majority', '%d vs %d' % (top[1], second[1])
    winner = sorted(counts, key=lambda n: (-len(n), -_marked(n), n))[0]
    return winner, 'longer', '%d vs %d characters' % (len(winner), len(min(counts, key=len)))


def load(path=None):
    """{team id: row} as stored."""
    path = path or PATH
    try:
        with open(path, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}
    return {str(r['id']): r for r in doc.get('teams') or [] if r.get('id') and r.get('name')}


def spellings(centre_rows, channel_rows):
    """{team id: {spelling: count}} over both lanes, keyed on the id and never on the name."""
    seen = {}
    for r in centre_rows or []:
        for idf, nmf in (('home_team_id', 'home_ar'), ('away_team_id', 'away_ar')):
            tid, name = r.get(idf), r.get(nmf)
            if tid and name:
                seen.setdefault(str(tid), {})
                seen[str(tid)][name] = seen[str(tid)].get(name, 0) + 1
    for r in channel_rows or []:
        parts = str(r.get('match_key') or '').split('|')
        if len(parts) != 4:
            continue
        for tid, name in ((parts[2], r.get('home_name_ar')), (parts[3], r.get('away_name_ar'))):
            if tid.startswith('ys:') and name:
                key = tid[3:]
                seen.setdefault(key, {})
                seen[key][name] = seen[key].get(name, 0) + 1
    return seen


def _key_ids(row):
    """The two team ids a row's match_key carries, whatever shape the key is in.

    A dated key is `date|time|home|away`; a postponed one is `postponed|home|away`, so the ids are read by their
    own shape rather than by position, and a key with fewer than two of them decides nothing.
    """
    ids = [p for p in str(row.get('match_key') or '').split('|') if re.match(r'^(ys|fm):\d+$', p)]
    if len(ids) < 2:
        return {}
    return {'home': ids[0], 'away': ids[1]}


def shared_from_centre(centre_rows):
    """{team id: the one name the centre prints}, and the ids the centre itself prints two ways.

    Owner 2026-12-08 (parent 13:29): the channels file applied only the stored table, and the table holds the ids
    that disagreed when it was written. An id it had never seen kept the channels lane's spelling while the centre
    printed another, so one club appeared twice on one screen - 95 ids on the 08 December tree. The centre is the
    lane that took the decision, so its name is the shared set. An id the centre prints two ways is not decided
    here: it comes back in `split` and the caller reports it rather than picking a spelling.
    """
    seen = {}
    for r in centre_rows or []:
        for idf, nmf in (('home_team_id', 'home_ar'), ('away_team_id', 'away_ar')):
            tid, name = r.get(idf), r.get(nmf)
            if tid and name:
                seen.setdefault(str(tid), set()).add(name)
    shared, split = {}, {}
    for tid, names in seen.items():
        if len(names) == 1:
            shared[tid] = next(iter(names))
        else:
            split[tid] = sorted(names)
    return shared, split


def apply_shared(rows, shared, split=None, skip=None):
    """Write the centre's name onto rows that carry their team ids inside match_key.

    Returns (changed, unknown): how many values moved, and how many ids the centre does not know at all - an id the
    centre has no name for is left exactly as the row had it, because a name this lane invents is the defect.
    `skip` holds the ids the decided table already owns, so a decided name is never overwritten by a lane.
    """
    shared = shared or {}
    split = split or {}
    skip = {str(x) for x in (skip or ())}
    changed, unknown = 0, set()
    for r in rows or []:
        ids = _key_ids(r)
        if not ids:
            continue
        for side in ('home', 'away'):
            tid = str(ids.get(side) or '')
            tid = tid[3:] if tid.startswith('ys:') else tid
            if not tid:
                continue
            nmf = side + '_name_ar'
            cur = r.get(nmf)
            if tid in skip or tid in split:
                continue
            name = shared.get(tid)
            if not name:
                unknown.add(tid)
                continue
            if not cur or cur == name:
                continue
            r[nmf + '_renamed_from'] = cur
            r[nmf] = name
            changed += 1
    return changed, len(unknown)


def apply(rows, table=None, centre=True, missing=None):
    """Write each row's team names from the table. Returns how many values changed.

    The centre rows carry `home_team_id`/`away_team_id`; the channels rows carry the same ids inside `match_key`.
    A row whose id has no decided name is left alone and counted in the return value's partner print, never
    renamed from a name that merely looks close.

    Owner 2026-12-08 (parent): a team id that prints more than one name and has no decided row in the table is
    recorded in `missing` when a caller passes a list, and the gate fails on it by name. The name is decided by a
    rule and by a person, not by whichever spelling a team happened to print the first time it appeared, so this
    function reports the gap and never fills it - a table that grew itself would make first appearance the
    decision, and nobody would have seen it.

    An id the table has no row for and that prints one name is not a gap: the table holds the ids that disagreed,
    not every team in the feed. Measured on the served centre when this was written: 534 ids have no row, and the
    ones that need one are the ids that print two names.
    """
    table = load() if table is None else table
    fixed = 0
    seen = set()
    if missing is not None:
        # which ids print more than one name among these rows - the only ids the table has to decide
        names = {}
        for r in rows or []:
            if centre:
                pairs = ((r.get('home_team_id'), r.get('home_ar')), (r.get('away_team_id'), r.get('away_ar')))
            else:
                parts = str(r.get('match_key') or '').split('|')
                if len(parts) != 4:
                    continue
                pairs = ((parts[2], r.get('home_name_ar')), (parts[3], r.get('away_name_ar')))
            for tid, nm in pairs:
                tid = str(tid or '')
                if tid.startswith('ys:'):
                    tid = tid[3:]
                if tid and nm:
                    names.setdefault(tid, set()).add(nm)
        conflicted = {t for t, v in names.items() if len(v) > 1}
    else:
        conflicted = None
    for r in rows or []:
        if centre:
            pairs = (('home_team_id', 'home_ar'), ('away_team_id', 'away_ar'))
        else:
            parts = str(r.get('match_key') or '').split('|')
            if len(parts) != 4:
                continue
            pairs = ((parts[2], 'home_name_ar'), (parts[3], 'away_name_ar'))
        key_ids = _key_ids(r)
        for idf, nmf in pairs:
            # the centre keeps the id in a field, the channels row keeps it inside match_key, so this pair holds a
            # field name in one case and the id itself in the other. A row whose id field is empty can still carry
            # the id inside its match_key (the postponed|ys:X|ys:Y shape), so the key is the fallback - without it
            # those rows keep the old spelling and leave one pair that looks like a fixture missing from the centre.
            # str(None) is 'None', which is truthy and would look like an id the table does not know
            tid = str((r.get(idf) if centre else idf) or '')
            if not tid:
                tid = key_ids.get('home' if nmf.startswith('home') else 'away') or ''
            if not tid:
                continue
            if tid.startswith('ys:'):
                tid = tid[3:]
            row = table.get(tid)
            cur = r.get(nmf)
            if not row:
                if conflicted is not None and tid in conflicted and cur and (tid, nmf) not in seen:
                    seen.add((tid, nmf))
                    missing.append({'team_id': tid, 'field': nmf, 'name': cur})
                continue
            if not cur or cur == row['name']:
                continue
            r[nmf + '_renamed_from'] = cur
            r[nmf] = row['name']
            notes = r.get('name_correction_notes')
            if not isinstance(notes, list):
                notes = []
                r['name_correction_notes'] = notes
            notes.append({'field': nmf, 'from': cur, 'to': row['name'],
                          'method': row.get('method'), 'note': 'one name per team id, data/team_names.json'})
            fixed += 1
    return fixed


CROSSWALK = os.path.join(ROOT, 'ys_365_crosswalk.json')


def by_competitor(table=None, path=None):
    """{365 competitor id: the name this table decided}, through the crosswalk that joins the two id spaces.

    The league table and the cup bracket are keyed by the source's own competitor id, and this table is keyed by our
    team id, so the decision cannot reach them without a bridge. `ys_365_crosswalk.json` is that bridge: every pair
    carries the match it was read from. A competitor id with no pair is absent from the map, and a row that is not in
    the map is left alone - a name is never matched to a club because it looks like one.
    """
    table = load() if table is None else table
    path = path or CROSSWALK
    try:
        with open(path, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}
    out = {}
    for p in doc.get('pairs') or []:
        cid = str(p.get('c365') or '')
        tid = str(p.get('ys_id') or '').replace('ys:', '')
        row = table.get(tid)
        if cid and row and row.get('name'):
            out.setdefault(cid, row['name'])
    return out


def decided_for_competitor(cid, current, table=None, decided=None):
    """The decided name for a source competitor id, when `current` is the same word written another way.

    The league table, the cup bracket and the scorer rows are keyed by the source's own competitor id, and the
    decision is keyed by ours; `by_competitor` is the bridge. This answers the same question `decided_name` asks for
    a row that carries our id directly, and returns None for every row it must not touch: no id, no pair in the
    crosswalk, no decided row, an empty current name, or a genuinely different name.

    It exists so a builder can correct the name where it still holds the source id, instead of publishing the id in
    the row: a new field on a published row is a shape change every reader has to learn, and the correction does not
    need one.
    """
    if not cid or not isinstance(current, str) or not current.strip():
        return None
    decided = by_competitor(table) if decided is None else decided
    want = decided.get(str(cid))
    if not want or current == want:
        return None
    if ar.key(current) != ar.key(want):
        return None
    return want


def decided_name(tid, current, table=None):
    """The name this table decided for `tid`, when `current` is the same word written another way; else None.

    A row that carries its own team id does not need the name to find the decision, so the only question left is
    whether the decision is a spelling of what the row prints. `apply_competitor_rows` asks it with `ar.key`; this
    asks the same question for a row whose id sits in a field instead of a crosswalk, and answers None for every
    row it must not touch: no id, no decided row, an empty current name, or a genuinely different name
    (`نيوكاسل يونايتد` is not `نيوكاسل`). Returning the name rather than writing it keeps the caller's schema its
    own business - the details index and the scorer rows hold their names in different fields.
    """
    if not tid or not isinstance(current, str) or not current.strip():
        return None
    table = load() if table is None else table
    row = table.get(str(tid).replace('ys:', ''))
    if not row or not row.get('name'):
        return None
    want = row['name']
    if current == want or ar.key(current) != ar.key(want):
        return None
    return want


def apply_competitor_rows(rows, idkey, namekey, table=None, decided=None):
    """Write the decided spelling into rows keyed by the source's competitor id.

    Only a row whose current name is the SAME WORD as the decided one is rewritten, and the fold decides that, not
    the eye: «البنك الاهلي» becomes «البنك الأهلي» because the two fold to one key, while «نيوكاسل يونايتد» is left
    exactly as it is because it is a different name - a decision this table took for the card, not a spelling of
    the table's word. Rewriting those would change what the table says instead of how it spells it, and the reader
    of the file would have no way to tell an intended change from a new defect.

    Returns (rewritten, holds another name, no decided row for this competitor id), so a caller prints what it did
    not touch instead of leaving it invisible.
    """
    decided = by_competitor(table) if decided is None else decided
    rewritten = other = unknown = 0
    for r in rows or []:
        cid = str(r.get(idkey) or '')
        cur = r.get(namekey)
        want = decided.get(cid)
        if not cid or want is None or not isinstance(cur, str) or not cur.strip():
            unknown += 1
            continue
        if cur == want:
            continue
        if ar.key(cur) == ar.key(want):
            r[namekey] = want
            rewritten += 1
        else:
            other += 1
    return rewritten, other, unknown


def seed(centre_rows, channel_rows, path=None):
    """Fill the table for every id that still prints more than one name, and say what it decided.

    Ids already in the table keep their decision: a name is decided once. Returns (added, kept).
    """
    path = path or PATH
    try:
        with open(path, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        doc = {'schema': 'team-names/1', 'rule': __doc__.strip().splitlines()[0], 'teams': []}
    have = {str(r['id']) for r in doc.get('teams') or []}
    added = 0
    centre_by_id = {}
    for m in centre_rows or []:
        for idf, nf in (('home_team_id', 'home_ar'), ('away_team_id', 'away_ar')):
            if m.get(idf) and m.get(nf):
                centre_by_id.setdefault(str(m[idf]), m[nf])
    for tid, counts in sorted(spellings(centre_rows, channel_rows).items()):
        if tid in have:
            continue
        verdict = decide(counts, tid, centre_by_id.get(str(tid)))
        if not verdict:
            continue
        name, method, evidence = verdict
        doc['teams'].append({'id': tid, 'name': name, 'method': method, 'evidence': evidence,
                             'replaced': {k: v for k, v in counts.items() if k != name}})
        added += 1
    doc['teams'].sort(key=lambda r: str(r['id']))
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
        f.write('\n')
    return added, len(have)
