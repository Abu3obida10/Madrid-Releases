#!/usr/bin/env python3
"""Club names this repo and 365 spell differently, each pair carrying the fixture that proves it.

Owner 2026-12-09: "التشابه اقتراح، والدليل تأكيد" - similarity proposes a pair, evidence confirms it. So a pair
never enters here because two strings look alike. It enters because one kickoff shows both spellings on the same
fixture with the same opponent, and that fixture is written on the pair. «تشيبا» and «جيف يونايتد إيتشيهارا» share
almost no letters and are the same club; that pair is in the table for exactly that reason - no matcher could have
proposed it, and no matcher may drop it.

What the table is used for, and what it is not:
  * a documented pair is the same club at score 1.0 in `fixture_match.team_sim`, in every lane at once;
  * it never creates a pair by itself, never widens a kickoff window, and never overrides a refusal for any other
    reason - a documented name still has to be at the fixture's own kickoff to resolve it;
  * a name documented to two different clubs is refused on load rather than resolved to whichever came first.
"""
import json
import os
import re
import unicodedata

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(ROOT, 'data', 'club_aliases_365.json')

_LOADED = None
AGE_GROUP = re.compile(r'تحت\s*(\d+)')


def scope_of(name):
    """(entity, age_group) read off the name: a club unless the name says it is a national team.

    The scope lives on the learning path, not on the documented table: every documented pair today is a club, and
    the names that need a scope are the ones a builder learns («إيطاليا تحت 17»). A scope derived only from the
    table would let those straight through.
    """
    m = AGE_GROUP.search(str(name or ''))
    if m:
        return 'national-team', 'under-%s' % m.group(1)
    return 'club', None


def norm(s):
    """The comparison form of a name: folded letters, no diacritics, no punctuation."""
    s = unicodedata.normalize('NFKC', str(s or '')).lower()
    s = re.sub(r'[\u064B-\u0652\u0670]', '', s)
    s = re.sub(r'[إأآا]', 'ا', s)
    s = s.replace('ى', 'ي').replace('ة', 'ه').replace('ؤ', 'و').replace('ئ', 'ي')
    return re.sub(r'[^\w\u0600-\u06FF]+', '', s)


def load(path=None):
    """{pairs, refused, map, generated_at} - every pair validated, every refusal named with its reason.

    A pair without evidence is not a pair. A pair whose two spellings are the same string says nothing. A pair
    that puts one name on two clubs is a conflict the table cannot hold, so it is refused and reported, not
    silently kept with whichever id was read last.
    """
    try:
        doc = json.load(open(path or PATH, encoding='utf-8'))
    except (IOError, OSError, ValueError):
        return {'pairs': [], 'refused': [], 'map': {}, 'generated_at': None}
    kept, refused, index = [], [], {}
    for p in doc.get('pairs') or []:
        ours, theirs = str(p.get('ours') or '').strip(), str(p.get('c365') or '').strip()
        why = None
        if not ours or not theirs:
            why = 'a pair needs both spellings'
        elif norm(ours) == norm(theirs):
            why = 'the two spellings are the same name: there is nothing to confirm'
        elif not [e for e in (p.get('evidence') or []) if e.get('kickoff_utc') and e.get('c365_id')]:
            why = 'no fixture in the evidence: a pair without a kickoff that shows both spellings is a guess'
        else:
            entity, age = scope_of(ours)
            entity2, age2 = scope_of(theirs)
            if (entity, age) != (entity2, age2):
                why = ('the two spellings name different kinds of entity (%s/%s vs %s/%s)'
                       % (entity, age, entity2, age2))
        if not why:
            for name, other, key in ((ours, theirs, 'ours'), (theirs, ours, 'c365')):
                seen = index.get(norm(name))
                if seen and seen['other'] != norm(other):
                    why = ('%s is already documented against another club (%s); one name cannot be two clubs'
                           % (name, seen['name']))
                    break
                if seen and p.get('team_id') and seen.get('team_id') and p['team_id'] != seen['team_id']:
                    why = '%s is documented with two different team ids' % name
                    break
        if why:
            refused.append({'ours': ours, 'c365': theirs, 'reason': why})
            continue
        entity, age = scope_of(ours)
        kept.append(dict(p, scope={'entity': entity, 'age_group': age}))
        index[norm(ours)] = {'other': norm(theirs), 'name': theirs, 'team_id': p.get('team_id'), 'side': 'ours',
                             'entity': entity, 'age_group': age}
        index[norm(theirs)] = {'other': norm(ours), 'name': ours, 'team_id': p.get('team_id'), 'side': 'c365',
                               'entity': entity, 'age_group': age}
    return {'pairs': kept, 'refused': refused, 'map': index, 'generated_at': doc.get('generated_at')}


def _table():
    global _LOADED
    if _LOADED is None:
        _LOADED = load()
    return _LOADED


def entry(name):
    """The documented entry for a name - {other, name, team_id, entity, age_group} - or {} when there is none."""
    return _table()['map'].get(norm(name)) or {}


def alias_of(name):
    """The documented counterpart of a name, or None. The table is keyed on the name AND its scope."""
    return entry(name).get('other')


def documented(a):
    """The counterpart spelling for a documented club name, or None."""
    return alias_of(a)


def same_club(a, b):
    """True only when the table documents these two spellings as one entity of the same kind and age group.

    Similarity is not consulted, and a scope that does not match is not a match: «إيطاليا» never resolves to
    «إيطاليا تحت 17» even if a table ever held both.
    """
    na, nb = norm(a), norm(b)
    if not na or not nb or na == nb:
        return False
    ra, rb = _table()['map'].get(na), _table()['map'].get(nb)
    if not ra or not rb or ra['other'] != nb:
        return False
    return (ra.get('entity'), ra.get('age_group')) == (rb.get('entity'), rb.get('age_group'))
