#!/usr/bin/env python3
"""Build match_stats.json: per-match team stats, two-source verified (FotMob + YSscores).

Why this file exists
--------------------
The old stats cycle ran on a sandbox cron as `madrid-bot` and died with the outage on
2026-12-04T23:34:48Z; nothing rebuilt match_stats.json for a day, so every fixture on the
2026-12-05 matchday stayed state=not_started with no stats and the details page had nothing
to draw. This builder runs inside GitHub Actions (.github/workflows/refresh-stats.yml) so it
cannot die with a machine.

The contract it must not break
------------------------------
screen-details/StatsReader.kt reads matches[].stats as a LIST of row objects and draws a row
only when it has key, home and away; anything else and it draws no stats at all. So:
  * every row carries key, label_ar, home, away, and the sources that back it;
  * pass_accuracy also carries pass_accuracy_int and xg carries xg_num, both {home, away}
    numbers, because the app never parses "81%" for the bar length (StatsReader.PLAIN);
  * the 18 keys are the ones DetailsText.STAT_LABELS names - no new keys invented here.

Rules carried over from the lane that wrote the file before (parent, 2026-12-04/05)
----------------------------------------------------------------------------------
  * Two sources or it says so. status is verified (both sources carry the same number),
    single-source (one source only) or conflict (they disagree: home/away keep the FotMob
    value, disagreement is true, and both values stay in sources[]).
  * Never derived. A stat neither source publishes has no row. A real 0 from a source stays 0.
  * Two sources, per field (2026-12-10). A row whose match id is unproved keeps its numbers under
    `stats_unverified`; the fields both sources carry the same value for are served in `stats` with
    `stats_source: two_sources`, and `stats_fields_present` lists what the row really serves. A withheld
    field is absent from `stats` - never null and never 0, because the screen prints a 0 as a measurement.
  * A finished match is read once and kept: the file already holds its stats, so a run only
    spends fetches on fixtures that still need them.
  * No key, no paid tier: both pages are public HTML.
"""
import datetime
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

from live_identity import match_id_of_row

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from match_identity import app_stats_key  # noqa: E402
import lineup_index_merge  # noqa: E402  this run's row changes onto match_stats.json at the write
from net_url import quote_url  # a url that carries text is quoted before it reaches the network
import publish_guard  # noqa: E402  the one predicate for "a page the owner's rule forbids", shared with the gate
import strip_banned_residue  # noqa: E402  2026-12-13 (owner): a placeholder row does not name the host it lost
import published_state  # noqa: E402  the one state dictionary (docs/state-contract.md): the three axes, §S4

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get('REPO_ROOT') or os.path.dirname(HERE)
CACHE = os.environ.get('STATS_CACHE') or os.path.join(ROOT, '.stats_cache')
UA = 'Mozilla/5.0 (compatible; MadridTV-personal-app; +personal use)'
N_PER_RUN = int(os.environ.get('N_STATS', '18'))
# a finished fixture with an id and no numbers is a backlog, not a live refresh.
# It shared the 18 reads a cycle that live rows and corrections also spend from, so 53 finished rows with an id sat
# on `not_read` inside the window and moved at best three at a time - a state that says "waiting" on a row nothing
# was moving. Finished backlog gets its own budget: 60 reads a run, 78 in total, about six minutes at the 4s gap
# inside the lane's 20-minute timeout, so the queue clears in one run instead of three.
FINISHED_BACKLOG_PER_RUN = int(os.environ.get('N_STATS_FINISHED', '60'))
# a page this lane already read and got nothing from - no stats block, or a
# fetch that failed - answers the same way on the next run, and the queue is oldest-kickoff-first, so those
# rows held the head of the 60-read budget and the fixtures that had just finished waited behind them (44
# candidates for 60 reads today, 79 when the 35 still to play finish). A row is retried when its own
# retry_after_utc passes, at rank 3 on a budget of its own.
NO_STATS_RETRY_HOURS = int(os.environ.get('N_STATS_NO_STATS_RETRY_HOURS', '6'))
NO_STATS_RETRIES_PER_RUN = int(os.environ.get('N_STATS_NO_STATS_RETRIES', '6'))
# 2026-12-12 (parent): the read window was 3 days and the centre keeps 12, so a finished match that fell behind
# the backlog budget left the window unread and stayed a gap on screen - five of them on 2026-12-07, all older
# than the window. The window now spans the centre, and match_stats_gap.py (baseline 0) is the guard that
# catches any row that slips again: extending the window does not make the gap impossible, it makes it visible.
WINDOW_PAST_DAYS = 12
# this cache existed and never worked. STATS_CACHE pointed at the runner's temp
# directory, which is thrown away with the runner, so every run started cold and paid for all 18 pages. The
# workflow now points it inside the workspace and restores it with actions/cache, the way the club profile
# does, and the run prints what the cache actually saved.
STATS_TTL = int(os.environ.get('STATS_CACHE_TTL') or 3600)
# a run may be handed a cache path it fills and reuses across calls. A build that re-reads every page from the
# network cannot finish inside one call, and a call that is cut off loses the work: with a path, each call adds
# the pages that are missing and the last call finds them all on disk and reads nothing.
def cache_path_from_argv(argv):
    """The path given after --fetch-cache, or None when the run was not given one."""
    for i, a in enumerate(argv):
        if a == '--fetch-cache':
            return argv[i + 1] if i + 1 < len(argv) else ''
        if a.startswith('--fetch-cache='):
            return a.split('=', 1)[1]
    return None


CACHE_ARG = cache_path_from_argv(sys.argv[1:])
if CACHE_ARG is not None:
    if not CACHE_ARG:
        raise SystemExit('--fetch-cache needs a path')
    CACHE = CACHE_ARG
# a page already in the file is served whatever its age: the point of the path is that the work carries over
# between calls. The plain run keeps its ttl and keeps fetching - the cache is a way to run the build, not a
# way to publish, so it is never the default.
CACHE_NO_EXPIRY = CACHE_ARG is not None
FETCH_STATS = {'hit': 0, 'miss': 0, 'fetch': 0}
SPACING = float(os.environ.get('STATS_SPACING', '4'))
NOW_DT = datetime.datetime.now(datetime.timezone.utc)

# a match's phase is not the source's word alone. The served file had a row
# 44 hours past kickoff published live because the source left status empty, and a fixture a month in the
# future published finished. The clock settles what the source cannot: a kickoff in the future is never
# finished, and a kickoff more than three hours past is never live. Inside that window the source's word
# stands, and a source with no word leaves the row live, because the match may still be on.
PHASE_WINDOW = datetime.timedelta(hours=3)


def parse_kickoff(value):
    try:
        return datetime.datetime.strptime(str(value), '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=datetime.timezone.utc)
    except Exception:
        return None


def phase_state(status, kickoff_utc, now_dt, has_values=True):
    if not has_values:
        return 'ys_only'
    st = (status or '').strip().lower()
    ko = parse_kickoff(kickoff_utc)
    if ko is not None:
        if ko > now_dt:
            return 'not_started'
        if ko <= now_dt - PHASE_WINDOW:
            return 'finished'
    if st in ('finished', 'ft'):
        return 'finished'
    if st in ('live', 'ht'):
        return st
    return 'live'


def move_state(entry, old, new):
    """Set a row's state and record what it was, so a row that moved is identifiable.

    Owner 2026-12-09 (parent 04:40): this file keeps no per-row state history. The only record of
    the previous state is the row itself at the start of the build (old), so a row whose state
    changes carries state_was and state_since_utc and a consumer can tell a row that moved from
    one that always said this. Without it, not_read 49 -> 35 would be a number nobody could audit.
    """
    was = str((old or {}).get('state') or '')
    if was and was != new:
        entry['state_was'] = was
        entry['state_since_utc'] = NOW
    entry['state'] = new


def say_why_there_is_no_id(entry, old, attempt):
    """A row with no match id says which of two things is true: nobody asked, or the source was asked and had none.

    Owner 2026-12-12 (parent): the public word for this row was one token, `no_source_id`, and it covered both. The
    two send a reader to different places - one is a gap of ours, the other is a limit of the source - and a counter
    that adds them answers neither question. Measured on the served file at 2026-12-12T12:37:07Z: 19 rows with no id,
    15 of them asked on 2026-12-10 and answered `no_team_ids` (data/fotmob_id_fixes.json carries the attempt and its
    time), 4 never attempted at all. The attempt is the record: an entry with a status is an answer, no entry is a
    question nobody asked.
    """
    status = str((attempt or {}).get('status') or '').strip()
    if status:
        move_state(entry, old, 'no_fotmob_id')
        entry['id_absent'] = status
        entry['id_attempted_at_utc'] = (attempt or {}).get('attempted_at_utc')
        return 'no_fotmob_id'
    # 2026-12-13 (owner): the name the centre and published_state.py moved to in diff3. This file was the one
    # writer still emitting the old token - measured on the served match_stats.json: 2 rows on `not_attempted`
    # while the centre and the details index carried none, and a rebuild from here would add more.
    move_state(entry, old, 'never_attempted')
    entry['id_absent'] = 'never_attempted'
    entry.pop('id_attempted_at_utc', None)
    return 'never_attempted'


def move_row_state(row, new):
    """Record a state change on a kept row, outside the read loop.

    Owner 2026-12-09 (parent 05:16): the same rule as move_state, for the rows this file rewrites after
    the loop. Every state change in this file is recorded, or the field is worth nothing.
    """
    was = str(row.get('state') or '')
    if was and was != new:
        row['state_was'] = was
        row['state_since_utc'] = NOW
    row['state'] = new


RETRY_404_MAX = 3


def a_404_gets_another_try(old):
    """Whether a row whose last read was refused with a 404 is owed another attempt.

    Owner 2026-12-19 (parent 20:21 EET): "أعِد قراية صف finished اللي فشل. الفشل مش قرار نهائي - ده محاولة." Measured
    that evening on the served match_stats.json: of the 26 rows saying `http 404`, 23 ids answer 200 today and their
    pages carry the numbers (possession, xG, shots, corners parsed off the saved html), 2 ids are genuinely wrong and
    1 row has no id. A row that failed once had data behind it and was closed forever.

    Three attempts, then `stats_unreadable_after_3` with `last_read_at` and `last_read_url` - a count a reader can see,
    not a status code pretending to be a cause.
    """
    ab = old.get('stats_absent') if isinstance(old.get('stats_absent'), dict) else {}
    reason = str(ab.get('reason') or '') + ' ' + str(old.get('reason') or '')
    if '404' not in reason and 'fotmob_rejected_the_read' not in reason:
        return False
    return int(old.get('read_attempts') or 0) < RETRY_404_MAX


def stats_absence_reason(body, how, ys):
    """Name what was looked for on a page that was fetched and carried no stats.

    Owner 2026-12-09 (parent 04:40): "no stats" is a shrug. This names the nav, the body and
    YSscores, so the row says what was read and what was missing from it.
    """
    txt = body or ''
    nav = ''
    if '"nav"' in txt:
        tail = txt.split('"nav"', 1)[1][:400]
        nav = ('no stats tab in the page nav' if '"stats"' not in tail
               else 'a stats tab is in the nav but the body carries no stats block')
    n = txt.count('"stats"')
    bits = ['page fetched (%s)' % how]
    if nav:
        bits.append(nav)
    bits.append('%d "stats" key(s) in the page body' % n)
    bits.append('no stat values parsed from the body' if n == 0 else 'the stats block parsed to no values')
    bits.append('YSscores carried none' if not ys else 'YSscores carried no stat values')
    return '; '.join(bits)


NOW = NOW_DT.strftime('%Y-%m-%dT%H:%M:%SZ')

# ---- the file's own keys (DetailsText.STAT_LABELS) and where each comes from -----------------
# key -> (arabic label, core, fotmob key, ysscores label)
STATS = {
    'possession':       ('الاستحواذ',                 True,  'BallPossesion',            'الاستحواذ'),
    'shots':            ('التسديدات',                  True,  'total_shots',              'التسديدات'),
    'shots_on_target':  ('التسديد على المرمى',         True,  'ShotsOnTarget',            'التسديد على المرمى'),
    'shots_off_target': ('التسديد بعيداً عن المرمى',   False, 'ShotsOffTarget',           'التسديد بعيداً عن المرمى'),
    'blocked_shots':    ('التسديدات المعترضة',         False, 'blocked_shots',            'التسديدات المعترضة'),
    'xg':               ('الأهداف المتوقعة (xG)',      True,  'expected_goals',           None),
    'corners':          ('الركنيات',                   True,  'corners',                  'الركنيات'),
    'fouls':            ('الأخطاء',                    True,  'fouls',                    'الأخطاء'),
    'offsides':         ('التسللات',                   True,  'Offsides',                 'التسللات'),
    'yellow_cards':     ('البطاقات الصفراء',           True,  'yellow_cards',             'البطاقات الصفراء'),
    'red_cards':        ('البطاقات الحمراء',           False, 'red_cards',                'البطاقات الحمراء'),
    'passes':           ('التمريرات',                  True,  'passes',                   'التمريرات'),
    'accurate_passes':  ('التمريرات الدقيقة',          False, 'accurate_passes',          'التمريرات الدقيقة'),
    'pass_accuracy':    ('دقة التمرير',                True,  None,                       'دقة التمرير'),
    'tackles':          ('التدخلات',                   True,  'matchstats.headers.tackles', 'التدخلات'),
    'interceptions':    ('قطع الكرات',                 True,  'interceptions',            'قطع الكرات'),
    'clearances':       ('الإبعادات',                  True,  'clearances',               'الإبعادات'),
    'keeper_saves':     ('تصديات الحارس',              False, 'keeper_saves',             'تصديات الحارس'),
}
FOTMOB_TO_KEY = {v[2]: k for k, v in STATS.items() if v[2]}
YS_TO_KEY = {v[3]: k for k, v in STATS.items() if v[3]}

NUM = re.compile(r'-?\d+(?:\.\d+)?')

# 2026-12-08 (parent 02:42 EET): a numeric id can belong to another provider's id space. Four fixtures carried a
# 365scores gameId in fotmob_match_id and each one served another match's numbers (4818346, 4818347, 4818353,
# 4906201 - the pages were Antwerp v Mechelen and Pescara v Mantova). The id's SHAPE cannot separate the two
# spaces: both print seven digits and the ranges overlap (measured 2026-12-08 over the 251 finished fixtures that
# carry rows: FotMob ids 3.4M-6.2M, the four 365scores ids 4.8M-4.9M, inside it). So the shape is only a cheap
# filter, and the gate that decides is the page's own team ids against the ids the fixture is keyed by.
# 2026-12-08 05:33 EET: 8 digits was too tight and would have withdrawn six rows that are fine. FotMob match ids
# run to ten digits - 1000022888 is Maniema Union v Singida Black Stars, 1000024121 is Al-Shahaniya v Al-Gharafa -
# so the ceiling is a garbage filter only (non-numeric, absurd length), never a verdict.
ID_MIN_DIGITS, ID_MAX_DIGITS = 4, 12
# 2026-12-08 05:30 EET: a FotMob page carries many team logos (4881765 carried ten, 22 occurrences), so scraping
# every teamlogo/<id>.png built a set that could never equal a fixture's two ids - and it withdrew a row that was
# fine by luck of the ids it happened to pick. The page's own schema.org SportsEvent block names the two teams,
# their ids and the date, so that is what this reads. A page without the block says nothing, and a check that says
# nothing withdraws nothing.
SPORTS_EVENT = re.compile(r'"@type":"SportsEvent".{0,8000}', re.S)


def id_shape_ok(mid):
    """Could this string be a FotMob match id at all? Cheap filter, never the identity check."""
    s = str(mid or '')
    return s.isdigit() and ID_MIN_DIGITS <= len(s) <= ID_MAX_DIGITS


def id_unusable_shape(mid):
    """True when the id cannot be a FotMob match id at all, so there is no page to compare it with.

    A row in this state is counted unchecked and keeps what it has: the shape says nothing about identity, and a
    row that cannot be checked is not a row that is wrong. Only the page withdraws a row.
    """
    return bool(mid) and not id_shape_ok(mid)


def page_identity(body):
    """What the page says it is: the two teams (name and id) and the date, from its schema.org SportsEvent block.

    Empty dict when the page does not say: the caller then compares nothing rather than guessing.
    """
    if not body:
        return {}
    m = SPORTS_EVENT.search(body)
    if not m:
        return {}
    seg = m.group(0)

    def side(name):
        t = re.search(r'"%s":\{"@context":"https://schema.org","@type":"SportsTeam","name":"(.*?)"'
                      r'.*?"logo":"[^"]*teamlogo/(\d+)\.png"' % name, seg, re.S)
        return (t.group(1), t.group(2)) if t else (None, None)

    h, hi = side('homeTeam')
    a, ai = side('awayTeam')
    d = re.search(r'"startDate":"(\d{4}-\d{2}-\d{2})', seg)
    return {'home_name': h, 'away_name': a, 'home_id': hi, 'away_id': ai,
            'date': d.group(1) if d else None}


def page_team_ids(body):
    """The two team ids of the match this page is, or an empty set when the page does not say."""
    pi = page_identity(body)
    ids = {pi.get('home_id'), pi.get('away_id')} - {None, ''}
    return ids if len(ids) == 2 else set()


def page_vs_fixture_reason(mid, pi, entry):
    """One sentence, the same shape the recorded file uses: what the page is, what the fixture is."""
    ids = '/'.join(sorted([pi.get('home_id') or '', pi.get('away_id') or '']))
    return ('the page at fotmob.com/match/%s is %s v %s on %s (team ids %s); the fixture %s v %s is keyed by %s'
            % (mid, pi.get('home_name'), pi.get('away_name'), pi.get('date'), ids,
               entry.get('home_name_ar'), entry.get('away_name_ar'),
               '/'.join(sorted(fixture_team_ids(entry)))))


def fixture_team_ids(row):
    """The team ids the fixture is keyed by (ys:<id>|ys:<id>). Empty set = the key carries none."""
    return set(re.findall(r'ys:(\d+)', str((row or {}).get('match_key') or '')))


# the age marker the centre prints on a youth fixture (team_display_names derives it from the competition). The
# club is the bare name; the marker belongs to the fixture, so a name join reads past it on both sides.
_AGE_SUFFIX = re.compile(r'\s*تحت\s*[0-9٠-٩]+\s*$')


def _bare_for_join(name):
    """A team name with the age marker off the end, for joining a stats row to a centre row."""
    return _AGE_SUFFIX.sub('', str(name or '')).strip()


def id_verdict(page_ids, fixture_ids):
    """What the page's team ids say about this fixture.

    verified    both sides are the same pair of teams: the page is this fixture.
    partial     one side matches: the same fixture with one team id disagreeing upstream. Seven rows from
                2026-11-30 (U17 World Cup) look like this - the page is the right match, the key carries an
                older id for one team. Served and flagged, never silently dropped.
    contradicted  no side matches: the page is another match, so a source states an identity this row does not have.
                The four 365scores ids all landed here, and the check is what keeps them off the wire. 2026-12-12
                (parent): this state was called `unverified`, which reads as "nobody has checked" - the opposite of
                what it says, since two sets that share nothing is the loudest disagreement the check can produce.
                Measured on the served file at 12:37:07Z: 0 of 396 rows carried it, so the rename moves no wire value
                today and stops the word lying the first time it fires.
    unknown     nothing to compare (no page ids, or a key with no team ids).
    """
    p, f = set(page_ids or ()), set(fixture_ids or ())
    if not p or not f:
        return 'unknown'
    if p == f:
        return 'verified'
    if p & f:
        return 'partial'
    return 'contradicted'


def load_identity(path=None):
    """data/fotmob_identity.json: the page-vs-key result for rows read before this gate existed."""
    path = path or os.path.join(ROOT, 'data', 'fotmob_identity.json')
    try:
        with open(path, encoding='utf-8') as fh:
            doc = json.load(fh)
        return doc if isinstance(doc, dict) else {}
    except FileNotFoundError:
        return {}
    except Exception as e:
        print('WARN fotmob_identity.json unreadable (%s): only the live check applies this run' % e)
        return {}


# 2026-12-08 (parent 02:47 EET): the withdrawn list is what exempts a build from the no-shrink guard, so the list
# itself needs a limit. A handful of rows taken off the wire for a wrong id is a repair; more than this in one build
# is a data incident and a person looks at it before it publishes, not a build that quietly withdrew 200 rows.
WITHDRAW_CEILING = 10


def withdraw_ceiling_ok(withdrawn_rows, ceiling=WITHDRAW_CEILING):
    """A build may withdraw a handful of rows for a wrong id; past the ceiling it is an incident, not a repair."""
    return withdrawn_rows <= ceiling


def guard_allows(before_ids, after_ids, before_stats, after_stats, withdrawn_stats,
                 prev_row_count, row_count, orphan_count, withdrawn_ids=0,
                 orphan_ids=0, orphan_stats=0, scope_ids=0, scope_stats=0, scope_count=0):
    """A field that covers fewer rows after a run means this build dropped something: publish nothing.

    A row withdrawn for a wrong id is an accounted drop, not a lost one: it counts towards what the file
    carried, so withdrawing four rows with numbers does not read as the build losing four rows. The same holds for
    an id withdrawn because no page exists at that number, and for numbers taken out of the confirmed count
    because the id behind them was never checked: both are accounted drops, named in counts.

    Pipeline parent 2026-12-11: a row moved to `orphans[]` is an accounted drop on all three counts, not on the row
    count alone. It left because match_channels - this file's key space - no longer carries its key, it travels whole
    with its id and its stats, and the orphan record carries the reason. Counting that move on the row test only left
    the id and the stats tests refusing forever over a loss that had not happened: one fact, measured the same way on
    all three counts. What the file carried is what it still serves, plus what it withdrew, plus what it moved.
    """
    return not (after_ids + withdrawn_ids + orphan_ids + scope_ids < before_ids
                or after_stats + withdrawn_stats + orphan_stats + scope_stats < before_stats
                or row_count < prev_row_count - orphan_count - scope_count)


def apply_identity(kept, ident):
    """Tag every row with what is known about its id, and mark the rows whose page is another match.

    A row whose page is another match keeps its place in `kept` (so it is carried forward and re-checked next
    run) but carries state id_unverified and no stats: the caller keeps it off the wire.
    """
    unv = (ident or {}).get('unverified') or {}
    stale = (ident or {}).get('stale_team_id') or {}
    unchk = (ident or {}).get('unchecked') or {}
    noids = (ident or {}).get('no_fixture_ids') or {}
    ver = set((ident or {}).get('verified') or ())
    n = {'verified': 0, 'stale_team_id': 0, 'unverified': 0, 'unchecked': 0, 'no_fixture_ids': 0, 'not_checked': 0}
    for k, m in kept.items():
        if m.get('state') == 'id_unverified':
            m.setdefault('id_check', 'contradicted')
            n['unverified'] += 1
            continue
        if k in unv:
            e = unv.get(k) or {}
            move_row_state(m, 'id_unverified')
            m['id_check'] = 'contradicted'
            m['id_unverified_reason'] = e.get('reason') or 'the page is another match'
            m.pop('stats', None)
            n['unverified'] += 1
            continue
        if k in stale:
            # not "unverified": the page is this fixture and its numbers are this fixture's. What is stale is one
            # team id on the key, and the field says so, so nobody reads this state as a doubt about the numbers.
            m['id_check'] = 'stale_team_id'
            m['id_check_note'] = (stale[k] or {}).get('reason') or ''
            n['stale_team_id'] += 1
        elif k in unchk:
            m['id_check'] = 'unchecked'
            m['id_check_note'] = (unchk[k] if isinstance(unchk[k], str) else (unchk[k] or {}).get('reason') or '')
            n['unchecked'] += 1
        elif k in noids:
            m['id_check'] = 'no_fixture_ids'
            m['id_check_note'] = (noids[k] if isinstance(noids[k], str) else (noids[k] or {}).get('reason') or '')
            n['no_fixture_ids'] += 1
        elif k in ver:
            # only a row whose page was actually compared is called verified: a row that never reached the check
            # says so, because "no mark" and "checked and fine" are different claims.
            m['id_check'] = 'verified'
            n['verified'] += 1
        else:
            n['not_checked'] += 1
    print('ID_CHECK verified %(verified)d | stale_team_id %(stale_team_id)d | unverified %(unverified)d | unchecked %(unchecked)d'
          ' | no_fixture_ids %(no_fixture_ids)d | not_checked %(not_checked)d' % n)
    return n


# ------------------------------------------------------------------ fetching
def fetch(url):
    req = urllib.request.Request(quote_url(url), headers={'User-Agent': UA, 'Accept-Language': 'ar,en;q=0.8'})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            return r.read().decode('utf-8', 'replace'), None
    except urllib.error.HTTPError as e:
        # Owner 2026-12-19 (parent 20:05 EET): "http 404 كود HTTP، مش سبب." Measured that evening with the ids the
        # parent named: https://www.fotmob.com/match/5996772 answers 200 and carries matchId=5996772, while
        # https://www.fotmob.com/api/matchDetails?matchId=5996772 answers 404 with an empty body - and so does
        # /api/matches?date=... for every id, which is the whole old path being gone, not a bad id. The new
        # /api/data/matchDetails answers 403 to a plain request. So the reason names the url and what the status
        # says about it, instead of handing a reader a status code and calling it a cause.
        if e.code in (403, 429):
            print('BLOCKED %s %s' % (e.code, url))
            return None, 'fotmob_blocked_the_read: http %s on %s' % (e.code, url)
        if e.code == 404:
            return None, ('fotmob_rejected_the_read: http 404 on %s - the id can be right and the path gone, so this '
                          'is the reader, not the fixture' % url)
        return None, 'fotmob_http_%s: %s' % (e.code, url)
    except Exception as e:
        return None, 'err %s' % e


def cached_fetch(url, key, ttl=None):
    """The page (or the copy of it this run may still use), how it was got, and when it was really read.

    A live match passes ttl=0: its numbers move between two runs, so a cached copy would let the row stamp a
    fresh read_at_utc on a page read half an hour ago. Everything else may reuse a page younger than
    STATS_TTL, and the row then carries the cache file's own time as its read time, not this run's clock.
    """
    ttl = STATS_TTL if ttl is None else ttl
    os.makedirs(CACHE, exist_ok=True)
    p = os.path.join(CACHE, key)
    if ttl > 0 and os.path.exists(p) and (CACHE_NO_EXPIRY or (time.time() - os.path.getmtime(p)) < ttl):
        FETCH_STATS['hit'] += 1
        return (open(p, encoding='utf-8').read(), 'cache',
                time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(os.path.getmtime(p))))
    # a read that failed is a fact about the source too, and a fill run that forgets it pays for the same 404 on
    # every call and never reaches the pages behind it. The failure is kept beside the page and answered from
    # there while the fill run lasts; a page that later answers deletes the note.
    if CACHE_NO_EXPIRY and os.path.exists(p + '.miss'):
        FETCH_STATS['hit'] += 1
        return (None, open(p + '.miss', encoding='utf-8').read().strip() or 'miss',
                time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(os.path.getmtime(p + '.miss'))))
    FETCH_STATS['miss'] = FETCH_STATS.get('miss', 0) + 1
    body, err = fetch(url)
    if body:
        open(p, 'w', encoding='utf-8').write(body)
        if os.path.exists(p + '.miss'):
            os.remove(p + '.miss')
    elif CACHE_NO_EXPIRY and err:
        open(p + '.miss', 'w', encoding='utf-8').write(err)
    FETCH_STATS['fetch'] += 1
    # the file's own time, so a fetch and a later hit of that same file report the same read instant
    stamp = os.path.getmtime(p) if body and os.path.exists(p) else time.time()
    return body, err or 'fetch', time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(stamp))


def cache_oldest_hours():
    """How old the oldest page in the cache is, in hours.

    A number that came off a disk instead of a source has to say when it was read, or the run reports a read it
    did not make. Zero when the cache holds nothing.
    """
    try:
        names = os.listdir(CACHE)
    except OSError:
        return 0.0
    ages = []
    for n in names:
        try:
            ages.append(time.time() - os.path.getmtime(os.path.join(CACHE, n)))
        except OSError:
            continue
    return (max(ages) / 3600.0) if ages else 0.0


# ------------------------------------------------------------------ fotmob parse
def _obj_after(src, key):
    i = src.find('"%s":' % key)
    if i < 0:
        return None
    start = i + len('"%s":' % key)
    while start < len(src) and src[start] in ' \n':
        start += 1
    if start >= len(src) or src[start] not in '{[':
        return None
    opener = src[start]
    closer = '}' if opener == '{' else ']'
    depth = 0
    for j in range(start, len(src)):
        if src[j] == opener:
            depth += 1
        elif src[j] == closer:
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(src[start:j + 1])
                except Exception:
                    return None
    return None


def _obj_at(src, needle):
    i = src.find(needle)
    if i < 0:
        return None
    start = src.index('{', i)
    depth = 0
    for j in range(start, len(src)):
        if src[j] == '{':
            depth += 1
        elif src[j] == '}':
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(src[start:j + 1])
                except Exception:
                    return None
    return None


def parse_fotmob(body):
    """{key: (home_raw, away_raw)} for the file's own keys, plus block_found."""
    out = {'values': {}, 'block_found': False}
    stats = _obj_at(body, '"stats":{"Periods"')
    out['block_found'] = stats is not None
    if not stats:
        return out
    allp = ((stats.get('Periods') or {}).get('All') or {})
    for grp in allp.get('stats') or []:
        for row in grp.get('stats') or []:
            if not isinstance(row, dict):
                continue
            fk = row.get('key')
            k = FOTMOB_TO_KEY.get(fk)
            if not k:
                continue
            vals = row.get('stats')
            if not (isinstance(vals, list) and len(vals) == 2):
                continue
            if vals[0] is None and vals[1] is None:
                continue
            if k in out['values']:      # same key can appear in two groups (Top stats + its own)
                continue
            out['values'][k] = (vals[0], vals[1])
    return out


# ------------------------------------------------------------------ ysscores parse
def parse_ys_stats(html):
    """{key: (home_raw, away_raw)} from the ys match page stats block."""
    out = {}
    if 'match-stats-block' not in html:
        return out
    m = re.search(r'team-item team-a">\s*(\d+)\s*%\s*</div>.*?progress-value">([^<]+)</div>.*?team-item team-b">\s*(\d+)\s*%', html, re.S)
    if m:
        out['possession'] = (m.group(1) + ' %', m.group(3) + ' %')
    for sec in re.split(r'match-stats-block', html)[1:]:
        for a, l, b in re.findall(r'<span>\s*([^<]+?)\s*</span>\s*<span class="title">([^<]+)</span>\s*<span>\s*([^<]+?)\s*</span>', sec[:9000]):
            k = YS_TO_KEY.get(l.strip())
            if not k or k in out:
                continue
            out[k] = (a.strip(), b.strip())
    return out


# ------------------------------------------------------------------ values
def num(v):
    """The number a source printed, or None. '34 %' -> 34, '280 (81%)' -> 280, 0 -> 0."""
    if v is None:
        return None
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    if not s:
        return None
    m = NUM.match(s)
    return float(m.group(0)) if m else None


def pretty(v, src=None):
    """What the row carries, in the form the file already uses.

    A number from FotMob stays a number (possession 34), a printed string stays a string
    ("244 (81%)", xG "2.55"), and a YSscores value keeps its own text with the space before a
    percent removed ("59 %" -> "59%", "12" -> 12), which is how the file has always carried
    the ys-only rows.
    """
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return int(v) if float(v).is_integer() else v
    s = str(v).strip()
    if src == 'YSscores':
        s = re.sub(r'\s+%', '%', s)
    if re.fullmatch(r'-?\d+', s):
        return int(s)
    if re.fullmatch(r'-?\d+\.\d+', s):
        return s
    return s


def pct_int(v):
    """'81%' or '280 (81%)' -> 81; '34 %' -> 34. Only for the percent companions.

    A bare number counts only when it can be a percentage at all (0-100): a source that prints
    "81" for a percentage means 81, but nothing turns a count like 244 into a percent.
    """
    if v is None:
        return None
    s = str(v)
    m = re.search(r'(\d+(?:\.\d+)?)\s*%', s)
    if m:
        return int(float(m.group(1)))
    n = num(s)
    if n is not None and 0 <= n <= 100:
        return int(n)
    return None


def key_has_time(match_key):
    """True when the key's second field is a real HH:MM.

    Owner 2026-12-07 (gate): one fixture was keyed `2026-12-05|NA|...` in the centre and `2026-12-08|NA|...` here,
    and the app splits match_key on the pipe, so the row was unusable in both files. A row whose key carries no
    time is not dropped: it goes to orphans[] with its reason and walks back in when the time is announced.

    Owner 2026-12-07 (relayed 03:42): unless match_channels already carries the key. An orphan is a row the match
    list does not know, so an orphan whose key match_channels carries is a contradiction, and stats_guard fails
    on it. A postponed fixture with no announced kickoff has no stats to report, so that row is dropped here; one
    that does carry stats is kept in matches[], because losing numbers is worse than a row the app cannot place.
    """
    parts = str(match_key or '').split('|')
    return len(parts) >= 2 and bool(re.match(r'^\d{1,2}:\d{2}$', parts[1].strip()))


def canon_value(key, v):
    """One type per stat key, whatever the source printed.

    Owner 2026-12-07 (gate): possession was 34 in one row and "59%" in another, shots 10 and "10", fouls 12 and
    "12" - one stat drawn by the app as two different types. A count is an int and xg is a float; a percentage a
    source prints beside a count belongs in home_pct/away_pct, not in the count's own field.
    """
    n = num(v)
    if n is None:
        return None
    if key == 'xg':
        return round(float(n), 2)
    return int(round(n))


def printed_pct(v):
    """The percentage a value printed beside its count, or None. '244 (81%)' -> 81, '59%' -> 59, '34' -> None."""
    m = re.search(r'(\d+(?:\.\d+)?)\s*%', str(v))
    return int(float(m.group(1))) if m else None


def normalise_stat_types(row):
    """Rewrite a row's stat values into one type per key. Returns the number of values whose type changed."""
    changed = 0
    for s in row.get('stats') or []:
        k = s.get('key')
        raw = {side: s.get(side) for side in ('home', 'away')}
        for side in ('home', 'away'):
            before = s.get(side)
            after = canon_value(k, before)
            if type(before) is not type(after) or (isinstance(before, str) and before != str(after)):
                changed += 1
            s[side] = after
        pcts = {side: printed_pct(raw[side]) for side in ('home', 'away')}
        if all(v is not None for v in pcts.values()) and any(pcts[side] != s.get(side) for side in ('home', 'away')):
            s['home_pct'], s['away_pct'] = pcts['home'], pcts['away']
        else:
            s.pop('home_pct', None)
            s.pop('away_pct', None)
    return changed


def build_rows(fot, ys, fm_url, ys_url, read_at):
    # pass_accuracy: FotMob prints it beside accurate passes ("280 (81%)"), YSscores prints it
    # as its own row. Take FotMob's own percentage first, and compare with the ys row when there
    # is one, so the row's status stays honest about how many sources carry it.
    if 'pass_accuracy' not in fot:
        ap = fot.get('accurate_passes')
        if ap is not None:
            h, a = pct_int(ap[0]), pct_int(ap[1])
            if h is not None and a is not None:
                fot = dict(fot)
                fot['pass_accuracy'] = ('%d%%' % h, '%d%%' % a)
    rows = []
    for key, (label, core, _fk, _yl) in STATS.items():
        f = fot.get(key)
        y = ys.get(key)
        if f is None and y is None:
            continue
        sources = []
        if f is not None:
            sources.append({'source': 'FotMob', 'url': fm_url, 'read_at_utc': read_at,
                            'home': pretty(f[0], 'FotMob'), 'away': pretty(f[1], 'FotMob')})
        if y is not None:
            sources.append({'source': 'YSscores', 'url': ys_url, 'read_at_utc': read_at,
                            'home': pretty(y[0], 'YSscores'), 'away': pretty(y[1], 'YSscores')})
        primary = f if f is not None else y
        primary_src = 'FotMob' if f is not None else 'YSscores'
        row = {'key': key, 'label_ar': label, 'core': core}
        if f is not None and y is not None:
            same = (num(f[0]) is not None and num(y[0]) is not None
                    and num(f[0]) == num(y[0]) and num(f[1]) == num(y[1]))
            row['status'] = 'verified' if same else 'conflict'
            if not same:
                row['disagreement'] = True
        else:
            row['status'] = 'single_source'
        row['home'] = pretty(primary[0], primary_src)
        row['away'] = pretty(primary[1], primary_src)
        if key == 'pass_accuracy':
            comp = {}
            for side, raw in (('home', primary[0]), ('away', primary[1])):
                v = pct_int(raw)
                if v is not None:
                    comp[side] = v
            if len(comp) == 2:
                row['pass_accuracy_int'] = comp
                row['home'] = '%d%%' % comp['home']
                row['away'] = '%d%%' % comp['away']
        if key == 'xg':
            comp = {}
            for side, raw in (('home', primary[0]), ('away', primary[1])):
                v = num(raw)
                if v is not None:
                    comp[side] = v
            if len(comp) == 2:
                row['xg_num'] = comp
        row['sources'] = sources
        rows.append(row)
    return rows


# ------------------------------------------------------------------ main
BACKFILL_WINDOW_H = 24


def backfill_eligible(added_at, now_dt, has_stats):
    """Whether a data/stats_backfill.json entry may buy a read right now.

    Two conditions, and no counter: the row still has no stats, and the entry is inside the 24 hours
    that start at its added_at. The window is what keeps the list from becoming an open loop - an
    entry whose read comes back empty would otherwise be retried every cycle for ever, which is the
    same disease this lane was fixed for tonight: a row that says "working on it" that nobody is
    working on. After the window the row carries backfill_gap and stays a gap on screen.
    An entry with no readable added_at is not eligible: the window is the safety, so it fails closed.
    """
    if has_stats:
        return False
    try:
        added = datetime.datetime.strptime(str(added_at), '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=datetime.timezone.utc)
    except Exception:
        return False
    return (now_dt - added) <= datetime.timedelta(hours=BACKFILL_WINDOW_H)


def out_of_window_state(ko_dt, horizon_past, has_stats, state):
    """The state a row carries once the read window has closed on it and no read will ever be spent.

    Owner 2026-12-09 (parent 01:40): a row past the window kept saying `not_read`, which reads as "waiting" on a
    fixture this lane will never read again - the same defect as a guard that counts zero reads as a pass. A state
    that says waiting has to have something that moves it, so this one says the window closed and why. Rows inside
    the window keep `not_read`: those really are waiting for their turn in the queue.
    """
    if has_stats or ko_dt is None or ko_dt >= horizon_past:
        return None
    if state not in (None, '', 'not_read'):
        return None
    return {
        'state': 'outside_read_window',
        'reason': ('kicked off before the %d-day read window this lane reads in, so no fetch is spent on it: it is '
                   'not waiting, it will not be read unless data/stats_backfill.json names it' % WINDOW_PAST_DAYS),
    }


def rewrite_not_played_on_a_future_kickoff(rows, now_dt):
    """A fixture that has not been played cannot carry the state that says it was not played.

    Owner 2026-12-18 (parent 09:11 Cairo). Measured on the served match_stats.json at 07:06:56Z: the row
    2027-01-07|20:00|ys:10260|ys:10261 (Manchester United x Newcastle) carried `not_played` with no stats and a
    reason that pointed back at its own state. The kickoff is a month away, so nothing about it was played or not
    played - the honest state is `not_started`, and the reason is the one that state already owns. The old state is
    kept on the row as `state_was`, never dropped silently. Returns the keys it rewrote.
    """
    rewritten = []
    for m in rows:
        if m.get('state') != 'not_played' or m.get('stats'):
            continue
        try:
            ko = datetime.datetime.strptime(str(m.get('kickoff_utc')), '%Y-%m-%dT%H:%M:%SZ').replace(
                tzinfo=datetime.timezone.utc)
        except Exception:
            continue
        if ko <= now_dt:
            continue
        rewritten.append(str(m.get('match_key')))
        m['state'] = 'not_started'
        m['state_was'] = 'not_played'
        m['stats_absent'] = {'state': 'not_started', 'reason': EMPTY_STATS_REASON['not_started']}
    return rewritten


def finished_without_a_row(shipping_rows, centre_rows):
    """How many finished matches in the centre have no row in this file at all.

    Owner 2026-12-18 (parent 15:07 Cairo). Every counter in this file says why a row that IS here is empty -
    `stats_empty`, `stats_empty_unrecorded`, and the states behind them. None of them can see a row that is not here
    at all, and a missing row is worse than an empty one: an empty row carries its reason, a missing row leaves no
    trace on the screen or in the counters. Measured 2026-12-18T12:59:54Z: 464 finished matches in the centre, 6 of
    them with no row, and nothing that could say so.

    `centre_rows` is passed in so the caller owns the read, and `None` means the centre could not be read - which is
    not zero, it is a measurement that did not happen.
    """
    if centre_rows is None:
        return None
    have = {str(m.get('match_key')) for m in (shipping_rows or [])}
    return len([m for m in centre_rows
                if str(m.get('status')) == 'finished' and str(m.get('match_key')) not in have])


def read_allowed(ko_dt, horizon_past, horizon_future, backfill_ok, has_stats):
    """Whether this run may spend a fetch on the fixture.

    Inside the window: yes. Outside it: only for a fixture whose stats_backfill.json entry is
    eligible right now (backfill_eligible above), so the list can never turn into a rolling re-read
    of old matches.
    """
    if ko_dt is not None and horizon_past <= ko_dt <= horizon_future:
        return True
    return bool(backfill_ok) and not has_stats


def drop_stats_on_unplayed(rows, now_dt):
    """Take a stats block off a fixture that has not been played yet.

    Owner 2026-12-08 (parent 15:00): the served file carried a `verified` possession block for
    2027-01-07|20:00|ys:10260|ys:10261 - Manchester United x Newcastle, a fixture a month away - with two
    sources cited, both read on 2026-12-04. The numbers were real; they were the 2026-12-02 meeting's, and
    `twin_of` had moved that row onto the January key by team names alone. A stats block is a statement about a
    match that has been played: on a row whose kickoff has not arrived it cannot be true of that row, whatever
    the sources say. Nothing is deleted silently - the block moves to `stats_dropped_unplayed` with the urls it
    cited and the reason, and the row stops saying `finished`.
    """
    dropped = []
    for m in rows:
        if not m.get('stats'):
            continue
        ko = m.get('kickoff_utc') or ''
        try:
            ko_dt = datetime.datetime.strptime(ko, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=datetime.timezone.utc)
        except Exception:
            ko_dt = None
        if ko_dt is not None and ko_dt <= now_dt:
            continue
        cited = []
        for st in m['stats']:
            for src in (st.get('sources') or []):
                u = src.get('url')
                if u and u not in cited:
                    cited.append(u)
        m['stats_dropped_unplayed'] = {
            'kickoff_utc': ko,
            'reason': ('the fixture has not been played, so a stats block on this row cannot be a statement about '
                       'it; the numbers it carried were read for another meeting of the same two teams'),
            'cited_urls': cited[:8],
            'dropped_at': NOW,
        }
        m.pop('stats', None)
        if m.get('state') == 'finished':
            move_row_state(m, 'not_played')
        dropped.append(m.get('match_key') or '')
    return dropped


def live_match_id(row, mid):
    """The match id a live row proves, or None when the number it carries is one of its own two team ids.

    Owner 2026-12-09 (parent 07:56): `match_live.json` carries a team id in `ys_match_id` on 69 of its 340 rows, and
    this builder copied that number into `fotmob_match_id` under the label `ys_id_same_numbering`, so 68 rows of
    match_stats.json served a team id where a match id belongs. A number equal to one of the fixture's own team ids
    is not a match id by definition. The row's own `source_url` carries the real id on all 69 of them, so the id is
    read from there; a row whose url carries no id keeps none rather than a wrong one.
    """
    if not mid:
        return mid
    return match_id_of_row(row, mid)


def repair_fotmob_ids(kept, live_rows):
    """A fotmob_match_id equal to one of the fixture's own team ids is not a match id: repair it or drop it.

    Owner 2026-12-09 (parent 14:54): the guard above runs on the rows a run builds, so a row the run did not touch
    kept whatever the previous file said - 36 served rows carried a team id in fotmob_match_id under
    fotmob_id_source ys_id_same_numbering. This pass runs on the whole file on the way out, and takes the real id
    from the row's own page url where the row carries one.
    """
    urls = {}
    for r in live_rows or []:
        k = r.get('match_key')
        if k and r.get('source_url'):
            urls[k] = r['source_url']
    fixed = refused = 0
    for m in (kept.values() if hasattr(kept, 'values') else kept):
        before = str(m.get('fotmob_match_id') or '')
        if not before:
            continue
        row = dict(m, ys_match_id=before, source_url=m.get('source_url') or urls.get(m.get('match_key')))
        after = match_id_of_row(row, before)
        if str(after or '') == before:
            continue
        m['fotmob_match_id'] = after or None
        if after:
            m['fotmob_id_source'] = 'live_source_url'
            fixed += 1
        else:
            m['fotmob_id_source'] = None
            m['fotmob_id_rejected'] = before
            refused += 1
    return fixed, refused


YS_SOURCES = ('ys_id_same_numbering', 'ys_only', 'ys_number_page_verified', 'ys_number_unverified')
YS_PROVEN = 'ys_number_page_verified'
YS_ONLY = 'ys_only'
YS_PENDING = 'ys_number_unverified'
YS_STATS_REASON = (
    'the id on this row is the number the live feed carried in ys_match_id and no run has proved it is a FotMob '
    'match id for this fixture, so the numbers below are not confirmed for this fixture. They are kept as read and '
    'served as unavailable until a read proves the id or finds no page at that number.')


def label_ys_ids(kept, quiet=False):
    """Say which of three different things a number copied from the live feed is, instead of one word for all three.

    `ys_id_same_numbering` claimed both sites number matches the same way. On the
    served file the 288 rows carrying it were three populations: 191 the FotMob page itself confirmed as this
    fixture, 19 whose number has no page at all, and 70 no run had ever checked. One label cannot say that, and a
    reader cannot tell a proved id from a guess.

    So: a proved id keeps its number under `ys_number_page_verified`; a number with no page leaves
    `fotmob_match_id` (into `fotmob_id_rejected`) and the row is `ys_only`, keeping the numbers YSscores gave it at
    that same number; a number no run has checked keeps the row's numbers under `stats_unverified` with
    `stats_state: unverified_id` and a written reason, so they are neither deleted nor served as confirmed, and a
    later read that proves the id moves them back. Idempotent: a second call changes nothing.
    """
    out = {'page_verified': 0, 'ys_only': 0, 'unverified': 0, 'stats_demoted': 0, 'ids_withdrawn': 0}
    is_map = hasattr(kept, 'values')
    # a row is replaced by a copy, never mutated: the writer merges this run's fields against the rows it read, and
    # a field changed in place on the object it read would compare equal to itself and never reach the file.
    for k, m in (list(kept.items()) if is_map else list(enumerate(kept))):
        if m.get('fotmob_id_source') not in YS_SOURCES:
            continue
        m = dict(m)
        kept[k] = m
        check = m.get('id_check')
        if check in ('verified', 'stale_team_id'):
            # the page was read and it is this fixture: the number is a FotMob match id, whatever it arrived as
            m['fotmob_id_source'] = YS_PROVEN
            out['page_verified'] += 1
            if m.get('stats_unverified') and not m.get('stats'):
                m['stats'] = m.pop('stats_unverified')
            if m.get('stats'):
                m.pop('stats_unverified', None)
                m.pop('stats_state', None)
                m.pop('stats_unverified_reason', None)
            continue
        if check == 'unchecked':
            # there is no page at this number, so it is not a match id: it leaves the id field and the row keeps
            # the numbers YSscores answered with at that same number
            if m.get('fotmob_match_id'):
                m['fotmob_id_rejected'] = str(m.get('fotmob_match_id'))
                m['fotmob_match_id'] = None
                out['ids_withdrawn'] += 1
            m['fotmob_id_source'] = YS_ONLY
            out['ys_only'] += 1
            continue
        m['fotmob_id_source'] = YS_PENDING
        out['unverified'] += 1
        if m.get('stats'):
            m['stats_unverified'] = m.pop('stats')
            out['stats_demoted'] += 1
        if m.get('stats_unverified'):
            m['stats_state'] = 'unverified_id'
            m['stats_unverified_reason'] = YS_STATS_REASON
    if any(out.values()) and not quiet:
        print('YS_IDS page_verified %(page_verified)d | ys_only %(ys_only)d | unverified %(unverified)d'
              ' | stats unconfirmed %(stats_demoted)d | ids withdrawn %(ids_withdrawn)d' % out)
    return out


TWO_SOURCE_AGREED = 'verified'
TWO_SOURCE_SENTENCE = (
    'serves the fields two independent sources carry the same number for, with stats_source: two_sources and their'
    ' keys in stats_fields_present; the fields only one source carries, or the two sources disagree on, stay under'
    ' stats_unverified and are absent from stats - never null and never zero - until a read proves or refutes the'
    ' id.')
# 2026-12-10 (owner): the clause above named the wrong home for a field whose two sources disagree, and it said a
# single-source field is withheld when it is served and marked. `conflict` is the one status that means the value is
# not established, so it leaves `stats` and moves to `stats_conflicts`; `single-source` is served as it is.
CONFLICT_NOTE_OLD = ('the fields only one source carries, or the two sources disagree on, stay under stats_unverified '
                     'and are absent from stats')
CONFLICT_NOTE_NEW = ('every field carries the status of its evidence - `verified` when two independent sources print '
                     'the same number, `single-source` when one does - and a field the two sources disagree on is '
                     'absent from stats, with both readings and the pages they came from kept under stats_conflicts')
CONFLICT_SENTENCE = (
    'the two sources carry different numbers for this field, so the row serves no value for it; both readings and '
    'the pages they came from are kept under stats_conflicts for an audit and are not read by the screen')
# the sentence the served note carried before this rule, so the file stops making a claim it no longer keeps
STALE_NO_STATS_CLAUSE = 'and serves no stats until a read proves or refutes the id.'


def agreed_field(f):
    """Whether two independent sources carry this field's own numbers.

    Not the field's `status` alone. A field can be carried from a build older than the rule, and the guarantee the
    served row needs is the one written in its own sources list: two different source names, both reporting the same
    numbers as the row would print. One name repeated is one reading, and a field with a missing side is a hole.

    2026-12-10: the two sources print the same percentage two ways - FotMob 61, YSscores "61%" - so the comparison
    runs through canon_value, the same function that decided the field's status. A string comparison read that as a
    disagreement and dropped all 31 two-source possession fields on the served file.
    """
    if not isinstance(f, dict) or f.get('status') != TWO_SOURCE_AGREED:
        return False
    if f.get('home') is None or f.get('away') is None:
        return False
    key = f.get('key')
    want = (canon_value(key, f.get('home')), canon_value(key, f.get('away')))
    if None in want:
        return False
    agree = set()
    for s in (f.get('sources') or []):
        name = (s.get('source') or '').strip()
        if not name:
            continue
        if (canon_value(key, s.get('home')), canon_value(key, s.get('away'))) == want:
            agree.add(name)
    return len(agree) >= 2


def contract_extras(f):
    """The two fields the details screen reads beside a value, rebuilt for a field that arrives without them."""
    key = f.get('key')
    if key == 'xg' and 'xg_num' not in f:
        comp = {}
        for side in ('home', 'away'):
            v = num(f.get(side))
            if v is not None:
                comp[side] = v
        if len(comp) == 2:
            f['xg_num'] = comp
    if key == 'pass_accuracy' and 'pass_accuracy_int' not in f:
        comp = {}
        for side in ('home', 'away'):
            v = pct_int(f.get(side))
            if v is not None:
                comp[side] = v
        if len(comp) == 2:
            f['pass_accuracy_int'] = comp
    return f


def serve_agreed_stats(rows, quiet=False):
    """Serve the stat fields two independent sources agree on; keep every other field withheld, and say which.

    `label_ys_ids` demotes a row's whole `stats` into `stats_unverified` because the match id is unproved, so one
    unknown id withheld every number on the row - 207 fields on the served file where FotMob and YSscores printed the
    same value. The id decides whether a number belongs to this fixture; two sources agreeing on the number decides
    whether the number is right, and those are two questions. A field both sources carry the same numbers for moves
    to `stats` with `stats_source: two_sources`; a single-source field, a disagreeing field and a field with a
    missing side stay in `stats_unverified` where they were, untouched.

    2026-12-10: the row keeps its fields, not only the ones the details screen calls core - five confirmed numbers
    draw more than two, and each of them is a number two sources agreed on rather than a guess.

    Absent stays absent. A withheld field is not written into `stats` as null and not as 0: the screen prints a 0 as
    "0 shots", which is a claim, and a hole is not a claim. `stats_fields_present` lists the keys the row really
    serves, so a reader draws what exists instead of inferring it from what is missing.
    """
    out = {'rows': 0, 'fields': 0, 'withheld': 0}
    for m in rows:
        if m.get('stats') or not m.get('stats_unverified'):
            continue
        agree, keep = [], []
        for f in m['stats_unverified']:
            (agree if agreed_field(f) else keep).append(f)
        if not agree:
            continue
        m['stats'] = [contract_extras(f) for f in agree]
        m['stats_source'] = 'two_sources'
        if keep:
            m['stats_unverified'] = keep
        else:
            # nothing is withheld any more, so the sentence explaining what was withheld goes with it
            for _gone in ('stats_unverified', 'stats_state', 'stats_unverified_reason'):
                m.pop(_gone, None)
        out['rows'] += 1
        out['fields'] += len(agree)
        out['withheld'] += len(keep)
    # the list is written for every row that serves stats, not only the ones this function touched: the screen reads
    # it to know what it may draw, and a row that serves nothing carries no list at all rather than an empty one.
    for m in rows:
        keys = [f.get('key') for f in (m.get('stats') or []) if isinstance(f, dict) and f.get('key')]
        if keys:
            m['stats_fields_present'] = keys
        else:
            m.pop('stats_fields_present', None)
    if not quiet:
        # 2026-12-12 (parent): the number on this line is what THIS run held back, and it was printed as
        # "still withheld", which reads as the file's total. The file's total is a different counter with a
        # different name, printed by withheld_log_line below once every writer has run.
        print('STATS_TWO_SOURCE rows %(rows)d | fields %(fields)d | still withheld this run %(withheld)d' % out)
    return out


def conflict_population(rows):
    """(rows, fields) the shipped file carries under `stats_conflicts`.

    A count of what the file holds, not of what this run found. The two were the same number while every
    disagreement was detected and published in one cycle; once the field survives a rebuild, a counter that counts
    this run's finds reads zero over a file that still names them - measured on 2026-12-10: 4 rows held the field
    and `counts.stats_conflict_rows` said 0.
    """
    rows_with = [m for m in (rows or []) if isinstance(m, dict) and m.get('stats_conflicts')]
    return len(rows_with), sum(len(m.get('stats_conflicts') or []) for m in rows_with)


def withheld_population(rows):
    """(rows, fields) the shipped file carries as withheld, over `stats_conflicts` and `stats_unverified`.

    A count of what the file holds, not of what this run held back. `stats_fields_withheld` was the second kind: it
    added up the fields `serve_agreed_stats` kept out of `stats` on the rows that run promoted, so it read 0 on a file
    carrying 27 - measured on the served file at 2026-12-11T10:07:33Z, 353 rows: 10 fields under `stats_conflicts`
    on 9 rows and 17 under `stats_unverified` on one row. A withheld field never leaves the file silently, it moves to
    one of those two lists, so the population is the union of them.

    `stats_withheld_unproved_id` is not a third list. It is the record `mark_withheld_unproved_id` writes on a row
    that holds numbers and serves none, and its `fields` is the length of that row's `stats_unverified` - the same
    fields seen from another angle. Counting it here would count those 17 twice. Keys are deduplicated within a row
    for the same reason: a field named in both blocks is one withheld field.
    """
    rows_with, fields = 0, 0
    for m in (rows or []):
        if not isinstance(m, dict):
            continue
        keys = set()
        for block in ('stats_conflicts', 'stats_unverified'):
            for f in (m.get(block) or []):
                if isinstance(f, dict) and f.get('key'):
                    keys.add(f.get('key'))
        if keys:
            rows_with += 1
            fields += len(keys)
    return rows_with, fields


def withheld_log_line(rows, this_run):
    """The one line that names both withheld numbers, each with the counter it is.

    2026-12-12 (parent): the file carries `stats_fields_withheld` (what it holds back, a population) and
    `stats_fields_withheld_this_run` (what this run held back). Two different questions, names a reader confuses,
    and the log printed only the second - so a reader who grepped for "withheld" found the delta and read 0 over a
    file withholding 27. Both numbers and both counter names go on one line, and the population is recomputed
    from the rows that ship rather than passed in, so the line cannot disagree with the file.
    """
    rows_with, fields = withheld_population(rows)
    return ('STATS_WITHHELD file withholds %d fields over %d rows (stats_fields_withheld) | '
            'this run withheld %d (stats_fields_withheld_this_run)' % (fields, rows_with, this_run))


def withhold_disagreements(rows, quiet=False):
    """A field the two sources disagree on is not served as a value; both readings are kept beside it.

    2026-12-10 (owner): a `conflict` row was published with one source's number in `home`/`away` and
    `disagreement: true` on it, and nothing downstream reads that flag - so the screen drew a number the file itself
    says is disputed. `conflict` is the one status that means the value is not established: two sources carried
    different numbers for it. The field leaves `stats`, and it leaves `stats_fields_present` too, because that list
    is what the screen opens: a key left in it is a field drawn empty. Both readings move to `stats_conflicts` with
    the pages they came from, where an audit sees the disagreement and the app does not read it.

    `single-source` stays served and marked: one source stating a number is not a contradiction, and a zero it
    states is a value rather than a hole. A field with a missing side is already withheld by `agreed_field` and is
    not touched here.
    """
    out = {'rows': 0, 'fields': 0, 'rows_emptied': 0}
    for m in rows:
        served, held = [], []
        for f in (m.get('stats') or []):
            if isinstance(f, dict) and (f.get('status') == 'conflict' or f.get('disagreement')):
                held.append(f)
            else:
                served.append(f)
        if not held:
            continue
        m['stats_conflicts'] = [dict(f, rule=CONFLICT_SENTENCE) for f in held]
        out['rows'] += 1
        out['fields'] += len(held)
        if served:
            m['stats'] = served
        else:
            # a row whose every field is disputed serves no value at all, and it says that with the record of what
            # it withheld rather than an empty block the screen would draw as a card with nothing in it
            m.pop('stats', None)
            out['rows_emptied'] += 1
    # the list is rebuilt from the fields that survived, in the same pass that writes it: a key left in it is a
    # field the screen opens and finds empty
    for m in rows:
        keys = [f.get('key') for f in (m.get('stats') or []) if isinstance(f, dict) and f.get('key')]
        if keys:
            m['stats_fields_present'] = keys
        else:
            m.pop('stats_fields_present', None)
    if not quiet:
        print('STATS_CONFLICT rows %(rows)d | fields %(fields)d | rows left with nothing %(rows_emptied)d' % out)
    return out


def mark_withheld_unproved_id(rows, quiet=False):
    """A row that holds numbers it cannot serve says so, and says why, in its own field.

    2026-12-10 (owner): 14 rows on the served file carried 112 fields under `stats_unverified`, served none of them,
    and read to a reader as `empty_stats_section` - the same number as a row nothing was ever read for. They are not
    empty: every one of those 112 fields is `single-source`, no field has a second source printing the same number,
    and the row's id is not proved by a page. The row now carries `stats_withheld_unproved_id` with the count and the
    rule, so the gap has a name a counter can read instead of a silence shared with 54 rows that have nothing.

    This is the rule the two states share, written down because it was working and nobody had written it: on a row
    whose id a page proved, a single-source field is served and marked; on a row whose id is not proved, only fields
    two independent sources agree on are served. The id decides whether a number belongs to this fixture, and an
    unproved id is doubt about which match the number belongs to - a second source cannot settle that, only a page
    can. The doubt is kept, and it is named.
    """
    out = {'rows': 0, 'fields': 0}
    for m in rows:
        if m.get('stats') or not m.get('stats_unverified'):
            continue
        fields = [f for f in (m.get('stats_unverified') or []) if isinstance(f, dict)]
        sources = sorted({(s.get('source') or '').strip() for f in fields
                          for s in (f.get('sources') or []) if (s.get('source') or '').strip()})
        m['stats_withheld_unproved_id'] = {
            'fields': len(fields),
            'sources': sources,
            'rule': ('the numbers on this row were read, and none of them is served: the fixture id is not proved by a '
                     'page and no field here has a second source printing the same number. The id decides which match '
                     'a number belongs to, and only a page can prove it.'),
        }
        out['rows'] += 1
        out['fields'] += len(fields)
    if not quiet:
        print('STATS_WITHHELD_UNPROVED_ID rows %(rows)d | fields %(fields)d' % out)
    return out


LEFT_COVERAGE_STATE = 'left_centre_coverage'
LEFT_COVERAGE_REASON_AR = (
    'الماتش ده خرج من تغطية المركز: المركز مابقاش بيكيّ الصف ده، فمفيش قراية جديدة ليه ومفيش أرقام جديدة هتوصل له. '
    'الأرقام اللي على الصف (لو فيه) من آخر قراية قبل ما يخرج.')


def _holds_numbers(m):
    # A row with `stats: []` can still hold numbers it may not serve: `stats_unverified` and
    # `stats_withheld_unproved_id` are where those live. A row that holds a number is not a row that left coverage -
    # it was read, the number is real, and the state that says so has to survive.
    return bool(m.get('stats')) or bool(m.get('stats_unverified')) or bool(m.get('stats_withheld_unproved_id'))


def _serves_fotmob(m):
    return any('FotMob' in {(s.get('source') or '') for s in (f.get('sources') or [])}
               for f in (m.get('stats') or []) if isinstance(f, dict))


def settle_row_states(rows, centre_keys, quiet=False):
    """The row's state is read off the row at the end, not inherited from the file it replaces.

    2026-12-10 (owner): `entry['state'] = old.get('state') or 'not_read'` carried the previous build's word onto a
    row whose fields had moved on. Two served rows said `no_fotmob_id` while carrying a `fotmob_match_id` - one of
    them a verified id serving numbers - because the id was supplied by a fix or by the resolver after the state was
    written, and the read loop never reached a point that rewrote it. A state that can be computed from the row must
    be computed from the row.

    Two things are settled here, and the boundary is written down because it is the whole argument:

    - a row the centre no longer keys and that holds no numbers says `left_centre_coverage`, in a state and in an
      Arabic sentence. Eleven of the twelve rows with no id and nothing served are in that position: the centre
      dropped them when the 34-competition fence landed, so no lane will ever read them again and a state that reads
      like a pending read is a promise nobody keeps.
    - a row whose state claims it has no FotMob id while it carries one is recomputed from its own fields: a row
      that serves numbers is `finished` when FotMob is one of the sources and `ys_only` when it is not, and a row
      with no numbers is `not_started` when its kickoff is still ahead and `not_read` otherwise.

    Everything else keeps its state. `not_read`, `fotmob_unreadable`, `no_stats_on_page`, `outside_read_window` and
    `id_unverified` record what a read did, and a row's fields cannot reconstruct an event: recomputing those would
    replace a record of an attempt with a guess, which is the defect this function exists to remove, not to repeat.
    """
    out = {'left_coverage': 0, 'recomputed': 0}
    for m in rows:
        was = str(m.get('state') or '')
        has_id = bool(str(m.get('fotmob_match_id') or '').strip())
        served = bool(m.get('stats'))
        new = None
        if m.get('match_key') not in centre_keys and not _holds_numbers(m):
            new = LEFT_COVERAGE_STATE
        elif was == 'no_fotmob_id' and has_id:
            if served:
                new = 'finished' if _serves_fotmob(m) else 'ys_only'
            else:
                ko = parse_kickoff(m.get('kickoff_utc'))
                new = 'not_started' if (ko is not None and ko > NOW_DT) else 'not_read'
        if new is None or new == was:
            continue
        if was:
            m['state_was'] = was
            m['state_since_utc'] = NOW
        m['state'] = new
        if new == LEFT_COVERAGE_STATE:
            m['reason'] = LEFT_COVERAGE_REASON_AR
            out['left_coverage'] += 1
        else:
            out['recomputed'] += 1
    if not quiet:
        print('STATS_STATE_SETTLED left_coverage %(left_coverage)d | recomputed %(recomputed)d' % out)
    return out


def build_h2h_meetings(path=None):
    """match_key -> the meetings the source holds, in the shape the screen reads.

    This block used to be copied from the previous published file and never rebuilt, so a meeting the source
    added or repaired after the first cycle never reached the screen. Measured on 2026-12-10: 174 of the
    centre's 699 rows carried meetings while match_h2h.json held them for far more.

    A meeting whose two sides the source does not name is not printed: one side is not a meeting.
    """
    p = path or os.path.join(ROOT, 'match_h2h.json')
    try:
        with open(p, encoding='utf-8') as f:
            doc = json.load(f)
    except FileNotFoundError:
        return {}
    except Exception as e:
        print('WARN match_h2h.json unreadable (%s): the h2h block is carried, not built' % e)
        return {}
    out = {}
    for fixture in doc.get('fixtures') or []:
        key = fixture.get('match_key')
        if not key:
            continue
        rows = []
        for m in fixture.get('matches') or []:
            home, away = m.get('home_ar'), m.get('away_ar')
            if not (home and away):
                continue
            rows.append({'dateUtc': m.get('utc'), 'competition': m.get('league_ar'),
                         'home': home, 'away': away,
                         'homeGoals': m.get('score_home'), 'awayGoals': m.get('score_away')})
        if rows:
            out[key] = rows
    return out


def merge_h2h(built, previous, carried_from):
    """The source's meetings, plus the ones it no longer holds, marked with where they came from.

    A rebuild alone would have taken 215 meeting rows off the screen: measured on 2026-12-10, the published
    block held 1,108 rows and the source reproduced 893 of them, and 209 of the rest were older meetings the
    source no longer lists. A row a viewer can see is not deleted by a change of source.
    """
    built = built or []
    have = {(m.get('dateUtc'), m.get('home'), m.get('away')) for m in built}
    carried = []
    for m in previous or []:
        if (m.get('dateUtc'), m.get('home'), m.get('away')) in have:
            continue
        kept = dict(m)
        kept['carried'] = True
        kept['carried_from'] = carried_from
        carried.append(kept)
    return built + carried, len(carried)


def load_scope_dropped(root):
    """The keys the centre recorded as outside the followed competitions, and how many rows were read.

    2026-12-12 (publisher): `data/scope_dropped.json` is the centre's own record of the fixtures it refused, with
    the reason beside each key. A stats row for one of them is a row the app cannot key and must not be served,
    so the builder reads that record instead of keeping a second opinion about what is in scope.
    Returns (keys, rows_read, note); a file that cannot be read drops nothing and says so.
    """
    path = os.path.join(root, 'data', 'scope_dropped.json')
    try:
        with open(path, encoding='utf-8') as fh:
            doc = json.load(fh)
    except FileNotFoundError:
        return set(), 0, 'file missing'
    except Exception as e:
        return set(), 0, 'unreadable: %s' % e
    rows = doc.get('rows') or []
    keys = set()
    for r in rows:
        if not isinstance(r, dict):
            continue
        if str(r.get('reason') or '') != 'out_of_scope_34':
            continue
        k = str(r.get('match_key') or '')
        if k:
            keys.add(k)
    return keys, len(rows), 'ok'


def drop_out_of_scope(kept, scope_keys, centre_keys):
    """Remove the rows whose fixture the centre dropped as out of scope, and return the keys removed.

    A key the centre carries is never dropped, whatever the scope record says about an older fixture at that key:
    the centre is the one that decides what the app can show, and it is read at the same moment as the record.
    """
    gone = [k for k in list(kept) if k in scope_keys and k not in centre_keys]
    for k in gone:
        kept.pop(k, None)
    return gone


def apply_competition_labels(rows, centre):
    """Give every stats row the competition the centre publishes for its key, and say where the label came from.

    2026-12-10: `match_stats.json` carried no competition at all (not null on some rows - the field did not exist),
    so the 27 World Cup under-17 rows printed a team with no context: "إيطاليا" alone does not say senior or youth.
    The centre is the one place that decides a competition's canonical Arabic name, so this reads it by match_key -
    the key this builder already rekeys onto - rather than deriving a second opinion here.

    A row whose key the centre does not carry is left exactly as it is: no label is invented, and nothing is
    written to say it has none. The centre said nothing about that row, so a note claiming it said "no
    competition" would be a claim the source never made. A label such a row already carries stays: it was true
    when the centre carried the row, and the row's problem is that it is orphaned, not that its label is wrong.
    A centre row that publishes no competition is a gap in the centre, and `feed_gate` counts it there
    (`centre_competition_blank`) instead of every reader re-deciding what an empty label means.
    """
    by_key, stamp = {}, None
    if isinstance(centre, dict):
        stamp = centre.get('updated_at')
        for r in centre.get('matches') or []:
            k = str(r.get('match_key') or '')
            label = (r.get('competition_ar') or '').strip()
            if k and label:
                by_key[k] = label
    labelled = untouched = 0
    for m in rows:
        want = by_key.get(str(m.get('match_key') or ''))
        if want:
            m['competition_ar'] = want
            m['competition_source'] = 'match_center'
            m['competition_source_updated_at'] = stamp
            labelled += 1
        else:
            untouched += 1
        # this builder does not write `competition_absent`, so a row that still carries it from an older file
        # does not keep it through a build.
        m.pop('competition_absent', None)
    return labelled, untouched


def a_forbidden_source_is_recorded_not_erased(doc):
    """Owner 2026-12-11: record the refusal, do not erase the number.

    This file keeps provenance in `sources[]` - one entry per page that carried the number - and not in
    `*_provenance` objects, so the gate's `check_source_banned` never saw it: it walks `_provenance` paths and
    nothing else. Measured on the published file at ce430263: 4,913 values in this document are URLs on a host the
    owner's rule forbids, and every one of them sat there looking like a source like any other.

    The number stays: a stat the screen draws is not deleted by a rule about pages. What changes is the entry beside
    it - `url` becomes NOT_PERMITTED_SOURCE, and the page it was is kept in `value_source_banned_was` with its host,
    the source's own name in `source_name_was`. A reader who asks "where did this number come from?" finds the honest
    answer on the row instead of a source that looks permitted.

    Returns how many entries moved, so the run can print it: a recording nobody can see gets argued about a week
    later, and the count is also what health.json's `not_permitted_source` line is checked against.
    """
    moved = 0

    def record(holder, key):
        nonlocal moved
        if not isinstance(holder, dict):
            return
        was = holder.get(key)
        if not publish_guard.is_banned_source(was):
            return
        publish_guard.record_banned_source(holder, was)
        if 'source' in holder:
            holder['source_name_was'] = holder.get('source')
            holder['source'] = publish_guard.NOT_PERMITTED_SOURCE
        holder[key] = publish_guard.NOT_PERMITTED_SOURCE
        moved += 1

    for row in doc.get('matches') or []:
        if not isinstance(row, dict):
            continue
        for block in ('stats', 'stats_conflicts', 'stats_unverified'):
            for entry in row.get(block) or []:
                for src in (entry or {}).get('sources') or []:
                    record(src, 'url')
        team_info = row.get('teamInfo') or {}
        for side in ('home', 'away'):
            record(team_info.get(side) or {}, 'source_url')
        record(row.get('stats_absent') or {}, 'page_url')
    legend = doc.get('sources')
    if isinstance(legend, dict):
        for name in list(legend):
            was = legend.get(name)
            if publish_guard.is_banned_source(was):
                legend[name] = publish_guard.NOT_PERMITTED_SOURCE
                doc.setdefault('sources_banned_was', {})[name] = was
                moved += 1
    return moved


def every_meeting_says_where_it_came_from(doc):
    """Owner 2026-12-11: a meeting with no source is an unknown source, not a permitted one, and it has to say so.

    Measured on the published file at ce430263: 2,333 meetings in 315 rows, and not one of them carried a source
    field. The absence was invisible - the row read like every other row - and the h2h card draws straight from it.
    The marker is written once and never overwritten, so a meeting that later carries a real page keeps it.
    """
    marked = 0
    for row in doc.get('matches') or []:
        for meeting in ((row or {}).get('h2h') or {}).get('meetings') or []:
            if isinstance(meeting, dict) and 'source' not in meeting:
                meeting['source'] = 'unrecorded'
                marked += 1
    return marked


# What an empty row means, per state it can be in. A state says where the row is; this says why it has no numbers.
EMPTY_STATS_REASON = {
    'not_started': 'the match has not started: stats are read after kickoff, and a fixture before kickoff has none',
    'no_fotmob_id': 'no fotmob id for this fixture, so there is no page to read stats from',
    'outside_read_window': 'kicked off before the read window this lane reads in: not waiting, not read',
    'not_read': 'not read yet by any run: the lane has not reached this fixture',
    'fotmob_unreadable': 'the page could not be read: the fetch failed, which is not the same as a page with no stats',
    'finished': 'the match is finished and neither source carries stats for it',
    # Owner 2026-12-19 (parent 20:21 EET): "صف واحد فشل مرة واحدة مايتقفلش." 23 of the 26 rows that said `http 404`
    # answer 200 today and their pages carry the numbers, so a single refusal closed rows that had data behind them.
    'stats_unreadable_after_3': ('the page answered 404 on three separate attempts, with the last time and the url '
                                 'on the row: this is the third failure, not the first'),
    # 2026-12-18 (parent 09:11 Cairo): two states fell through to the fallback string, and that string said
    # «the row records no reason beyond its state» - a reason pointing at itself. Measured on the served file
    # (2026-12-18T07:06:56Z): ys_only 2 rows and not_played 1 row carried it. A state is not a reason; these are.
    'ys_only': ('only YSscores carries numbers for this fixture, and it carried none for this match: there is no '
                'second source to ask'),
    'not_played': 'the fixture was not played, so it has no stats: a match that never kicked off has none',
}


KICKOFF_MOVE_RECORD = os.path.join(ROOT, 'data', 'kickoff_reread_worker.json')


def apply_the_kickoff_moves_the_reread_lane_recorded(doc):
    """Apply the kickoff corrections `refresh-kickoff-reread` recorded for this file.

    Owner 2026-12-18 (parent 08:40 EET). That lane moved a corrected kickoff's key in `match_stats.json` and
    committed the whole file, so a stats rebuild and a reread correction were two writers of one file. This lane
    owns the file, so it applies the move: `scripts/kickoff_reread_worker.py` records every move under `stats_moves`
    in `data/kickoff_reread_worker.json`, and `apply_stats` is the function the worker itself used - it moves the
    row's key and repoints `key_map`, so a stats row is not orphaned. A move this file already carries answers
    `absent`, so replaying the record every cycle is a no-op.
    """
    try:
        with open(KICKOFF_MOVE_RECORD, encoding='utf-8') as fh:
            record = json.load(fh)
    except (OSError, ValueError):
        return 0
    moves = record.get('stats_moves') if isinstance(record, dict) else None
    if not moves:
        return 0
    try:
        from apply_match_channels_patch import apply_stats
    except ImportError:
        return 0
    out = apply_stats(doc, {'corrections': moves})
    return int(out.get('moved') or 0)


def main():
    # 2026-12-11 (parent): the guards in this builder call the one attempt record, and it was called without being
    # imported - NameError on both refusal paths and on the line before save_feed, so match_stats.json could not be
    # written at all. Imported where the guards that call it are, the shape build_match_center.py uses.
    try:
        from write_attempt import nonnull, record_refusal, write_attempt
    except ImportError:  # running from another cwd
        import sys as _sys
        _sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from write_attempt import nonnull, record_refusal, write_attempt
    live_path = os.path.join(ROOT, 'match_live.json')
    out_path = os.path.join(ROOT, 'match_stats.json')
    live = json.load(open(live_path, encoding='utf-8'))
    try:
        prev = json.load(open(out_path, encoding='utf-8'))
    except Exception:
        prev = {'schema': 1, 'block': 'match_stats', 'matches': []}
    h2h_built = build_h2h_meetings()
    h2h_built_rows = 0
    h2h_carried_rows = 0
    prev_stamp = 'match_stats.json@%s' % (prev.get('updated_at') or 'unknown')
    have = {m.get('match_key'): m for m in (prev.get('matches') or [])}
    # 2026-12-06 (parent 03:31Z): match_channels.json is the match list, so it is this file's key
    # space. A row whose key is not in match_channels is not deleted and not re-keyed: it leaves
    # matches[] and is kept whole in orphans[] with the reason, so no row and no stat is lost.
    # Seeding from orphans too means a key that match_channels gains later walks back in on its own.
    for o in (prev.get('orphans') or []):
        row = o.get('row') or {}
        if row.get('match_key') and row['match_key'] not in have:
            have[row['match_key']] = row
    channels = {}
    try:
        ch_doc = json.load(open(os.path.join(ROOT, 'match_channels.json'), encoding='utf-8'))
        for m in (ch_doc.get('matches') or []):
            if m.get('match_key'):
                channels[m['match_key']] = m
    except Exception as e:
        print('WARN match_channels.json unreadable (%s): key reconciliation skipped this run' % e)

    # 2026-12-06 (parent 03:37Z): match_channels is moving to a stable key shape
    # (date|HH:MM|home_id|away_id) with the old key kept in legacy_keys. A row under a legacy key is
    # the same fixture, not an orphan: it moves to the new key and keeps its stats (rekeyed_from says
    # what it was). It only moves when the new key has no stats yet, so two rows never fight over one
    # fixture and no stat is counted twice.
    # 2026-12-07: a FotMob id that was resolved and then proven by opening the match page wins over the
    # YS number of the same shape, which was never anything but a guess. Only a verified entry is used,
    # and only where it replaces the id it was found for (or fills a hole): anything else is a conflict
    # and is reported, never applied.
    fixes = {}
    id_attempts = {}
    try:
        fx = json.load(open(os.path.join(ROOT, 'data', 'fotmob_id_fixes.json'), encoding='utf-8'))
        for fk, fv in (fx.get('matches') or {}).items():
            if fv.get('status') == 'found' and fv.get('verified') and fv.get('new_id'):
                fixes[str(fk)] = fv
            # every attempt is kept, not only the ones that found an id: the ones that did not are the answer a
            # row with no id has to publish (`no_team_ids`, `not_found`) together with when it was asked.
            if fv.get('status'):
                id_attempts[str(fk)] = {'status': fv.get('status'),
                                        'attempted_at_utc': fv.get('attempted_at_utc')}
    except Exception as e:
        print('WARN fotmob_id_fixes.json unreadable (%s): verified ids not applied' % e)
    applied, conflicts = [], []
    resolver_ids = {}
    try:
        _rid = json.load(open(os.path.join(ROOT, 'data', 'fotmob_match_ids.json'), encoding='utf-8'))
        resolver_ids = _rid.get('ids') or {}
    except FileNotFoundError:
        pass
    except Exception as e:
        print('WARN fotmob_match_ids.json unreadable (%s): resolver ids not applied' % e)
    # 2026-12-08: six finished fixtures from 2026-12-01/02 were never read by any
    # source - their kickoff left this file's three-day window before anything read them, and their
    # FotMob ids 404 - so the details screen would draw an empty stats tab on a match that finished.
    # This is not a wider window: the list is explicit, every entry carries why it is there, and an
    # entry buys one read only (the moment the row has stats it leaves the queue like any other
    # finished match, and no other old fixture is ever picked up by this path).
    backfill = {}
    try:
        bf = json.load(open(os.path.join(ROOT, 'data', 'stats_backfill.json'), encoding='utf-8'))
        for bk, bv in (bf.get('matches') or {}).items():
            if isinstance(bv, dict) and (bv.get('reason') or '').strip() and (bv.get('added_at') or '').strip():
                backfill[str(bk)] = bv
            else:
                print('WARN stats_backfill.json entry without a reason or an added_at ignored: %s' % bk)
    except FileNotFoundError:
        pass
    except Exception as e:
        print('WARN stats_backfill.json unreadable (%s): backfill not applied' % e)

    legacy_to = {}
    ch_by_fm = {}
    for ck, cm in channels.items():
        for lk in (cm.get('legacy_keys') or []):
            if lk and lk != ck:
                legacy_to[lk] = ck
        fmid = str(cm.get('fotmob_match_id') or '')
        if fmid:
            ch_by_fm.setdefault(fmid, ck)

    def twin_of(m):
        """The match_channels key for this row's fixture, or None. Never invents a key."""
        k = m.get('match_key')
        if k in legacy_to:
            return legacy_to[k]
        fmid = str(m.get('fotmob_match_id') or '')
        if fmid and fmid in ch_by_fm:
            return ch_by_fm[fmid]
        h, a, ko = m.get('home_name_ar'), m.get('away_name_ar'), m.get('kickoff_utc')
        if h and a and ko:
            for ck, cm in channels.items():
                if cm.get('kickoff_utc') != ko:
                    continue
                blob = json.dumps(cm, ensure_ascii=False)
                if h in blob and a in blob:
                    return ck
        if h and a:
            hits = [ck for ck, cm in channels.items()
                    if h in json.dumps(cm, ensure_ascii=False) and a in json.dumps(cm, ensure_ascii=False)]
            # a name-only hit is not a fixture. The 2026-12-02 Manchester
            # United x Newcastle row was rekeyed onto 2027-01-07|20:00 by these two names alone, and carried a
            # verified possession block onto a fixture a month away. Two teams meet more than once, so a hit
            # only counts when it falls on the row's own date; a row with no other twin stays where it is.
            _row_date = str(ko or k or '')[:10]
            hits = [ck for ck in hits if str(ck).split('|')[0] == _row_date]
            if len(hits) == 1:
                return hits[0]
        return None

    rekeyed = []
    if channels:
        for k in sorted(have):
            m = have[k]
            if k in channels:
                continue
            tgt = twin_of(m)
            if not tgt:
                continue
            cur = have.get(tgt)
            if cur is None:
                m['rekeyed_from'] = m.get('rekeyed_from') or k
                m['match_key'] = tgt
                have[tgt] = m
                rekeyed.append('%s -> %s' % (k, tgt))
            else:
                # 2026-12-06 (parent 03:41Z): two rows for one fixture (the same fotmob id under two
                # keys) merge here instead of one overwriting the other. The row that carries stats
                # wins; otherwise the row already at the match_channels key stays the base. Nothing is
                # dropped: the losing key is recorded in rekeyed_from.
                base = m if (m.get('stats') and not cur.get('stats')) else cur
                for f, v in m.items():
                    if f in ('stats', 'h2h', 'teamInfo', 'match_key'):
                        continue
                    if base.get(f) in (None, '', []) and v not in (None, '', []):
                        base[f] = v
                if m.get('stats') and not cur.get('stats'):
                    base['stats'] = m['stats']
                prev_keys = base.get('rekeyed_from') or []
                if isinstance(prev_keys, str):
                    prev_keys = [prev_keys]
                for kk in list(prev_keys) + [k] + ([m['rekeyed_from']] if isinstance(m.get('rekeyed_from'), str) else (m.get('rekeyed_from') or [])):
                    if kk and kk != tgt and kk not in prev_keys:
                        prev_keys.append(kk)
                base['rekeyed_from'] = prev_keys
                have[tgt] = base
                rekeyed.append('%s -> %s (merged)' % (k, tgt))
            have.pop(k, None)
    for line in rekeyed:
        print('REKEYED %s' % line)

    horizon_past = NOW_DT - datetime.timedelta(days=WINDOW_PAST_DAYS)
    horizon_future = NOW_DT + datetime.timedelta(hours=6)
    wanted = []
    # a fixture that has left match_live.json is still a row in this file, and
    # the stats_backfill list could not reach it: the loop below is the only place a read happens, and it walked
    # live rows only. 14 of the 43 finished fixtures carrying a verified FotMob match id are in exactly that
    # state - the list bought nothing for them. A carried row is offered to the loop only when it has no stats
    # and a backfill entry exists for it, so the list stays closed and no old match is picked up by this path.
    live_rows = list(live.get('rows') or [])
    _live_keys = set(r.get('match_key') for r in live_rows if r.get('match_key'))
    carried_offered = []
    for _ck in sorted(have):
        if _ck in _live_keys or not backfill.get(_ck):
            continue
        _crow = have.get(_ck) or {}
        if _crow.get('stats') or _crow.get('state') == 'id_unverified':
            continue
        live_rows.append({'match_key': _ck,
                          'kickoff_utc': _crow.get('kickoff_utc'),
                          'home_ar': _crow.get('home_name_ar'),
                          'away_ar': _crow.get('away_name_ar'),
                          'status': 'finished',
                          'carried_from': 'match_stats.json (left match_live.json)'})
        carried_offered.append(_ck)
    if carried_offered:
        print('CARRIED_OFFERED %d: %s' % (len(carried_offered), ', '.join(carried_offered[:6])))
    for r in live_rows:
        key = r.get('match_key')
        if not key:
            continue
        mid = str(r.get('ys_match_id') or '') or (have.get(key) or {}).get('fotmob_match_id')
        ko = r.get('kickoff_utc') or ''
        try:
            ko_dt = datetime.datetime.strptime(ko, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=datetime.timezone.utc)
        except Exception:
            ko_dt = None
        # 2026-12-06 (parent 03:41Z): match_live still publishes the old key shape while match_channels
        # has already moved. A live row under a key match_channels does not carry is the same fixture:
        # resolve it here, before the entry is created, or every live row would land as an orphan.
        key_raw = key
        if channels and key not in channels:
            tgt = twin_of({'match_key': key, 'fotmob_match_id': mid,
                           'home_name_ar': r.get('home_ar'), 'away_name_ar': r.get('away_ar'),
                           'kickoff_utc': ko})
            if tgt:
                key = tgt
        old = have.get(key) or {}
        fix = fixes.get(key) or fixes.get(key_raw)
        from_fix = False
        from_resolver = False
        if fix and str(fix.get('kickoff_utc') or '')[:16] not in ('', (channels.get(key) or {}).get('kickoff_utc', ko or '')[:16]):
            # the id was proven for another kickoff: the row's own schedule disagrees with the fixture
            # it was resolved against, so the id does not belong on this row
            print('IDS_KICKOFF_MISMATCH %s | row %s | fix proven at %s'
                  % (key, ((channels.get(key) or {}).get('kickoff_utc') or ko or '?'), fix.get('kickoff_utc')))
            fix = None
        if fix:
            new_id = str(fix['new_id'])
            if str(mid or '') in ('', str(fix.get('old_id') or ''), str(fix.get('supersedes') or ''), new_id):
                if str(mid or '') != new_id:
                    applied.append((key, str(mid or ''), new_id))
                    from_fix = True
                mid = new_id
            else:
                conflicts.append((key, str(mid), new_id))
        # 43 finished fixtures had a verified FotMob match id in
        # data/fotmob_match_ids.json and this file never looked at it - `mid` came from the channel row's
        # ys_match_id and from the previous row only - so they sat on `no_fotmob_id` with the page one lookup
        # away. The resolver's id is used only when the row has none, only when its status is `verified`, and
        # only when the kickoff it was proved against is this row's own kickoff: an id proved for another
        # kickoff is the trap, not the fix.
        if not str(mid or '').strip():
            _res = resolver_ids.get(key) or resolver_ids.get(key_raw) or {}
            _res_ko = str(_res.get('fixture_kickoff_utc') or '')[:16]
            if (_res.get('status') == 'verified' and str(_res.get('fotmob_id') or '').isdigit()
                    and _res_ko and _res_ko == str(ko or '')[:16]):
                mid = str(_res['fotmob_id'])
                from_resolver = True
        # whatever produced the number, a team id is not a match id. This runs on
        # the finished value so the guard covers the live row, the previous row, a fix and a resolver id alike.
        # the guard compared the number with the teams of the live row, and a
        # carried row has no live row at all - its team ids exist only in the key it is being built under - so an
        # inherited team id walked past the guard untouched. The key being built is passed in, which is also the
        # right key for a row rekeyed in this run.
        _mid_before = mid
        mid = live_match_id(dict(r, match_key=key), mid)
        from_live_url = bool(mid) and str(mid) != str(_mid_before or '')
        entry = {
            'match_key': key,
            'kickoff_utc': ko or old.get('kickoff_utc'),
            'home_name_ar': r.get('home_ar') or old.get('home_name_ar'),
            'away_name_ar': r.get('away_ar') or old.get('away_name_ar'),
            'fotmob_match_id': mid or None,
            'coverage_window': ('past' if (ko_dt and ko_dt < NOW_DT) else 'future'),
            'fotmob_id_source': ('live_source_url' if from_live_url else
                                 ('resolver_verified' if from_resolver else
                                  ('verified_fix' if from_fix
                                   else (old.get('fotmob_id_source') or ('ys_id_same_numbering' if mid else None))))),
            'state': old.get('state') or 'not_read',
        }
        if key != key_raw:
            entry['rekeyed_from'] = old.get('rekeyed_from') or [key_raw]
        if old.get('stats'):
            entry['stats'] = old['stats']
            # a carried row kept whatever state string it arrived
            # with, so nine fixtures that carry YSscores numbers were served as state "not_read" -
            # the file said it had never read a match it has numbers for. Nothing would ever correct
            # it: the read queue is built from rows with no stats (needs = not old.get('stats')), so
            # a row that has them is never queued again. A carried row's state is derived from the
            # block it carries, not inherited.
            if entry.get('state') in (None, '', 'not_read'):
                _carried_fot = any('FotMob' in {s.get('source') for s in (row.get('sources') or [])}
                                   for row in entry['stats'])
                _derived = phase_state(r.get('status'), entry.get('kickoff_utc'), NOW_DT, _carried_fot)
                if _derived == 'not_started':
                    # a row that carries numbers is not "not started"
                    _derived = 'finished' if _carried_fot else 'ys_only'
                move_state(entry, old, _derived)
        # a row carried forward kept its numbers and lost the fields that say when
        # they were read and which sources were read for them, so the served file showed 380 rows of stats with no
        # provenance at all - the content never shrank, the statement of where it came from did. A carried row
        # carries its provenance with it; a row read in this run overwrites both below.
        # the record of why a row has no numbers, and of where it moved
        # from, has to survive the build that follows, or the file states a condition and then loses the
        # sentence that explains it. Carried as they are; a read in this run overwrites them below.
        for _carried in ('stats_absent', 'state_was', 'state_since_utc', 'reason', 'retry_after_utc',
                         'stats_unverified'):
            if old.get(_carried) and _carried not in entry:
                entry[_carried] = old[_carried]
        if old.get('read_at_utc'):
            entry['read_at_utc'] = old['read_at_utc']
        if old.get('sources_read'):
            entry['sources_read'] = old['sources_read']
        # the block is built from the source now, not copied: a copy freezes whatever the first cycle saw, and
        # 525 of the centre's 699 rows were telling a viewer there was no meeting while the source held them.
        _h2h_rows, _h2h_carried = merge_h2h(h2h_built.get(key), (old.get('h2h') or {}).get('meetings'),
                                           prev_stamp)
        if _h2h_rows:
            entry['h2h'] = {'meetings': _h2h_rows}
        h2h_built_rows += len(h2h_built.get(key) or [])
        h2h_carried_rows += _h2h_carried
        # `teamInfo` is deliberately NOT carried forward. Every one of the 244 sides it held was read on
        # 2026-12-04T22:43 and its source_url now reads `not_permitted_source`: the block is a frozen copy of a
        # source the owner excludes, and carrying it forward is what kept an eight-day-old banned number on the
        # details screen. A file does not inherit a block whose source is excluded; nothing writes this one any
        # more, so the next build drops it and the rows that used it name the reason instead.
        have[key] = entry

        # 2026-12-08 (parent 02:42 EET): the shape check runs before the id is used for anything. A fixture whose
        # id cannot be a FotMob match id is counted id_unverified and not read: it is not "no id", the row has an
        # id and that id is wrong, and the two states send the reader to different places.
        if id_unusable_shape(mid):
            # no page can exist at this id, so there is nothing to compare - but the shape is not evidence that the
            # row is wrong, and this check never withdraws one. Counted unchecked, read skipped, numbers kept.
            entry['id_check'] = 'unchecked'
            entry['id_check_note'] = ('the id %s is not a FotMob match id shape (digits, %d-%d digits), so there is '
                                      'no page to compare it with; the row keeps what it has'
                                      % (mid, ID_MIN_DIGITS, ID_MAX_DIGITS))
            print('ID_SHAPE_UNUSABLE %s | %s' % (key, mid))
            continue

        if not mid:
            say_why_there_is_no_id(entry, old, id_attempts.get(key) or id_attempts.get(key_raw))
            continue
        if (old.get('state') == 'id_unverified'
                and str(old.get('fotmob_match_id') or '') == str(mid)):
            # this id's page was measured as another match: reading it again buys the same answer and costs a
            # request every build. A different id (a verified fix) re-opens the read.
            continue
        status = (r.get('status') or '').lower()
        bf_entry = backfill.get(key) or backfill.get(key_raw) or {}
        backfill_reason = bf_entry.get('reason')
        has_stats = bool(old.get('stats'))
        bf_ok = backfill_eligible(bf_entry.get('added_at'), NOW_DT, has_stats) if bf_entry else False
        if backfill_reason or old.get('backfill_reason'):
            # set before the window gate, so the record survives: a row read through the backfill list
            # keeps saying why it was read outside the window, otherwise the reason would vanish on the
            # very next cycle and the row would look like any other ys_only match.
            entry['backfill_reason'] = old.get('backfill_reason') or backfill_reason
        if bf_entry and not bf_ok and not has_stats:
            # the window closed and the read never landed: say so on the row and stop trying, instead
            # of queueing the same fixture every cycle.
            entry['backfill_gap'] = (old.get('backfill_gap') or
                                     'backfill window closed with no read: %s' % (backfill_reason or 'no reason recorded'))
        _retry_404 = a_404_gets_another_try(old)
        if not read_allowed(ko_dt, horizon_past, horizon_future, bf_ok, has_stats) and not _retry_404:
            # outside this file's window: keep whatever it had, never claim freshness
            _closed = out_of_window_state(ko_dt, horizon_past, has_stats, entry.get('state'))
            if _closed:
                # this branch wrote the state directly, so the one state a
                # row reaches by leaving the read window was the only move in the file with no record of
                # where it came from. A field that is filled in three places out of four is worse than one
                # that is never filled, because it makes a reader trust the fourth. Every state change in
                # this file goes through move_state.
                entry['stats_absent'] = _closed
                move_state(entry, old, _closed['state'])
            continue
        if status in ('not_started', 'ns', 'postponed', 'cancelled') and not old.get('stats'):
            move_state(entry, old, 'not_started')
            continue
        needs = not old.get('stats')
        if needs and (old.get('state') or '') in ('no_stats_on_page', 'fotmob_unreadable'):
            # a page already measured empty, or a fetch already failed, is not queued again before its own
            # retry_after_utc: see NO_STATS_RETRY_HOURS. Without this the dead rows sit at the head of the
            # queue every run and the fixtures that just finished starve behind them.
            _retry = str(old.get('retry_after_utc') or '')
            if _retry and NOW < _retry:
                needs = False
        # a match read while it was still being played keeps the numbers from that
        # minute forever, because "a finished match is read once and kept" assumes the one read
        # happened after the whistle. Sevilla 6-1 Malaga served minute-39 numbers for three hours
        # this way. A row whose stored state is live while the centre now says finished is a
        # correction of numbers already published, so it is read again - and queued ahead of
        # first-time reads, or the oldest finished fixtures take the whole batch every run.
        # the same clock rule: a row stored live whose kickoff is long past is a correction even when the
        # centre has dropped the row and left no status at all
        ko_row = parse_kickoff(old.get('kickoff_utc') or ko)
        clock_says_over = ko_row is not None and ko_row <= NOW_DT - PHASE_WINDOW
        correction = ((status in ('finished', 'ft') or clock_says_over)
                      and (old.get('state') or '') in ('live', 'ht'))
        if correction and not needs:
            needs = True
        if not needs and status in ('live', 'ht', 'ft'):
            # a live match's numbers move; refresh one read older than 10 minutes
            ra = None
            for s in (old.get('stats') or []):
                ra = (s.get('sources') or [{}])[0].get('read_at_utc')
                if ra:
                    break
            if ra:
                try:
                    age = (NOW_DT - datetime.datetime.strptime(ra, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=datetime.timezone.utc)).total_seconds()
                    needs = age > 600
                except Exception:
                    needs = True
        if needs:
            # a retry does not take a first-time read's slot. It queues at
            # rank 3, behind corrections, first-time finished reads and live refreshes, on its own budget.
            _retry_row = (old.get('state') or '') in ('no_stats_on_page', 'fotmob_unreadable')
            rank = 0 if correction else (3 if _retry_row else (1 if status in ('finished', 'ft') else 2))
            wanted.append((rank, ko, entry, mid, status))

    # corrections (numbers published from a match still in play) first, newest kickoff first: the match
    # that just finished is the one on screen. Then first-time reads of finished fixtures, oldest first.
    corr = sorted([w for w in wanted if w[0] == 0], key=lambda x: x[1] or '', reverse=True)
    rest = sorted([w for w in wanted if w[0] != 0], key=lambda x: (x[0], x[1] or ''))
    wanted = corr + rest
    fetched = 0
    fetched_live = 0
    fetched_finished = 0
    fetched_retry = 0
    for _p, _ko, entry, mid, status in wanted:
        # two budgets, counted apart: live rows and corrections keep the 18 they always had, the finished backlog
        # gets its own 60. One shared counter is what let a finished row wait behind every live refresh.
        if _p == 1:
            if fetched_finished >= FINISHED_BACKLOG_PER_RUN:
                continue
        elif _p == 3:
            if fetched_retry >= NO_STATS_RETRIES_PER_RUN:
                continue
        elif fetched_live >= N_PER_RUN:
            continue
        fetched += 1
        if _p == 1:
            fetched_finished += 1
        elif _p == 3:
            fetched_retry += 1
        else:
            fetched_live += 1
        fm_url = 'https://www.fotmob.com/match/%s' % mid
        # a live row is never served from the cache: the numbers on it are the reason the run exists
        _ttl = 0 if status in ('live', 'ht') else None
        body, how, fm_read_at = cached_fetch(fm_url, 'fm_%s.html' % mid, _ttl)
        # the identity check costs no request: the body is the one this read already fetched.
        pids, fids = page_team_ids(body), fixture_team_ids(entry)
        verdict = id_verdict(pids, fids)
        if verdict == 'unverified':
            move_state(entry, old, 'id_unverified')
            entry['id_check'] = 'unverified'
            entry['id_unverified_reason'] = page_vs_fixture_reason(mid, page_identity(body), entry)
            entry.pop('stats', None)
            print('ID_UNVERIFIED %s | id %s | page ids %s | fixture ids %s'
                  % (entry['match_key'], mid, '/'.join(sorted(pids)), '/'.join(sorted(fids))))
            if how != 'cache':
                time.sleep(SPACING)
            continue
        if verdict == 'partial':
            entry['id_check'] = 'partial'
            entry['id_check_note'] = ('one side of the key is a stale id: ' +
                                      page_vs_fixture_reason(mid, page_identity(body), entry))
        fot = parse_fotmob(body) if body else {'values': {}, 'block_found': False}
        ys_url = 'https://www.ysscores.com/ar/match/%s/x' % mid
        ys_body, ys_how, _ys_read_at = cached_fetch(ys_url, 'ys_%s.html' % mid, _ttl)
        # the gap between reads is owed to the source, not to the disk. A row served from the cache asked
        # nothing of anyone, so a run filling a cache does not pay the source's delay for it - that delay is
        # what kept a build at five minutes whether it read the network or a file.
        if how != 'cache' or ys_how != 'cache':
            time.sleep(SPACING)
        ys = parse_ys_stats(ys_body) if ys_body else {}
        rows = build_rows(fot['values'], ys, fm_url, ys_url, NOW)
        if rows:
            entry['stats'] = rows
            # the record of a condition that has ended is a lie once the
            # condition is gone. A row that comes back with numbers drops the whole record, not just the
            # state string: stats_absent, retry_after_utc, state_was and state_since_utc all go.
            for _stale in ('stats_absent', 'retry_after_utc', 'state_was', 'state_since_utc'):
                entry.pop(_stale, None)
            # a row that comes back with numbers keeps no record of where it was: the whole record is
            # dropped just above, on purpose
            entry['state'] = phase_state(status, entry.get('kickoff_utc'), NOW_DT, bool(fot['values']))
            # the time the page was really read: this run's clock when it was fetched, the cache file's
            # own time when it was reused
            entry['read_at_utc'] = fm_read_at
            entry['sources_read'] = {'fotmob': how, 'ysscores': ys_how,
                                     'fotmob_block': fot['block_found']}
            nv = sum(1 for r in rows if r['status'] == 'verified')
            print('STATS %s | %s | rows %d | verified %d | fotmob %s | ys %s'
                  % (entry['match_key'], entry['state'], len(rows), nv, how, ys_how))
        elif body:
            # a page that was fetched and carried no stats is not a
            # read failure, and calling it one hid the difference between "the network dropped this"
            # and "FotMob has no stats for this fixture". fotmob_unreadable stays for fetch failures
            # only; a page that answered gets its own state and says what was missing from it.
            entry['stats_absent'] = {
                'reason': stats_absence_reason(body, how, ys),
                'page_url': fm_url,
                'read_at_utc': fm_read_at,
            }
            entry['retry_after_utc'] = (NOW_DT + datetime.timedelta(hours=NO_STATS_RETRY_HOURS)
                                        ).strftime('%Y-%m-%dT%H:%M:%SZ')
            move_state(entry, old, 'no_stats_on_page')
            print('STATS %s | %s | no rows (fotmob %s, ys %s) | %s'
                  % (entry['match_key'], entry['state'], how, ys_how, entry['stats_absent']['reason']))
        else:
            # Owner 2026-12-19 (parent 13:39 EET): a row with no fotmob_match_id carried `http 404` as its reason.
            # A page cannot answer 404 for a match that has no id - the row never had a page to fetch. The reason
            # claimed a fetch that could not happen, and it read as absence at the source when it is our own gap.
            if not entry.get('fotmob_match_id'):
                move_state(entry, old, 'no_fotmob_id')
                entry['reason'] = ('no_fotmob_id: this row carries no fotmob match id, so no page was fetched for '
                                   'it and no 404 was ever received')
                entry['retry_after_utc'] = (NOW_DT + datetime.timedelta(hours=NO_STATS_RETRY_HOURS)
                                            ).strftime('%Y-%m-%dT%H:%M:%SZ')
                print('STATS %s | %s | no rows | %s' % (entry['match_key'], entry['state'], entry['reason']))
                continue
            _attempts = int(old.get('read_attempts') or 0) + 1
            entry['read_attempts'] = _attempts
            entry['last_read_at'] = NOW
            entry['last_read_url'] = fm_url
            if _attempts >= RETRY_404_MAX and '404' in str(how):
                move_state(entry, old, 'stats_unreadable_after_3')
                entry['reason'] = ('stats_unreadable_after_3: the page answered 404 on %d attempt(s); the last try '
                                   'was %s on %s' % (_attempts, NOW, fm_url))
                print('STATS %s | %s | no rows | %s' % (entry['match_key'], entry['state'], entry['reason']))
                continue
            move_state(entry, old, 'fotmob_unreadable')
            entry['reason'] = (how if body is None else 'no stats from either source')
            entry['retry_after_utc'] = (NOW_DT + datetime.timedelta(hours=NO_STATS_RETRY_HOURS)
                                        ).strftime('%Y-%m-%dT%H:%M:%SZ')
            print('STATS %s | %s | no rows (fotmob %s, ys %s) | %s'
                  % (entry['match_key'], entry['state'], how, ys_how, entry['reason']))

    _n = FETCH_STATS['hit'] + FETCH_STATS['miss']
    print('page cache: %d fetched, %d from cache, %d misses, %.0f%% hits (ttl %ds, %s, oldest entry %.1fh%s)'
          % (FETCH_STATS['fetch'], FETCH_STATS['hit'], FETCH_STATS['miss'],
             (100.0 * FETCH_STATS['hit'] / _n) if _n else 0.0, STATS_TTL, CACHE, cache_oldest_hours(),
             ', no expiry' if CACHE_NO_EXPIRY else ''))
    base_note = prev.get('note') or ('Per-match team stats, two-source verified (FotMob + YSscores). '
                                    'Values are as the source reports them: no derived values, no units added. '
                                    'A stat absent from every source has no row (never zero).')
    ys_note = (' fotmob_id_source names where the id came from and how far it is proved: ys_number_page_verified ='
               ' the number arrived in the live feed as ys_match_id and the FotMob page itself proved it is this'
               ' fixture; ys_only = there is no page at that number, so the row has no fotmob_match_id and its'
               ' numbers are YSscores\'; ys_number_unverified = the number arrived in the live feed and no run has'
               ' checked it. A row whose id is unproved keeps the numbers it was read with under stats_unverified,'
               ' with stats_state unverified_id and a reason, and ' + TWO_SOURCE_SENTENCE)
    id_note = (' id_check says what is known about a row\'s fotmob_match_id, from the page\'s own schema.org '
               'SportsEvent block compared with the ids the fixture is keyed by: verified = the page is this '
               'fixture; stale_team_id = the page is this fixture and one team id on the key is stale (its numbers '
               'are this fixture\'s, the note names the side); unchecked = no FotMob page at that number, so nothing '
               'could be compared; no_fixture_ids = the key carries no team ids. A row whose page is another match '
               'is not in matches at all: it is listed in id_unverified with the page it landed on, its team ids and '
               'its date, and counted in counts.id_unverified. counts carries the whole accounting for the file.')
    state_note = (' state: finished / live = the page carried stats and the match is in that phase; '
                  'ys_only = only YSscores carries numbers for this fixture; no_fotmob_id = the fixture has no '
                  'FotMob id; fotmob_unreadable = the page could not be read at all (fetch failed); '
                  'no_stats_on_page = the page was fetched and carried no stats - stats_absent names what was '
                  'looked for and not found, with the page and the read time; not_started = not played yet; '
                  'not_read = never read by any run. A row that was read and got nothing (either state) carries '
                  'retry_after_utc and is not read again before it. A row that changed state carries state_was and '
                  'state_since_utc. '
                  'A row is rewritten only when it needs a read: a finished match is read once and kept. '
                  'backfill_reason = the row was read outside the normal window on purpose, and the reason '
                  'is recorded in data/stats_backfill.json, where an entry is eligible for 24 hours from its '
                  'added_at and never after; a row whose window closed with no read carries backfill_gap.')
    # 2026-12-18 (parent 15:07 Cairo): the finished-without-a-row counter needs the centre's own rows. Read once,
    # and `None` when it cannot be read, so the counter says "not measured" instead of a zero it cannot prove.
    try:
        _centre_rows_for_counts = (json.load(open(os.path.join(ROOT, 'match_center.json'), encoding='utf-8'))
                                   .get('matches') or [])
    except Exception as _e:  # noqa: BLE001
        _centre_rows_for_counts = None
        print('WARN match_center.json unreadable (%s): matches_finished_without_a_row is not measured' % _e)

    # ---- key reconciliation against match_channels (the match list) ----
    kept, orphans = {}, []
    dropped_no_time = []
    new_orphans = 0
    if channels:
        ch_by_fm = {}
        for ck, cm in channels.items():
            fmid = str(cm.get('fotmob_match_id') or '')
            if fmid:
                ch_by_fm.setdefault(fmid, ck)
        for k in sorted(have):
            m = have[k]
            if not key_has_time(k):
                cm = channels.get(k)
                if cm is None:
                    for a in list(m.get('rekeyed_from') or []) + list(m.get('legacy_keys') or []):
                        if a in channels:
                            cm = channels[a]
                            break
                if cm is not None:
                    # 42): the match list carries this key, so it is not an orphan.
                    if m.get('stats'):
                        kept[k] = m
                    else:
                        dropped_no_time.append(k)
                    continue
                orphans.append({
                    'match_key': k,
                    'reason': ('match_key carries no kickoff time: the app splits the key on the pipe and reads the '
                               'second field as a time, so the row is unplaceable until the time is announced'),
                    'superseded_by': None,
                    'stats_rows': len(m.get('stats') or []),
                    'row': m,
                })
                new_orphans += 1
                continue
            # the row's key space is the centre's, so a row re-keyed there is still this file's row: find the
            # match_channels row that carries it under any of the row's own keys.
            cm, alias = (channels[k], k) if k in channels else (None, None)
            if cm is None:
                for a in list(m.get('rekeyed_from') or []) + list(m.get('legacy_keys') or []):
                    if a in channels:
                        cm, alias = channels[a], a
                        break
            if cm is not None:
                # match_channels is the truth for the schedule: follow its kickoff, keep what we had
                cko = cm.get('kickoff_utc')
                if cko and m.get('kickoff_utc') and cko != m['kickoff_utc']:
                    # 2026-12-11 (parent): setdefault kept whatever the key held, so a row carrying
                    # `kickoff_corrected_from: null` lost the correction this line was about to record - presence
                    # was read as "already recorded". The question is whether a moment is on the row, not whether
                    # the key exists.
                    if not str(m.get('kickoff_corrected_from') or '').strip():
                        m['kickoff_corrected_from'] = m['kickoff_utc']
                    m['kickoff_utc'] = cko
                kept[k] = m
                continue
            fmid = str(m.get('fotmob_match_id') or '')
            sup = twin_of(m)
            orphans.append({
                'match_key': k,
                'reason': ('duplicate of %s: same fotmob match id, and that key is the one match_channels carries'
                           % sup) if sup else ('no row in match_channels carries this key or its fotmob match id'),
                'superseded_by': sup,
                'stats_rows': len(m.get('stats') or []),
                'row': m,
            })
    else:
        kept = have

    # the owner reads the reads off the run instead of inferring them from the
    # file: how many fetches this run spent, split by the two budgets, and what the queue still holds.
    print('STATS_READS live=%d finished=%d caps live=%d finished=%d queued=%d'
          % (fetched_live, fetched_finished, N_PER_RUN, FINISHED_BACKLOG_PER_RUN, len(wanted)))
    # ---- state refresh (parent 03:41Z: a finished match must not read not_started) ----
    # state was carried from the previous row and only rewritten when a row was actually read, so a
    # row created before kick-off kept saying not_started after the match ended (44 such rows on the
    # 23:48Z file, 9 of them carrying stats). Recompute it from the clock and from match_live's
    # status every run, for every row, read or not. postponed/cancelled keep not_started: they really
    # have not started.
    live_status = {}
    for r in (live.get('rows') or []):
        if r.get('match_key'):
            live_status[r['match_key']] = (r.get('status') or '').lower()

    def live_state_of(m):
        for a in [m.get('match_key')] + list(m.get('rekeyed_from') or []) + list(m.get('legacy_keys') or []):
            if a and a in live_status:
                return live_status[a]
        for a in [m.get('match_key')] + list(m.get('rekeyed_from') or []) + list(m.get('legacy_keys') or []):
            st = str((channels.get(a) or {}).get('status') or '').lower()
            if a and st:
                return st
        return ''
    state_fixed = 0
    for m in kept.values():
        if m.get('state') != 'not_started':
            continue
        st = live_state_of(m)
        if st in ('postponed', 'cancelled', 'canceled'):
            continue
        ko = m.get('kickoff_utc')
        try:
            ko_dt = datetime.datetime.strptime(ko, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=datetime.timezone.utc)
        except Exception:
            continue
        if ko_dt > NOW_DT - PHASE_WINDOW:      # one window, named once: PHASE_WINDOW
            continue  # a match that kicked off less than 3h ago can still be starting late
        m['state_corrected_from'] = 'not_started'
        move_row_state(m, 'finished' if (m.get('stats') and st in ('finished', 'ft')) else 'not_read')
        state_fixed += 1
    print('STATE_FIX rows moved off not_started: %d' % state_fixed)

    # unkeyed_fixtures is a diagnostic: an entry whose key match_channels now carries is stale
    unkeyed, resolved = [], []
    for entry in (prev.get('unkeyed_fixtures') or []):
        key = str(entry).split(' (')[0].strip()
        if channels and key in channels:
            resolved.append(key)
        else:
            unkeyed.append(entry)
    for k in resolved:
        print('UNKEYED_RESOLVED %s (match_channels carries it now)' % k)

    # 2026-12-06 (parent 03:55Z): key_map is cumulative. A key published as an alias in an earlier
    # cycle stays in the map after its row settles: a consumer holding the pre-migration key can show
    # up at any time, and a map that shrinks re-opens exactly the window it was added to close.
    # 2026-12-06 (parent 03:58Z): two rows carrying one fotmob_match_id are one match counted twice.
    # Clean it at build time and keep the newest `updated` instead of letting the guard block the
    # commit: a lane that cannot publish because of 16 rows is worse than 16 rows for one cycle. The
    # losing key goes into the winner's rekeyed_from, so key_map still resolves a client holding it.
    def _u(m):
        return str(m.get('updated') or m.get('updated_at') or '')
    by_fm = {}
    dropped_dups = []
    for k in sorted(kept, key=lambda x: _u(kept[x])):
        m = kept[k]
        fm = str(m.get('fotmob_match_id') or '')
        if not fm:
            continue
        cur = by_fm.get(fm)
        if cur is None:
            by_fm[fm] = k
            continue
        a, b = kept[cur], kept[k]
        # keep the row that has stats; between equals, the newer `updated` (the loop goes oldest first)
        winner, loser = (a, b) if (a.get('stats') and not b.get('stats')) else (b, a)
        wkey = cur if winner is a else k
        lkey = k if winner is a else cur
        if loser.get('stats') and not winner.get('stats'):
            winner['stats'] = loser['stats']
        prev_keys = winner.get('rekeyed_from') or []
        if isinstance(prev_keys, str):
            prev_keys = [prev_keys]
        for kk in [lkey] + ([loser['rekeyed_from']] if isinstance(loser.get('rekeyed_from'), str)
                            else (loser.get('rekeyed_from') or [])):
            if kk and kk != wkey and kk not in prev_keys:
                prev_keys.append(kk)
        if prev_keys:
            winner['rekeyed_from'] = prev_keys
        kept[wkey] = winner
        kept.pop(lkey, None)
        by_fm[fm] = wkey
        dropped_dups.append('%s (kept %s)' % (lkey, wkey))
    for line in dropped_dups:
        print('DEDUP_DROPPED %s' % line)

# ---- the file's key space is the centre's ------------------------------------------------------------
    # match_stats and match_center named the same fixture two ways and
    # shared only 46 keys of 366, so a client holding a centre key found no stats. A stats row now takes the centre
    # key of the row that shares its kickoff_utc and both Arabic names exactly, one candidate or nothing, and keeps
    # every key it arrived under in rekeyed_from so key_map still resolves a client holding the old one.
    # match_stats is a join, not a source. It computes no key and no kickoff of its own:
    # both come from the centre row for the same fixture. The join is the two clubs, because a kickoff correction
    # moves the kickoff and the date too, and joining on the kickoff is what left this file naming a time the centre
    # had already withdrawn. A name pair that matches more than one centre row joins nothing.
    # 2026-12-12: the centre now prints the age group on a youth fixture (تحت 17, derived from the competition by
    # team_display_names), so the same club reads إيطاليا on a stats row read before that change and إيطاليا تحت 17
    # on the centre row. The marker is a property of the fixture, not of the club, so the join reads the bare name
    # on both sides. A pair that exists both senior and youth then becomes ambiguous and joins nothing - the rule
    # this block already applies to any shared pair, rather than letting a senior إيطاليا take a youth fixture.
    centre_by_names, ambiguous = {}, set()
    try:
        for r in (json.load(open(os.path.join(ROOT, 'match_center.json'), encoding='utf-8')).get('matches') or []):
            nk = (_bare_for_join(r.get('home_ar')), _bare_for_join(r.get('away_ar')))
            if not all(nk) or not r.get('match_key'):
                continue
            if nk in centre_by_names:
                ambiguous.add(nk)
            centre_by_names[nk] = r
    except Exception as e:
        print('WARN match_center.json unreadable (%s): rows keep their own keys' % e)
    for nk in ambiguous:
        centre_by_names.pop(nk, None)
    rekeyed_centre = copied = 0
    for old in list(kept):
        m = kept[old]
        c = centre_by_names.get((_bare_for_join(m.get('home_name_ar')),
                                 _bare_for_join(m.get('away_name_ar'))))
        if not c:
            continue
        if c.get('kickoff_utc') != m.get('kickoff_utc') or c.get('date') != m.get('date'):
            m['kickoff_utc'] = c.get('kickoff_utc')
            if c.get('date'):
                m['date'] = c.get('date')
            copied += 1
        nk = c.get('match_key')
        if not nk or nk == old or nk in kept:
            continue
        olds = ([m['rekeyed_from']] if isinstance(m.get('rekeyed_from'), str)
                else list(m.get('rekeyed_from') or []))
        if old not in olds:
            olds.append(old)
        m['rekeyed_from'] = olds
        m['match_key'] = nk
        kept[nk] = m
        kept.pop(old)
        rekeyed_centre += 1
    print('REKEY_CENTRE rows moved onto the centre key: %d | kickoffs taken from the centre: %d | ambiguous name '
          'pairs %d' % (rekeyed_centre, copied, len(ambiguous)))

    # the name join above misses a fixture whose two spellings differ, and the
    # missed row keeps a kickoff the centre has withdrawn. The ids never disagree, so the pair runs second and wins.
    try:
        _centre_rows = json.load(open(os.path.join(ROOT, 'match_center.json'), encoding='utf-8')).get('matches') or []
    except Exception as e:
        _centre_rows = []
        print('WARN match_center.json unreadable (%s): ids are not joined' % e)
    _by_id = rekey_to_centre_by_ids(kept, _centre_rows)
    print('REKEY_BY_IDS rows moved onto the centre key: %d | kickoffs taken from the centre: %d | dates filled: %d | '
          'dropped as duplicates: %d' % (_by_id['moved'], _by_id['kickoff_from_centre'], _by_id['date_from_centre'],
                                         _by_id['dropped']))
    # one row the centre cannot key froze this whole file for six runs, because nothing
    # said the row was a known gap rather than a defect. The number is printed every run and carried in counts, so
    # the rows sitting outside the app key are read from the log instead of discovered by a failed gate.
    print('JOIN_GAP %d row(s) the centre carries but cannot key (its kickoff is unknown): %s'
          % (_by_id['unkeyable'], ', '.join(sorted(_by_id['unkeyable_keys'])[:6]) or 'none'))

    try:
        _centre_doc = json.load(open(os.path.join(ROOT, 'match_center.json'), encoding='utf-8'))
    except Exception as e:
        _centre_doc = {}
        print('WARN match_center.json unreadable (%s): no competition label is applied in this build' % e)
    _labelled, _untouched = apply_competition_labels(list(kept.values()), _centre_doc)
    print('COMPETITION labels from the centre: %d | rows the centre does not carry, left as they are: %d'
          % (_labelled, _untouched))
    # 2026-12-12 (parent, publisher): a row for a fixture the centre recorded as out_of_scope_34 is not a row this
    # file serves. It is not deleted as if it never existed: it is an accounted drop, the way a withdrawn row is,
    # so the no-shrink guard reads it as a row that left on purpose and `stats_guard` stops seeing rows the app
    # cannot key. The counter prints how many rows it looked at and how many keys the record holds, so a run that
    # drops nothing because the file is missing reads as that and not as a clean fence.
    _scope_keys, _scope_rows, _scope_note = load_scope_dropped(ROOT)
    _centre_keys = {str(r.get('match_key') or '') for r in (_centre_doc.get('matches') or [])}
    _looked_at = len(kept)
    scope_dropped_keys = drop_out_of_scope(kept, _scope_keys, _centre_keys)
    print('SCOPE_DROPPED looked at %d row(s) against %d recorded out_of_scope_34 key(s) in %d row(s) (%s): '
          'dropped %d | kept %d'
          % (_looked_at, len(_scope_keys), _scope_rows, _scope_note, len(scope_dropped_keys), len(kept)))
    type_fixed = sum(1 for m in kept.values() if normalise_stat_types(m))
    print('STATS_TYPES rows normalised to one type per key: %d' % type_fixed)

    # 2026-12-08 (parent 02:42 EET): rows read before the gate existed keep their place until a run re-reads them,
    # and a finished match is read once. data/fotmob_identity.json carries the page-vs-key result measured over
    # every finished row that has numbers, so a row whose page is another match stops shipping on the next build
    # instead of waiting for a read that will never come.
    identity = load_identity()
    id_counts = apply_identity(kept, identity)
    ys_counts = label_ys_ids(kept)

    key_map = {}
    prev_km = prev.get('key_map') or {}
    if isinstance(prev_km, dict):
        for k, v in prev_km.items():
            if k and v:
                key_map[str(k)] = v
    for m in kept.values():
        olds = ([m['rekeyed_from']] if isinstance(m.get('rekeyed_from'), str)
                else (m.get('rekeyed_from') or []))
        for k in olds:
            if k and k != m.get('match_key'):
                key_map[str(k)] = m['match_key']
    for k in list(key_map):  # follow a chain (old -> mid -> new) so nobody has to resolve twice
        seen, cur = {k}, key_map[k]
        while cur in key_map and cur not in seen:
            seen.add(cur)
            cur = key_map[cur]
        key_map[k] = cur
    key_map = {k: v for k, v in key_map.items() if k != v}
    # every target must be a key something actually carries: a map that points at a key nobody serves is the
    # same dead end it was meant to close (46 of 393 targets were alive before this)
    # a target must be a key a row actually carries (stats_guard invariant 5). A row withdrawn for a wrong id
    # no longer carries its key, so a mapping onto it is the same dead end the map was added to close.
    alive = set(m.get('match_key') for m in kept.values() if m.get('state') != 'id_unverified')
    dead = sum(1 for v in key_map.values() if v not in alive)
    key_map = {k: v for k, v in key_map.items() if v in alive}
    print('KEYMAP alive targets %d | dropped %d dead target(s)' % (len(key_map), dead))

    print('IDS_APPLIED %d | conflicts %d' % (len(applied), len(conflicts)))
    for line in applied:
        print('IDS_FIXED %s | %s -> %s' % line)
    for line in conflicts:
        print('IDS_CONFLICT %s | keeps %s | fix proposed %s' % line)
    # a field that covers fewer rows after a run means this build dropped something: publish nothing
    unplayed_dropped = drop_stats_on_unplayed(list(kept.values()), NOW_DT)
    if unplayed_dropped:
        print('STATS_DROPPED_UNPLAYED %d: %s'
              % (len(unplayed_dropped), ', '.join(sorted(unplayed_dropped)[:6])))
    prev_rows = prev.get('matches') or []
    # a row this build dropped because the centre recorded its fixture as out_of_scope_34 is an accounted drop on
    # all three counts, exactly like a withdrawn row: it left because it is not one of the followed competitions,
    # not because the build lost it.
    _prev_by_key = {m.get('match_key'): m for m in prev_rows}
    _scope_in_prev = [_prev_by_key[k] for k in scope_dropped_keys if k in _prev_by_key]
    scope_ids = sum(1 for m in _scope_in_prev if m.get('fotmob_match_id'))
    scope_stats = sum(1 for m in _scope_in_prev if m.get('stats'))
    scope_count = len(_scope_in_prev)
    id_unverified_rows = [m for m in kept.values() if m.get('state') == 'id_unverified']
    prev_stats_by_key = {m.get('match_key'): bool(m.get('stats')) for m in prev_rows}
    # a row taken off the wire for a wrong id is an accounted drop, not a shrinking file: the guard compares
    # against what the file carried plus what this build deliberately withdrew, and prints the number.
    withdrawn_stats = (sum(1 for m in id_unverified_rows if prev_stats_by_key.get(m.get('match_key')))
                       + len(unplayed_dropped)
                       + ys_counts['stats_demoted'])
    withdrawn_ids = ys_counts['ids_withdrawn']
    # Pipeline parent 2026-12-11: only a row this build moved out of `matches[]` counts as moved. An orphan the
    # previous file already carried was never in before_ids or before_stats, so counting it on the after side would
    # inflate the count and let a real loss hide behind a row that was already off the wire last build.
    prev_keys = set(m.get('match_key') for m in prev_rows)
    moved_orphans = [o for o in orphans if (o.get('row') or {}).get('match_key') in prev_keys]
    orphan_ids = sum(1 for o in moved_orphans if (o.get('row') or {}).get('fotmob_match_id'))
    orphan_stats = sum(1 for o in moved_orphans if (o.get('row') or {}).get('stats'))
    before_ids = sum(1 for m in prev_rows if m.get('fotmob_match_id'))
    after_ids = sum(1 for m in kept.values() if m.get('fotmob_match_id'))
    before_stats = sum(1 for m in prev_rows if m.get('stats'))
    after_stats = sum(1 for m in kept.values() if m.get('stats'))
    if not withdraw_ceiling_ok(len(id_unverified_rows)):
        print('GUARD_REFUSED withdrawn %d exceeds ceiling %d: that many fixtures off the wire in one build is a '
              'data incident, not a repair - nothing written'
              % (len(id_unverified_rows), WITHDRAW_CEILING))
        # the build is refused before it assembles its document, so there is no would-be count to record; the
        # block says so rather than carrying a zero that would read as "this build would have published nothing"
        record_refusal(out_path, prev, nonnull(prev), 'not computed',
                       why='withdrawn %d exceeds ceiling %d' % (len(id_unverified_rows), WITHDRAW_CEILING))
        return 3
    if not guard_allows(before_ids, after_ids, before_stats, after_stats, withdrawn_stats,
                        len(prev_rows), len(kept), len(moved_orphans), withdrawn_ids=withdrawn_ids,
                        orphan_ids=orphan_ids, orphan_stats=orphan_stats, scope_ids=scope_ids,
                        scope_stats=scope_stats, scope_count=scope_count):
        print('GUARD_REFUSED fotmob ids %d -> %d (+%d withdrawn, +%d moved to orphans) | rows with stats %d -> %d'
              ' (+%d withdrawn, +%d moved to orphans) | rows %d -> %d (+%d moved to orphans): nothing written'
              % (before_ids, after_ids, withdrawn_ids, orphan_ids, before_stats, after_stats, withdrawn_stats,
                 orphan_stats, len(prev_rows), len(kept), len(moved_orphans)))
        record_refusal(out_path, prev, nonnull(prev), 'not computed',
                       why='fotmob ids %d -> %d | rows with stats %d -> %d | rows %d -> %d'
                           % (before_ids, after_ids, before_stats, after_stats, len(prev_rows), len(kept)))
        return 3
    if id_unverified_rows:
        print('ID_WITHDRAWN %d fixture(s) whose page is another match: %s'
              % (len(id_unverified_rows),
                 ', '.join(sorted(m.get('match_key') or '' for m in id_unverified_rows)[:6])))
    _fot_fixed, _fot_refused = repair_fotmob_ids(kept, live.get('rows') or [])
    if _fot_fixed or _fot_refused:
        print('FOTMOB_IDS repaired %d row(s) from their own page | %d refused a team id and published it empty'
              % (_fot_fixed, _fot_refused))
    if STALE_NO_STATS_CLAUSE in base_note:
        base_note = base_note.replace(STALE_NO_STATS_CLAUSE, 'and ' + TWO_SOURCE_SENTENCE)
    # A row that ships with no stats says why, in the row itself. 39 of the 41 empty rows on the served file at
    # 2026-12-11T10:46Z carried no stats_absent and no reason: a state is not a reason, and `stats_empty_unrecorded`
    # counted them as silent. The reason is derived from the state the row already has, so nothing new is measured -
    # a reader can tell "not started yet" from "nothing to read" without opening the lane's log.
    # The two numbers that did not agree on the served file at 2026-12-11T10:46Z: counts.stats_empty said 86 while
    # the published rows carried 41 with no stats. Both are read from kept.values() with the same predicate, so the
    # difference is something between the two - a row counted and then not shipped. Printed side by side, because a
    # counter nobody can reconcile with the file is the same defect as a counter that says zero.
    _pub = [m for m in kept.values() if m.get('state') != 'id_unverified']
    _pub_empty = [m for m in _pub if not m.get('stats')]
    print('stats empty: counted %d of %d kept rows | published %d rows, %d of them empty'
          % (len([m for m in kept.values() if m.get('state') != 'id_unverified' and not m.get('stats')]),
             len(kept), len(_pub), len(_pub_empty)))
    if len(_pub_empty) != len([m for m in kept.values()
                               if m.get('state') != 'id_unverified' and not m.get('stats')]):
        print('stats empty: THE TWO NUMBERS DISAGREE - the count is not the file')
    _stats_key_ignored = published_state.stats_key_ignored({'matches': list(kept.values())})
    _stat_value_not_numeric = published_state.stat_value_not_numeric({'matches': list(kept.values())})
    # 2026-12-12 21:13 (parent): `test_stats_join_key` refused a build with a duplicate match_key and named only
    # the count. A first attempt counted duplicates over `kept.values()` and found none - 401 rows, 0 duplicates -
    # while the shipped list held 398 rows and one repeated key, because a later pass writes `match_key` onto a row
    # without re-keying the dict. So the count has to be taken from the list that actually ships, which is this one.
    # 2026-12-13 (parent 01:45): two entries in `kept` can carry the same match_key because the map is keyed by the
    # id the row was found under, not by the key it ships with. Measured: 419 rows for 418 keys, the duplicate being
    # 2026-12-12|17:30|ys:101918|ys:101916 - the same fixture tickGuard flags as a stale LIVE. The row with the
    # richer record wins (stats first, then the one the centre carries), the other is counted and named, and the
    # file ships one row per key. A duplicate is dropped here, not in a test.
    _by_key = {}
    _dup_dropped = []
    for _m in kept.values():
        if _m.get('state') == 'id_unverified':
            continue
        _k = _m.get('match_key')
        if _k not in _by_key:
            _by_key[_k] = _m
            continue
        _have = _by_key[_k]
        _better = _m if (bool(_m.get('stats')), bool(_m.get('fotmob_match_id'))) > \
                         (bool(_have.get('stats')), bool(_have.get('fotmob_match_id'))) else _have
        _loser = _have if _better is _m else _m
        _by_key[_k] = _better
        _dup_dropped.append({'match_key': _k, 'dropped': _loser.get('state') or 'unstated',
                             'kept': _better.get('state') or 'unstated'})
    print('duplicate_match_keys: %d key(s) carried two rows and one was dropped, out of %d row(s) examined'
          % (len(_dup_dropped), len(kept)))
    for _d in _dup_dropped[:6]:
        print('  DUP %s | dropped %s | kept %s' % (_d['match_key'], _d['dropped'], _d['kept']))
    _shipping_rows = sorted([m for m in _by_key.values() if m.get('state') != 'id_unverified'],
                            key=lambda m: (m.get('match_key') or ''))
    # 2026-12-13 (parent): this pass ran over `kept` while the document ships `_shipping_rows`, and a row that
    # reached the file through `_by_key` kept no reason at all - one row, 2026-12-07|16:00|ys:6585|ys:78789, on the
    # served file. A row that ships with no stats says why, in the row itself, and the pass runs on what ships.
    # 2026-12-13 (parent 23:08): `teamInfo` was read from FotMob team pages, which the owner excludes, and nothing
    # writes it any more - but one row, 2026-12-04|14:00|ys:201142|ys:1068865, still carried a block read on
    # 2026-12-04T22:43 because that row has not been rebuilt since. A value still on screen from a writer that no
    # longer runs is worse than a missing one: it is dropped here, by name, and counted so the drop is visible.
    _banned_block = [m.get('match_key') for m in _shipping_rows
                     if str(((m.get('teamInfo') or {}).get('home') or {}).get('source_url') or '') ==
                     'not_permitted_source']
    for _m in _shipping_rows:
        _m.pop('teamInfo', None)
    # 2026-12-13 (parent 23:09): the block the app actually reads, built here from permitted material. The app
    # parses `matches[].teamInfo` out of this file by match_key, so the block has to be written here and nowhere
    # else. A row with nothing to say gets no block rather than an empty one.
    try:
        _scorers_doc = json.load(open(os.path.join(ROOT, 'competition_scorers.json'), encoding='utf-8'))
    except Exception as _e:
        _scorers_doc = None
        print('WARN competition_scorers.json unreadable (%s): the club block publishes no competition list' % _e)
    try:
        import club_name_key as _cnk
    except Exception:
        _cnk = None
    _ti_rows = _ti_top = _ti_rating = 0
    for _m in _shipping_rows:
        _b = team_numbers_block(_m, _centre_rows, _scorers_doc, _cnk)
        if not _b:
            continue
        _m['teamInfo'] = _b
        _ti_rows += 1
        if any('in_competition_top20' in (_b.get(_s) or {}) for _s in ('home', 'away')):
            _ti_top += 1
        if (_b.get('absent_global') or {}).get('team_rating'):
            _ti_rating += 1
    print('teamInfo: %d row(s) carry the club block | %d name a competition top-20 player | '
          '%d carry the team_rating absence' % (_ti_rows, _ti_top, _ti_rating))
    if _banned_block:
        print('teamInfo dropped from %d row(s) read off an excluded source: %s'
              % (len(_banned_block), ', '.join(str(k) for k in _banned_block[:5])))
    for _m in _shipping_rows:
        if _m.get('stats'):
            continue
        # 2026-12-16 (parent 11:03 Cairo): a row whose state is fotmob_unreadable already carries its reason in
        # `reason` ("http 404"), and this loop skipped it because it only wrote stats_absent when BOTH were missing.
        # Measured on the served file: 40 empty rows, 1 with no stats_absent, and that row's reason sitting one key
        # away - so the counter called a row with a stated reason "unrecorded". The reason the row already states is
        # the reason stats_absent carries; a state is never promoted to a reason, and nothing is invented when both
        # are missing.
        if not _m.get('stats_absent'):
            _why = _m.get('reason') or EMPTY_STATS_REASON.get(_m.get('state')) or (
                'no stats for this fixture and the row records no reason beyond its state')
            _m['stats_absent'] = {'state': _m.get('state'), 'reason': _why}
    # Parent 2026-12-16 15:18 (Cairo): the fill above is a rule with no guard, and a rule written without a guard
    # is executed wrongly. Measured on the served match_stats.json at 12:51:09Z: 436 rows, 40 with empty stats, 0
    # of them without a reason in stats_absent/reason/state - the fill works. What was missing is the refusal: a row
    # that ships with empty stats and an empty stats_absent is a row telling the screen nothing and saying nothing
    # about why. One field for counting (stats_absent), the human reason beside it in reason.
    # 2026-12-18 (parent 09:11 Cairo): a state that names an outcome cannot sit on a row whose outcome has not
    # arrived. Counted and printed, not rewritten in silence.
    _not_played_future = rewrite_not_played_on_a_future_kickoff(_shipping_rows, NOW_DT)
    if _not_played_future:
        print('not_played on a future kickoff rewritten to not_started: %d row(s): %s'
              % (len(_not_played_future), ', '.join(_not_played_future[:5])))
    _absent_missing = [str(_m.get('match_key')) for _m in _shipping_rows
                       if not _m.get('stats') and not _m.get('stats_absent')]
    print('stats_absent_missing: %d row(s) carry no stats and say nothing about why' % len(_absent_missing))
    if _absent_missing:
        print('::error:: %d row(s) ship with no stats and no stats_absent: %s'
              % (len(_absent_missing), ', '.join(_absent_missing[:5])))
        print('refusing to write match_stats.json: %d row(s) carry no stats and no reason' % len(_absent_missing))
        raise SystemExit(2)
    # The count is taken by a function so it can run on the list that actually ships. It has to: the merge below
    # replaces doc['matches'] with the disk's rows carried in, and that pass is what took the shipped list from 396
    # rows to 398 with one repeated key while this print, taken before it, still said 396 and no duplicates.
    def _duplicate_key_report(rows):
        # 2026-12-13 (parent 02:01): a row with no match_key was skipped here, so the report said "0 duplicate
        # key(s)" about 419 rows the test counted as 418 keys. `set()` folds every empty key into one value, so a
        # keyless row reads as a duplicate and the report that was written to catch this could not see it. Empty
        # keys are counted on their own line and returned with the duplicates, so the caller drops both.
        _d, _s = [], {}
        for _m in rows:
            _k = str(_m.get('match_key') or '')
            if not _k:
                _d.append(('', _m, _m))
                continue
            if _k in _s:
                _d.append((_k, _s[_k], _m))
            else:
                _s[_k] = _m
        print('STATS_DUPLICATE_KEYS looked at %d shipping row(s) | duplicate key(s): %d%s'
              % (len(rows), len(_d),
                 ''.join('\n   %s | row A: state=%s kickoff=%s updated=%s | row B: state=%s kickoff=%s updated=%s'
                         % (k, (a.get('state') or '-'), (a.get('kickoff_utc') or '-'), (a.get('updated') or '-'),
                            (b.get('state') or '-'), (b.get('kickoff_utc') or '-'), (b.get('updated') or '-'))
                         for k, a, b in _d[:6])))
        return _d
    doc = {
        'schema': 1,
        'block': 'match_stats',
        'updated_at': NOW,
        'note': (base_note if 'state: finished' in base_note else base_note + state_note)
                + ('' if 'id_check says' in base_note else id_note)
                + ('' if 'fotmob_id_source names' in base_note else ys_note),
        'sources': prev.get('sources'),
        # a row whose page is another match does not ship: it stays in `kept` to be re-checked, and it is
        # counted here with the reason, so the number on the wire and the number of withdrawn rows are one story.
        'matches': _shipping_rows,
        'counts': {
            'rows': len([m for m in kept.values() if m.get('state') != 'id_unverified']),
            'id_verified': id_counts['verified'],
            'id_stale_team_id': id_counts['stale_team_id'],
            'id_unverified': id_counts['unverified'],
            'id_unchecked': id_counts['unchecked'],
            'id_no_fixture_ids': id_counts['no_fixture_ids'],
            'id_not_checked': id_counts['not_checked'],
            # a row that leaves the file must leave a mark in the file it left. Both of
            # these were printed to the log and never reached counts, so four rows left stats in the 05:01 rekey
            # and the file said nothing about it - a reader could not tell a row never fetched from a row dropped.
            'dropped_no_time': len(dropped_no_time),
            'dropped_dups': len(dropped_dups),
            # rows the centre carries but cannot key: they ship on the key they already have, and this is the
            # number of them, so an exception is a counted exception and never a silent one.
            'join_gap': _by_id['unkeyable'],
            # `join_gap` counts a row that is missing; these count a row that is there and holds nothing. Measured
            # 2026-12-11T08:44Z: 353 rows, 40 with no `stats` at all, and `join_gap` 0 while those 40 sat inside it -
            # a counter that says the join is clean while a tenth of the file is empty. `stats_empty_unrecorded` is
            # the part that says nothing about why: 39 of the 40 on that file. A row with no reason is a counted
            # state, not a zero, because a silent empty row cannot be told from a fetched one that failed.
            # 2026-12-13 (parent): both counted `kept` while the document ships `_shipping_rows`, so the counter
            # described a population the file does not carry - it read 128 on a served file where 48 rows had
            # `stats: null`. A counter is only a measurement of the file if it is taken over the file.
            'stats_empty': len([m for m in _shipping_rows if not m.get('stats')]),
            # 2026-12-18 (parent 15:07 Cairo): the counters above say why a row that is here is empty. This one says
            # how many finished matches are not here at all. `None` when the centre could not be read - not zero.
            'matches_finished_without_a_row': finished_without_a_row(_shipping_rows, _centre_rows_for_counts),
            'stats_empty_unrecorded': len([m for m in _shipping_rows
                                           if not m.get('stats') and not m.get('stats_absent')]),
            # the id's own accounting, in the four states the file can be in: a number the page proved, a number
            # with no page, a number nothing checked, and the numbers held back because of the last one.
            'ys_number_page_verified': ys_counts['page_verified'],
            'ys_only': ys_counts['ys_only'],
            'ys_number_unverified': ys_counts['unverified'],
            'stats_unverified_id': ys_counts['stats_demoted'],
            # 2026-12-11 (state contract §7.1, §S4): two counters the app's own reader makes necessary. `Books.kt`
            # shows only the fourteen keys in its SHOW list and drops any stat row whose home or away is not a
            # number (`toDoubleOrNull() ?: continue`). Both facts are published as numbers instead of being
            # discovered by a reader who wonders why a row is missing.
            'stats_key_ignored': _stats_key_ignored,
            'stat_value_not_numeric': _stat_value_not_numeric,
        },
        # the keys themselves, capped and with the real total beside the cap so a truncated list is never read as
        # the whole of it
        'dropped': {
            'no_time': {'total': len(dropped_no_time), 'keys': sorted(dropped_no_time)[:50]},
            'dups': {'total': len(dropped_dups), 'keys': dropped_dups[:50]},
        },
        'id_unverified': sorted(
            [{'match_key': m.get('match_key'), 'fotmob_match_id': m.get('fotmob_match_id'),
              'home_name_ar': m.get('home_name_ar'), 'away_name_ar': m.get('away_name_ar'),
              'kickoff_utc': m.get('kickoff_utc'), 'reason': m.get('id_unverified_reason')}
             for m in id_unverified_rows], key=lambda m: m.get('match_key') or ''),
        'orphans': orphans,
        # 2026-12-06 (parent 03:55Z): the old -> new key for every row this run re-keyed, so a consumer
        # still joining on the pre-migration key can map instead of finding nothing.
        'key_map': key_map,
        'unkeyed_fixtures': unkeyed,
    }
    # 2026-12-10 (owner): the published note described the rule as it was before a disagreeing field left `stats`,
    # so it named the wrong home for it and called a single-source field withheld. Corrected where it is read.
    if CONFLICT_NOTE_OLD in doc['note']:
        doc['note'] = doc['note'].replace(CONFLICT_NOTE_OLD, CONFLICT_NOTE_NEW)
    # this file has several writers and a run can outlive another lane's push - the same
    # shape that put a post-whistle entry back on lineups_index.json at 03:18Z. The rows this run changed are merged
    # field by field onto the document that is on disk now: a row it did not touch keeps what the file says, a row it
    # touched keeps every field it did not change (another lane's state_was survives a cycle that only moved a
    # score), and only the rows it withdrew leave the list.
    try:
        with open(out_path, encoding='utf-8') as fh:
            _disk = json.load(fh)
    except Exception:  # noqa: BLE001 - no readable file means nothing newer to merge onto
        _disk = None
    if isinstance(_disk, dict) and isinstance(_disk.get('matches'), list):
        # `stats_conflicts` is a record a run does not re-derive: the two readings were taken once, and the row is
        # rebuilt without them every cycle after that. The merge carries it while the built row says nothing about
        # it, and an explicit list (including an empty one) is the only thing that replaces or clears it - so a
        # disagreement stays on the file until a fresh read settles it, instead of vanishing with the cycle that
        # happens to rebuild the row.
        doc['matches'] = lineup_index_merge.merge_rows(_disk['matches'], (prev or {}).get('matches') or [],
                                                      doc['matches'],
                                                      carry=('stats_conflicts', 'stats_unverified'))
        # The merge is the last pass that can add a row, so the duplicate count is taken here, on the list that
        # ships, and nowhere earlier.
        _dups = _duplicate_key_report(doc['matches'])
        # 2026-12-13: the report was taken and thrown away, so it counted the defect it exists to catch and shipped
        # it anyway. The rows it names are dropped from the list that ships: the second row of a duplicated key and
        # any row carrying no key at all (which `set()` folds into one value, which is why 419 rows read as 418).
        if _dups:
            _drop = {id(_b) for _k, _a, _b in _dups}
            doc['matches'] = [m for m in doc['matches'] if id(m) not in _drop]
            doc['counts']['rows_dropped_no_key_or_duplicate'] = len(_drop)
            print('STATS_DUPLICATE_KEYS dropped %d row(s) from the shipping list: %d keyless, %d second-of-a-pair'
                  % (len(_drop), sum(1 for k, _a, _b in _dups if not k),
                     sum(1 for k, _a, _b in _dups if k)))
        # 2026-12-13 (owner): the merge above replaces doc['matches'] with the previous file's rows carried in, and
        # it runs *after* the rekey pass, so a row the centre rekeyed comes back from the disk under the key it had
        # before the centre moved the kickoff. Measured on run 49043899633: REKEY_BY_IDS moved 0 and
        # REKEY_BY_IDS_STUCK looked at 499 keyed rows and left 0, while the shipped list carried
        # `2026-12-12|17:30|ys:101918|ys:101916` beside the centre's `16:00` and `2026-12-14|09:00|ys:101745|
        # ys:139526` beside the centre's `18:00`. The counter was right about the list it was handed and blind to
        # the list that ships: it reads `kept`, and the merge adds rows after it. A counter that cannot see the case
        # is a defect in the counter, so the reconciliation runs again on the merged list and reports the rows it
        # looked at, the rows it moved and the rows it dropped - a row already on the centre key is left alone.
        _merged, _unkeyed = {}, []
        for _m in doc['matches']:
            _mk = _m.get('match_key')
            if _mk and _mk not in _merged:
                _merged[_mk] = _m
            else:
                _unkeyed.append(_m)
        _after = rekey_to_centre_by_ids(_merged, _centre_rows)
        doc['matches'] = sorted(list(_merged.values()) + _unkeyed, key=lambda m: (m.get('match_key') or ''))
        doc['counts']['rekeyed_after_merge'] = _after['moved']
        doc['counts']['dropped_after_merge'] = _after['dropped']
        print('REKEY_AFTER_MERGE looked at %d shipped row(s) (%d keyless kept as they are) · moved onto the centre '
              'key %d · dropped as a second row for a key the centre already carries %d · unkeyable %d'
              % (len(_merged), len(_unkeyed), _after['moved'], _after['dropped'], _after['unkeyable']))
        # the merge is the last writer of a row's fields, so the labels are applied to the rows that ship: a row
        # this run did not touch comes back from the disk with the label the file carries, and it is the same rule.
        _shipped = label_ys_ids(doc['matches'], quiet=True)
        # 2026-12-10: the merge above is the last writer of a row's fields, and a row this run did not rebuild
        # comes back from the disk as the file has it. The label pass runs before the merge, so those rows
        # shipped unlabelled: measured on the 04:46Z file, 38 of 444 rows the centre carries had no label.
        # The pass runs again on the rows that ship, and only when the centre was read, so an unreadable
        # centre never strips a label the file has.
        if (_centre_doc.get('matches') or []):
            _labelled_ship, _untouched_ship = apply_competition_labels(doc['matches'], _centre_doc)
            doc['counts'].update({'competition_labelled': _labelled_ship,
                                  'competition_no_centre_row': _untouched_ship})
        # a population, not this run's delta: a row demoted by an earlier build still carries its numbers under
        # stats_unverified, and a reader asking how many are held back wants the file's answer, not tonight's.
        doc['counts'].update({'ys_number_page_verified': _shipped['page_verified'],
                              'ys_only': _shipped['ys_only'],
                              'ys_number_unverified': _shipped['unverified'],
                              'stats_unverified_id': sum(1 for r in doc['matches'] if r.get('stats_unverified'))})
    # 2026-12-10: the fields two sources agree on are served, per field, and the rest stay withheld. It runs on the
    # rows that ship and after the last label pass, because the label pass is what demotes a row's numbers -
    # promoting before it would hand the row straight back to `stats_unverified`.
    _agreed = serve_agreed_stats(doc['matches'])
    doc['counts'].update({'stats_two_source_rows': _agreed['rows'],
                          'stats_two_source_fields': _agreed['fields'],
                          'stats_fields_withheld_this_run': _agreed['withheld']})
    # 2026-12-10 (owner): after the last pass that can put a field on a row, the fields the two sources disagree on
    # leave the served list. It runs on the rows that ship, so a row this build did not touch is covered too.
    _conf = withhold_disagreements(doc['matches'])
    # the counter says what the file carries, not what this run happened to look at: a row whose disagreement was
    # detected in an earlier cycle and carried forward is a row that still holds the field, and a number that only
    # counts this run's finds reads zero over a file that names 55 of them. This run's own finds stay beside it.
    _conf_pop_rows, _conf_pop_fields = conflict_population(doc['matches'])
    doc['counts'].update({'stats_conflict_rows': _conf_pop_rows,
                          'stats_conflict_fields': _conf_pop_fields,
                          'stats_conflict_rows_this_run': _conf['rows'],
                          'stats_conflict_fields_this_run': _conf['fields'],
                          'stats_conflict_rows_emptied': _conf['rows_emptied']})
    # 2026-12-10 (owner): a row that holds numbers it cannot serve is not an empty row, and it says so on itself.
    _wh = mark_withheld_unproved_id(doc['matches'])
    doc['counts'].update({'stats_withheld_unproved_id_rows': _wh['rows'],
                          'stats_withheld_unproved_id_fields': _wh['fields']})
    # every writer of a withheld list has run by here - `serve_agreed_stats` leaves the fields it kept out in
    # `stats_unverified`, `withhold_disagreements` moves the disputed ones to `stats_conflicts` - so the counter
    # reads the file that ships rather than the part of it this run touched.
    _with_pop_rows, _with_pop_fields = withheld_population(doc['matches'])
    doc['counts'].update({'stats_fields_withheld': _with_pop_fields,
                          'stats_fields_withheld_rows': _with_pop_rows})
    print(withheld_log_line(doc['matches'], _agreed['withheld']))
    # 2026-12-10 (owner): last, on the rows that ship, because a state is a reading of the row and every field it
    # reads has to be final by then.
    _centre_keys = {c.get('match_key') for c in (_centre_rows or []) if c.get('match_key')}
    if not _centre_keys:
        _centre_keys = set(channels or {})
        print('WARN match_center.json gave no keys: out-of-coverage is measured against match_channels.json this run')
    _settled = settle_row_states(doc['matches'], _centre_keys, quiet=True)
    doc['counts'].update({'stats_state_left_coverage': _settled['left_coverage'],
                          'stats_state_recomputed': _settled['recomputed'],
                          # a carried meeting is a meeting the source stopped holding: the number has to be on the
                          # file, or a block that freezes again looks exactly like a block that is being rebuilt.
                          'h2h_meeting_rows_built': h2h_built_rows,
                          'h2h_meeting_rows_carried': h2h_carried_rows,
                          # where this run's numbers came from: a page off the disk is a read this run did not
                          # make, and the file says how many and how old the oldest one was.
                          'cache_hits': FETCH_STATS['hit'],
                          'cache_misses': FETCH_STATS['miss'],
                          'cache_oldest_hours': round(cache_oldest_hours(), 2),
                          'cache_no_expiry': CACHE_NO_EXPIRY})
    print('H2H_MEETINGS built %d row(s) from match_h2h.json | carried %d the source no longer holds'
          % (h2h_built_rows, h2h_carried_rows))
    # Owner 2026-12-14 (parent): "عدّاد بيقول ١٢٧ و٤٦ صف فاضي هو نفس العيب اللي البند ده اتفتح عشانه." The two counters
    # were computed when `counts` was built, and the passes after that point fill and reshape `stats` - so the published
    # file said stats_empty 127 while 46 rows carried no `stats` at all. They are measured here, on the document that is
    # about to be written, and both numbers are printed so a future drift shows up in the log and not only on the file.
    _shipped = doc.get('matches') or []
    _empty_now = [m for m in _shipped if not m.get('stats')]
    _unrec_now = [m for m in _empty_now if not m.get('stats_absent')]
    print('STATS_EMPTY measured on the document: %d row(s) with no stats (%d of them name no reason) | the counters '
          'said %s and %s' % (len(_empty_now), len(_unrec_now),
                              (doc.get('counts') or {}).get('stats_empty'),
                              (doc.get('counts') or {}).get('stats_empty_unrecorded')))
    doc['counts']['stats_empty'] = len(_empty_now)
    doc['counts']['stats_empty_unrecorded'] = len(_unrec_now)
    doc['counts']['stats_empty_definition'] = ('a row whose `stats` is empty in this file; '
                                               'stats_empty_unrecorded is the part of it that carries no stats_absent')
    doc['counts']['stats_empty_unrecorded_rows'] = [m.get('match_key') for m in _unrec_now][:20]
    # the marker describes the content. This writer used to stamp its own clock, so five body
    # changes today went out under an unchanged stamp (d3386c4, 42bea8e, 712a037, d980172, d5313d4).
    try:
        from feed_stamp import save_feed, now_z
    except ImportError:
        import sys as _sys
        _sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from feed_stamp import save_feed, now_z
    # the file now says when it was last READ, not only when its content last
    # changed. `updated_at` here is a content stamp - measured on 2026-12-09: the same body written again keeps it -
    # so a reader that found nothing new and a reader that is not running published the same bytes and no observer
    # could tell them apart. `last_read_at` moves on every run; `updated_at` still moves only when the rows do,
    # because the comparison below is narrowed to leave `last_read_at` out of it. The commit still happens: the file
    # carries new information, and stamp_only_files compares the whole body.
    # 2026-12-11 (parent): "إحنا بنسجّل، مش بنمسح". Both passes run at the write, on the document as it stands, so a
    # row that was carried from the previous file is recorded exactly like one this run rebuilt.
    _recorded = a_forbidden_source_is_recorded_not_erased(doc)
    _marked = every_meeting_says_where_it_came_from(doc)
    print('SOURCE_RECORDED %d value(s) keep their number and record the page as not permitted' % _recorded)
    print('H2H_SOURCE %d meeting(s) now say they have no recorded source' % _marked)
    # 2026-12-13 (parent 23:32): the club block, at the write, on the rows that actually ship. The first version of
    # this pass ran before the merge and one row came back from the disk with the block it had just removed.
    _ti = settle_the_club_block(doc, _centre_rows, _scorers_doc, _cnk)
    doc.setdefault('counts', {}).update({'teamInfo_rows': sum(1 for m in doc.get('matches') or []
                                                              if isinstance(m, dict) and m.get('teamInfo')),
                                         'teamInfo_absent_rows': _ti['absent'],
                                         'teamInfo_removed_excluded_source': _ti['dropped']})
    write_attempt(doc, nonnull(doc), False, path=out_path)
    # 2026-12-11 (state contract §S4): the three axes beside the row's own `state`, which keeps its word because the
    # app reads none of this. `stats` was the field with 40 empty rows and no reason; every row now carries one.
    _shaped = published_state.shape_stats_rows(doc)
    print('state contract: %d row(s) carry match_status, provenance_state and fields{stats} | '
          'stats_key_ignored %d | stat_value_not_numeric %d'
          % (_shaped, _stats_key_ignored, _stat_value_not_numeric))
    # 2026-12-13 (owner): the fields that recorded a host ban come off the document at the write.
    _residue = strip_banned_residue.strip(doc)
    print('banned residue: %d row(s) reading %s had %d field(s) removed, %d row(s) naming a page left alone'
          % (_residue['rows'], publish_guard.NOT_PERMITTED_SOURCE, _residue['fields'], _residue['untouched']))
    # 2026-12-18 (parent 08:40 EET): `refresh-kickoff-reread` used to move a corrected kickoff's key in this file
    # too, which made two writers of one whole-file rebuild. The owner of this file is this lane, so the move is
    # read from the record that lane publishes - `data/kickoff_reread_worker.json` `stats_moves` - and applied here,
    # last, with the same `apply_stats` the worker used (it repoints `key_map` as well, so a stats row is not
    # orphaned). Idempotent: a move this file already carries answers `absent` and changes nothing.
    _stats_moved = apply_the_kickoff_moves_the_reread_lane_recorded(doc)
    if _stats_moved:
        print('kickoff moves from the reread lane: %d stats row(s) re-keyed from its record' % _stats_moved)
    doc['last_read_at'] = now_z()
    _changed, _marker = save_feed(out_path, doc,
                                  content=lambda d: {k: v for k, v in d.items() if k != 'last_read_at'})
    withstats = sum(1 for m in doc['matches'] if m.get('stats'))
    print('STATS_DONE rows %d | with stats %d | fetched %d | updated_at %s | changed %s'
          % (len(doc['matches']), withstats, fetched, _marker, _changed))
    print('KEYMAP cumulative %d | this run %d' % (len(key_map), len(rekeyed)))
    print('DEDUP dropped %d duplicate fotmob id(s)' % len(dropped_dups))
    if dropped_no_time:
        print('DROPPED %d row(s) with no kickoff time whose key match_channels already carries (no stats to lose): %s'
              % (len(dropped_no_time), ', '.join(sorted(dropped_no_time)[:5])))
    print('KEYAUDIT channels %d | matches keyed by it %d | orphans %d (stat rows kept %d) | unkeyed resolved %d'
          % (len(channels), len(kept), len(orphans), sum(o['stats_rows'] for o in orphans), len(resolved)))

    # a key with the time either stated or NA: the shape the centre uses when it publishes no time at all
KEY_PAIR = re.compile(r'^(\d{4}-\d{2}-\d{2})\|(?:NA|\d{2}:\d{2})\|(ys:\d+)\|(ys:\d+)$')


# Owner 2026-12-18 (parent 02:42 Cairo): the ban is off, so the sentence may not claim one. Kept identical to
# `build_match_details_feed.TEAM_RATING_ABSENT` - two spellings of one fact is how the 257 and the 785 drifted apart.
TEAM_RATING_ABSENT = ('not_read: no source this build reads states a club rating for this fixture, so the block is '
                      'not published')


def _ids_from_key(match_key):
    """The two team ids the match key carries: `<date>|<time>|ys:HOME|ys:AWAY`."""
    parts = str(match_key or '').split('|')
    if len(parts) < 4:
        return None, None
    return parts[2].split(':')[-1], parts[3].split(':')[-1]


def _last_five(team_id, before, centre_rows, team_name):
    """The side's last five finished results before this kickoff, from the centre's own rows."""
    out = []
    for r in centre_rows or []:
        if str(r.get('status') or '').strip().lower() != 'finished':
            continue
        ko = str(r.get('kickoff_utc') or '')
        if not ko or ko >= before:
            continue
        h, a = str(r.get('home_team_id') or ''), str(r.get('away_team_id') or '')
        if team_id == h:
            ours, theirs, opp = r.get('score_home'), r.get('score_away'), r.get('away_ar')
        elif team_id == a:
            ours, theirs, opp = r.get('score_away'), r.get('score_home'), r.get('home_ar')
        else:
            continue
        if not isinstance(ours, int) or not isinstance(theirs, int):
            continue
        out.append({'date': ko[:10], 'kickoff_utc': ko, 'opponent': opp,
                    'score': '%d-%d' % (ours, theirs),
                    'result': 'W' if ours > theirs else ('D' if ours == theirs else 'L'),
                    'match_key': r.get('match_key')})
    out.sort(key=lambda x: x['kickoff_utc'], reverse=True)
    return out[:5]


def team_numbers_block(row, centre_rows, scorers_doc, club_name_key=None):
    """The club block the details screen draws, built only from material this project may publish.

    Owner 2026-12-13 (parent 23:09): the app reads `teamInfo` out of `match_stats.json` - `Books.kt:294-297`
    `parseTeamInfo(raw, key(m))`, then `JSONObject(raw).optJSONArray("matches")` and `m.optJSONObject("teamInfo")`
    - so a block written anywhere else never reaches the screen. Its only writer used to read FotMob team pages,
    which the owner excludes, and it survived on 1 of 424 rows for eight days.

    What it carries now:
      * `form` - the side's last five finished results before this kickoff, from the centre's own rows.
      * `in_competition_top20` - the competition's scorer and assist lists with this side's players marked inside
        them, from our own `competition_scorers.json`. The name says what the number is; the old `top_scorer`
        claimed the club's own scorer, which is false when his best man is ninth in the league.
      * `absent_global.team_rating` - no permitted source publishes a rating, so no number is published.
    """
    before = str(row.get('kickoff_utc') or '')
    home_id, away_id = _ids_from_key(row.get('match_key'))
    sides = {}
    for side, tid, name in (('home', home_id, row.get('home_name_ar')),
                            ('away', away_id, row.get('away_name_ar'))):
        block = {}
        if tid and before:
            five = _last_five(tid, before, centre_rows, name)
            if five:
                block['form'] = {'last5': five, 'count': len(five), 'derived': True,
                                 'source': 'match_center',
                                 'note': 'the last results from the centre, not from a team page'}
        if scorers_doc:
            comp = (scorers_doc.get('competitions') or {}).get(str(row.get('competition_ar') or '').strip())
            if isinstance(comp, dict):
                top = {}
                for key, field in (('scorers', 'scorers'), ('assists', 'assists')):
                    rows = [r for r in (comp.get(field) or []) if isinstance(r, dict)]
                    if not rows:
                        continue
                    mine = [r for r in rows if r.get('team_ar') and name and
                            (str(r.get('team_ar')).strip() == str(name).strip()
                             or (club_name_key is not None
                                 and club_name_key.compare(name, r.get('team_ar')) in
                                 (club_name_key.SAME, club_name_key.AMBIGUOUS)))]
                    if not mine:
                        continue
                    best = min(mine, key=lambda r: (r.get('rank') is None, r.get('rank')))
                    top[key] = {'kind': 'competition_top', 'player': best.get('player_ar'),
                                'rank': best.get('rank'), 'value': best.get('value'),
                                'club_players_in_the_list': len(mine),
                                'top': [{'rank': r.get('rank'), 'player_ar': r.get('player_ar'),
                                         'team_ar': r.get('team_ar'), 'value': r.get('value')}
                                        for r in rows[:3]],
                                'list_scope': ('the competition list, not the club scorer: the three rows above '
                                               'are the competition top three and this side players are marked '
                                               'inside it'),
                                'source': 'competition_scorers', 'derived': True}
                if top:
                    block['in_competition_top20'] = top
        if block:
            sides[side] = block
    if not sides:
        return None
    out = dict(sides)
    out['absent_global'] = {'team_rating': TEAM_RATING_ABSENT}
    out['note'] = ("built from the centre's own results and our competition lists; the competition list is named "
                   "as a competition list, never as the club's own scorer")
    return out


def settle_the_club_block(doc, centre_rows, scorers_doc, club_name_key=None):
    """Every shipped row either carries the club block or says why it does not.

    2026-12-13 (parent 23:32): two gaps in the first version of this pass, both mine.

    The drop and the build ran on `_shipping_rows`, but the merge below replaces `doc['matches']` with the previous
    file's rows carried in - so one row, 2026-12-04|14:00|ys:201142|ys:1068865, came back from disk with the FotMob
    block the pass had just removed, and the guard named it. A pass that edits rows must run on the list that ships,
    which is `doc['matches']` at the write.

    And a row with no block said nothing: 73 of 424 carried `absent: {}`. The owner's rule is that an absence is
    written with its reason, never silent - so a row without a block names which of the three reasons left it bare.
    """
    dropped, built, absent = 0, 0, 0
    for rec in doc.get('matches') or []:
        if not isinstance(rec, dict):
            continue
        block = rec.get('teamInfo')
        if block and _names_a_banned_source(block):
            rec.pop('teamInfo', None)
            rec['teamInfo_was'] = 'read off an excluded source and removed at the write'
            dropped += 1
            block = None
        if not block:
            fresh = team_numbers_block(rec, centre_rows, scorers_doc, club_name_key)
            if fresh:
                rec['teamInfo'] = fresh
                built += 1
                continue
            home_id, away_id = _ids_from_key(rec.get('match_key'))
            if not (home_id and away_id):
                why = 'no_team_id: the match key does not carry two team ids, so no side can be looked up'
            elif not str(rec.get('kickoff_utc') or ''):
                why = 'no_kickoff_utc: with no kickoff time there is no "before this match" to measure form against'
            else:
                why = ('insufficient_history_or_not_in_scorers: neither side has a finished match before this '
                       'kickoff and neither has a player in the competition list')
            rec['teamInfo_absent'] = why
            absent += 1
    print('teamInfo at the write: %d built here | %d block(s) from an excluded source removed | '
          '%d row(s) carry the reason they have none' % (built, dropped, absent))
    return {'built': built, 'dropped': dropped, 'absent': absent}


def _names_a_banned_source(block):
    if not isinstance(block, dict):
        return False
    for entry in block.values():
        if not isinstance(entry, dict):
            continue
        if str(entry.get('source_url') or '') == 'not_permitted_source':
            return True
        if 'fotmob' in str(entry.get('source') or '').strip().lower():
            return True
    return False


def rekey_to_centre_by_ids(kept, centre_rows):
    """Move every stats row onto the centre row for the same id pair, and take the centre's kickoff with it.

    Owner 2026-12-09 (parent 07:44): the join below matches on the two Arabic names, and a name comparison invents
    defects that do not exist. غزل المحلة × الأهلي (stats) and غزل المحلة × الأهلي المصري (centre) are one fixture with
    two spellings, so the stats row kept a 20:00Z kickoff the centre had already refused, and the app - which builds
    its key from the centre and compares it to this file's keys - found no row for it. The ids never disagree, so the
    pair is the join. The centre is the only writer of a time: a row whose centre publishes none takes None, and the
    centre's key, with it.
    """
    by_pair = {}
    for c in centre_rows or []:
        m = KEY_PAIR.match(str(c.get('match_key') or ''))
        if m:
            by_pair.setdefault((m.group(2), m.group(3)), c)
    out = {'moved': 0, 'kickoff_from_centre': 0, 'date_from_centre': 0, 'dropped': 0,
           'unkeyable': 0, 'unkeyable_keys': []}
    for old in list(kept):
        m = KEY_PAIR.match(str(old or ''))
        if not m:
            continue
        c = by_pair.get((m.group(2), m.group(3)))
        if c is None:
            continue
        row = kept[old]
        want = str(c.get('match_key') or '')
        if not want or want == old:
            # the centre keeps a timed key on a row it has already played while publishing no kickoff_utc (the slot
            # table never rewrites the past). That time is history, not a withdrawal: this pass fills a date, and it
            # takes a time only when the centre publishes one.
            if c.get('kickoff_utc') and row.get('kickoff_utc') != c.get('kickoff_utc'):
                row['kickoff_utc'] = c.get('kickoff_utc')
                out['kickoff_from_centre'] += 1
            if c.get('date') and row.get('date') != c.get('date'):
                row['date'] = c.get('date')
                out['date_from_centre'] += 1
            continue
        if want in kept:                 # two rows for one fixture: the one already on the centre key wins
            kept.pop(old)
            out['dropped'] += 1
            continue
        # this row is moving onto a centre key the app cannot compute - the centre
        # carries the fixture but publishes no kickoff, so its own match_key reads "|NA|". The row still follows the
        # centre (a stats row never keeps a time the centre has withdrawn), and it is counted here so the rows
        # sitting outside the app key are a number in the log every run instead of a gate that fails and freezes it.
        if app_stats_key(c) is None:
            out['unkeyable'] += 1
            out['unkeyable_keys'].append(old)
        olds = ([row['rekeyed_from']] if isinstance(row.get('rekeyed_from'), str)
                else list(row.get('rekeyed_from') or []))
        if old not in olds:
            olds.append(old)
        row['rekeyed_from'] = olds
        row['match_key'] = want
        row['kickoff_utc'] = c.get('kickoff_utc')
        if c.get('date'):
            row['date'] = c.get('date')
        kept[want] = row
        kept.pop(old)
        out['moved'] += 1
    # 2026-12-12 19:42 (parent): a row the centre keys differently and this pass did not move is the one case this
    # function cannot report on itself - `moved: 0` says nothing about whether the row was never here, or here and
    # skipped. Measured on run 428: the centre carries ys:101745 x ys:139526 at 18:00, the published file carries
    # the same pair at 09:00, this pass reported moved 0 while the same function moves that row when it is handed
    # the two published files on a laptop. The line below names which of the two it is, every run, and prints the
    # number of rows it looked at so a run over zero rows reads as that.
    stuck = []
    looked = 0
    for old in kept:
        m = KEY_PAIR.match(str(old or ''))
        if not m:
            continue
        looked += 1
        c = by_pair.get((m.group(2), m.group(3)))
        want = str((c or {}).get('match_key') or '')
        if want and want != old:
            stuck.append('%s (centre %s)' % (old, want))
    print('REKEY_BY_IDS_STUCK looked at %d keyed row(s); the centre keys the same id pair differently and this pass '
          'left them: %d%s' % (looked, len(stuck), (': ' + ', '.join(sorted(stuck)[:6])) if stuck else ''))
    return out


if __name__ == '__main__':
    main()
