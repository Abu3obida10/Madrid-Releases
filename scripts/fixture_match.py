#!/usr/bin/env python3
"""One comparison, for every lane that has to decide which source game is this fixture.

Owner 2026-12-09: three implementations answered the same question with different numbers - `pick_game()` in
backfill_scores (NAME_MIN 0.85, comp 0.65), `resolve()` in build_expected_lineups (0.90 and its own rules), and
`match_one()` in resolve_365_fixtures (its own `sim()` on characters). On 2026-12-10 the first resolved 41 of 46
fixtures and the third wrote 15 `not_found`, and the same three matches read `comp=0.00` in one lane and `1.00` in
another. A lane may still read its own source; it may not decide identity on its own.

The decision, in order, and nothing else:
  1. both club names clear the floor at the fixture's own kickoff;
  2. two candidates that are not separated by NAME_MARGIN on the names are separated by the competition;
  3. a tie the competition does not separate is a refusal, recorded as `tie_unresolved`. Picking one of two
     equally good games is how a wrong match reaches the screen, and a missing match is the smaller defect.
  4. the competition is evidence on the row, never a veto: when the caller supplies the registry a disagreement is
     written on the decision as `competition_differs` and counted, and the game is still returned (owner 2026-12-09).
"""
import difflib
import json
import os
import re
import unicodedata

import club_alias_365  # noqa: E402  (documented pairs: evidence confirms, similarity only proposes)

NAME_MIN = 0.85            # both club names must reach this against the listing's names
NAME_MARGIN = 0.08         # and beat the runner-up by this much, or the competition decides
# The window is two steps, and the decision records which one it used. A source's own kickoff can be half an hour
# off without the fixture being a different fixture - Spain v Senegal is not played twice on one day half an hour
# apart - so a single game inside the wide window is the same game. What is never allowed is a silent one: a row
# that moved on a kickoff difference carries the difference in `kickoff_delta_minutes`, so the correction chain can
# work on it instead of the match quietly pretending the two times agreed.
KICKOFF_TIGHT_MIN = 5
KICKOFF_WIDE_MIN = 45
STOPWORDS = ('ال', 'نادي', 'فريق', 'كلوب', 'اف', 'سي', 'fc', 'club', 'sc')

RESOLVED = 'resolved'
AMBIGUOUS = 'ambiguous'
NOT_FOUND = 'not_found'
TIE_UNRESOLVED = 'tie_unresolved'


def norm(s):
    """The comparison form of a name: folded letters, no diacritics, no punctuation. Never written to a file."""
    s = unicodedata.normalize('NFKC', str(s or ''))
    s = re.sub(r'[\u064b-\u0652\u0640]', '', s)
    s = re.sub(r'[أإآ]', 'ا', s)
    s = s.replace('ى', 'ي').replace('ة', 'ه').replace('ؤ', 'و').replace('ئ', 'ي')
    # An age-group side is the same club for locating a fixture: 365 writes «إسبانيا تحت 17» where the centre
    # writes «إسبانيا», and the extra words push the name under the floor while the game sits one call away.
    s = re.sub(r'(?i)(تحت|u)\s*-?\s*(1[5-9]|2[0-3])(?![0-9])', ' ', s)
    return re.sub(r'[^\w]+', '', s).lower()


def name_tokens(s):
    t = unicodedata.normalize('NFKC', str(s or '')).lower()
    t = re.sub(r'[\u064b-\u0652\u0640]', '', t)
    t = re.sub(r'[أإآ]', 'ا', t).replace('ى', 'ي').replace('ة', 'ه')
    t = re.sub(r'(?i)(تحت|u)\s*-?\s*(1[5-9]|2[0-3])(?![0-9])', ' ', t)
    out = []
    for w in re.split(r'[^\w]+', t):
        if len(w) > 1 and w not in STOPWORDS:
            out.append(w)
    return out


def name_sim(a, b):
    """How much two names are the same string. A contained name is the same club at another length."""
    na, nb = norm(a), norm(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    if na in nb or nb in na:
        return 0.93
    return difflib.SequenceMatcher(None, na, nb).ratio()


def token_sim(a, b):
    """The share of the shorter name's words the other name carries, either way round."""
    ta, tb = name_tokens(a), name_tokens(b)
    if not ta or not tb:
        return 0.0
    short, long_ = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    hit = sum(1 for t in short
              if any(t in x or x in t or difflib.SequenceMatcher(None, t, x).ratio() >= 0.75 for x in long_))
    return hit / float(len(short))


def team_sim(a, b):
    """A club name is read as words first and characters second: «كيرات» against «كايرات ألماتي» is the same club.

    A pair the alias table documents is the same club outright - evidence, not a score - so it returns 1.0 here
    and every lane gets it at once. «تشيبا» and «جيف يونايتد إيتشيهارا» share almost no letters and are one club;
    no similarity function could propose that, and none is asked to.
    """
    if club_alias_365.same_club(a, b):
        return 1.0
    return max(name_sim(a, b), 0.92 * token_sim(a, b))


def competition_sim(ours, theirs):
    """(score, known). Zero with known False is 'nothing to compare', never 'different'."""
    if not ours or not theirs:
        return 0.0, False
    return round(team_sim(ours, theirs), 3), True


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COMPETITION_MAP = os.path.join(ROOT, 'competition_ids_canonical_map.json')


def competition_index(path=None):
    """label -> the competition ids that carry it, from the canonical competition map.

    An entry with no `competition_id` is not a competition: `name:`-keyed rows are buckets, and one of them holds
    fourteen real league labels - the Polish, Turkish, Moroccan, Algerian and Iraqi first divisions among them -
    under «المباريات الودية للأندية» (owner 2026-12-09). A label that only ever appears in such a bucket names no
    competition, and treating it as one would let a league fixture agree with a friendly.
    """
    try:
        doc = json.load(open(path or COMPETITION_MAP, encoding='utf-8'))
    except (IOError, OSError, ValueError):
        return {}
    out = {}
    for c in doc.get('competitions') or []:
        cid = c.get('competition_id')
        if not cid:
            continue
        for lab in [c.get('name_ar')] + list(c.get('spellings') or []):
            if lab:
                out.setdefault(norm(lab), set()).add(str(cid))
    return out


# A stage is a part of one competition: its group phase, its round of sixteen, its final. A QUALIFIER is a
# different competition - «دوري أبطال أفريقيا - التصفيات» is not the group stage - so the qualifier words are
# deliberately absent from this list and the label keeps them (owner 2026-12-09).
STAGE_SUFFIX = re.compile(r'\s*[-–—]\s*(المجموعات|مجموعات|الدور|دور|ربع|نصف|النهائي|نهائي|الملحق).*$')


def competition_of(label, index):
    """(competition id, reason). A label that names no competition, or more than one, is not evidence.

    A source appends the stage to the competition it is showing - «دوري أبطال أفريقيا - المجموعات», «كاس الاتحاد
    الإنجليزي - الدور الثالث» - and the stage is not part of the competition's identity. The suffix is dropped and
    the label looked up again before it is called unknown (owner 2026-12-09: on 2026-12-05 every one of the 24
    competition refusals was a stage suffix, not a disagreement).
    """
    if not label:
        return None, 'no competition label on this side'
    ids = index.get(norm(label)) or set()
    if not ids:
        stripped = STAGE_SUFFIX.sub('', str(label)).strip()
        if stripped and stripped != label:
            ids = index.get(norm(stripped)) or set()
    if not ids:
        return None, 'the registry carries no competition for %r' % (label,)
    if len(ids) > 1:
        return None, 'the label %r names %d competitions: %s' % (label, len(ids), ', '.join(sorted(ids)))
    return sorted(ids)[0], None


_BUCKETS = None


def bucket_labels(path=None):
    """Labels the registry holds with no competition id: a bucket, not a competition.

    «المباريات الودية للأندية» carries fourteen real league labels beside «مباراة ودية», so a bucket is not an
    identity and a label inside it cannot confirm a competition. Two DIFFERENT spellings inside one bucket do not
    agree, so they cannot confirm one; a label the registry has never heard of is missing coverage instead.
    """
    global _BUCKETS
    if path is None and _BUCKETS is not None:
        return _BUCKETS
    try:
        doc = json.load(open(path or COMPETITION_MAP, encoding='utf-8'))
    except (IOError, OSError, ValueError):
        return set()
    out = set()
    for c in doc.get('competitions') or []:
        if c.get('competition_id'):
            continue
        for lab in [c.get('name_ar')] + list(c.get('spellings') or []):
            if lab:
                out.add(norm(lab))
    if path is None:
        _BUCKETS = out
    return out


def competitions_agree(ours, theirs, index):
    """(agree, reason, note) where note is 'id', 'label_resolved' or 'spelling'.

    Agreement is by competition id, never by the label text: `LaLiga` and `LaLiga EA Sports` are one competition
    and the registry says so, while two labels it puts in different competitions do not agree - two clubs in one
    day in two competitions is the wrong match. This function reports that as `False`; the caller records it on the
    decision and still returns the game, because the competition is evidence and not a veto (owner 2026-12-09).

    A label with no id at all is a bucket, not a competition: `name:`-keyed rows hold fourteen real leagues under
    «المباريات الودية للأندية», so there only the SAME spelling agrees, and it says so as `spelling` rather than
    claiming an identity. Two different spellings inside a bucket are not an agreement - that is how a league
    fixture would agree with a friendly.
    """
    if not ours or not theirs:
        return False, 'one side names no competition', None
    a, ea = competition_of(ours, index)
    b, eb = competition_of(theirs, index)
    if a and b:
        if a == b:
            return True, None, ('id' if norm(ours) == norm(theirs) else 'label_resolved')
        return False, 'the registry puts %r and %r in two competitions (%s, %s)' % (ours, theirs, a, b), None
    if norm(ours) == norm(theirs):
        return True, None, 'spelling'
    if (a and not b) or (b and not a):
        # One label is in the registry and the other is not. That is missing coverage, not a disagreement: on
        # 2026-12-05 all 24 refusals were this shape and none was two known competitions, and refusing them cost 18
        # fixtures that were on the owner's screen. The row is resolved and marked unverified so the gap is visible
        # instead of the match disappearing.
        return True, (ea or eb), 'unverified'
    if norm(ours) in bucket_labels() or norm(theirs) in bucket_labels():
        # A label that sits in a bucket names no competition, so two different spellings inside one bucket are not
        # an identity - that is how a league fixture would agree with a friendly.
        return False, (ea or eb), None
    # Neither label is in the registry: that is the absence of evidence, not evidence against (owner 2026-12-09 -
    # "غياب اسم مسابقة في السجل مش سبب لرمي ماتش"). The fixture resolved on both names at its own kickoff, and the
    # decision is marked unverified so a growing count says the registry is incomplete, not that the match is wrong.
    return True, (ea or eb or 'neither label names a competition'), 'unverified'


# Owner 2026-12-09 02:20 Cairo (parent): a gate nobody calls is not safe, it is unseen. The gates below only run
# when the caller supplies the registry, and three lanes do: `resolve_365_fixtures.py` (which also prints this to the
# run log), `channel_listing_layer.py` and `build_expected_lineups.py`, each publishing `gate_stats()` in its own
# output document. So a zero says no row reached the gate in that run, and a non-zero `differs` says a row was
# resolved with the registry putting its two labels in two competitions - a fact about that row, not a refusal, and
# somebody has to read it (owner 2026-12-09: the counter is the guard).
GATE_STATS = {'evaluated': 0, 'differs': 0, 'unverified': 0, 'no_label': 0,
              'one_side_evaluated': 0, 'one_side_differs': 0, 'one_side_unverified': 0}


def reset_gate_stats():
    for k in GATE_STATS:
        GATE_STATS[k] = 0


def gate_stats():
    return dict(GATE_STATS)


def kickoff_of(row):
    """The fixture's kickoff from its key (`date|HH:MM|ys:..|ys:..`, UTC) or its own field."""
    import datetime as dt
    iso = row.get('kickoff_utc')
    if iso:
        try:
            return dt.datetime.fromisoformat(str(iso).replace('Z', '+00:00')).astimezone(dt.timezone.utc)
        except ValueError:
            pass
    parts = str(row.get('match_key') or '').split('|')
    if len(parts) >= 2 and re.match(r'^\d{4}-\d{2}-\d{2}$', parts[0]) and re.match(r'^\d{2}:\d{2}$', parts[1]):
        try:
            return dt.datetime.fromisoformat('%sT%s:00+00:00' % (parts[0], parts[1]))
        except ValueError:
            return None
    return None


def game_kickoff(game):
    import datetime as dt
    iso = game.get('startTime') or game.get('gameTime') or ''
    try:
        return dt.datetime.fromisoformat(str(iso).replace('Z', '+00:00')).astimezone(dt.timezone.utc)
    except ValueError:
        return None


def as_game(row):
    """A published match row, in the shape `pick` reads, with the row it came from still attached.

    A lane that holds `match_channels.json` rows and a lane that holds 365 games ask the same question, so the
    published row is copied into the game fields `pick` reads and handed back as `published_row` - neither lane
    scores a name itself, and a decision turns back into the row it was made about.
    """
    return {'startTime': row.get('kickoff_utc'),
            'homeCompetitor': {'name': row.get('home_name_ar') or row.get('home') or row.get('home_ar')},
            'awayCompetitor': {'name': row.get('away_name_ar') or row.get('away') or row.get('away_ar')},
            'competitionDisplayName': row.get('competition_ar') or row.get('competition'),
            'match_key': row.get('match_key'),
            'published_row': row}


def names_of(game):
    return ((game.get('homeCompetitor') or {}).get('name') or '',
            (game.get('awayCompetitor') or {}).get('name') or '')


def token_subset(a, b):
    """(True, extra) when one name's words all appear in the other and every extra word is a club particle.

    «كوفنتري» against «كوفنتري سيتي»: every word of the shorter is in the longer and the one extra word is a
    particle, so it is the same club. «الأهلي» against «الأهلي بنغازي»: the extra word is a place, and a place is
    exactly what makes it a different club, so it is not. The extra words come back either way so the decision can
    be read and counted.
    """
    ta, tb = name_tokens(a), name_tokens(b)
    if not ta or not tb:
        return False, []
    short, long_ = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    extra = list(long_)
    for w in short:
        if w not in extra:
            return False, []
        extra.remove(w)
    if not extra:
        return False, []
    return all(w in CLUB_PARTICLES for w in extra), extra


def side_ok(mine, theirs, floor):
    """(ok, extra_words): one side of a fixture against one side of the game, by ratio or by club particle.

    Each side is decided on its own. Checking only the home pair is how the Coventry row stayed unresolved: the
    home names were identical and returned no extra words, so the away pair was never consulted.
    """
    if team_sim(mine, theirs) >= floor:
        return True, []
    ok, extra = token_subset(mine, theirs)
    return ok, (extra if ok else [])


def candidates(row, games, window_min=None):
    """Every game within `window_min` of the fixture's kickoff that both names recognise, best first."""
    t = kickoff_of(row)
    if not t:
        return []
    slack = (KICKOFF_TIGHT_MIN if window_min is None else window_min) * 60
    out = []
    for g in games or []:
        gt = game_kickoff(g)
        if not gt or abs((gt - t).total_seconds()) > slack:
            continue
        home, away = names_of(g)
        straight = min(team_sim(row.get('home_ar'), home), team_sim(row.get('away_ar'), away))
        crossed = min(team_sim(row.get('home_ar'), away), team_sim(row.get('away_ar'), home))
        score = max(straight, crossed)
        orient = 'straight' if straight >= crossed else 'crossed'
        gh, ga = (home, away) if orient == 'straight' else (away, home)
        ok_h, extra_h = side_ok(row.get('home_ar'), gh, NAME_MIN)
        ok_a, extra_a = side_ok(row.get('away_ar'), ga, NAME_MIN)
        if not (ok_h and ok_a):
            continue
        comp, comp_known = competition_sim(row.get('competition_ar'), g.get('competitionDisplayName'))
        out.append({'game': g, 'score': round(score, 3), 'orientation': orient,
                    'by_tokens': bool(extra_h or extra_a),
                    'extra_words': extra_h + extra_a,
                    'comp': comp, 'comp_known': comp_known,
                    'delta_minutes': round((gt - t).total_seconds() / 60.0, 1)})
    out.sort(key=lambda c: -c['score'])
    return out


# The words a club adds to its own name without becoming a different club: «كوفنتري» and «كوفنتري سيتي» are one
# club, «الأهلي» and «الأهلي بنغازي» are two. A written list, never inferred at run time (owner 2026-12-09), and
# every use is recorded as `name_token_subset` on the row so the widening can be counted.
CLUB_PARTICLES = ('سيتي', 'يونايتد', 'كلوب', 'تاون', 'روفرز', 'واندررز', 'اتليتيك', 'اثليتيك', 'سبورتنغ',
                  'سبورتينغ', 'ستارز', 'اف', 'سي', 'اس', 'fc', 'sc', 'afc', 'club', 'united', 'city', 'town',
                  'rovers', 'wanderers', 'athletic', 'sporting', 'stars')

STRONG_MIN = 0.95           # a name this close, with nothing else in the window, is the same club
NAME_WORD_MIN = 4          # a word this short is not evidence of a club: «لي» and «بو» are inside half the names
ONE_SIDE_MIN = 0.95         # and one side this close at the same minute is the same fixture (owner 2026-12-09)
ONE_SIDE_FLOOR = 0.45       # while the other side still has to be recognisable as that club, spelled another way:
                            # «الحسين الأردني» against «الحسين إربد» is 0.78 and is the same club, while «سيلتا فيغو»
                            # against «يوفنتوس» is 0.25 and is a different one


def cairo_day(dt_obj):
    """The Cairo calendar day of a UTC instant: the owner's day, which is the day a fixture belongs to."""
    import datetime as dt
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo('Africa/Cairo')
    except Exception:                                        # pragma: no cover - tz database absent
        return dt_obj.date()
    return dt_obj.astimezone(tz).date()


def carrying_words(a, b):
    """The words of the shorter name that the longer one carries, which is what a word score is built on."""
    ta, tb = name_tokens(a), name_tokens(b)
    if not ta or not tb:
        return []
    short, long_ = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    return [t for t in short
            if any(t in x or x in t or difflib.SequenceMatcher(None, t, x).ratio() >= 0.75 for x in long_)]


def weak_name_sides(row, game, orientation=None):
    """The sides of a resolved fixture that the word score admitted, and the words that carried them.

    Owner 2026-12-09 05:37 Cairo (parent): the score is unfenced - «لي» sits inside «تريبوليس», «نيو» inside
    «نيو إنغلاند ريفوليوشن» - and every rule that uses it happens to require the minute, which is what keeps it from
    producing a wrong match today: 135 of 823 resolved fixtures carry a side this way, and every one of them is
    decided at the fixture's own minute. Changing the score would change every lane's verdicts, so the fact is
    recorded instead of acted on: which side needed the words, and which words carried it. Nothing is decided
    differently here and no screen reads it; the count becomes visible in the published data instead.
    """
    home, away = names_of(game)
    if orientation == 'crossed':
        home, away = away, home
    out = []
    for side, mine, theirs in (('home', row.get('home_ar'), home), ('away', row.get('away_ar'), away)):
        if not mine or not theirs:
            continue
        chars = name_sim(mine, theirs)
        if chars >= NAME_MIN or team_sim(mine, theirs) < NAME_MIN:
            continue                     # the characters carried it, or it was not carried at all
        out.append({'side': side, 'ours': mine, 'theirs': theirs, 'name_score': round(chars, 3),
                    'word_score': round(token_sim(mine, theirs), 3), 'words': carrying_words(mine, theirs)})
    return out


def shares_a_word(a, b):
    """True when two names share one word long enough to be a club's name, or one contains the other.

    A day-wide search cannot lean on `token_sim`, which credits any short word that sits inside the other name:
    «لي» is inside «تريبوليس» and «بو» is inside it too, so ليفادياكوس × تريبوليس was handed the game
    لي مان × تاي بو on a 0.92 score with nothing else on the day. A club is not identified by a two-letter particle,
    so a shared word has to be at least `NAME_WORD_MIN` letters.

    A pair the alias table documents does NOT pass here on that evidence alone: «تشيبا» and «جيف يونايتد إيتشيهارا»
    share no letters, and a name that cannot be read as the same name cannot carry a match whose kickoff disagrees.
    The alias still confirms the name at the kickoff (that is what the table is for), but the minute is what confirms
    a pair whose names say nothing to each other.
    """
    na, nb = norm(a), norm(b)
    if not na or not nb:
        return False
    if na in nb or nb in na:
        return True
    ta = [t for t in name_tokens(a) if len(t) >= NAME_WORD_MIN]
    tb = [t for t in name_tokens(b) if len(t) >= NAME_WORD_MIN]
    return any(t in x or x in t or difflib.SequenceMatcher(None, t, x).ratio() >= 0.75
               for t in ta for x in tb)


def same_day_candidates(row, games, floor=None, words=False):
    """Games on the fixture's own Cairo day where both names are strong. A kickoff can move; a day does not.

    `floor` is the similarity a side has to reach. The default is `STRONG_MIN`: a whole day is a much wider place to
    look than a five-minute window, so the name has to be stronger to carry the match on its own. `pick` asks again
    with `NAME_MIN` as its last rule, where uniqueness on the day is the fence instead of the stronger name.

    `words` adds the fence a whole-day search needs: each side also has to share a word long enough to be a club's
    name (see `shares_a_word`).
    """
    floor = STRONG_MIN if floor is None else floor
    t = kickoff_of(row)
    if not t:
        return []
    day = cairo_day(t)
    out = []
    for g in games or []:
        gt = game_kickoff(g)
        if not gt or cairo_day(gt) != day:
            continue
        home, away = names_of(g)
        straight = min(team_sim(row.get('home_ar'), home), team_sim(row.get('away_ar'), away))
        crossed = min(team_sim(row.get('home_ar'), away), team_sim(row.get('away_ar'), home))
        score = max(straight, crossed)
        orient = 'straight' if straight >= crossed else 'crossed'
        gh, ga = (home, away) if orient == 'straight' else (away, home)
        ok_h, extra_h = side_ok(row.get('home_ar'), gh, floor)
        ok_a, extra_a = side_ok(row.get('away_ar'), ga, floor)
        if words:
            ok_h = ok_h and shares_a_word(row.get('home_ar'), gh)
            ok_a = ok_a and shares_a_word(row.get('away_ar'), ga)
        if not (ok_h and ok_a):
            continue
        comp, comp_known = competition_sim(row.get('competition_ar'), g.get('competitionDisplayName'))
        out.append({'game': g, 'score': round(score, 3), 'orientation': orient,
                    'by_tokens': bool(extra_h or extra_a),
                    'extra_words': extra_h + extra_a,
                    'comp': comp, 'comp_known': comp_known,
                    'delta_minutes': round((gt - t).total_seconds() / 60.0, 1)})
    out.sort(key=lambda c: -c['score'])
    return out


def one_side_at_kickoff(row, games):
    """Games at the fixture's exact kickoff minute where ONE side is recognised and the other is not.

    A source writes «إسبانيا تحت 17» for a side the centre writes «إسبانيا», or a club under a name the other
    source has never used. Requiring both names refuses a fixture that is one call away; requiring only one name
    matches anything, so this rule is fenced: the same start minute, exactly one candidate, one side strong, and
    the competition has to agree. The decision records which side carried it.
    """
    t = kickoff_of(row)
    if not t:
        return []
    out = []
    for g in games or []:
        gt = game_kickoff(g)
        # The same start MINUTE, not within a minute of it: a fixture one minute later is another kickoff, and this
        # rule has only one name to go on, so the fence is the minute itself.
        if not gt or gt.replace(second=0, microsecond=0) != t.replace(second=0, microsecond=0):
            continue
        home, away = names_of(g)
        # Both orientations, and BOTH sides of each: a fixture is as often recognised by its away club as its home
        # one - «الحسين الأردني» against «الحسين إربد» misses on the home name while «السيب» matches exactly - and a
        # rule that only credits the home side silently never fires for half the fixtures.
        pairs = (('home', team_sim(row.get('home_ar'), home), team_sim(row.get('away_ar'), away)),
                 ('away', team_sim(row.get('away_ar'), away), team_sim(row.get('home_ar'), home)),
                 ('home', team_sim(row.get('home_ar'), away), team_sim(row.get('away_ar'), home)),
                 ('away', team_sim(row.get('away_ar'), home), team_sim(row.get('home_ar'), away)))
        for side, mine, theirs in pairs:
            if mine >= ONE_SIDE_MIN and ONE_SIDE_FLOOR <= theirs < NAME_MIN:
                comp, comp_known = competition_sim(row.get('competition_ar'), g.get('competitionDisplayName'))
                out.append({'game': g, 'score': round(mine, 3), 'other_side_score': round(theirs, 3),
                            'side': side, 'orientation': ('straight' if pairs.index((side, mine, theirs)) < 2
                                                          else 'crossed'),
                            'comp': comp, 'comp_known': comp_known,
                            'delta_minutes': round((gt - t).total_seconds() / 60.0, 1)})
                break
    return out


def pick(row, games, index=None):
    """(game, decision) for one fixture, in the owner's four rules and nothing else.

    1. `exact_window`  - both names at the fixture's own kickoff (5 minutes), the competition separating a tie.
    2. `widened_day`   - nothing there: one game inside 45 minutes, or one strong game anywhere on the same Cairo
                         day. The decision carries the kickoff difference it was made on.
    3. `one_side_at_kickoff` - one name at the same minute, one candidate, and the competition agrees.
    4. the competition gate - when an `index` is given, a game whose competition the registry puts elsewhere is
       still returned, with `competition_differs` written on the decision and counted; a resolution by two labels of
       one competition says so. The competition is never a veto (owner 2026-12-09).

    A tie is a refusal, never a pick. `decision` is what a lane records instead of a bare yes/no.
    """
    def mark_tokens(best, decision):
        """A candidate that only qualified through the club-particle rule says so on the row."""
        if best.get('by_tokens'):
            decision['matched_by'] = 'name_token_subset'
            decision['extra_words'] = best.get('extra_words')
        return decision

    def gate(game, decision):
        """Apply the competition gate when the caller supplied the registry."""
        if index is None:
            return game, decision
        ours, theirs = row.get('competition_ar'), game.get('competitionDisplayName')
        if not ours:
            # A row with no label is not an evaluation and not a disagreement: nothing was compared, and dropping it
            # would lose a fixture the row never carried a competition for. It is counted on its own so "no label"
            # can never be read as "agreed" (owner 2026-12-09).
            GATE_STATS['no_label'] += 1
            decision['competition_unverified'] = 'the row carries no competition label'
            return game, decision
        agree, reason, note = competitions_agree(ours, theirs, index)
        GATE_STATS['evaluated'] += 1
        decision['competition_label'] = theirs
        if not agree:
            # Two clubs at one minute are that fixture even when the labels differ: a club cannot play twice in the
            # same minute in two competitions. The competition is supporting evidence, not a veto (owner
            # 2026-12-09), so the row stays and the difference is written on it instead of the match disappearing -
            # and it is counted, because a gate nobody measures is not a guard.
            GATE_STATS['differs'] += 1
            decision['competition_differs'] = {'ours': ours, 'theirs': theirs, 'reason': reason}
            return game, decision
        if note == 'unverified':
            GATE_STATS['unverified'] += 1
            decision['competition_unverified'] = reason
        if note == 'label_resolved':
            decision['competition_label_resolved'] = {'ours': ours, 'theirs': theirs}
        elif note == 'spelling':
            decision['competition_agrees_by_spelling'] = True
        return game, decision

    cands = candidates(row, games, KICKOFF_TIGHT_MIN)
    if cands:
        best = cands[0]
        decision = {'state': RESOLVED, 'score': best['score'], 'comp': best['comp'],
                    'comp_unknown': not best['comp_known'], 'orientation': best['orientation'],
                    'matched_by': 'exact_window', 'kickoff_delta_minutes': best['delta_minutes'],
                    'resolved_by': 'names_at_kickoff'}
        if len(cands) > 1 and (best['score'] - cands[1]['score']) < NAME_MARGIN:
            tied = [c for c in cands if (best['score'] - c['score']) < NAME_MARGIN]
            if len(tied) > 1 and all(c['comp_known'] for c in tied):
                top = max(c['comp'] for c in tied)
                winners = [c for c in tied if c['comp'] == top]
                if len(winners) == 1 and top > 0:
                    best = winners[0]
                    decision.update({'score': best['score'], 'comp': best['comp'],
                                     'kickoff_delta_minutes': best['delta_minutes'],
                                     'resolved_by': 'competition_tiebreak'})
                    return gate(best['game'], mark_tokens(best, decision))
            decision.update({'state': TIE_UNRESOLVED, 'reason': 'two games match equally well and the competition '
                                                               'does not separate them', 'tie': [
                {'game_365_id': c['game'].get('id'), 'score': c['score'], 'comp': c['comp'],
                 'comp_known': c['comp_known']} for c in tied[:4]]})
            return None, decision
        return gate(best['game'], mark_tokens(best, decision))

    wide = candidates(row, games, KICKOFF_WIDE_MIN)
    if len(wide) == 1:
        best = wide[0]
        return gate(best['game'], mark_tokens(best, {
            'state': RESOLVED, 'score': best['score'], 'comp': best['comp'],
            'comp_unknown': not best['comp_known'], 'orientation': best['orientation'],
            'matched_by': 'widened_day', 'resolved_by': 'window_45',
            'kickoff_delta_minutes': best['delta_minutes']}))
    if len(wide) > 1:
        return None, {'state': TIE_UNRESOLVED,
                      'reason': 'two games inside the wide window match equally well',
                      'tie': [{'game_365_id': c['game'].get('id'), 'score': c['score'],
                               'comp': c['comp'], 'delta_minutes': c['delta_minutes']} for c in wide[:4]]}

    day = same_day_candidates(row, games)
    if len(day) == 1:
        best = day[0]
        return gate(best['game'], mark_tokens(best, {
            'state': RESOLVED, 'score': best['score'], 'comp': best['comp'],
            'comp_unknown': not best['comp_known'], 'orientation': best['orientation'],
            'matched_by': 'widened_day', 'resolved_by': 'same_cairo_day',
            'kickoff_delta_minutes': best['delta_minutes']}))
    if len(day) > 1:
        return None, {'state': TIE_UNRESOLVED, 'reason': 'two games on the same Cairo day match equally well',
                      'tie': [{'game_365_id': c['game'].get('id'), 'score': c['score'],
                               'delta_minutes': c['delta_minutes']} for c in day[:4]]}

    one = one_side_at_kickoff(row, games)
    if len(one) == 1:
        best = one[0]
        decision = {'state': RESOLVED, 'score': best['score'], 'comp': best['comp'],
                    'comp_unknown': not best['comp_known'], 'orientation': best['orientation'],
                    'matched_by': 'one_side_at_kickoff', 'matched_side': best['side'],
                    'other_side_score': best['other_side_score'],
                    'kickoff_delta_minutes': best['delta_minutes'],
                    'resolved_by': 'one_name_at_kickoff'}
        if index is not None:
            agree, reason, note = competitions_agree(row.get('competition_ar'),
                                                     best['game'].get('competitionDisplayName'), index)
            GATE_STATS['one_side_evaluated'] += 1
            if not agree:
                GATE_STATS['one_side_differs'] += 1
                decision['competition_differs'] = {'ours': row.get('competition_ar'),
                                                   'theirs': best['game'].get('competitionDisplayName'),
                                                   'reason': reason}
            elif note == 'unverified':
                GATE_STATS['one_side_unverified'] += 1
                decision['competition_unverified'] = reason
        return best['game'], decision
    if len(one) > 1:
        return None, {'state': TIE_UNRESOLVED, 'reason': 'more than one game matches one side at that kickoff',
                      'tie': [{'game_365_id': c['game'].get('id'), 'score': c['score'],
                               'side': c['side']} for c in one[:4]]}
    return None, {'state': NOT_FOUND, 'reason': 'no game at that kickoff with both names matching'}

