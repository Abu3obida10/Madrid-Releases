"""One team name per row, and a sync may never drop a category.

Owner 2026-12-08 (parent): a row that carries the club name twice must carry the same name in both fields, and the
second field takes the first's value - never a second source's spelling. That is what this module does.

The exception, same day: a name that states a category the other does not - `اليابان تحت 17` against `اليابان`,
`فيلم تيلبورغ II` against `فيلم تيلبورغ` - is not the same team, and shortening it claims the senior side played a
youth fixture. `team_names.py`'s `category` method already decided that the name keeping the category is the right
one, so the source's category beats the centre's short name: the sync refuses the write and reports it rather than
silently dropping the category. A refusal is recorded on the document, never swallowed.
"""
import re
import unicodedata

# تحت 17 / تحت 20 / تحت 21 / تحت 23, U17/U20/U21/U23, women's sides, and the roman/letter suffixes a reserve or
# second team carries. Deliberately narrow: a token here means the name states which team of the club it is.
CATEGORY = re.compile(
    r'(?:تحت\s*[0-9\u0660-\u0669]+'
    r'|\bU\s*-?\s*(?:1[5-9]|2[0-3])\b'
    r'|نساء|سيدات'
    r'|\b(?:II|III|IV|B)\b)'
)


def norm(s):
    """The comparison form: NFKC, no tatweel, no diacritics, single spaces."""
    s = unicodedata.normalize('NFKC', s or '').strip()
    s = re.sub(r'[\u0640\u064b-\u065f]', '', s)
    return re.sub(r'\s+', ' ', s)


def has_category(name):
    """True when the name says which team of the club it is - youth, women's, second or reserve side."""
    return bool(CATEGORY.search(norm(name)))


def sync_rows(rows, sides=('home', 'away')):
    """Set each side's team name to the fixture-level name. Returns (changed, refused).

    `changed` counts sides whose name actually moved. `refused` lists the sides left alone because the fixture name
    would have dropped a category the side's own name states - each with the name kept, the name offered and the
    reason, so the report can name them instead of the difference disappearing.
    """
    changed = 0
    refused = []
    for r in rows or []:
        for s in sides:
            offered = r.get('%s_name_ar' % s)
            side = r.get(s) or {}
            if not offered:
                continue
            kept = side.get('team_name_ar')
            if kept == offered:
                continue
            if kept and has_category(kept) and not has_category(offered):
                refused.append({'match_key': r.get('match_key'), 'side': s,
                                'kept': kept, 'offered': offered,
                                'reason': 'category_would_be_dropped'})
                continue
            if kept:
                changed += 1
            side['team_name_ar'] = offered
    return changed, refused
