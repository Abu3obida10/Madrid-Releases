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
"""
import difflib
import json
import os
import re
import unicodedata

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
    """A club name is read as words first and characters second: «كيرات» against «كايرات ألماتي» is the same club."""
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


def competition_of(label, index):
    """(competition id, reason). A label that names no competition, or more than one, is not evidence."""
    if not label:
        return None, 'no competition label on this side'
    ids = index.get(norm(label)) or set()
    if not ids:
        return None, 'the registry carries no competition for %r' % (label,)
    if len(ids) > 1:
        return None, 'the label %r names %d competitions: %s' % (label, len(ids), ', '.join(sorted(ids)))
    return sorted(ids)[0], None


def competitions_agree(ours, theirs, index):
    """(agree, reason, note) where note is 'id', 'label_resolved' or 'spelling'.

    Agreement is by competition id, never by the label text: `LaLiga` and `LaLiga EA Sports` are one competition
    and the registry says so, while two labels it puts in different competitions are a refusal - two clubs in one
    day in two competitions is the wrong match (owner 2026-12-09).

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
    return False, (ea or eb or 'neither label names a competition'), None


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


def names_of(game):
    return ((game.get('homeCompetitor') or {}).get('name') or '',
            (game.get('awayCompetitor') or {}).get('name') or '')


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
        if score < NAME_MIN:
            continue
        comp, comp_known = competition_sim(row.get('competition_ar'), g.get('competitionDisplayName'))
        out.append({'game': g, 'score': round(score, 3),
                    'orientation': 'straight' if straight >= crossed else 'crossed',
                    'comp': comp, 'comp_known': comp_known,
                    'delta_minutes': round((gt - t).total_seconds() / 60.0, 1)})
    out.sort(key=lambda c: -c['score'])
    return out


def pick(row, games):
    """(game, decision) for one fixture. `decision` is what a lane records instead of a bare yes/no.

    The tight window decides first. Only a fixture with nothing in it, and exactly one strong game in the wide
    window, is matched on a widened one - and that decision carries the kickoff difference it was made on.
    """
    cands = candidates(row, games, KICKOFF_TIGHT_MIN)
    if not cands:
        wide = candidates(row, games, KICKOFF_WIDE_MIN)
        if len(wide) == 1:
            best = wide[0]
            return best['game'], {'state': RESOLVED, 'score': best['score'], 'comp': best['comp'],
                                  'comp_unknown': not best['comp_known'], 'orientation': best['orientation'],
                                  'matched_by': 'widened_window',
                                  'kickoff_delta_minutes': best['delta_minutes'],
                                  'resolved_by': 'names_at_kickoff'}
        if len(wide) > 1:
            return None, {'state': TIE_UNRESOLVED,
                          'reason': 'two games inside the wide window match equally well',
                          'tie': [{'game_365_id': c['game'].get('id'), 'score': c['score'],
                                   'comp': c['comp'], 'delta_minutes': c['delta_minutes']} for c in wide[:4]]}
        return None, {'state': NOT_FOUND, 'reason': 'no game at that kickoff with both names matching'}
    if not cands:
        return None, {'state': NOT_FOUND, 'reason': 'no game at that kickoff with both names matching'}
    best = cands[0]
    decision = {'state': RESOLVED, 'score': best['score'], 'comp': best['comp'],
                'comp_unknown': not best['comp_known'], 'orientation': best['orientation'],
                'matched_by': 'tight_window', 'kickoff_delta_minutes': best['delta_minutes'],
                'resolved_by': 'names_at_kickoff'}
    if len(cands) > 1 and (best['score'] - cands[1]['score']) < NAME_MARGIN:
        # The names do not separate them, so the competition does - and only when it separates exactly one. A
        # competition nobody could compare (comp_known False) is not evidence either way.
        tied = [c for c in cands if (best['score'] - c['score']) < NAME_MARGIN]
        if len(tied) > 1 and all(c['comp_known'] for c in tied):
            top = max(c['comp'] for c in tied)
            winners = [c for c in tied if c['comp'] == top]
            if len(winners) == 1 and top > 0:
                best = winners[0]
                decision.update({'score': best['score'], 'comp': best['comp'],
                                 'matched_by': 'tight_window',
                                 'kickoff_delta_minutes': best['delta_minutes'],
                                 'resolved_by': 'competition_tiebreak'})
                return best['game'], decision
        decision.update({'state': TIE_UNRESOLVED, 'reason': 'two games match equally well and the competition does '
                                                           'not separate them', 'tie': [
            {'game_365_id': c['game'].get('id'), 'score': c['score'], 'comp': c['comp'],
             'comp_known': c['comp_known']} for c in tied[:4]]})
        return None, decision
    return best['game'], decision
