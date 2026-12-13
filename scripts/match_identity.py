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
import datetime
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


def fixture_key_no_time(date, home, away, competition):
    """One fixture, with the kickoff time left out: (date, home, away, competition), normalised.

    Owner 2026-12-13 (parent): a match key is `date|HH:MM|home|away`, so a corrected kickoff mints a new key. Every
    file filed under the old one is then a fixture the centre carries and no reader can reach: measured on the tree
    of that morning, 62 detail files were in exactly that state, each one a match whose details screen is blank
    while the file holding them sits beside it under a key nothing asks for. The date and the two sides do not move
    when the time does, and the competition is what keeps two fixtures between the same clubs on the same day
    apart, so this is the identity a file is found by when the time it was filed under is no longer the time the
    centre publishes.

    The sides are the identities the key already carries - a source id (`ys:101628`) or, for a row with no id, the
    name placeholder. A file keyed by club slug and a centre row keyed by id do NOT meet here: that is the other
    defect (two shapes of key, not a time that moved), and build_match_details_feed.details_reachability names it
    on its own. Nor does a swap of the two sides meet here: home and away are not interchangeable, and a rule that
    swapped them would put one club's goals on the other's card.

        fixture_key_no_time('2026-11-29', 'ys:101628', 'ys:1426272', 'كأس الكونفيدرالية')
            -> ('2026-11-29', 'ys101628', 'ys1426272', 'كاسالكونفيدراليه')
    """
    d = (date or '')[:10]
    h, a = norm_team(home), norm_team(away)
    return (d, h, a, norm_team(competition)) if d and h and a else None


def fixture_key_no_time_of(row, competition_field='competition_ar'):
    """The same key read off a row: the date and the two sides from its own match key, the competition from the row.

    A row with no key parts has no identity here: the key is where a row states the date and the sides it was filed
    under, and a row that states neither is not a fixture this rule can place. The time half is read and dropped -
    that is the whole point - and `NA` in it (a fixture with no announced kickoff) drops the same way.
    """
    parts = key_parts((row or {}).get('match_key'))
    if not parts:
        return None
    return fixture_key_no_time(parts[0], parts[2], parts[3], (row or {}).get(competition_field))


def app_stats_key(centre_row):
    """The key the app computes for a match_stats row, or None when it cannot compute one.

    Owner 2026-12-07 (the verifier's read of the 0.1.24 bytecode, relayed 03:50Z). StatsBook.key(MatchInfo)
    builds the key itself and StatsBook.parse compares it to matches[].match_key with exact string equality -
    no map, no fallback, no normalisation. The sequence: pattern "yyyy-MM-dd|HH:mm", zone UTC, format the
    kickoff, then append "|ys:" plus the home ysId, then "|ys:" plus the away ysId. MatchJson supplies those
    ids from match_center's home_team_id/away_team_id, and the kickoff from its kickoff_utc.

    So a stats row is reachable only when its match_key is exactly this string. None means the centre row
    cannot produce it (no kickoff_utc, or a missing team id): the app cannot form the string either, so the
    row stays unjoinable until match_center carries the id. That is a centre gap, not a stats one.
    """
    ko = str(centre_row.get('kickoff_utc') or '').strip()
    home, away = centre_row.get('home_team_id'), centre_row.get('away_team_id')
    if not ko or home in (None, '') or away in (None, ''):
        return None
    try:
        dt = datetime.datetime.fromisoformat(ko.replace('Z', '+00:00'))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return '%s|ys:%s|ys:%s' % (dt.astimezone(datetime.timezone.utc).strftime('%Y-%m-%d|%H:%M'), home, away)


def postponed_key(centre_row):
    """The key a postponed fixture takes when it has both ids and no kickoff to name.

    Owner 2026-12-07 (parent): a postponed fixture with no announced kickoff has no date|HH:MM to put in the key,
    and the hash fallback wrote `2026-12-08|NA|had607ef5|h7070a0d7` - an NA where every reader expects a time.
    The documented third shape is `postponed|ys:HOME|ys:AWAY`: it invents no date, both fields are the same
    identities every other key uses, and a reader that splits on the pipe gets four fields with the word in the
    first one instead of a date that is not there. None when the row is not postponed or lacks an id - then the
    row belongs in match_center's no_team_id list, not in the ys key space.
    """
    if str(centre_row.get('status') or '').strip().lower() != 'postponed':
        return None
    home, away = centre_row.get('home_team_id'), centre_row.get('away_team_id')
    if home in (None, '') or away in (None, ''):
        return None
    return 'postponed|ys:%s|ys:%s' % (home, away)

def match_key(date, time, home, away):
    """The key string every served file writes: date|HH:MM|home|away.

    The parts are identities, not labels: a source id (ys:101614) when the row has one, a name placeholder
    (n:<normalised name>) only when it does not. Every builder used to format this string itself, and the files
    ended up disagreeing about the same fixture - which is what a second copy of a rule always does. Formatting
    this string anywhere but here is the defect this module exists to remove.
    """
    d = str(date or '')[:10]
    t = str(time or '')
    if 'T' in t:
        t = t.split('T', 1)[1]
    return '%s|%s|%s|%s' % (d, t[:5], home or '', away or '')


def key_parts(key):
    """(date, time, home, away) of a key string, or None when the string is not a match key."""
    parts = str(key or '').split('|')
    if len(parts) != 4 or not parts[0] or not parts[1]:
        return None
    return parts[0], parts[1], parts[2], parts[3]


def identity_of(row, date_field='date', kickoff_field='kickoff_utc',
                home_fields=('home_ar', 'home_name_ar', 'home'),
                away_fields=('away_ar', 'away_name_ar', 'away')):
    """What this row is, as one value both lanes compute the same way.

    Owner 2026-12-08 (parent): the centre and the channels carried the same eleven fixtures under one match_key -
    the ys ids, which are the identity the app itself uses - and were still compared by Arabic name, so every one
    of them was reported as a missing fixture and a phantom at the same time. The key wins when the row has one;
    the name-based fixture key is the fallback for a row that has none (a postponed row, a source with no ids).

    The two shapes are tagged so they can never be mistaken for one another: ('key', date, time, home, away) or
    ('names', date, home, away). A name is what a card prints; it is not what a row is.
    """
    parts = key_parts(row.get('match_key'))
    if parts:
        return ('key',) + parts
    k = fixture_key_of(row, date_field, kickoff_field, home_fields, away_fields)
    return ('names',) + k if k else None


CANON_TIME = re.compile(r'^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2}))?(Z|[+-]\d{2}:?\d{2})?$')


def canon_time(kickoff):
    """The time half of a canon, in the one form every lane publishes: `YYYY-MM-DDTHH:MM:SSZ`.

    Owner 2026-12-08 (parent): match_channels wrote `2026-11-29T16:35:00` while match_center wrote the same value
    with a Z, so any canon comparison across the two files had to normalise first and a comparison that forgot
    silently missed. The form is settled where it is written, not where it is read. A naive time is UTC, which is
    what `kickoff_utc` means, and an offset is converted, so the instant never moves: only the spelling does.
    """
    m = CANON_TIME.match(str(kickoff or '').strip())
    if not m:
        return ''
    y, mo, d, hh, mm, ss, off = m.groups()
    stamp = datetime.datetime(int(y), int(mo), int(d), int(hh), int(mm), int(ss or 0))
    if off and off != 'Z':
        digits = off[1:].replace(':', '')
        delta = datetime.timedelta(hours=int(digits[:2]), minutes=int(digits[2:]))
        stamp = stamp - delta if off[0] == '+' else stamp + delta
    return stamp.strftime('%Y-%m-%dT%H:%M:%SZ')


def match_date(kickoff_utc):
    """The date half of a match key: the UTC calendar date of the kickoff.

    one row carried `match_key = 2026-12-02|23:00|ys:10077|ys:10089` and
    `date = 2026-12-03` in the same object - the key written in UTC, the date written in Cairo - so a reader that
    walks the date and a reader that walks the key disagreed about which day the match was on. The key is the
    identity and it is UTC, so the date a row prints is this one.
    """
    stamp = canon_time(kickoff_utc)
    return stamp[:10] if stamp else ''


def date_conflict(row, date_field='date'):
    """(key date, the date the row prints) when they disagree, else None. A row is one day, or it is a defect."""
    parts = key_parts(row.get('match_key'))
    if not parts:
        return None
    shown = str(row.get(date_field) or '')[:10]
    if shown and shown != parts[0]:
        return parts[0], shown
    return None


def date_from_key(row, date_field='date'):
    """Set a row's date from its own key when the two disagree, keeping what it printed. True when it moved.

    The write, not the check: three builders carry a row's date and each one can take it from a source that answers
    in another timezone. A row is one day - the day its key names - and the day it used to print stays on the row as
    `<field>_from_source` so the change is visible instead of silent.
    """
    conflict = date_conflict(row, date_field)
    if not conflict:
        return False
    row[date_field + '_from_source'] = row.get(date_field)
    row[date_field] = conflict[0]
    return True


def canon_key(kickoff_utc, home, away):
    """The canon string every lane carries: the kickoff in its one published form, then the two side identities."""
    return '%s|%s|%s' % (canon_time(kickoff_utc), home or '', away or '')


def retime_canon(canon, kickoff_utc):
    """The same canon with its time half re-read from `kickoff_utc`, and its two side ids left exactly as they were.

    Owner 2026-12-08 (parent): a kickoff corrected from the source leaves the canon spelling the old instant,
    because the two halves are written in different places - the kickoff by the channels lane, the canon by
    build_canon.py. Three rows were repaired that way and the canon kept the pre-correction time in all three.
    The repair is the time only. Rebuilding the ids from the row's slugs looks equivalent and is not: two of those
    three rows carry `ys:` ids in their canon while their slugs are club slugs, so a rebuild would have renamed
    two fixtures while the canon test, which compares the time, stayed green. Ids are identity, not a rendering
    of the row, so this never invents them: a canon with no ids, or a kickoff that is not a time, is returned
    untouched for a human to look at.
    """
    if not canon or not kickoff_utc:
        return canon
    parts = str(canon).split('|')
    if len(parts) < 2 or not all(parts[1:]):
        return canon
    new_time = canon_time(kickoff_utc)
    if not new_time:
        return canon
    return '|'.join([new_time] + parts[1:])

# --- the scope mark ---------------------------------------------------------------------------------------------
# 2026-12-10: a fixture outside the 34 followed competitions is no longer deleted from match_channels.json -
# deleting it to hide it cost the data and silenced centre_guard, which counts the fixtures on both sides. The row
# stays byte for byte and carries scope: hidden with a written scope_reason, and every lane that walks fixtures asks
# this one question instead of remembering the field name. One rule, one place: a second copy of `== "hidden"` in
# another file is how two lanes end up disagreeing about what a hidden row is.
HIDDEN = 'hidden'


def scope_hidden(row):
    """True when the row is in the file but outside the 34 followed competitions. Written by scope_filter."""
    return (row.get('scope') or '') == HIDDEN


def visible_rows(rows):
    """The rows a lane that walks fixtures should see: everything the file carries except the marked ones."""
    return [r for r in (rows or []) if not scope_hidden(r)]


def rejected_key(item):
    """The key a `rejected_legacy_keys` entry names, in either shape the field is written in.

    2026-12-10: the field carries two shapes - `{'key': ..., 'why': ...}` from apply_match_channels_patch.py and
    fixture_layer_merge.py, and a bare string from apply_channel_key_repair.py. Three guards compared only the dict
    shape (fixture_layer_merge's moved_away, apply_match_channels_patch's retired_keys, build_match_center's
    kept_keys), so 46 of the 99 entries published on 2026-12-10 were invisible to every guard that stops a retired
    key from coming back as a new fixture, while kickoff_policy._key_times read both. The same blind comparison ran in
    the writers, which is how one key could be recorded twice - once in each shape. One shape is written from now on;
    every reader normalises, because the entries already published stay as they were written.
    """
    k = item.get('key') if isinstance(item, dict) else item
    return k if isinstance(k, str) and k else None


def rejected_keys(row):
    """Every key this row's `rejected_legacy_keys` names, both shapes, in order. [] when the row has none."""
    out = []
    for item in (row or {}).get('rejected_legacy_keys') or ():
        k = rejected_key(item)
        if k:
            out.append(k)
    return out


def drop_keys_a_row_calls_dead(rows):
    """Run `drop_self_keys` over every row, and say how many rows changed. The one owner of the rule.

    2026-12-11 (Pipeline parent): measured on the served files, the centre had 11 rows naming their own live key
    inside `rejected_legacy_keys` and 20 carrying `rekeyed_from` equal to their own key; the channels file had 27,
    6 and 29. The gate's `legacy_key_is_the_own_key` reads `legacy_keys` only, so neither shape was ever counted, and
    no builder called this rule - it lived in the patch appliers alone. A key a row sits on is not a dead key.
    """
    changed = 0
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        before = (tuple(sorted(str(k) for k in (row.get('rejected_legacy_keys') or []))),
                  tuple(sorted(str(k) for k in (row.get('legacy_keys') or []))),
                  str(row.get('rekeyed_from') or ''))
        drop_self_keys(row)
        after = (tuple(sorted(str(k) for k in (row.get('rejected_legacy_keys') or []))),
                 tuple(sorted(str(k) for k in (row.get('legacy_keys') or []))),
                 str(row.get('rekeyed_from') or ''))
        if before != after:
            changed += 1
    return changed


def drop_self_keys(row):
    """A key equal to the row's own match_key is the key, not a retired or a legacy alias of it.

    2026-12-10: 26 published rows named their own match_key in `rejected_legacy_keys`, 21 listed it in
    `legacy_keys`, and 3 carried it in `rekeyed_from`, so a row said its live key was dead while it sat on it. The
    sequence that writes it: a correction moves A to B and records A as retired; a later correction moves B back to
    A, or a builder re-aligns the key to the row's canon, and nothing removes the record naming the key the row
    ended on. A record that says "this key is retired" while it is the key being served contradicts the row it sits
    on. Called after match_key is final in every writer.
    """
    mk = (row or {}).get('match_key')
    if not mk:
        return row
    for field in ('rejected_legacy_keys', 'legacy_keys'):
        vals = row.get(field)
        if not vals:
            continue
        kept = [j for j in vals if rejected_key(j) != mk]
        if kept:
            row[field] = kept
        else:
            row.pop(field, None)
    if row.get('rekeyed_from') == mk:
        row.pop('rekeyed_from', None)
    return row
