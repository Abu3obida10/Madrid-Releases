#!/usr/bin/env python3
"""Which Arabic name a Latin one may take, and what may never be written over it.

Two rules live here because they are the same defect twice.

1. A name is Arabic when a source states it. `player_names_ar.json` is that record: the Latin spelling a lane
   prints -> the Arabic 365scores prints for that athlete. A team block written from a different Latin spelling
   (`Julián Quiñones` against a map keyed `Julian Quinones`) missed the record and generated a name the source had
   already stated, so the lookup folds case, accents and punctuation before it gives up.

2. A fold may not turn one player into another. The map holds `Jobe Bellingham` (جوب بيلينغهام), Jude's brother;
   nothing in the map is Jude. Folding is a spelling convenience, and a match that changes the given name is not
   the same person, so `Jude Bellingham` stays a name the map does not hold instead of taking his brother's
   Arabic. The same check refuses a surname-only or fuzzy match, which is the shape this comes back in the moment
   anyone widens the matcher: the given name is what separates the two Bellinghams.

Measured 2026-12-11 over team_blocks/ (410 files, 16,004 names carrying a Latin and an Arabic form): 5,605 came
from the map, 10,399 were written `generated`, and the folded map holds a record for 18 of those. The 18 are a
rebuild; the other 10,381 are names the map does not hold, which is a worklist for the map and never a name to
invent here.

Nothing in this module writes a name. It answers two questions - which record the map holds for a Latin name, and
whether a write may put `generated` on it - and every writer asks them here instead of keeping its own copy.
"""
import json
import os
import re
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAP_FILE = 'player_names_ar.json'
REJECTED_FILE = os.path.join('data', 'player_names_rejected.json')

# A Latin letter NFKD does not decompose into a base letter and a mark, so it is folded by hand.
# `Højbjerg` and `Hojbjerg` are one player, and so are `Łukasz` and `Lukasz`.
_LATIN_FOLD = str.maketrans({'ø': 'o', 'Ø': 'O', 'đ': 'd', 'Đ': 'D', 'ł': 'l', 'Ł': 'L',
                             'ı': 'i', 'ß': 'ss', 'æ': 'ae', 'Æ': 'AE', 'œ': 'oe', 'Œ': 'OE',
                             'þ': 'th', 'Þ': 'TH', 'ð': 'd', 'Ð': 'D'})


def fold_latin(name):
    """The same Latin name with what a source is free to drop: case, accents, punctuation.

    Folding belongs to the lookup alone: the Latin name published beside the Arabic stays exactly as the source
    wrote it.
    """
    s = unicodedata.normalize('NFKD', name or '')
    s = ''.join(ch for ch in s if not unicodedata.combining(ch)).translate(_LATIN_FOLD)
    return ' '.join(re.sub(r'[^0-9a-z]+', ' ', s.casefold()).split())


# ---------------------------------------------------------------- is this the same person
_AR_LETTER = {'ا': 'a', 'أ': 'a', 'إ': 'a', 'آ': 'a', 'ب': 'b', 'ت': 't', 'ث': 't', 'ج': 'j', 'ح': 'h',
              'خ': 'k', 'د': 'd', 'ذ': 'd', 'ر': 'r', 'ز': 's', 'س': 's', 'ش': 's', 'ص': 's', 'ض': 'd',
              'ط': 't', 'ظ': 's', 'ع': 'a', 'غ': 'g', 'ف': 'f', 'ق': 'k', 'ك': 'k', 'ل': 'l', 'م': 'm',
              'ن': 'n', 'ه': 'h', 'و': 'w', 'ي': 'y', 'ى': 'a', 'ة': 'a'}
# Letters a reader hears as one sound are one letter here: ب/پ are both `b`, ف/ڤ both `f`, and the
# vowels a Latin spelling and an Arabic one rarely agree on are folded together.
_SOUND = {'p': 'b', 'v': 'f', 'q': 'k', 'c': 'k', 'x': 'ks', 'z': 's', 'g': 'j',
          'e': 'i', 'o': 'u', 'y': 'i', 'w': 'u'}


def _letters(text, arabic=False):
    if arabic:
        return ''.join(_AR_LETTER.get(c, '') for c in (text or ''))
    s = unicodedata.normalize('NFKD', text or '')
    s = ''.join(c for c in s if not unicodedata.combining(c)).casefold()
    return re.sub(r'[^a-z]', '', s)


def _sound(text, arabic=False):
    return ''.join(_SOUND.get(c, c) for c in _letters(text, arabic))


def name_pair_score(latin, arabic):
    """How much the Arabic given name sounds like the Latin given name, 0..1.

    The given name is the first Latin token; Arabic may print it first or last, so every Arabic token is tried. A
    Latin given name shorter than three letters carries too little signal to judge and scores 1.0, which is the
    answer that flags nothing.
    """
    import difflib
    toks = [t for t in (arabic or '').split() if t]
    parts = (latin or '').split()
    if not parts or not toks:
        return 1.0
    a = _sound(parts[0])
    if len(a) < 3:
        return 1.0
    return max((difflib.SequenceMatcher(None, a, _sound(t, arabic=True)).ratio() for t in toks), default=0.0)


REVIEW_SCORE = 0.45


def given_tokens(latin):
    """The given name as folded whole words: everything but the surname, or the one token when there is no surname.

    `Pierre-Emile Højbjerg` keeps both halves of the given name, and `Jude Bellingham` keeps `jude`, so the two
    Bellinghams cannot pass for each other on the strength of the surname they share.
    """
    toks = fold_latin(latin).split()
    if len(toks) <= 1:
        return toks
    return toks[:-1]


def same_given_name(latin_a, latin_b):
    """Whether two Latin spellings name the same given name.

    This is the check a fold has to pass. It is a floor, not a proof: two different players who share a given name
    and a surname still pass it, which is why the exact key keeps its own weight and a folded key whose two records
    disagree is dropped instead of guessed.
    """
    a, b = given_tokens(latin_a), given_tokens(latin_b)
    return bool(a) and a == b


class OwnedNameWrittenAsGenerated(Exception):
    """A writer tried to stamp `generated` on a name the map holds."""

    def __init__(self, latin, how):
        self.latin = latin
        self.how = how
        super().__init__('%r is in the map (%s), so it may not be written as generated' % (latin, how))


class NameMap(object):
    """`player_names_ar.json` read as two lookups: the exact key, and the folded one where folding is unambiguous.

    Fourteen folded keys in the published map carry two different Arabic names, so a folded match there would have
    to pick one of two athletes. Those keys are dropped and the exact lookup stays the only answer for them: a
    wrong name is worse than a generated one.
    """

    def __init__(self, names, path=None, rejected=None):
        self.path = path
        # a pair that names the wrong person is not a decision this map makes, whoever asks. The list is an input
        # (data/player_names_rejected.json) so it survives every rebuild and reaches every consumer at once.
        self.rejected = {k.strip().lower() for k in (rejected or ())}
        self.exact = {}
        self.folded = {}
        self.ambiguous = set()
        for latin, v in (names or {}).items():
            if not (isinstance(v, dict) and v.get('ar')):
                continue
            rec = {'ar': v['ar'], 'url': v.get('source_url'), 'source': v.get('source'), 'key': latin}
            self.exact[latin.strip().lower()] = rec
            f = fold_latin(latin)
            if not f:
                continue
            if f in self.folded and self.folded[f]['ar'] != rec['ar']:
                self.ambiguous.add(f)
            self.folded[f] = rec
        for f in self.ambiguous:
            self.folded.pop(f, None)

    def owns(self, latin):
        """(True, how) when the map holds a record for this Latin name, (False, None) when it does not."""
        if (latin or '').strip().lower() in self.rejected:
            return False, 'rejected'
        if (latin or '').strip().lower() in self.exact:
            return True, 'exact'
        f = fold_latin(latin)
        if not f:
            return False, None
        if f in self.ambiguous:
            return False, 'ambiguous-fold'
        rec = self.folded.get(f)
        if not rec:
            return False, None
        if not same_given_name(latin, rec['key']):
            # the fold reached a different player: the given name is what tells Jude Bellingham from Jobe.
            return False, 'fold-changes-the-given-name'
        return True, 'folded'

    def resolve(self, latin):
        """(record, how) when the map may name this Latin name, (None, reason) when it may not."""
        ok, how = self.owns(latin)
        if not ok:
            return None, how
        return (self.exact[(latin or '').strip().lower()] if how == 'exact'
                else self.folded[fold_latin(latin)]), how


_CACHE = {}


def load(path=None):
    """The map at `path` (default: the repo's player_names_ar.json), read once per process."""
    path = path or os.path.join(ROOT, MAP_FILE)
    key = os.path.abspath(path)
    if key not in _CACHE:
        try:
            with open(path, encoding='utf-8') as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            d = {}
        rejected = set()
        try:
            with open(os.path.join(os.path.dirname(key), REJECTED_FILE), encoding='utf-8') as fh:
                rejected = {r.get('name_latin') for r in (json.load(fh).get('rows') or [])}
        except (OSError, ValueError):
            rejected = set()
        _CACHE[key] = NameMap((d or {}).get('names') or {}, path, rejected)
    return _CACHE[key]


def guard_write(latin, name_ar_source, name_map=None):
    """Refuse a write that would put `generated` on a name the map holds.

    The writer's own honesty is not the guard: a rebuild that copies a block and keeps its `generated` stamp over a
    name the map owns is this exact defect returning, so every writer asks here before it writes and a refusal is
    an error, not a note.
    """
    if name_ar_source != 'generated':
        return True
    ok, how = (name_map or load()).owns(latin)
    if ok:
        raise OwnedNameWrittenAsGenerated(latin, how)
    return True


def arabic_from_map(latin, name_map=None):
    """The Arabic a source stated for this Latin spelling, or None.

    The lookup a writer asks *before* it falls back to the Latin name, so a name the map holds is
    never published as Latin and never as a rule-built spelling. The guard is the one above: a fold
    that reaches a different given name is not a match, and an ambiguous fold is no match at all.
    """
    rec, _how = (name_map or load()).resolve(latin)
    return (rec or {}).get('ar') or None
