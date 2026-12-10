"""Why a fixture is unmapped: the name, the kickoff, or the source not carrying it.

Owner 2026-12-09 02:10 Cairo (parent): "no game at that kickoff with both names matching" is one sentence over three
different worlds with three different owners. A club written another way is an alias the matcher can learn. Two
clubs that exist at another hour is a kickoff problem, and it is nobody's naming defect. A competition the source
does not carry is not a defect at all, and it must stop being re-investigated every month.

Two things are not used here, on purpose:
  - an Arabic name similarity threshold as the proof of identity. Measured on the live cases it does not separate
    them: قرطاجنة/كارتاخينا, which are the same club, score 0.38, while وي/بوليس, which are not, score 0.57. A
    threshold that low would attach a sheet to the wrong fixture.
  - the team ids. The centre carries ys ids and the day listing carries 365 competitor ids, and the crosswalk
    between them is thin: 6 of the 63 unmapped fixtures have both clubs in it, and none of those pairs is in the
    day's listing.

So a name is called a variant only when the pair was verified against the listing and written down in
lineup_alias_evidence.json with the source's own names and kickoff. Everything else keeps the best candidate it
saw and says it is unclassified, because that is what it is.
"""
import datetime as dt
import difflib
import json
import os
import re
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold

_DIAC = re.compile('[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640]')
_MAP = str.maketrans({'أ': 'ا', 'إ': 'ا', 'آ': 'ا', 'ٱ': 'ا', 'ى': 'ي', 'ئ': 'ي', 'ؤ': 'و', 'ة': 'ه'})
_KEEP = re.compile('[^\\w\u0621-\u064a]+')

BOTH_NAMES = 0.70       # a name score high enough to look at, never enough on its own to call it the same club
NEAR_KICKOFF = 30       # minutes
EVIDENCE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'lineup_alias_evidence.json')


def norm(name):
    name =ar .fold (name ,form =None ,marks =ar .MARKS_WIDE ,letters =ar .LETTERS_WASLA ,lower =False ,keep ='all')
    name =re .sub (r'[^\w\u0621-\u064a]+',' ',name )
    words =[w for w in name .split ()if w ]
    return ' '.join (w [2 :]if w .startswith ('ال')and len (w )>3 else w for w in words )


def key(home, away):
    return norm(home) + '|' + norm(away)


def load_aliases(path=EVIDENCE):
    """The verified pairs, keyed the way a fixture row is keyed."""
    try:
        with open(path, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}
    out = {}
    for p in doc.get('pairs') or []:
        if p.get('home_ar') and p.get('away_ar') and p.get('source_home_ar') and p.get('source_away_ar'):
            out[key(p['home_ar'], p['away_ar'])] = p
    return out


def same_competition(a, b):
    """One competition under two spellings, without letting a generic tail match anything.

    Owner 2026-12-09 02:10 Cairo (parent): a wrong "the source does not cover it" closes a real defect, so the names
    are compared folded and not as exact strings - the centre writes الدوري النمساوي where the listing writes
    الدوري النمساوي الممتاز. But folding alone is not enough: درجة أولى appears in every first division, and a plain
    containment test called the Iraqi first division covered because a listing row said "درجة أولى". A league is
    named by its first word (دوري / كأس / تصفيات), so that word has to agree before the rest may extend it.
    """
    ca, cb = norm(a), norm(b)
    if not ca or not cb:
        return False
    if ca == cb:
        return True
    wa, wb = ca.split(), cb.split()
    if wa[0] != wb[0]:
        return False
    short, long_ = (ca, cb) if len(ca) <= len(cb) else (cb, ca)
    return short in long_ and len(short) >= 0.5 * len(long_)


def _when(iso):
    if not iso:
        return None
    try:
        return dt.datetime.fromisoformat(str(iso).replace('Z', '+00:00'))
    except ValueError:
        return None


def _delta_minutes(ours, theirs):
    a, b = _when(ours), _when(theirs)
    if not a or not b:
        return None
    return int(round((b - a).total_seconds() / 60.0))


def _names(game):
    return (((game.get('homeCompetitor') or {}).get('name') or ''),
            ((game.get('awayCompetitor') or {}).get('name') or ''))


def source_pair(game):
    """The source's own two names for a game, in the order the listing gives them.

    Public because the resolver looks a verified pair up by exactly these two names, and it must read them the same
    way the classifier does. One reader for one fact.
    """
    return _names(game)


def _best(row, games):
    best = None
    for g in games:
        sh, sa = _names(g)
        for x, y in ((sh, sa), (sa, sh)):  # a listing may carry the fixture the other way round
            score = min(difflib.SequenceMatcher(None, norm(row.get('home_ar')), norm(x)).ratio(),
                        difflib.SequenceMatcher(None, norm(row.get('away_ar')), norm(y)).ratio())
            if best is None or score > best[0]:
                best = (score, x, y, g)
    return best


def classify(row, games, aliases=None, tolerance=NEAR_KICKOFF, listing_read=True):
    """One unmapped row, against the same day listing the resolver refused.

    An empty listing is not the same fact as a listing that answered with nothing. The builder
    sets `days[day] = []` when the fetch for that day failed, and this function then published
    `source_does_not_cover` - "the day listing is empty, so it carries no game of any kind" - a claim about the
    source made from a request that never came back. `listing_read` is False for exactly that case, and the row
    says `listing_not_read` instead: we do not know, and it is still fixable by reading. A verified pair is still a
    verified pair (the alias needs no listing), so it is read first.
    """
    games = games or []
    aliases = aliases if aliases is not None else load_aliases()
    verdict = aliases.get(key(row.get('home_ar'), row.get('away_ar')))
    if verdict:
        delta = _delta_minutes(row.get('kickoff_utc'), verdict.get('source_kickoff_utc'))
        out = {'source_home_ar': verdict['source_home_ar'], 'source_away_ar': verdict['source_away_ar'],
               'source_kickoff_utc': verdict.get('source_kickoff_utc'), 'kickoff_delta_minutes': delta,
               'coverage_evidence': 'the pair was verified against the day listing on %s'
                                    % (verdict.get('verified_at') or 'an earlier run')}
        out['coverage'] = 'name_variant' if delta is not None and abs(delta) <= tolerance else 'kickoff_disagrees'
        return out
    if not listing_read:
        return {'coverage': 'listing_not_read',
                'coverage_evidence': 'the day listing was not read this cycle, so an empty list says nothing about '
                                     'what the source carries'}
    best = _best(row, games)
    if best is None:
        return {'coverage': 'source_does_not_cover',
                'coverage_evidence': 'the day listing is empty, so it carries no game of any kind'}
    score, x, y, g = best
    delta = _delta_minutes(row.get('kickoff_utc'), g.get('startTime'))
    out = {'source_home_ar': x, 'source_away_ar': y, 'source_kickoff_utc': g.get('startTime'),
           'kickoff_delta_minutes': delta, 'name_score': round(score, 2)}
    if score >= BOTH_NAMES:
        out['coverage'] = 'name_variant' if delta is not None and abs(delta) <= tolerance else 'kickoff_disagrees'
        out['coverage_evidence'] = 'both names score %.2f in the day listing' % score
        return out
    comp = row.get('competition_ar')
    same = [g2 for g2 in games if same_competition(comp, g2.get('competitionDisplayName'))]
    if not same:
        # Owner 2026-12-09 (parent 07:32): the nearest game the comparison saw plays in ANOTHER competition, so its
        # names, its name score and its kickoff are not this fixture's evidence. Publishing them put «أندورا × ريال
        # مايوركا» beside «الحدود × مصافي الجنوب» and «شتوتجارت × ليل» beside «الشطرة × مصافي الشمال», which invites
        # the next reader to compare two club names from two different competitions and call the difference a naming
        # problem. The verdict is the only thing this row can honestly carry.
        return {'coverage': 'source_does_not_cover',
                'coverage_evidence': ('no game from %s among the %d in the day listing; the nearest game was in '
                                      'another competition, so its names and its hour are not recorded on this row'
                                      % (comp, len(games)))}
    out['coverage'] = 'unclassified'
    out['coverage_evidence'] = ('closest game scores %.2f on both names; %s is in the listing %d time(s) that day, '
                                'so the competition is covered and this is not a coverage gap'
                                % (score, comp, len(same)))
    return out
