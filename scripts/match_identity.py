"""One fixture identity, for every consumer.

Owner 2026-12-07. Three files needed to know "is this the same fixture" and each answered it its own way:
match_center and its projection by normalised (date, home, away), match_stats by the raw (kickoff_utc, home_ar,
away_ar) strings, and the canon by re-deriving it from a projection. Two of them agreeing by luck is not a rule:
match_stats shared 77 of 404 keys with the centre, and every join that looked like a data gap was that.

This module is the answer, and it is deliberately the same normalisation the centre already used, so switching a
consumer to it changes nothing that consumer already got right. What it does not do is decide whether two *names*
are one club - that is team_identity.similar_name, and it stays separate, because "the same fixture" and "the same
club" are different questions and merging them is how one wrong club takes a fixture with it.

    fixture_key('2026-12-07', 'فينيسيا', 'ساسولو')  ->  ('2026-12-07', 'فينيسيا', 'ساسولو')
    fixture_key(None, 'فينيسيا', 'ساسولو')          ->  None   (no date, no identity)
"""
import re
import unicodedata

_DIACRITICS = re.compile('[\u064b-\u0652\u0640]')
_TRANSLATE = str.maketrans('أإآىةؤئ', 'ااايهوي')


def norm_team(name):
    """The spelling differences that are never a different club: harakat, tatweel, alef/ya/ta forms, spacing."""
    s = unicodedata.normalize('NFKC', name or '').strip().lower()
    s = _DIACRITICS.sub('', s)
    s = s.translate(_TRANSLATE)
    return re.sub(r'[^\w]+', '', s)


def fixture_key(date, home, away):
    """(date, home, away), normalised, or None when the row cannot carry an identity."""
    d = (date or '')[:10]
    return (d, norm_team(home), norm_team(away)) if d and home and away else None


def fixture_key_of(row, date_field='date', kickoff_field='kickoff_utc',
                   home_fields=('home_ar', 'home_name_ar', 'home'),
                   away_fields=('away_ar', 'away_name_ar', 'away')):
    """The same key, read off a row whose field names vary by lane. First non-empty field wins."""
    def first(fields):
        for f in fields:
            v = row.get(f)
            if v:
                return v
        return None
    date = row.get(date_field) or (row.get(kickoff_field) or '')[:10]
    return fixture_key(date, first(home_fields), first(away_fields))
