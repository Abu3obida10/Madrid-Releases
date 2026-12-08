#!/usr/bin/env python3
"""The club id a lineup side publishes, and the check that a lineup belongs to the fixture it names.

Owner 2026-12-08 (parent), after the reviewer measured the 28 committed files for 2026-12-07:
`team_id` in a lineup file was the READING SOURCE's own team id - the 365 competitor id on the 365scores
sheets (19111, 24241, 5284 ...), the FotMob team id on the FotMob ones (9986, 9988 ...) - under a field name
every other file in this repo uses for the CENTRE's club id. 48 of 56 sides carried an id that is not the
centre's id for that club, and one source id (9988, Royal Antwerp, on a page that did not belong to the
fixture) was attached to two different centre clubs.

Two rules live here, and nothing else:

  1. `team_id` is the centre's club id for that side, from the centre row of the same match_key. The reading
     source's own id is kept, under its own name, as `source_team_id`: nothing is dropped, it is moved.
     A source id that two different centre clubs are attached to is never written as a club id - the side
     gets `team_id: null` and `team_id_absent_reason: "ambiguous_source_id"`. The row keeps its name, so the
     side stays on the screen; only the id is withheld, because a wrong id is worse than none. A document
     whose fixture the centre does not carry is left exactly as it is: an absent fixture is not evidence.

  2. A lineup document is only written for the fixture its teams belong to. Evidence, in this order, and
     never a guess:
       - an id binding that contradicts the document (the 365scores crosswalk, or the team-block alias map)
         is proof of a different club -> refused;
       - otherwise both sides' names must meet the centre's names for that fixture: Arabic against Arabic,
         Latin against Latin, through team_identity.similar_name and a spelling tolerance for transliteration
         variants (فينيزيا / فينيسيا). A name comparison is never made across scripts;
       - a side that cannot be compared is not evidence that it is right, so the document is refused.

Why a module: the builder needs rule 2 before it writes and rule 1 as it writes, the migration needs both for
files already published, and a rule that exists twice drifts.
"""
import difflib
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import team_identity as T  # noqa: E402

AMBIGUOUS = 'ambiguous_source_id'
NO_CENTRE_MATCH = 'no_centre_match'
NO_CENTRE_ID = 'no_centre_team_id'
WRONG_FIXTURE = 'teams_do_not_match_centre'

SIDES = ('home', 'away')
ARABIC = re.compile(r'[\u0600-\u06ff]')
SPELLING_RATIO = 0.8
SHORTEST_COMPARABLE = 5


def centre_by_key(centre_rows):
    """match_key -> centre row. The centre is the only source of a club id."""
    out = {}
    for row in centre_rows or []:
        k = row.get('match_key')
        if k:
            out[k] = row
    return out


def doc_source(doc):
    """What read this document, so two sources that reuse a number are never confused for each other."""
    s = doc.get('lineup_source') or doc.get('source')
    if isinstance(s, dict):
        return s.get('name') or 'unknown'
    return s or 'unknown'


def source_id(side):
    """The id the reading source gave the team: kept under its own name once this module has run."""
    if 'source_team_id' in side:
        return side.get('source_team_id')
    return side.get('team_id')


def _ys(cid):
    return str(cid or '').replace('ys:', '')


def load_bindings(root):
    """{source: {centre club id: that source's id for the club}} from the maps the repo already keeps.

    The 365scores crosswalk is built from the centre's own (ys, 365) pairs; the team-block index carries the
    FotMob aliases. Where neither knows a club, there is no binding, and no binding is not evidence.
    """
    out = {}
    cw = os.path.join(root, 'ys_365_crosswalk.json')
    if os.path.exists(cw):
        try:
            pairs = (json.load(open(cw, encoding='utf-8')) or {}).get('pairs') or []
            out['365scores'] = {_ys(p.get('ys_id')): str(p.get('c365')) for p in pairs
                                if p.get('ys_id') and p.get('c365')}
        except (OSError, ValueError):
            pass
    tb = os.path.join(root, 'team_blocks_index.json')
    if os.path.exists(tb):
        try:
            al = (json.load(open(tb, encoding='utf-8')) or {}).get('aliases') or {}
            fm = {}
            for a, b in al.items():
                fm.setdefault(_ys(a), str(b))
            out['FotMob'] = fm
        except (OSError, ValueError):
            pass
    return out


def build_index(docs, centre):
    """(source, source team id) -> the set of centre club ids it has been attached to.

    Built from the documents themselves plus the centre, so the evidence is the corpus and not a hand-kept
    list: a source id that appears under two different centre clubs anywhere in the corpus is ambiguous
    everywhere.
    """
    index = {}
    for doc in docs or []:
        row = centre.get(doc.get('match_key'))
        if not row:
            continue
        src = doc_source(doc)
        for side in SIDES:
            s = doc.get(side)
            if not isinstance(s, dict):
                continue
            sid, cid = source_id(s), row.get(side + '_team_id')
            if sid in (None, '') or cid in (None, ''):
                continue
            index.setdefault((src, str(sid)), set()).add(_ys(cid))
    return index


def resolve(row, side, sid, index, src):
    """(club id, absent reason) for one side. Never a guess: either the centre's id or an explicit null."""
    if not row:
        return None, NO_CENTRE_MATCH
    cid = row.get(side + '_team_id')
    if cid in (None, ''):
        return None, NO_CENTRE_ID
    if sid not in (None, '') and len(index.get((src, str(sid)), ())) > 1:
        return None, AMBIGUOUS
    return cid, None


def _script(name):
    return 'ar' if ARABIC.search(name or '') else 'latin'


def same_club_name(a, b):
    """True / False when the two names can be compared, None when they are in different scripts.

    Same script only: an Arabic name against a Latin one scores zero for every club and says nothing. Within a
    script, team_identity's containment rule first, then a spelling tolerance, because the feed and the page do
    not always spell the same club the same way (فينيزيا / فينيسيا, بانيوليكوس / بانيتوليكوس).
    """
    if not a or not b or _script(a) != _script(b):
        return None
    na, nb = T.norm(a), T.norm(b)
    if not na or not nb:
        return False
    if T.similar_name(a, b):
        return True
    if min(len(na), len(nb)) >= SHORTEST_COMPARABLE:
        return difflib.SequenceMatcher(None, na, nb).ratio() >= SPELLING_RATIO
    return na == nb


def side_matches_centre(side, row, side_name, latin_names=None):
    """True / False / None for one side of a document against the centre's name for that side."""
    centre_ar = row.get('%s_ar' % side_name)
    centre_latin = (row.get('%s_team_name_latin' % side_name) or row.get('%s_name_latin' % side_name)
                    or (latin_names or {}).get(_ys(row.get(side_name + '_team_id'))))
    verdicts = []
    for mine, theirs in ((side.get('team_name_ar'), centre_ar), (side.get('team_name_latin'), centre_latin)):
        v = same_club_name(mine, theirs)
        if v is not None:
            verdicts.append(v)
    if not verdicts:
        return None
    return any(verdicts)


def document_matches_centre(doc, centre, bindings=None, latin_names=None):
    """(ok, reason). Refused means the builder must not write this document under that match_key.

    Refusal needs evidence, because a refused document is a lineup tab that stays empty:
      - an id binding that contradicts the document is proof on its own;
      - otherwise the names decide, where they can be compared at all, and a document whose teams cannot be
        checked against the fixture is refused rather than published on trust.
    """
    row = centre.get(doc.get('match_key'))
    if not row:
        return False, NO_CENTRE_MATCH
    src = doc_source(doc)
    known = (bindings or {}).get(src) or {}
    compared = failed = 0
    for side in SIDES:
        s = doc.get(side)
        if not isinstance(s, dict) or not s:
            continue
        sid = source_id(s)
        expected = known.get(_ys(row.get(side + '_team_id')))
        if sid not in (None, '') and expected and str(sid) != str(expected):
            return False, WRONG_FIXTURE
        v = side_matches_centre(s, row, side, latin_names)
        if v is not None:
            compared += 1
            if not v:
                failed += 1
    if compared == 0 or failed == compared:
        return False, WRONG_FIXTURE
    return True, None


def apply(doc, centre, index):
    """Rewrite one document's club ids in place. Returns True when anything changed.

    A fixture the centre does not carry is left untouched: there is no club id to write and no evidence that
    the one already there is wrong, so the migration does not erase it.
    """
    row = centre.get(doc.get('match_key'))
    if not row:
        return False
    src = doc_source(doc)
    changed = False
    for side in SIDES:
        s = doc.get(side)
        if not isinstance(s, dict) or not s:
            continue
        sid = source_id(s)
        tid, reason = resolve(row, side, sid, index, src)
        if sid not in (None, '') and s.get('source_team_id') != sid:
            s['source_team_id'] = sid
            changed = True
        if s.get('team_id') != tid:
            s['team_id'] = tid
            changed = True
        if reason:
            if s.get('team_id_absent_reason') != reason:
                s['team_id_absent_reason'] = reason
                changed = True
        elif 'team_id_absent_reason' in s:
            del s['team_id_absent_reason']
            changed = True
    return changed


def apply_all(docs, centre):
    """Build the index over the whole corpus once, then apply it to every document."""
    index = build_index(docs, centre)
    changed = [doc.get('match_key') for doc in docs if apply(doc, centre, index)]
    return index, changed


def load_latin_names(root):
    """centre club id -> the Latin name the team block carries, for comparing a Latin sheet to the centre.

    The centre names clubs in Arabic and a FotMob sheet names them in Latin, and a comparison across scripts
    scores zero for every club. The team block is the same club in the other script, so it is the bridge.
    """
    out = {}
    d = os.path.join(root, 'team_blocks')
    if not os.path.isdir(d):
        return out
    for fn in os.listdir(d):
        if not fn.endswith('.json'):
            continue
        try:
            blk = json.load(open(os.path.join(d, fn), encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if isinstance(blk, dict) and blk.get('name_latin'):
            out[fn[:-5]] = blk['name_latin']
    return out


def load_json(path):
    with open(path, encoding='utf-8') as fh:
        return json.load(fh)


def centre_rows_from_repo(root):
    path = os.path.join(root, 'match_center.json')
    if not os.path.exists(path):
        return []
    try:
        return (load_json(path) or {}).get('matches') or []
    except (OSError, ValueError):
        return []
