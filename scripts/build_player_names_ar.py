#!/usr/bin/env python3
"""player_names_ar.json: the Latin player names the feed prints -> the Arabic name 365scores prints.

Why this file: match_center.json carries 239 distinct Latin player names (Patrik Schick, Raphinha,
Josué Dorrio ...) beside 368 Arabic ones, because the scorer sources are mixed. The app can only
render one language on the scorers line, so it needs one map.

How a name is resolved, and why nothing is invented:
  * 220 of the 239 names already carry a 365scores athlete id inside the photo URL the feed
    publishes (imagecache.365scores.com/.../Athletes/<id>). That id is asked for directly at
    365scores' athletes endpoint, and the name that comes back is the name 365 prints for that
    same athlete. No transliteration, no search, no guessing.
  * a name whose athlete id 365 answers in Latin (it does for 35 English lower-league players) is
    NOT resolved: 365 has no Arabic name for him, so there is nothing to copy.
  * a name with no athlete id at all is searched by name at 365scores, and the answer is accepted
    only when exactly one athlete 365 prints in Arabic sits at the same club the row names. Two
    candidates at that club, or none, or a row with no club, stays unresolved: 365's search returns
    several athletes for one Latin name ("Mamadou Koné" returns three), and picking one would be a
    guess. The club is the tie, never the spelling.
  * the same rule covers the Latin names in competition_scorers.json for the competitions whose rows
    are still Latin (الدوري الأوروبي, دوري المؤتمر الأوروبي, كأس الكونفدرالية, كأس السوبر الأفريقي,
    كأس الرابطة الإنجليزية). Those rows carry no athlete id, so they are searched, not looked up by id.

Usage: build_player_names_ar.py [--write]
Env: FEED_URL overrides the feed the names are read from.
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import unicodedata
import difflib

import carry_mark  # a carried name says which file it came from and how old its read is
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold
from net_url import quote_url  # a url that carries text is quoted before it reaches the network
from write_attempt import nonnull, record_refusal, write_attempt  # the one attempt record every guard writes

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'player_names_ar.json')
# 2026-12-10 (parent): a warning that only reaches stdout reaches nobody - the CI log needs a token to read, and a
# failure nobody can read is close to one that never happened. This file carries the two numbers on every run.
HEALTH = os.path.join(ROOT, 'health', 'player_names_ar.json')
FEED = os.environ.get('FEED_URL') or 'https://madrid-live.mostafahassan1582000.workers.dev/match_center.json'
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'
P = 'appTypeId=5&langId=27&timezoneName=Egypt&userCountryId=63'
ATHLETES = 'https://webws.365scores.com/web/athletes/?' + P + '&athletes=%s'
SEARCH = 'https://webws.365scores.com/web/search/?' + P + '&query=%s'
SCORERS = os.path.join(ROOT, 'competition_scorers.json')
AR = re.compile(r'[\u0600-\u06FF]')


def get_json(url, tries=3):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(quote_url(url), headers={'User-Agent': UA, 'Accept-Language': 'ar',
                                                       'Accept': 'application/json'})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode('utf-8', 'replace'))
        except Exception as e:
            last = e
            time.sleep(2 + 2 * i)
    raise last


def feed_names():
    """(latin name -> {photo urls, clubs}) from the published feed."""
    try:
        mc = get_json(FEED)
        src = 'worker'
    except Exception:
        mc = json.load(open(os.path.join(ROOT, 'match_center.json'), encoding='utf-8'))
        src = 'repo copy'
    latin = {}
    arabic = set()
    for m in mc.get('matches') or []:
        sc = m.get('scorers') or {}
        for side in ('home', 'away'):
            for s in (sc.get(side) or []):
                p = (s.get('player') or '').strip()
                if not p:
                    continue
                if AR.search(p):
                    arabic.add(p)
                    continue
                rec = latin.setdefault(p, {'photo': [], 'clubs': set()})
                if s.get('photo') and s['photo'] not in rec['photo']:
                    rec['photo'].append(s['photo'])
                rec['clubs'].add(m.get('home_ar') if side == 'home' else m.get('away_ar'))
    return latin, arabic, src, (mc.get('updated_at') or '')


def athlete_id(rec):
    for u in rec['photo']:
        m = re.search(r'Athletes/(\d+)', u)
        if m:
            return m.group(1)
    return None


def norm_ar(s):
    """The fold, and the article is left alone: this table holds names where ال is part of the name.

    `strip_after=r'^(ال)'` runs after the letters are folded, and أ/إ/آ all fold to ا, so every name beginning with
    أل, إل or آل lost its first two letters - 116 of the 4007 Arabic strings this table reads on the 2026-12-10
    file: `ألبرتو موليرو` -> `برتوموليرو`, `أليكس روبرتسون` -> `يكسروبرتسون`. A key that drops the front of a name
    merges two different people.

    Stripping the plain-alef article instead was tried and is still wrong: 47 of those strings start with ال, and
    they are both kinds - `البرازيل` and `الأهلي` carry the article, `البيرتو مورينو`, `الفارو فرناندز` and
    `الكس مكارثي` carry it as the first syllable of a name, and it also split `أليكس` from `اليكس`, two spellings
    of one player. No string rule separates those, so the fold does not touch the article at all: two spellings of
    one name still meet, and no name loses a letter.
    """
    # measured 2026-12-10: 116 of 4007 Arabic names lost their first segment while this strip
    # ran, because أ/إ/آ all fold to ا first. It is not coming back. No text rule separates
    # البرازيل (article) from البيرتو مورينو (first name).
    return ar.fold(s or '', marks=ar.MARKS_WIDE, letters=ar.LETTERS_WIDE)


def club_ok(a, b):
    """Two Arabic club names for the same club: equal, one a prefix of the other, or a close spelling.

    A prefix only counts from five letters, so ميلان never swallows إنتر ميلان. Two names that pass
    are only ever accepted when exactly one athlete passes, so a near miss turns into unresolved, not
    into a wrong name."""
    if not a or not b:
        return False
    if a == b:
        return True
    if len(a) >= 5 and len(b) >= 5 and (b.startswith(a) or a.startswith(b)):
        return True
    return difflib.SequenceMatcher(None, a, b).ratio() >= 0.8


def cup_names():
    """Latin player names in competition_scorers.json for competitions whose rows are still Latin."""
    try:
        d = json.load(open(SCORERS, encoding='utf-8'))
    except Exception:
        return {}
    out = {}
    for name, c in (d.get('competitions') or {}).items():
        if c.get('names_ar') or c.get('status') != 'ok':
            continue
        for key in ('scorers', 'assists'):
            for r in (c.get(key) or []):
                p = (r.get('player_en') or '').strip()
                if not p or AR.search(p):
                    continue
                out.setdefault(p, set())
                if r.get('team_ar'):
                    out[p].add(r['team_ar'])
    return out


def search_one(name, clubs):
    """(entry, None) when exactly one Arabic-named athlete at one of these clubs answers, else (None, reason)."""
    try:
        d = get_json(SEARCH % urllib.parse.quote(name))
    except Exception as e:
        return None, 'the 365 name search failed (%r)' % (e,)
    ath = d.get('athletes') or []
    want = [norm_ar(c) for c in clubs if c]
    hits = [a for a in ath if AR.search(a.get('name') or '')
            and any(club_ok(norm_ar(a.get('clubName')), w) for w in want)]
    if len(hits) == 1:
        a = hits[0]
        return {'ar': ' '.join((a.get('name') or '').split()),
                'source': '365scores',
                'source_url': SEARCH % urllib.parse.quote(name),
                'athlete_id': str(a.get('id')),
                'club_ar': a.get('clubName'),
                'nationality_ar': a.get('nationalityName'),
                'resolved_by': 'name search, tied to the club the row names'}, None
    if len(hits) > 1:
        return None, ('365 returns %d Arabic-named athletes at a club this close to the row\'s - '
                      'no way to tell which one' % len(hits))
    if not want:
        return None, 'the row carries no club, so a name search hit cannot be tied to it'
    if not [a for a in ath if any(club_ok(norm_ar(a.get('clubName')), w) for w in want)]:
        return None, 'no 365 athlete at this club carries this name'
    return None, '365 prints this player in Latin, so it has no Arabic name to copy'

FRESH_DROP_TOLERANCE = 5


def fresh_drop_warning(fresh, prev_fresh, carried):
    """Say so when this run derived materially fewer names for itself than the previous run did.

    The total guard below compares the whole file, and carry_forward keeps the total from ever shrinking, so on
    its own it can no longer fire on a source that has gone quiet or started returning junk: the carried entries
    would hold the file up indefinitely. This is the check that sees that. It warns rather than refuses, because
    a real source outage should not stop the hourly job - but it has to be visible in the run output and in
    counts, not absorbed.
    """
    if not isinstance(prev_fresh, int):
        return None
    drop = prev_fresh - fresh
    if drop <= FRESH_DROP_TOLERANCE:
        return None
    return ('WARNING: this build derived %d names for itself, the previous run derived %d (%d fewer). The '
            'published total is held up by %d carried entries, so a source that has started failing or '
            'returning junk would be hidden behind them. Check the sources before trusting this file.'
            % (fresh, prev_fresh, drop, carried))


# 2026-12-10: this builder already refused to write a total smaller than the published one. That guard was read
# off a file whose shape it never checked, and at 13:25:49Z the published table was replaced by another writer's
# skeleton, {"rows": [], "built": "player_names_ar.json"} - a document with no `names` key at all. This builder
# then read "0 names published", the comparison passed, and its 13:26:30 run wrote a table with 0 names over one
# that had held 3921. A count is only a floor when the file it was read from is the file this builder writes, so
# the shape is checked first. The drop allowance is stated here rather than implied: 0 means any drop refuses.
NAME_DROP_TOLERANCE = 0

# 2026-12-10 (parent): a reference that is empty is not a reference. At 13:36Z this builder read a published file
# with 0 names, the comparison passed, and it wrote 4 names over a table that held 3921 - the guard reported
# "no drop" while it was blind. A count is a floor only when the document holding it is a real table, so a
# reference with no names, or with fewer than this table has ever legitimately held, stops the write instead of
# being compared against. 100 is far under the 3921 this file has carried and far over any skeleton.
NAME_REFERENCE_FLOOR = 100


def reference_from_main(path):
    """The published table as origin/main has it: (doc, None), or (None, why it could not be read).

    The file in the working tree is not the published file. On 2026-12-10 this builder compared against a
    checkout that had been wiped 53 seconds before its own run, so the floor it read was zero. main is the only
    copy that says what was published.
    """
    rel = os.path.relpath(path, ROOT).replace(os.sep, '/')
    try:
        out = subprocess.run(['git', '-C', ROOT, 'show', 'origin/main:%s' % rel],
                             capture_output=True, text=True, timeout=60)
    except Exception as exc:
        return None, 'git could not be run (%s)' % exc
    if out.returncode != 0:
        return None, 'origin/main carries no readable %s (%s)' % (rel, (out.stderr or '').strip()[:120])
    try:
        return json.loads(out.stdout), None
    except Exception as exc:
        return None, 'the copy on origin/main is not JSON (%s)' % exc


def refusal(names, published, base=None):
    """Why this build must not write over `published`, or None when it may.

    Four refusals, and each one prints the numbers it refused on:
      * the reference carries no names, or fewer than NAME_REFERENCE_FLOOR, so it is not a published table and
        there is nothing to compare against - the write stops and says the reference itself is not normal;
      * the published file is not this builder's document - no `block`, or no `names` map - so its count is not a
        floor and writing over it would replace whatever it actually is with this build's result;
      * this build resolves nothing while the published file carries names;
      * the total drops by more than NAME_DROP_TOLERANCE.
    """
    if published is None:
        return None
    if not isinstance(published, dict) or published.get('block') != 'player_names_ar' \
            or not isinstance(published.get('names'), dict):
        block = published.get('block') if isinstance(published, dict) else type(published).__name__
        keys = sorted(published)[:8] if isinstance(published, dict) else []
        return ('the published file is not this builder\'s document: block=%r, keys=%s. Its names cannot be '
                'counted, so a comparison against it proves nothing' % (block, keys))
    before = len(published['names'])
    where = base or 'the published file'
    if before == 0:
        return ('the reference itself is not normal: %s carries a document with 0 names. There is nothing to '
                'compare against, so this build does not write' % where)
    if before < NAME_REFERENCE_FLOOR:
        return ('the reference itself is not normal: %s carries %d names, under the %d this table has held. '
                'A comparison against it proves nothing, so this build does not write'
                % (where, before, NAME_REFERENCE_FLOOR))
    if not names and before:
        return 'this build resolves 0 names and the published file carries %d' % before
    if len(names) < before - NAME_DROP_TOLERANCE:
        return ('this build resolves %d names, the published file carries %d (NAME_DROP_TOLERANCE %d)'
                % (len(names), before, NAME_DROP_TOLERANCE))
    return None


def carry_forward(names, prev, prev_updated_at=None):
    """Keep entries this build cannot re-derive.

    Since 2026-12-07 the published file also carries names sourced from the lineups lane: two 365 game calls
    per fixture (langId=1 and langId=27), joined on athlete id. This builder reads match_center and the scorer
    file, so it never sees those names. Without this, the next hourly run would write a smaller file, the guard
    below would refuse, and the job would fail - taking the competition-tables step with it. The guard stays
    armed: it compares the total against the published file, so a build that genuinely loses a name still
    refuses.
    """
    out = dict(names)
    carried = 0
    for n, v in (prev or {}).items():
        if n not in out and isinstance(v, dict) and v.get('ar'):
            # Owner 2026-12-09 (parent): `v.get('ar')` is not proof the name still holds - it only says an older
            # build found one. The entry now says which file it came from and when that file was written, so the
            # age of a carried name is measurable instead of a boolean nobody counts.
            out[n] = carry_mark.mark(dict(v), 'player_names_ar.json',
                                     v.get('read_at') or prev_updated_at,
                                     'read' if v.get('read_at') else 'file_write')
            carried += 1
    return out, carried


def write_guarded(doc, names, path, fresh=0, carried=0, unresolved=0, feed_updated=None):
    """Write doc to path, or refuse and say what would have been written and what was kept.

    2026-12-10: the refusal lived inline in main() as two lines that printed one sentence, and the run that wiped
    the table was a run that never reached them. It is a function so a test can put a skeleton file in front of it
    and see the refusal, the numbers, and the file left exactly as it was.
    """
    published = None
    if os.path.exists(path):
        try:
            published = json.load(open(path, encoding='utf-8'))
        except Exception as exc:
            print('REFUSING to write: the published file could not be read (%s)' % exc)
            print('  would have written: %d names (%d fresh, %d carried), %d unresolved'
                  % (len(names), fresh, carried, unresolved))
            print('  kept: the published file as it is')
            # nothing can be recorded on a file that could not be parsed, and inventing a count would be worse than
            # the silence this replaces
            return 1
        main_doc, main_why = reference_from_main(path)
        base = 'origin/main'
        if main_doc is not None:
            published = main_doc
        else:
            base = 'the published file in this checkout (%s)' % main_why
        print('reference: %s, %d name(s)' % (base, len(published.get('names') or {})
                                             if isinstance(published, dict) else 0))
        why = refusal(names, published, base)
        if why:
            print('REFUSING to write: %s' % why)
            print('  would have written: %d names (%d fresh, %d carried), %d unresolved, feed %s'
                  % (len(names), fresh, carried, unresolved, feed_updated))
            kept = published.get('names') if isinstance(published, dict) else None
            print('  kept: the published file as it is, %d name(s)'
                  % (len(kept) if isinstance(kept, dict) else 0))
            # 2026-12-11 (parent): the refusal goes on player_names_ar.json, so a table frozen by this guard reads
            # as frozen instead of as one nobody has rebuilt.
            record_refusal(path, doc, nonnull(published), nonnull(doc), why=why)
            return 1
    write_attempt(doc, nonnull(doc), False)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)
    print('written', path)
    return 0


def write_health(warning, names, fresh, carried, unresolved, published, feed_updated, why=None, path=None):
    """Write health/player_names_ar.json: what this run would publish, and what the published file holds.

    Owner 2026-12-10 (parent): `fresh_drop_warning` stays a warning and not a refusal, because a real source outage
    should not stop the hourly job - that decision is above it and it is unchanged. But the warning has to be
    readable from the repository, with both numbers: the run that derives three names for itself while the
    published file carries thousands looks exactly like a healthy run in every count the file itself prints, so
    the comparison is what says otherwise. Written on every run, ok or warn, so its age is measurable.
    """
    pub = published if isinstance(published, dict) else None
    kept = len(pub.get('names') or {}) if isinstance(pub, dict) else 0
    doc = {
        'at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'block': 'player_names_ar',
        'state': 'refused' if why else ('warn' if warning else 'ok'),
        'warning': warning,
        'refused': why,
        'would_write': {'names': len(names), 'fresh': fresh, 'carried': carried, 'unresolved': unresolved},
        'published': {'names': kept,
                      'shape': ('player_names_ar' if pub is not None and pub.get('block') == 'player_names_ar'
                                and isinstance(pub.get('names'), dict) else
                                ('missing' if pub is None else 'not this builder\'s document'))},
        'fresh_drop_tolerance': FRESH_DROP_TOLERANCE,
        'name_drop_tolerance': NAME_DROP_TOLERANCE,
        'feed_updated_at': feed_updated,
    }
    target = path or HEALTH
    try:
        os.makedirs(os.path.dirname(target), exist_ok=True)
        tmp = target + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
        os.replace(tmp, target)
    except Exception as exc:
        print('health not written: %s' % exc)
        return None
    return doc


def main():
    write = '--write' in sys.argv
    latin, arabic, src, feed_updated = feed_names()
    ids = {n: athlete_id(r) for n, r in latin.items()}
    with_id = {n: i for n, i in ids.items() if i}
    names = {}
    batch = 25
    items = list(with_id.items())
    for i in range(0, len(items), batch):
        chunk = items[i:i + batch]
        try:
            d = get_json(ATHLETES % ','.join(v for _, v in chunk))
        except Exception as e:
            print('batch %d failed: %r' % (i, e))
            time.sleep(3)
            continue
        got = {str(a.get('id')): a for a in (d.get('athletes') or [])}
        for name, aid in chunk:
            a = got.get(aid)
            if not a:
                continue
            ar = (a.get('name') or '').strip()
            if not ar or not AR.search(ar):
                continue  # 365 prints this athlete in Latin: nothing Arabic to copy
            names[name] = {
                'ar': ar,
                'source': '365scores',
                'source_url': ATHLETES % aid,
                'athlete_id': aid,
                'nationality_ar': a.get('nationalityName'),
                # Owner 2026-12-09 (parent): when this name was read. A carried name keeps the time it was read
                # rather than the time it was copied, so "how old is what the screen shows" is answerable.
                'read_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
            }
        time.sleep(1)

    # the Latin names in the competitions whose scorer rows are still Latin carry no athlete id, so they
    # are searched by name; a name already in the published file is reused rather than searched again
    prev = {}
    prev_updated_at = None
    if os.path.exists(OUT):
        try:
            _prev_doc = json.load(open(OUT, encoding='utf-8'))
            prev = _prev_doc.get('names') or {}
            prev_updated_at = _prev_doc.get('updated_at')
        except Exception:
            prev = {}
    extra = {n: v for n, v in cup_names().items() if n not in latin}
    searched = 0
    extra_unresolved = []
    for n in sorted(extra):
        if n in names:
            continue
        if n in prev:
            names[n] = prev[n]
            continue
        entry, reason = search_one(n, sorted(extra[n]))
        searched += 1
        if entry:
            names[n] = entry
        else:
            extra_unresolved.append({'name': n, 'reason': reason, 'clubs': sorted(extra[n])})
        time.sleep(0.25)

    fresh_names = set(names)
    fresh = len(fresh_names)
    names, carried = carry_forward(names, prev, prev_updated_at)
    # a key that appears for the first time must be read in that cycle: a carried key that was never in the previous
    # file is a key nobody read, which is the one case the carry is not allowed to cover
    _new_keys = set(names) - set(prev)
    new_keys = len(_new_keys)
    fresh_required = len(_new_keys - fresh_names)

    prev_fresh = None
    try:
        prev_fresh = (json.load(open(OUT, encoding='utf-8')).get('counts') or {}).get('resolved_fresh')
        prev_fresh = int(prev_fresh) if prev_fresh is not None else None
    except Exception:
        prev_fresh = None
    warning = fresh_drop_warning(fresh, prev_fresh, carried)
    if warning:
        print(warning)

    unresolved = []
    for n in sorted(latin):
        if n in names:
            continue
        if ids.get(n):
            reason = '365 has this athlete but prints his name in Latin, so it has no Arabic name to copy'
        else:
            reason = 'the feed carries no athlete id for this name (photo from another source or none)'
        unresolved.append({'name': n, 'reason': reason, 'clubs': sorted(latin[n]['clubs'])})
    unresolved.extend(extra_unresolved)

    doc = {
        'schema': 1,
        'block': 'player_names_ar',
        'updated_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'feed_updated_at': feed_updated,
        'feed_source': src,
        'note': ('Key is the Latin player name exactly as match_center.json prints it (or as '
                 'competition_scorers.json prints it for the competitions whose scorer rows are still Latin). '
                 'Value is the Arabic name 365scores prints for that athlete, with the URL it came from. '
                 'Nothing is transliterated and no name is guessed: an id is asked for directly where the row '
                 'carries one, and a name search is accepted only when exactly one Arabic-named athlete sits at '
                 'the club the row names. Everything else is listed in unresolved with its reason and never '
                 'mapped.'),
        'counts': {
            'latin_names': len(latin),
            'latin_names_in_scorer_file': len(extra),
            'resolved': len(names),
            'resolved_fresh': fresh,
            'resolved_fresh_previous': prev_fresh,
            'fresh_drop_tolerance': FRESH_DROP_TOLERANCE,
            'carried_from_previous': carried,
            'resolved_from_feed': sum(1 for n in names if n in latin),
            'resolved_from_scorer_file': sum(1 for n in names if n in extra),
            'unresolved': len(unresolved),
            'unresolved_from_scorer_file': len(extra_unresolved),
            'sources_used': 1,
            'names_with_a_365_id': len(with_id),
            'name_searches_this_run': searched,
        },
        'sources': {'365scores': 'https://webws.365scores.com/web/athletes/?' + P + '&athletes=<id>'},
        'names': names,
        'unresolved': unresolved,
        'carried_no_read': carry_mark.no_read_block(names),
        'fresh_required': {'new_keys': new_keys, 'new_keys_not_read_fresh': fresh_required,
                           'reason': ('a key that appears for the first time is read in that cycle, never carried: '
                                      '%d new key(s) this run, %d of them carried instead of read'
                                      % (new_keys, fresh_required))},
        'carried_note': ('the two counters that answer the question are counts.resolved_fresh and '
                         'counts.carried_from_previous: a name is either read this cycle or copied from the '
                         'previous file, and only the first kind has a read behind it'),
    }
    print('latin %d (+%d in the scorer file) | resolved %d (%d fresh, %d carried) | unresolved %d | with id %d | searched %d | feed %s' % (
        len(latin), len(extra), len(names), fresh, carried, len(unresolved), len(with_id), searched, feed_updated))
    if not write:
        print('report only (pass --write to publish)')
        return 0
    published_doc = None
    if os.path.exists(OUT):
        try:
            published_doc = json.load(open(OUT, encoding='utf-8'))
        except Exception:
            published_doc = None
    write_health(warning, names, fresh, carried, len(unresolved), published_doc, feed_updated,
                 why=refusal(names, published_doc) if published_doc is not None else None)
    return write_guarded(doc, names, OUT, fresh=fresh, carried=carried,
                         unresolved=len(unresolved), feed_updated=feed_updated)


if __name__ == '__main__':
    sys.exit(main())
