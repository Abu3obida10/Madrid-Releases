#!/usr/bin/env python3
"""Mark every centre row with `followed` and the reason, and stamp the two inputs that decided it.

Owner 2026-12-07 (parent): every row carries a boolean `followed`; a row with `followed: false` stays in the file.
The decision order is the club file's own: favourite, competition, followed_club, then hide. A favourite is not a
followed club - the three he named outrank everything, and the other clubs on his list only rescue a fixture the
competition rule would have hidden. The reason code says which rule fired, so that distinction stays visible.

The two inputs are versioned by their own schema and content hash, and the stamp names both under one spelling
(alias_table_*, clubs_*) plus the stamp's own `schema`. Nothing older is accepted: the build refuses to stamp a pair
it was not given. The counts are stated once, under `counts`, as rows / followed / not_followed / unclassified /
reasons: a second spelling of the same number is how a reader ends up trusting the wrong one.

Exact match only on the competition string. 'الدوري الإنجليزي' is a prefix of 'الدوري الإنجليزي | الدرجة الأولى'
and the two are different competitions, so a substring test would put the Championship on his list.

Usage:
  python3 apply_follow_flags.py --centre match_center.json [--write] [--alias-table PATH] [--clubs PATH]
Prints the counts; with --write it rewrites the centre in place with the flags and the stamp.
"""
import argparse
import hashlib
import json
import os
import re
import sys

import feed_stamp

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ALIAS_TABLE = os.path.join(ROOT, 'data', 'competition_alias_table.json')
ALIAS_SCHEMA = 'competition-alias-table/5'
CLUBS = os.path.join(ROOT, 'data', 'follow_filter_clubs.json')
STAMP_SCHEMA = 'follow-filter/1'

FAVOURITE = 'favourite'
COMPETITION = 'competition'
FOLLOWED_CLUB = 'followed_club'
HIDDEN = 'competition_not_followed'
UNCLASSIFIED = 'unclassified'


def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def sha_of(path):
    with open(path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


def norm(s):
    return ' '.join(str(s or '').split())


# Owner 2026-12-08 (parent): the centre, the source and his list spell the same competition several ways, and an
# exact compare hides a competition he follows over a hamza. Both sides are folded before they are compared - hamza
# forms to alef, alef maqsura to ya, taa marbuta to ha, diacritics and tatweel dropped - which is the same fold the
# news lane uses for Arabic headlines (scripts/build_news_ticker.py, _fold_ar, 2026-12-08). It is copied rather than
# imported because that module loads its event lists at import time and this one runs inside the centre build.
_DIACRITIC = re.compile('[\u064B-\u0652\u0670\u06D6-\u06ED]')
_TATWEEL = '\u0640'
_AR_FOLD = str.maketrans({'\u0623': '\u0627', '\u0625': '\u0627', '\u0622': '\u0627', '\u0671': '\u0627',
                          '\u0649': '\u064A', '\u0629': '\u0647', '\u0624': '\u0648', '\u0626': '\u064A'})

# A round or a stage is a suffix, not a competition. The list is closed on purpose: a word that is not here leaves
# the string whole, so a name that legitimately contains a dash is never cut in half.
STAGE_WORDS = ('\u062F\u0648\u0631', '\u062C\u0648\u0644\u0629', '\u0627\u0644\u062C\u0648\u0644\u0629',
               '\u0627\u0644\u0645\u0633\u062A\u0648\u0649', '\u0645\u0633\u062A\u0648\u0649',
               '\u0645\u0631\u062D\u0644\u0629', '\u0627\u0644\u0645\u0644\u062D\u0642',
               '\u0627\u0644\u0645\u062C\u0645\u0648\u0639\u0629', '\u0645\u062C\u0645\u0648\u0639\u0629',
               '\u0631\u0628\u0639', '\u0646\u0635\u0641', '\u0627\u0644\u0646\u0647\u0627\u0626\u064A',
               '\u0627\u0644\u062A\u0635\u0641\u064A\u0627\u062A', '\u0630\u0647\u0627\u0628',
               '\u0639\u0648\u062F\u0629', '\u0625\u064A\u0627\u0628')
_STAGE_SEP = re.compile('\\s*[-\u2013\u2014]\\s*')


def fold_ar(s):
    """Arabic with its letter variants folded to one spelling per letter, whitespace collapsed."""
    return norm(_DIACRITIC.sub('', str(s or '')).replace(_TATWEEL, '').translate(_AR_FOLD))


def strip_stage(s):
    """'X - \u062F\u0648\u0631 \u0627\u0644\u0640 32' -> 'X'. Only a trailing round or stage is dropped."""
    whole = norm(s)
    parts = _STAGE_SEP.split(whole)
    if len(parts) < 2:
        return whole
    for p in parts[1:]:
        f = fold_ar(p)
        if not any(f.startswith(fold_ar(w)) for w in STAGE_WORDS):
            return whole          # a part that is not a stage: the dash belongs to the name
    return parts[0]


def _by_fold(comp, followed_comps, comp_map):
    """(his entry or None, how) when the folded string is exactly another folded string. None, None when it is not.

    Folding is still an exact compare, never a substring: '\u0627\u0644\u062F\u0648\u0631\u064A \u0627\u0644\u0625\u0646\u062C\u0644\u064A\u0632\u064A' stays a different competition from
    '\u0627\u0644\u062F\u0648\u0631\u064A \u0627\u0644\u0625\u0646\u062C\u0644\u064A\u0632\u064A | \u0627\u0644\u062F\u0631\u062C\u0629 \u0627\u0644\u0623\u0648\u0644\u0649'. Two different competitions folding onto one string
    resolve to nothing and say so: picking one of them would be a guess written down as a rule.
    """
    f = fold_ar(comp)
    hits = {}
    for s, t in comp_map.items():
        if t and fold_ar(s) == f:
            hits[t] = 'folded match on the table entry %r' % s
    for c in followed_comps:
        if fold_ar(c) == f:
            hits[c] = 'folded match on his list'
    if len(hits) == 1:
        target, how = next(iter(hits.items()))
        return target, how
    if len(hits) > 1:
        return None, 'ambiguous fold: %s' % ' / '.join(sorted(hits))
    return None, None


def resolve(comp, followed_comps, comp_map, hidden=()):
    """(his list entry or None, how) for one centre string.

    Order: an entry's own maps_to, then an entry that hides the string on purpose, then his list by exact string,
    then the fold, then the same three with a trailing round or stage dropped. An entry that hides a string wins
    over the fold, because a hide is a decision and a fold is a spelling.
    """
    comp = norm(comp)
    if not comp:
        return None, 'no competition string'
    if comp in comp_map:
        return comp_map[comp], 'exact entry'
    if comp in hidden:
        return None, 'the table hides this string on purpose'
    if comp in followed_comps:
        return comp, 'exact on his list'
    target, how = _by_fold(comp, followed_comps, comp_map)
    if target or how:
        return target, how
    head = strip_stage(comp)
    if head != comp:
        if head in comp_map:
            return comp_map[head], 'round suffix dropped, exact entry on %r' % head
        if head in followed_comps:
            return head, 'round suffix dropped, exact on his list'
        target, how = _by_fold(head, followed_comps, comp_map)
        if target or how:
            return target, 'round suffix dropped, %s' % how
        return None, 'round suffix dropped to %r, which is not on his list' % head
    return None, 'not in the table and not on his list'


def canonical_map(alias):
    """centre string -> the one competition it belongs to, from `same_competition_as` in the alias table.

    Owner 2026-12-07 (parent): the centre files the Portuguese league under two names, so a channel one name
    carries was invisible to the other and those fixtures read as if no source had named a broadcaster. Joining
    them is the alias layer's job, not the box list's. A target that is not itself an entry raises rather than
    being ignored: an alias pointing nowhere is how a name silently stops resolving.
    """
    entries = {norm(e.get('centre_string')): e for e in alias.get('entries') or []
               if norm(e.get('centre_string'))}
    out = {}
    for name, e in entries.items():
        target = norm(e.get('same_competition_as'))
        if not target:
            continue
        if target not in entries:
            raise ValueError('same_competition_as %r is not an entry in the table (on %r)' % (target, name))
        seen = {name}
        while entries.get(target, {}).get('same_competition_as'):
            if target in seen:
                raise ValueError('same_competition_as loops at %r' % (target,))
            seen.add(target)
            target = norm(entries[target].get('same_competition_as'))
        out[name] = target
    return out


def ids_of(row):
    return [i for i in (row.get('home_team_id'), row.get('away_team_id')) if i is not None]


def decide(row, followed_comps, favourites, clubs, comp_map=None, hidden=()):
    """(followed, reason, evidence) for one row, in the club file's own decision order.

    The centre's competition string is mapped through the alias table's own entries before it is compared: the
    table exists because the centre prints a name that is not the one on his list ('البطولة المغربية الاحترافية
    إنوي' and so on), and only the entry that maps_to one of the 34 is followed. Exact match only, never substring.
    """
    for side in ('home', 'away'):
        tid = row.get(side + '_team_id')
        if tid is not None and tid in favourites:
            return True, FAVOURITE, {'side': side, 'ys_id': tid, 'club': favourites[tid]}
    comp = norm(row.get('competition_ar'))
    mapped, how = resolve(comp, followed_comps, comp_map or {}, hidden or ())
    if mapped:
        return True, COMPETITION, {'competition_ar': comp, 'maps_to': mapped, 'matched_by': how}
    for side in ('home', 'away'):
        tid = row.get(side + '_team_id')
        if tid is not None and tid in clubs:
            return True, FOLLOWED_CLUB, {'side': side, 'ys_id': tid, 'club': clubs[tid],
                                         'competition_ar': comp}
    return False, HIDDEN, {'competition_ar': comp, 'why': how}


def apply(doc, alias_path=ALIAS_TABLE, clubs_path=CLUBS):
    """Mark the rows in place and return the stamp. Raises when the two inputs do not reconcile."""
    alias = load(alias_path)
    club_file = load(clubs_path)
    if alias.get('schema') != ALIAS_SCHEMA:
        raise ValueError('alias table schema is %r, expected %s' % (alias.get('schema'), ALIAS_SCHEMA))
    if club_file.get('schema') != 'follow-filter-clubs/2':
        raise ValueError('club file schema is %r, expected follow-filter-clubs/2' % club_file.get('schema'))
    canonical_map(alias)          # a broken join fails the build here rather than quietly not resolving
    followed_comps = {norm(c) for c in alias.get('followed') or []}
    comp_map = {norm(e.get('centre_string')): e.get('maps_to')
                for e in alias.get('entries') or []
                if norm(e.get('centre_string')) and e.get('maps_to')}
    # an entry with no maps_to is a decision to hide that string; the fold must not walk over it
    hidden = {norm(e.get('centre_string')) for e in alias.get('entries') or []
              if norm(e.get('centre_string')) and not e.get('maps_to')}
    favourites = {f['ys_id']: f.get('name_ar') for f in club_file.get('favourites') or [] if f.get('ys_id') is not None}
    clubs = {c['ys_id']: c.get('name_ar') for c in club_file.get('followed_clubs') or [] if c.get('ys_id') is not None}

    counts = {FAVOURITE: 0, COMPETITION: 0, FOLLOWED_CLUB: 0, HIDDEN: 0, UNCLASSIFIED: 0}
    for row in doc.get('matches') or []:
        followed, reason, evidence = decide(row, followed_comps, favourites, clubs, comp_map, hidden)
        row['followed'] = followed
        row['follow_reason'] = reason
        row['follow_evidence'] = evidence
        counts[reason] += 1
    rows = len(doc.get('matches') or [])
    shown = counts[FAVOURITE] + counts[COMPETITION] + counts[FOLLOWED_CLUB]
    if counts[UNCLASSIFIED]:
        raise ValueError('%d rows could not be classified' % counts[UNCLASSIFIED])
    if shown + counts[HIDDEN] != rows:
        raise ValueError('counts do not reconcile: %d shown + %d hidden != %d rows'
                         % (shown, counts[HIDDEN], rows))
    stamp = {
        # Owner 2026-12-07 (parent): one spelling per fact. The verifier tolerated club_file_* beside clubs_* and
        # shown/hidden beside followed/not_followed and said which it used; two names for one fact is how a reader
        # ends up trusting the wrong one, so this emits the canonical names and the stamp's own schema, and the
        # verifier's tolerance goes away. The nested alias_table/club_file objects are gone with them: the flat
        # fields carry the same facts, and the counts are stated once, under counts.
        'schema': STAMP_SCHEMA,
        # the instant the decision was made, not the file's previous marker: the build moves the marker after this
        # runs, so reading it here made decided_at describe the build before this one
        'decided_at': feed_stamp.now_z(),
        'alias_table_schema': alias.get('schema'),
        'alias_table_sha256': sha_of(alias_path),
        'alias_table_competitions_followed': len(followed_comps),
        'clubs_schema': club_file.get('schema'),
        'clubs_sha256': sha_of(clubs_path),
        'clubs_favourites': len(favourites),
        'clubs_followed': len(clubs),
        'counts': {'rows': rows, 'followed': shown, 'not_followed': counts[HIDDEN],
                   'unclassified': counts[UNCLASSIFIED], 'reasons': counts},
    }
    doc['follow_filter'] = stamp
    return stamp


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--centre', default=os.path.join(ROOT, 'match_center.json'))
    ap.add_argument('--alias-table', default=ALIAS_TABLE)
    ap.add_argument('--clubs', default=CLUBS)
    ap.add_argument('--write', action='store_true')
    a = ap.parse_args()
    doc = load(a.centre)
    stamp = apply(doc, a.alias_table, a.clubs)
    if a.write:
        # Owner 2026-12-07 (parent): a write that changes the document must move its marker in the same write. This
        # used to dump the file raw, so a standalone run rewrote the follow_filter stamp while updated_at stayed put
        # and the feed gate read that as a stamp that lies (match_center.json stamp_frozen at commit 33d9990).
        changed, moved = feed_stamp.save_feed(a.centre, doc)
        print('written %s (%s, %s)' % (os.path.relpath(a.centre, ROOT), 'changed' if changed else 'unchanged', moved))
    print(json.dumps(doc['follow_filter'], ensure_ascii=False, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
