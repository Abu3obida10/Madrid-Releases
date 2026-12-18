#!/usr/bin/env python3
"""Refresh broadcast channels in match_channels.json from public pages (read-only, one GET per page).

Source: goal.com/ar daily table "جدول مباريات اليوم ... القنوات الناقلة والمعلقين", found from the goal.com/ar home page.
Rules: never invent a channel. A row only gets a channel the table lists for the same kickoff and similar team names.
Existing pairs are kept. Commentator fields are not written here (owned by the commentator lane).
Rows in the table's day with no listed broadcaster get a channel_note saying so (explicit, not empty); their channel_state is then decided with every other row, before the write.
"""
import datetime as dt, difflib, html, json, os, random, re, sys, time, unicodedata, urllib.parse, urllib.request
import feed_stamp
import channel_merge  # the merge owns the transponder attach; without the import the write below raises
import name_corrections  # the Arabic name table, one owner for every lane that prints a name
import elgoal_weekly  # the weekly table the centre also reads, so both files name one channel the same way
import team_names  # one name per team id, decided once
import team_display_names  # the qualifier when two team ids print one name
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold
import match_identity  # noqa: E402  one key, one date
from net_url import quote_url  # a url that carries text is quoted before it reaches the network

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
UA = 'Mozilla/5.0 (compatible; madrid-live-bot; read-only, one GET per page)'
HOME = 'https://www.goal.com/ar'
MONTHS = {'يناير': 1, 'فبراير': 2, 'مارس': 3, 'أبريل': 4, 'ابريل': 4, 'مايو': 5, 'يونيو': 6, 'يوليو': 7,
          'أغسطس': 8, 'اغسطس': 8, 'سبتمبر': 9, 'أكتوبر': 10, 'اكتوبر': 10, 'نوفمبر': 11, 'ديسمبر': 12}
SA_OFFSET = 3  # Saudi time = UTC+3


# Every source failure this run hit, newest last, so the error line at the end can say the source refused instead of
# only that a number was zero. Owner 2026-12-08 (parent).
SOURCE_ERRORS = []
_JITTERED = {'done': False}
BACKOFF = (30, 90)                      # seconds before attempt 2 and 3: three attempts in all
RETRY_STATUS = (429, 500, 502, 503, 504)


# the adjectives team_display_names builds a qualifier from; a name can only end in one of these if this lane put it
# there, so reading them back is reading our own output and not guessing at a club's name
_QUALIFIERS = tuple(sorted(set(team_display_names.NISBA.values()), key=len, reverse=True))


def split_qualifiers(name):
    """(the name with its trailing qualifiers removed, the qualifiers in the order they were found)."""
    out = (name or '').strip()
    found = []
    moved = True
    while moved:
        moved = False
        for q in _QUALIFIERS:
            if out.endswith(' ' + q):
                out = out[: -len(' ' + q)]
                found.append(q)
                moved = True
                break
    return out, found


def repair_doubled_qualifier(name):
    """One qualifier where a build without the marker wrote two: «النصر المصري المصري» -> «النصر المصري».

    Owner 2026-12-08 (parent): the channels file published at 14:35Z was built 84 seconds before the guard that
    stops a second qualification, so 37 values went out doubled. The marker those rows carry points at the doubled
    name, so re-running the module rebuilds the same wrong target and never repairs it - measured: 37 before, 37
    after. This reads the qualifier back off the end of the name, which is this lane's own output, and keeps one.
    """
    bare, found = split_qualifiers(name)
    if len(found) < 2 or not bare:
        return name
    return bare + ' ' + found[0]


def apply_display_names(rows, centre_rows):
    """The qualifier when two team ids print one name, applied to this lane's rows.

    Owner 2026-12-08 (parent): this lane printed the bare name for every id, so a card built from it said النصر
    and did not say which club - 95 ids across centre+channels, 156 (match, side) pairs, all the same club named
    twice on one screen. The centre is the lane that decides which ids collide, and it reads that collision set
    from the whole feed. The ids here live in `canon` (|ys:home|ys:away) and the name in `home_name_ar` /
    `away_name_ar`, which is not the shape the module reads, so the two are mapped onto a view instead of the
    module being copied. A row with no ys id in its canon is counted and left alone: this lane never picks a
    spelling to make a number go to zero, and a missing centre qualifies nothing.
    """
    # the repair runs on every row, not only the ones whose canon carries two ys ids: a doubled qualifier is wrong
    # whoever printed it, and a row this lane cannot qualify is still a row it can un-double.
    for m in rows or []:
        for side in ('home', 'away'):
            field = side + '_name_ar'
            fixed = repair_doubled_qualifier(m.get(field))
            if fixed != m.get(field):
                m[field] = fixed
    view, pairs = [], []
    for m in rows or []:
        canon = (m.get('canon') or '').split('|')
        if len(canon) >= 3 and canon[1].startswith('ys:') and canon[2].startswith('ys:'):
            v = {'home_id': canon[1], 'away_id': canon[2],
                 'home_ar': m.get('home_name_ar'), 'away_ar': m.get('away_name_ar')}
            # the module's guard against qualifying twice is the name it started from: a row already qualified
            # carries it, and a second run reads it instead of qualifying «النصر السعودي» into «النصر السعودي
            # السعودي». The marker is carried in and written back for that reason, and for no other.
            for side in ('home', 'away'):
                # the base the module rebuilds from is the name without its qualifier, read off the name itself.
                # A marker left by the build that doubled it points at the doubled name, so trusting it would
                # rebuild the same wrong target - which is exactly what a repair run must not do.
                bare, found = split_qualifiers(m.get(side + '_name_ar'))
                was = m.get(side + '_name_ar_qualified_from')
                if found:
                    v[side + '_ar_qualified_from'] = bare
                elif was:
                    v[side + '_ar_qualified_from'] = was
            view.append(v)
            pairs.append((m, v))
    report = team_display_names.apply(view, shared=team_display_names.shared_ids(centre_rows or []))
    changed = 0
    for m, v in pairs:
        for side in ('home', 'away'):
            new = v.get(side + '_ar')
            if new and new != m.get(side + '_name_ar'):
                m[side + '_name_ar'] = new
                changed += 1
            was = v.get(side + '_ar_qualified_from')
            if was and m.get(side + '_name_ar_qualified_from') != was:
                m[side + '_name_ar_qualified_from'] = was
    # `conflicts` and `qualifier_already_present` are carried out of the module and into the report: a name two ids
    # still share after qualifying is a finding the feed gate reads, and a qualifier the guard skipped is how the
    # doubling was found in the first place (owner 2026-12-09). A number nobody can read every cycle is not a check.
    return {'qualified': report.get('qualified', 0), 'shared_ids': report.get('shared_ids', 0),
            'changed': changed, 'unresolved': len(report.get('unresolved') or []),
            'conflicts': len(report.get('conflicts') or []),
            'conflicts_detail': report.get('conflicts') or [],
            'qualifier_already_present': report.get('qualifier_already_present', 0),
            'no_ys_id': len(rows or []) - len(pairs)}


def reapply_names(rows, centre_rows, shared=None, split=None):
    """The name tables again, on the file as it stands after every layer that can add or rewrite a row.

    Owner 2026-12-08 (parent): the tables ran before the write and the published file still carried the bare name
    for 97 rows whose id the decided table in data/team_names.json had already renamed - measured on the 12:15Z
    file, where the mirror had run (`home` equals `home_name_ar` on 495 of 496 rows) so the block above had not
    been skipped, and no row carried a rename marker. Whatever writes last decides what the file says, and the two
    layers below the write (the ys channel layer and the TV guide) both re-read and rewrite it. So the names are
    written last, on the same rows, by the same three functions. Idempotent: a second run changes nothing.
    """
    from_table = team_names.apply(rows, centre=False)
    from_centre, _unknown = team_names.apply_shared(rows, shared or {}, split=split or {},
                                                    skip=set(team_names.load()))
    display = apply_display_names(rows, centre_rows)
    for m in rows or []:
        for side in ('home', 'away'):
            if m.get(side + '_name_ar'):
                m[side] = m[side + '_name_ar']
    return {'from_table': from_table, 'from_centre': from_centre, 'qualified': display['changed']}


def source_label(url):
    host = urllib.parse.urlsplit(url).netloc or url
    return 'goal.com' if 'goal.com' in host else host


def _retry_after(err):
    try:
        v = err.headers.get('Retry-After')
        return min(int(v), 300) if v else None
    except Exception:
        return None


def get(url):
    """One GET, jittered before the very first call and backed off when the source refuses.

    Owner 2026-12-08 (parent): this is the first thing the lane asks the source for, and a refusal here ended the run
    with no rows and a green step. Three attempts 30 s then 90 s apart, Retry-After honoured, and the final failure is
    recorded in SOURCE_ERRORS so the run's error line can name the source instead of saying "0 written". The jitter
    keeps this runner from arriving at goal.com at the same second as every other scheduled lane.
    """
    if not _JITTERED['done']:
        _JITTERED['done'] = True
        time.sleep(random.uniform(0, 3))
    req = urllib.request.Request(quote_url(url), headers={'User-Agent': UA})
    started, last, made = time.time(), None, 0
    for wait in (0,) + BACKOFF:
        if wait:
            time.sleep(wait)
        made += 1
        try:
            return urllib.request.urlopen(req, timeout=30).read().decode('utf-8', 'replace')
        except Exception as e:
            last = e
            pause = _retry_after(e) if getattr(e, 'code', None) in RETRY_STATUS else None
            if getattr(e, 'code', None) not in RETRY_STATUS:
                msg = '%s -> %s: %s' % (source_label(url), type(e).__name__, e)
                SOURCE_ERRORS.append(msg)
                raise RuntimeError(msg)
            if pause is not None:
                time.sleep(pause)
    msg = ('%s -> %s: %s after %d attempts in %ds'
           % (source_label(url), type(last).__name__, last, made, time.time() - started))
    SOURCE_ERRORS.append(msg)
    raise RuntimeError(msg)


# Owner 2026-12-16 (parent 01:12 Cairo): goal.com renamed the daily table's slug. It was
# `جدول-مباريات-اليوم-DD-شهر-YYYY-...-القنوات-الناقلة`; measured on the home page at 2026-12-15T23:12Z (754234 bytes
# on the wire, 379 hrefs) the only article that carried today's table was
# `/ar/أخبار/نهائي-باريس-سان-جيرمان-وصن-داونز-مباريات-الأربعاء-16-ديسمبر-والقنوات-الناقلة/blt2ecd278bbab51f10` - no
# `جدول-مباريات-اليوم`, and no year. `find_articles` required both strings and a four-digit year, returned [] on a
# page that carried the table, and the lane exited 2 before it read a single row.
# The old shape is still linked (the older articles are still on the site), so both match. A slug with no year is
# only accepted when its day and month land within DATE_WINDOW_DAYS of today; a slug that cannot is named and
# refused, because resolving it to "the nearest match this year" would publish an old table as today's.
DATE_WINDOW_DAYS = 2


def _date_from_slug(u, today):
    """(date, why) for the day a channels slug names. (None, reason) when it names no day it can stand behind."""
    for m in re.finditer(r'-(\d{1,2})-([^-/]+)', u):
        month = MONTHS.get(m.group(2))
        if month is None:
            continue
        day = int(m.group(1))
        year = re.match(r'-(\d{4})(?=[-/]|$)', u[m.end():])
        if year:
            try:
                return dt.date(int(year.group(1)), month, day), ''
            except ValueError:
                return None, 'day %d does not exist in month %d' % (day, month)
        best = None
        for y in (today.year - 1, today.year, today.year + 1):
            try:
                d = dt.date(y, month, day)
            except ValueError:
                continue
            if abs((d - today).days) <= DATE_WINDOW_DAYS:
                if best is None or abs((d - today).days) < abs((best - today).days):
                    best = d
        if best is None:
            return None, ('no year in the slug and %02d-%02d is more than %d day(s) from %s'
                          % (day, month, DATE_WINDOW_DAYS, today.isoformat()))
        return best, ''
    return None, 'no day-and-month in the slug'


def find_articles(home_html, today=None):
    """[(date, absolute url)] of the daily table articles linked from the home page.

    A link that is not a daily table at all (the section page, a competition guide) names no day-and-month and is
    skipped in silence. A link that names a day it cannot place is a ::error:: with the slug in it, so a home page
    that stopped carrying today's table says so instead of the lane reading an old one.
    """
    today = today or dt.datetime.utcnow().date()
    out, seen = [], set()
    for href in re.findall(r'href="([^"]+)"', home_html):
        u = urllib.parse.unquote(href)
        if 'القنوات' not in u or u in seen:
            continue
        seen.add(u)
        if not any(MONTHS.get(m.group(2)) for m in re.finditer(r'-(\d{1,2})-([^-/]+)', u)):
            continue
        d, why = _date_from_slug(u, today)
        if d is None:
            print('::error::goal.com/ar: a channels article names no date this lane can stand behind (%s): %s'
                  % (why, u[:200]))
            continue
        out.append((d, urllib.parse.urljoin(HOME, href)))
    return out


def txt(s):
    return html.unescape(re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', s))).strip()


def parse_table(page):
    """[{'comp','home','away','time_sa','channel'}] from the article html."""
    rows = []
    for sec in re.split(r'<h2[^>]*>', page)[1:]:
        comp = txt(sec.split('</h2>')[0])
        for tr in re.findall(r'<tr[^>]*>(.*?)</tr>', sec, re.S):
            tds = [txt(x) for x in re.findall(r'<td[^>]*>(.*?)</td>', tr, re.S)]
            if len(tds) < 3 or ' - ' not in tds[0]:
                continue
            t = re.search(r'(\d{1,2}):(\d{2})\s*\u0627\u0644\u0633\u0639\u0648\u062f\u064a\u0629', tds[1])
            if not t:
                continue
            h, a = [x.strip() for x in tds[0].split(' - ', 1)]
            ch = tds[2].strip(' -\u2013')
            rows.append({'comp': comp, 'home': h, 'away': a, 'time_sa': (int(t.group(1)), int(t.group(2))), 'channel': ch or None})
    return rows


def norm(s):
    return ar.fold(s, form=None, marks=ar.MARKS_WIDE, letters=ar.LETTERS_WIDE)


def chan_keys(c):
    """Comparable keys for a channel text: 'beIN SPORTS 1' == 'بي إن سبورت 1'; 'stc tv / StarzPlay' -> stc, starz."""
    t = (c or '').lower()
    t = re.sub(r'\u0628\u064a \u0625\u0646|\u0628\u0649 \u0625\u0646|\u0628\u064a\u0646', 'bein', t)
    t = t.replace('\u0633\u0628\u0648\u0631\u062a', 'sports')
    keys = set()
    for part in re.split(r'/', t):
        part = part.strip()
        if 'bein' in part:
            n = re.search(r'\d+', part)
            keys.add('bein-xtra-%s' % (n.group() if n else '') if 'xtra' in part else 'bein-%s' % (n.group() if n else ''))
        elif part:
            keys.add(norm(part))
    return keys


def sim(a, b):
    return difflib.SequenceMatcher(None, norm(a), norm(b)).ratio()


def kickoff(m):
    if m.get('kickoff_utc'):
        return dt.datetime.strptime(m['kickoff_utc'], '%Y-%m-%dT%H:%M:%SZ')
    if m.get('date') and m.get('kickoff_gmt'):
        return dt.datetime.strptime(m['date'] + ' ' + m['kickoff_gmt'], '%Y-%m-%d %H:%M')
    return None


def team_score(names, target):
    return max([sim(n, target) for n in names if n] or [0])


CHANNEL_STATE_RULE = ('channel_state: announced when a pair names a channel; none when a source states there is no '
                      'broadcast; not_checked when the kickoff has passed and no source has said yet; otherwise '
                      'not_yet. "Not yet" is a claim about the future and is never written on a fixture that has '
                      'already started. It describes the channel only - status/status_ar stay the kickoff time.')


def load_rights():
    """competition -> {broadcaster, coverage} from pipeline/channel_rights.json, each entry with its source."""
    try:
        with open(os.path.join(ROOT, 'pipeline', 'channel_rights.json'), encoding='utf8') as f:
            return json.load(f).get('competitions') or {}
    except Exception:
        return {}


def _broadcast_name(b):
    """The channel a broadcast entry names, or '' - one reader for the field names the layers use."""
    if not isinstance(b, dict):
        return ''
    return str(b.get('channel') or b.get('channel_name_ar') or b.get('name') or '').strip()


# How long a state stays good before the lane owes the fixture another look. A fixture whose kickoff is near is
# re-read sooner because the answer changes with it; a fixture nobody has listed is re-read daily.
STATE_RECHECK_HOURS = {'announced': 12, 'expected': 6, 'not_yet': 4, 'not_checked': 24, 'not_listed': 24,
                       'not_read': 24}


def _now_z():
    return dt.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')


def _plus_hours(stamp, hours):
    try:
        d = dt.datetime.strptime(str(stamp)[:19], '%Y-%m-%dT%H:%M:%S')
    except (TypeError, ValueError):
        return None
    return (d + dt.timedelta(hours=hours)).strftime('%Y-%m-%dT%H:%M:%SZ')


def rows_older_than_policy(feed, now=None):
    """The fixtures whose state is older than the interval that state allows.

    Parent 2026-12-13: the number that was hidden was `269 of 411` - the lane believed itself fresh because the file
    was written, while two thirds of the rows inside its own policy had not been looked at inside it. This is the
    count that says so, published with the file so /debug can show it beside the lane ages.
    """
    now = now or _now_z()
    inside = older = 0
    for m in (feed.get('matches') or []):
        due = m.get('next_recheck_at')
        if not due:
            continue
        inside += 1
        if str(due)[:19] < str(now)[:19]:
            older += 1
    return {'rows_in_policy': inside, 'rows_older_than_policy': older,
            'rows_older_than_policy_note': ('a row whose state is older than the interval that state allows; the lane '
                                            'believed itself fresh because the file was written, not because the rows '
                                            'were read')}


def channel_state_of(m, rights=None):
    """announced / none / expected / not_yet, decided from the row's own evidence. Never from a guess.

    'expected' is package level only: the competition's MENA rights holder is on record, so the match is expected on
    that broadcaster. Which numbered channel carries it is not derivable and is never written.
    """
    if any((p.get('channel') or '').strip() for p in m.get('pairs') or []):
        return 'announced'
    # Owner 2026-12-09 (parent): the row `2026-12-09|20:00|ys:316652|ys:102035` said `channel_state: not_yet`
    # while its own `broadcasts` carried «المغربية الرياضية» (kind tv) - the state was computed from `pairs`
    # alone, so a channel that arrived on the broadcast layer and not on the pair layer left the row
    # contradicting itself. The state is decided from the row's own evidence in both layers now, and a named
    # broadcast is an announcement, whatever layer it arrived on.
    if any(_broadcast_name(b) for b in m.get('broadcasts') or []):
        return 'announced'
    if m.get('no_broadcast') is True or m.get('channel_none_source'):
        return 'none'
    if rights and (rights.get(m.get('competition')) or {}).get('broadcaster'):
        return 'expected'
    # 2026-12-10 (parent): a state that says "not yet" is a claim about the future, so it cannot survive the
    # kickoff it was talking about. Measured on the served file: 48 finished matches carried `not_yet`, and the
    # screen shows those as a channel slot with no reason at all. Once the kickoff has passed, "nobody has said
    # yet" is `not_checked` - the same distinction combined_table_build.py:747 already draws between
    # not_yet_published and not_checked. A row with no readable kickoff keeps `not_yet`: nothing says it started.
    started = kickoff(m)
    if started is not None and started <= dt.datetime.utcnow():
        return 'not_checked'
    return 'not_yet'


CHANNEL_KIND_RULE = ('channel_kind: app for a platform with no frequency (شاهد, stc tv, StarzPlay, شاشا, '
                     'Apple TV, ثمانية), web for a web/YouTube broadcast, tv for a broadcaster that owns '
                     'frequencies, unknown otherwise. It describes the channel only.')

_KIND_APP = ('شاهد', 'shahid', 'stc tv', 'stctv', 'starzplay', 'starz play', 'شاشا', 'apple tv',
             'ثمانية', 'thmanyah', 'تطبيق', 'منصة', 'watch it', 'watchit', 'tod tv', 'osn')
_KIND_WEB = ('يوتيوب', 'youtube', 'فيسبوك', 'facebook', 'twitch', 'ويب', 'web')
_KIND_TV = ('بي إن', 'bein', 'الكأس', 'أون سبورت', 'on sport', 'أبو ظبي', 'أبوظبي', 'دبي', 'الشارقة',
            'الكويت', 'العراقية', 'السعودية', 'ssc', 'time sport', 'الوطنية', 'الأرضية', 'الجزائرية',
            'الرياضية', 'mbc', 'dubai', 'abu dhabi', 'alkass', 'النهار', 'الحياة')


def _kind_norm(s):
    return ar.fold(s, keep='all')


_REGISTRY_CACHE = {}


def _registry_doc():
    if 'doc' not in _REGISTRY_CACHE:
        try:
            _REGISTRY_CACHE['doc'] = json.load(open(os.path.join(ROOT, 'channels_frequencies.json'), encoding='utf-8'))
        except Exception:                  # noqa: BLE001 - no registry, fall back to the name lists
            _REGISTRY_CACHE['doc'] = {}
    return _REGISTRY_CACHE['doc']


def registry_channel(name):
    """The registry record a channel name names, or None.

    Owner 2026-12-07: the goal.com table prints a channel the way the page writes it ('stc tv', 'stc tv / StarzPlay'),
    and this lane used to copy that string into a pair with no id at all. Two spellings of ستارزبلاي reached the
    published file that way, and a pair that names a registry channel without its id fails the channel id gate -
    which is what stopped refresh-channels-30 at 10:56Z. The registry decides the name and the id; the source only
    proposes a spelling. One spelling that folds to two different registry ids is ambiguous and resolves to nothing
    rather than to a guess."""
    n = _kind_norm(name)
    if not n:
        return None
    hits = []
    for c in (_registry_doc().get('channels') or []):
        names = [c.get('channel_id'), c.get('channel_ar'), c.get('ledger_name')] + list(c.get('aliases_ar') or [])
        if any(_kind_norm(x) and _kind_norm(x) == n for x in names):
            hits.append(c)
    ids = {c.get('channel_id') for c in hits if c.get('channel_id')}
    if len(ids) != 1:
        return None
    return hits[0]


def registry_kind(name):
    """The kind channels_frequencies.json gives a channel, or None when the registry does not know it.

    Owner 2026-12-07: the registry decides, the source only proposes. A channel with a satellite line is tv, full stop,
    even when a list somewhere calls it an app (eight of them did, and 24 rows carried an app badge on a channel with a
    transponder). It is app only when the registry marks that channel app_only.

    Owner 2026-12-12 (parent): a satellite line settles app versus tv. It does not overwrite a kind the registry states,
    because a kind and a line are two independent facts: `terrestrial` is where a channel is received, and it stays
    `terrestrial` after the row gains a transponder. The old order asked `satellites` first and returned `tv`, so a
    terrestrial channel lost its kind the moment it took a line - which is what made
    test_merge_channel_fill's test_the_kind_comes_from_the_registry_not_from_the_fill_row fail on 2026-12-12 and
    stopped match-channels-file.yml at its unit-test step."""
    c = registry_channel(name)
    if not c:
        return None
    kind = c.get('kind')
    # 2026-12-13: `both` is the registry's word for a channel that is received on the ground AND carried on a
    # satellite. It belongs on the terrestrial side of this question - the kind the registry states decides, and the
    # line does not override it - so a both row keeps the answer these three rows had before the kind existed.
    if c.get('satellites') and kind not in ('terrestrial', 'both'):
        return 'tv'
    if c.get('app_only'):
        return 'app'
    return kind or 'tv'


def channel_kind_of(name):
    n = _kind_norm(name)
    if not n:
        return None
    from_registry = registry_kind(name)
    if from_registry:
        return from_registry
    if any(_kind_norm(a) in n for a in _KIND_APP):
        return 'app'
    if any(_kind_norm(w) in n for w in _KIND_WEB):
        return 'web'
    if any(_kind_norm(t) in n for t in _KIND_TV):
        return 'tv'
    return 'unknown'


def fill_channel_kinds(feed):
    """Derive every channel_kind from the channel name on every build, and keep the value a correction replaced.

    Owner 2026-12-07 (parent): the kind was only ever written into an empty field, so a pair whose channel was
    corrected kept the kind of the name it used to carry - a satellite reading as an app, and nothing could move it.
    The name is the source of the kind, so the kind is recomputed from the name each time: a value that changes
    keeps the one it replaced, and a name the classifier cannot place ('unknown') never overwrites a real kind.

    Returns (filled, corrected): kinds written into an empty field, and kinds that moved from a stale one.
    """
    filled = corrected = 0
    for m in feed.get('matches') or []:
        primary = None
        for p in m.get('pairs') or []:
            if not p.get('channel'):
                continue
            want = channel_kind_of(p['channel'])
            if want and want != 'unknown' and want != p.get('channel_kind'):
                if p.get('channel_kind'):
                    p['channel_kind_previous'] = p['channel_kind']
                    corrected += 1
                else:
                    filled += 1
                p['channel_kind'] = want
            primary = primary or p.get('channel_kind')
        for b in m.get('broadcasts') or []:
            if not b.get('channel'):
                continue
            want = channel_kind_of(b['channel'])
            if want and want != 'unknown' and want != b.get('channel_kind'):
                if b.get('channel_kind'):
                    b['channel_kind_previous'] = b['channel_kind']
                    corrected += 1
                else:
                    filled += 1
                b['channel_kind'] = want
        # Owner 2026-12-09 (parent): the row's kind came from the primary pair only, so a row whose channel
        # arrived on the broadcast layer kept `channel_kind: none` beside a real tv broadcast. The row's kind is
        # the primary pair's kind, and the primary broadcast's when there is no pair.
        if not primary:
            for b in m.get('broadcasts') or []:
                if b.get('channel') and b.get('channel_kind') and b['channel_kind'] != 'unknown':
                    primary = b['channel_kind']
                    break
        # the row's own kind is the primary pair's kind: a stale one on the row is the same defect one level up
        if primary and primary != m.get('channel_kind'):
            if m.get('channel_kind'):
                m['channel_kind_previous'] = m['channel_kind']
                corrected += 1
            else:
                filled += 1
            m['channel_kind'] = primary
    return filled, corrected


# Owner 2026-12-17 21:34 Cairo: «التوقيت مش هوية الماتش — الفريقين هوية الماتش». A table's time comes from a zone and
# the row's from UTC, so an exact-equality test dropped a fixture whose two teams matched exactly: the Al-Hilal x
# Abha row carried 17:30Z and live-feed listed 19:00 Riyadh (= 16:00Z), 90 minutes apart. Two hours is the cap: two
# fixtures between the same two teams are days apart, not minutes.
KICKOFF_TOLERANCE_MINUTES = 120

# A gap wider than this is not two sources disagreeing about one kickoff: it is the same two teams on another day,
# which the `day + 1` pass reaches on purpose. Marking those would fill the file with 1440-minute "disagreements"
# that are not disagreements at all. Measured 2026-12-17: 13 rows were marked before this band was added.
KICKOFF_FAR_RECORD_MINUTES = 720

# Owner 2026-12-17 21:35 Cairo: a table's short name is the same team as the row's longer name («الهلال» inside
# «الهلال السعودي»), but only while the answer is unique: «الأهلي» sits inside both «الأهلي المصري» and «الأهلي
# السعودي», and two candidates mean no pairing and a reason on the row. The article is not a word, and neither is
# the word «club».
NAME_NOT_A_WORD = {'ال', 'فريق', 'نادي', 'club', 'fc', 'sc'}


def name_tokens(s):
    """The words of a team name, folded the way the file folds a name, article dropped."""
    folded = ar.fold(str(s or ''), marks=ar.MARKS_FULL, keep='all')
    out = set()
    for w in re.split(r'[^0-9a-z\u0600-\u06ff]+', folded):
        if not w or w in NAME_NOT_A_WORD:
            continue
        if w.startswith('ال') and len(w) > 3:
            w = w[2:]
        if w not in NAME_NOT_A_WORD:
            out.add(w)
    return out


def name_is_a_subset(target, names):
    """Every word of the table's name sits inside one of the row's names."""
    t = name_tokens(target)
    if not t:
        return False
    return any(t <= name_tokens(n) for n in names if n)


def _side_agrees(names, target, min_sim):
    """One side of a fixture: the same team by score, or by the words of its name sitting inside the row's."""
    return team_score(names, target) >= min_sim or name_is_a_subset(target, names)


def match_row(tr, day, matches, min_sim=0.7):
    """Best file row for table row tr: same two teams, kickoff inside KICKOFF_TOLERANCE_MINUTES, and unique.

    A fixture whose teams match but whose time is further apart than the cap is not paired: the row it almost
    matched is marked `kickoff_too_far` with the gap in minutes. A fixture that matches more than one row inside the
    window is not paired either: each candidate is marked `ambiguous_name` with the number of candidates, because a
    short name that fits two fixtures is not an answer.
    """
    cands = {}
    for add in (0, 1):
        k = dt.datetime.combine(day + dt.timedelta(days=add), dt.time(*tr['time_sa'])) - dt.timedelta(hours=SA_OFFSET)
        for m in matches:
            mk = kickoff(m)
            if not mk:
                continue
            home_names = [m.get('home'), m.get('home_name_ar')] + (m.get('home_aliases') or [])
            away_names = [m.get('away'), m.get('away_name_ar')] + (m.get('away_aliases') or [])
            if not (_side_agrees(home_names, tr['home'], min_sim) and _side_agrees(away_names, tr['away'], min_sim)):
                continue
            gap = int(abs((mk - k).total_seconds()) // 60)
            if gap > KICKOFF_TOLERANCE_MINUTES:
                # the teams say it is this fixture and the clock says it is not: neither answer is thrown away -
                # but only inside the band where a disagreement is possible (see KICKOFF_FAR_RECORD_MINUTES)
                if gap <= KICKOFF_FAR_RECORD_MINUTES and not str(m.get('kickoff_too_far') or '').strip():
                    m['kickoff_too_far'] = gap
                continue
            s = min(team_score(home_names, tr['home']), team_score(away_names, tr['away']))
            key = str(m.get('match_key') or '') or str(id(m))
            if key not in cands or gap < cands[key][1]:
                cands[key] = (m, gap, s)
    if not cands:
        return None, 0
    if len(cands) > 1:
        n = len(cands)
        for m, _gap, _s in cands.values():
            m['ambiguous_name'] = n
        return None, 0
    m, gap, s = next(iter(cands.values()))
    if gap:
        m['kickoff_disagrees_minutes'] = int(gap)
    return m, s


def apply(feed, table, day, label, now):
    stamp = now.strftime('%Y-%m-%d %H:%M UTC')
    added = unmatched = 0
    unresolved = []
    touched = set()
    for tr in table:
        m, s = match_row(tr, day, feed['matches'])
        if not m:
            unmatched += 1
            continue
        touched.add(m['match_key'])
        if not tr['channel']:
            continue
        rec = registry_channel(tr['channel'])
        if not rec:
            # Owner 2026-12-07: a channel the registry cannot name is not written as a guess. It is counted and
            # named in the log instead, so the fix is a registry entry rather than a bad card.
            unresolved.append(tr['channel'])
            continue
        name_ar = rec.get('channel_ar') or tr['channel']
        # the dedupe is on the resolved name AND the resolved id: a row that already names this channel under
        # another spelling must not gain a second pair for it, and a re-run must add nothing (owner 2026-12-07).
        have = set().union(*[chan_keys(p.get('channel')) for p in m['pairs']]) if m['pairs'] else set()
        have_ids = {p.get('channel_id') for p in m['pairs'] if p.get('channel_id')}
        if chan_keys(name_ar) <= have or rec.get('channel_id') in have_ids:
            continue
        src = '%s (read %s)' % (label, stamp)
        m['pairs'].append({'channel': name_ar, 'channel_id': rec.get('channel_id'),
                           'channel_id_source': 'channels_frequencies.json registry',
                           'channel_kind': channel_kind_of(name_ar), 'channel_as_listed': tr['channel'],
                           'commentator': None, 'sources': [src], 'platform': rec.get('platform'),
                           'tags': [{'origin': 'goal', 'source': src}], 'origin': 'goal', 'origin_set': ['goal'], 'source_label': src})
        m.pop('channel_state', None)
        added += 1
    blanks = 0
    for m in feed['matches']:
        k = kickoff(m)
        if m['pairs'] or not k or (k + dt.timedelta(hours=SA_OFFSET)).date() != day:
            continue
        m['channel_note'] = 'no broadcaster in %s daily table (checked %s)' % (label, stamp)
        blanks += 1
    for _n in sorted(set(unresolved)):
        print('channel not in the registry, no pair written: %s' % _n)
    return {'added': added, 'table_rows_unmatched': unmatched, 'marked_not_listed': blanks,
            'channel_not_in_registry': len(unresolved), 'table_rows': len(table)}


def day_layer_window_is_current(window, today):
    """True when the day layer's window contains today.

    Owner 2026-12-07 (parent): a skipped or failed listing leaves the previous layer on disk, and merging it again
    would append fixtures whose kickoff has passed while carrying yesterday's generated_at - a stale file that looks
    fresh. A layer whose window does not contain today is skipped loudly and left in place as evidence.
    """
    # 2026-12-08 (parent): the committed layer carried `window: 2` (a day count, not a pair), len() of it raised
    # TypeError, the broad except below swallowed it and the lane published 496 rows with 331 fixtures never
    # merged, green, for days. Anything that is not a two-entry list is "no window to judge".
    if not (isinstance(window, (list, tuple)) and len(window) == 2):
        return True  # no window to judge: the merge path reports the file as absent or malformed
    return str(window[0]) <= today <= str(window[1])


def reconcile_channel_kinds(feed):
    """channel_kind says what the channel line is, and the registry says it - never the source that proposed it.

    Owner 2026-12-07: measured across the table, 16 rows said app while the channel was a tv channel with a published
    transponder (thmanyah1/2/3), 11 broadcast rows said tv where the registry has no transponder at all (seven
    terrestrial channels, four package labels), and 177 rows carried null. A wrong or null kind is invisible until the
    first filter is written over it, and then it hides data quietly instead of failing loudly.

    Match row: tv when the card's own channel line is a tv channel that carries a transponder, terrestrial when the
    registry says terrestrial, app only when the app is the only route, and 'none' when the row has no channel line at
    all - a value that says itself rather than a null that says nothing. Broadcast row: the registry's kind for that
    channel id. A label the registry does not carry keeps the kind it had and is named in the return value.
    """
    counts = {'tv': 0, 'app': 0, 'terrestrial': 0, 'none': 0, 'changed': 0, 'unresolved': []}
    for m in feed.get('matches') or []:
        pairs = m.get('pairs') or []
        row_kind = None
        for i, p in enumerate(pairs):
            rec = registry_channel(p.get('channel_id') or p.get('channel') or '')
            if not rec:
                counts['unresolved'].append(p.get('channel'))
                continue
            # Owner 2026-12-12 (parent): a satellite line settles app versus tv; it does not overwrite the kind the
            # registry states. The line was `'tv' if rec.get('satellites') else ...`, which contradicted this
            # function's own docstring - "terrestrial when the registry says terrestrial" - because a terrestrial
            # channel that gained a transponder was relabelled tv. That is what made
            # test_merge_channel_fill's test_the_kind_comes_from_the_registry_not_from_the_fill_row fail on
            # 2026-12-12 and stopped match-channels-file.yml at its unit-test step, so the channel lane published
            # nothing for two hours. The app-versus-tv rule the docstring above records is kept: a channel the
            # registry marks app but which carries a line still reads tv.
            kind = ('terrestrial' if rec.get('kind') in ('terrestrial', 'both')
                    else ('tv' if rec.get('satellites') else (rec.get('kind') or 'app')))
            if p.get('channel_kind') != kind:
                p['channel_kind_previous'] = p.get('channel_kind')
                p['channel_kind'] = kind
                counts['changed'] += 1
            if i == 0:
                row_kind = kind
        if row_kind is None:
            row_kind = 'none' if not pairs else None
            if row_kind is None:                     # a first pair the registry cannot name: use its own kind
                row_kind = pairs[0].get('channel_kind')
        if row_kind is None:
            row_kind = 'none'
        if m.get('channel_kind') != row_kind:
            m['channel_kind'] = row_kind
            counts['changed'] += 1
        counts[row_kind] = counts.get(row_kind, 0) + 1
    return counts


LAYER_FAILURES = []


def apply_layer_or_record(module_name, label):
    """Apply one layer inside this cycle, and record a raise instead of only printing it.

    2026-12-10 (parent): channel_listing_layer raised on its second row - a name reused for two types - and
    this cycle printed one line, wrote the file and exited 0. A whole tv-guide round was dropped and the run
    said it was fine, which is worse than a red run: it is a green run that lies. The rows already written are
    still written (that is why this does not re-raise), and the run is red, naming the layer that raised.
    """
    try:
        mod = __import__(module_name)
        mod.apply_layer({})
        return True
    except Exception as e:                                    # noqa: BLE001 - recorded, then the run goes red
        msg = '%s apply failed: %s: %s' % (label, type(e).__name__, e)
        print(msg)
        LAYER_FAILURES.append(msg)
        return False


def layer_exit_code(failures):
    """0 when every layer applied, 1 when one raised - printed as ::error:: so the step's colour is red."""
    for msg in failures:
        print('::error::CHANNELS LANE: %s' % msg)
    if failures:
        print('::error::CHANNELS LANE: %d layer(s) raised inside this cycle; the file was written, the run is red'
              % len(failures))
        return 1
    return 0


def apply_elgoal_weekly(feed, mod=None):
    """Fill a fixture's channel from elgoal's weekly table, only where this file has none.

    2026-12-18 (owner 17:35 Cairo, parent): the centre already reads this snapshot for the channel name
    (`elgoal_weekly.apply` in build_match_center.py) and this file did not, so a channel the centre knew stayed
    `not_listed` here and the app drew an empty channel box on a fixture that had one. Same source, same precedence:
    the window reads above decide, and this only fills a row that has no channel at all. Nothing already published is
    replaced, and a name the registry cannot resolve is counted, never written as a guess.
    """
    counts = {'state': 'read', 'snapshot_rows': 0, 'read_at_utc': '', 'matched': 0,
              'channel_filled': 0, 'already_had_channel': 0, 'page_said_no_name': 0,
              'channel_not_in_registry': 0, 'filled_keys': []}
    mod = mod or elgoal_weekly
    snapshot = mod.load()
    if not snapshot:
        counts['state'] = 'no snapshot'
        return counts
    rows = feed.get('matches') or []
    counts['snapshot_rows'] = len(snapshot.get('rows') or [])
    counts['read_at_utc'] = snapshot.get('read_at_utc') or ''
    # this file names a fixture's teams `home_name_ar`/`away_name_ar` and the module matches on `home_ar`/`away_ar`,
    # so it is handed the shape it reads instead of a second matcher that could disagree with the centre's.
    shaped = [{'match_key': m.get('match_key'),
               'home_ar': m.get('home_name_ar') or m.get('home'),
               'away_ar': m.get('away_name_ar') or m.get('away'),
               'kickoff_utc': m.get('kickoff_utc')} for m in rows]
    by_key = mod.match(shaped, snapshot.get('rows') or [])
    counts['matched'] = len(by_key)
    for m in rows:
        prow = by_key.get(m.get('match_key'))
        if not prow:
            continue
        if (m.get('channel') or '').strip() or any((p.get('channel') or '').strip() for p in (m.get('pairs') or [])):
            counts['already_had_channel'] += 1
            continue
        name = mod.stated(prow.get('channel_ar'))
        if not name:
            counts['page_said_no_name'] += 1
            continue
        rec = registry_channel(name)
        if not rec:
            counts['channel_not_in_registry'] += 1
            print('elgoal weekly: channel not in the registry, no pair written: %s (%s)' % (name, m.get('match_key')))
            continue
        name_ar = rec.get('channel_ar') or name
        src = 'elgoal.net weekly table (read %s)' % (counts['read_at_utc'] or 'unknown')
        m.setdefault('pairs', []).append({
            'channel': name_ar, 'channel_id': rec.get('channel_id'),
            'channel_id_source': 'channels_frequencies.json registry',
            'channel_kind': channel_kind_of(name_ar), 'channel_as_listed': name,
            'commentator': None, 'sources': [src], 'platform': rec.get('platform'),
            'tags': [{'origin': 'elgoal_weekly', 'source': src}], 'origin': 'elgoal_weekly',
            'origin_set': ['elgoal_weekly'], 'source_label': src})
        # the file's own invariant: `channel` mirrors the first pair's channel on every row that has one, so a pair
        # added here sets it rather than leaving a row whose pairs and whose `channel` disagree.
        if not (m.get('channel') or '').strip():
            m['channel'] = name_ar
        m.pop('channel_state', None)
        counts['channel_filled'] += 1
        counts['filled_keys'].append(m.get('match_key'))
    return counts


def main(argv):
    path = os.path.join(ROOT, 'match_channels.json')
    feed = json.load(open(path))
    now = dt.datetime.utcnow()
    home_html = get(HOME)
    arts = find_articles(home_html)
    if not arts:
        # Owner 2026-12-08 (parent): this return is the head of the lane. When it fires nothing downstream runs -
        # no merge, no fetch round, no channel rows - and until now it said one line to stdout and exited 2, which
        # the step's last-script colour turned green. Name the source and the size of what came back.
        print('::error::no daily table article found on %s (%d bytes read) - source: %s -> the home page was read but '
              'carries no daily-table link' % (HOME, len(home_html), source_label(HOME)))
        return 2
    report = {}
    for day, url in sorted(arts)[-2:]:
        page = get(url)
        table = parse_table(page)
        if not table:
            print('empty table', url); continue
        report[str(day)] = dict(apply(feed, table, day, 'goal.com/ar daily table ' + str(day), now), url=url)
    # The matcher lane's fixture layer, appended HERE and not in a second script: a fixture is born in this file, and
    # the projection carries it into the centre. Append only, never overwrite, never re-key, and one invalid row
    # refuses the whole layer (fixture_layer_merge.py). Three numbers every run, so a quiet layer is visible.
    # Owner 2026-12-07.
    #
    # 2026-12-10 (patch 0059): this comment used to say match_channels.json has one writer. It had seventeen, and a
    # rule that lives in a comment is not a rule. What is enforced now is narrower and true: feed_stamp.save_feed
    # refuses a write to this file that does not declare what it did to the scope, and the record beside the file
    # moves with every write, so a commit that moves the file carries its record.
    _fl_error = None
    _fl = {}
    _dl = {}
    _rows_before = len(feed.get('matches') or [])
    try:
        import fixture_layer_merge
        _fl = fixture_layer_merge.merge_from_repo(feed)
        report['fixture_layer'] = {k: _fl.get(k) for k in ('appended', 'skipped', 'refused', 'absent') if k in _fl}
        print('fixture layer: appended %d, skipped %d, refused %d%s'
              % (_fl.get('appended', 0), _fl.get('skipped', 0), _fl.get('refused', 0),
                 ' (no layer this cycle)' if _fl.get('absent') else ''))
        for _p in (_fl.get('problems') or [])[:10]:
            print('  fixture layer refused: %s' % _p)
    except Exception as e:  # the refresh still writes what it computed; the run fails at the end, see the return
        _fl_error = e
        print('fixture layer not merged: %s: %s' % (type(e).__name__, e))
    # The day-listing reader (scripts/ys_day_fixtures.py) appends the fixtures the forward walk cannot key from a
    # name: it reads the two ys ids off the listing row itself. Same contract, same validated append path, its own
    # file. It runs before the channel_state loop below, so a fixture it creates is decided with every other row.
    # Owner 2026-12-07.
    _dl_error = None
    try:
        import fixture_layer_merge
        _dl_path = os.path.join(ROOT, 'pipeline', 'ys_day_layer.json')
        # Owner 2026-12-07 (parent): a skipped or failed listing leaves the previous layer in place, and merging it
        # again would append fixtures whose kickoff has passed while carrying yesterday's generated_at - a stale file
        # that looks fresh, which is the failure shape this whole lane exists to remove. A layer whose window does not
        # contain today is skipped loudly and left on disk as evidence: it is not deleted, and nothing from it merges.
        _window = None
        try:
            _window = (json.load(open(_dl_path, encoding='utf-8')) or {}).get('window') or None
        except Exception:  # no file yet: the merge below reports it as absent
            _window = None
        _today = dt.datetime.utcnow().date().isoformat()
        if not day_layer_window_is_current(_window, _today):
            print('day layer SKIPPED: its window is %s..%s and today is %s, so it describes days that are not today. '
                  'Nothing from it is merged and the file is left in place as evidence.' % (_window[0], _window[1], _today))
            report['ys_day_layer'] = {'skipped_stale_window': '%s..%s' % (_window[0], _window[1])}
        else:
            _dl = fixture_layer_merge.merge_from_repo(feed, path=_dl_path)
            report['ys_day_layer'] = {k: _dl.get(k) for k in ('appended', 'skipped', 'refused', 'absent') if k in _dl}
            print('day layer: appended %d, skipped %d, refused %d%s'
                  % (_dl.get('appended', 0), _dl.get('skipped', 0), _dl.get('refused', 0),
                     ' (no layer this cycle)' if _dl.get('absent') else ''))
            for _p in (_dl.get('problems') or [])[:10]:
                print('  day layer refused: %s' % _p)
    except Exception as e:  # the refresh still finishes and still writes; the run fails at the end, see the return
        _dl_error = e
        print('day layer not merged: %s: %s' % (type(e).__name__, e))
    # 2026-12-18 (owner 17:35 Cairo, parent): the weekly table is a source for the channel NAME, applied after the
    # window reads so it can only fill a row they left empty, and before `channel_state_of` below, which is the state
    # the app reads. A source that fails here is named and fails the run: a channel that silently stops arriving is
    # the defect this lane exists to remove.
    _ew_error = None
    try:
        report['elgoal_weekly'] = apply_elgoal_weekly(feed)
        _ew = report['elgoal_weekly']
        print('elgoal weekly: %(state)s, %(snapshot_rows)d row(s) read %(read_at_utc)s, matched %(matched)d, '
              'channel filled %(channel_filled)d, already had a channel %(already_had_channel)d, '
              'page said no name %(page_said_no_name)d, not in the registry %(channel_not_in_registry)d'
              % {k: (v if v is not None else '') for k, v in _ew.items()})
    except Exception as e:  # the refresh still writes what it computed; the run fails at the end, see the return
        _ew_error = e
        print('elgoal weekly not applied: %s: %s' % (type(e).__name__, e))
    rights = load_rights()
    # Parent 2026-12-13 (04:10Z): every row carried the file's one `checked_at`, so 806 fixtures stated the same
    # instant and the state was spread over them as if they had all been read together - 269 of 411 rows inside the
    # lane's own policy were older than it and nothing said so. The stamp belongs on the row, and it names the moment
    # the state was derived, not the moment this file was written: a carried state keeps the stamp that produced it.
    for m in feed['matches']:
        st = channel_state_of(m, rights)
        if m.get('channel_state') != st or not m.get('state_as_of'):
            m['state_as_of'] = _now_z()
        m['next_recheck_at'] = _plus_hours(m['state_as_of'], STATE_RECHECK_HOURS.get(st, 12))
        m['channel_state'] = st
        exp = (rights.get(m.get('competition')) or {}).get('broadcaster') if st == 'expected' else None
        if exp:
            m['expected_broadcaster'] = exp
        else:
            m.pop('expected_broadcaster', None)
        # channel_kind is computed here, before the write, because this file has one writer and the app
        # reads the kind to offer "open the app" instead of a channel number for a platform.
        primary = None
        for p in m.get('pairs') or []:
            if p.get('channel'):
                p['channel_kind'] = channel_kind_of(p['channel'])
                primary = primary or p['channel_kind']
        for b in m.get('broadcasts') or []:
            if b.get('channel'):
                b['channel_kind'] = channel_kind_of(b['channel'])
        m['channel_kind'] = primary
    feed['channel_state_rule'] = CHANNEL_STATE_RULE
    feed['channel_kind_rule'] = CHANNEL_KIND_RULE
    # the aging counter travels with the file, so a reader of match_channels.json alone can see how much of it is
    # older than its own policy instead of trusting the write stamp
    feed.update(rows_older_than_policy(feed))
    print('channel_state aging: %(rows_older_than_policy)d of %(rows_in_policy)d row(s) older than the interval their '
          'own state allows' % feed)
    # a row's date lives in its match_key; without it the row drops out of every past/upcoming count
    for m in feed['matches']:
        if not m.get('date'):
            k = (m.get('match_key') or '').split('|')[0]
            if re.match(r'^\d{4}-\d{2}-\d{2}$', k):
                m['date'] = k
        # a date that disagrees with the key is the same defect as a missing one - the
        # row would print a day the key does not name. The key wins; the printed day stays on the row.
        match_identity.date_from_key(m)
    _kinds = reconcile_channel_kinds(feed)
    print('channel_kind reconciled: %s, labels the registry cannot name: %d'
          % ({k: v for k, v in _kinds.items() if k != 'unresolved'}, len(_kinds['unresolved'])))
    # Owner 2026-12-08 (parent): the name table is applied here, before the write, because this file has one writer
    # and the centre lane is not the only card the app reads. A corrected name that reached one lane and not the
    # other printed two names for one match_key; the field names differ by lane, so they are mapped onto the table's
    # instead of the table being copied.
    _names = name_corrections.apply(feed.get('matches') or [],
                                    field_alias={'home_name_ar': 'home_ar', 'away_name_ar': 'away_ar',
                                                 'competition': 'competition_ar'})
    if _names:
        print('name corrections applied to match_channels.json: %d value(s)' % _names)
    # Owner 2026-12-08 (parent): the same one-name-per-team-id table, applied here because this file has one writer
    # and a name that is unified in the centre only is a name the other file contradicts.
    _team_names = team_names.apply(feed.get('matches') or [], centre=False)
    if _team_names:
        print('team names unified in match_channels.json: %d value(s)' % _team_names)
    # Owner 2026-12-08 (parent 13:29): the decided table only covers the ids that disagreed when it was written,
    # so an id it has never seen kept this lane's spelling while the centre printed another - 95 ids on one tree,
    # the same club named twice on one screen. The centre is the lane that decided, so its name is the shared set,
    # and the decided table still wins over it. An id the centre prints two ways, or does not know, is left alone
    # and counted: this lane never picks a spelling to make a number go to zero.
    try:
        with open(os.path.join(ROOT, 'match_center.json'), encoding='utf-8') as f:
            _centre_rows = json.load(f).get('matches') or []
    except (OSError, ValueError):
        _centre_rows = []
    _shared, _split = team_names.shared_from_centre(_centre_rows)
    _from_centre, _unknown = team_names.apply_shared(feed.get('matches') or [], _shared,
                                                    split=_split, skip=set(team_names.load()))
    print('team names taken from the centre: %d value(s) | ids the centre prints two ways: %d | ids the centre '
          'does not know: %d' % (_from_centre, len(_split), _unknown))
    # Owner 2026-12-08 (parent): the qualifier for a name two ids share, on the same rule as the two tables above,
    # and it runs before the mirror below copies `home_name_ar` onto `home` - so a row cannot leave with the
    # qualified name in one field and the bare one in the other.
    _display = apply_display_names(feed.get('matches') or [], _centre_rows)
    print('team display names qualified in match_channels.json: %d of %d shared ids, %d name value(s) changed, '
          '%d unresolved, %d row(s) with no ys id in canon left alone'
          % (_display['qualified'], _display['shared_ids'], _display['changed'], _display['unresolved'],
             _display['no_ys_id']))
    # Owner 2026-12-08 (parent): the row carries the name twice - `home_name_ar` and a plain `home` - and both
    # tables rewrite only the `*_name_ar` field, so a renamed team printed the new name beside the old one in the
    # same row. Half a row renamed is worse than a wrong row: it reads right on one screen and wrong on the next.
    # The mirror follows the decided name here, before the write, so a row cannot leave with two names in it.
    for m in feed.get('matches') or []:
        for _side in ('home', 'away'):
            if m.get(_side + '_name_ar'):
                m[_side] = m[_side + '_name_ar']
    # Owner 2026-12-14 (parent): a row that names the fixture carried no way to reach the transponder published in
    # channels_frequencies.json, so a channel with a recorded frequency reached the screen with nothing under it.
    # Runs before every write of this file, so a row the layers below add carries it too.
    _sats = channel_merge.attach_satellites(feed.get('matches') or [])
    print('satellites attached to match_channels.json: by id %d, by name %d, channel known but no transponder %d, '
          'channel not in the registry %d (null, never invented)'
          % (_sats['by_id'], _sats['by_name'], _sats['empty'], _sats['absent']))
    _changed, _stamp = _save_feed(path, feed, scope={'merged': False, 'by': 'refresh_channels'})
    print('match_channels.json written, version marker %s (%s)' % (_stamp, 'moved' if _changed else 'unchanged'))
    # ORDER IS LOAD-BEARING (owner's contract): write -> apply the ys channel layer -> fill channel_kind on the    # pairs the layer just added -> rebuild the alias/satellite layer -> publish. All in this one process, so the
    # published file has exactly one writer and nothing downstream reads a half-built file.
    # channel_ys_layer.json is the CHANNELS lane's file: it writes it, this script only reads and applies it.
    # The ys fetch used to live in its own GitHub Action. That Action never fired once - 0 runs while every
    # other scheduled workflow on the repo ran - so the fetch moved here, into the cycle that is known to run.
    # Bounded: 12 pages per round, 62 s apart (the data owner's rule), at most one round every 30 minutes, and
    # a written line per round in pipeline/ys_fetch_log.json. Owner 2026-12-06 01:51Z; page budget cut 20 -> 12
    # by the owner 2026-12-06 05:32Z: 20 pages cost ~18 of the 30-minute cadence and bought no extra channel,
    # because a row with an unresolved identity has no channel to find.
    try:
        import ys_channel_layer
        # The page budget is the lane's clock: one GET per page, 62 s apart, so 12 pages is ~12 minutes of the
        # run. A lane that has to publish inside a few minutes reads fewer pages rather than skipping the fetch,
        # and the number is an environment knob so the long lane keeps its 12 and the short one asks for its own.
        _pages = int(os.environ.get('MC_YS_PAGES') or 12)
        _gap = int(os.environ.get('MC_YS_GAP') or 30)
        ys_channel_layer.maybe_fetch_in_cycle(_pages, _gap)
    except Exception as e:  # a fetch problem must not stop the publish that was already written
        print('ys fetch round failed: %s' % e)
    apply_layer_or_record('ys_channel_layer', 'ys layer')
    # Owner 2026-12-11 (parent): this listing lane is retired - it no longer fetches and no longer applies. A
    # value it already put on a published row is marked unverified here, by name, rather than deleted in silence.
    try:
        import channel_listing_layer
        channel_listing_layer.retire_published_values()
    except Exception as e:  # a marking problem must not stop the publish that was already written
        print('channel listing retirement failed: %s' % e)
    try:
        feed = json.load(open(path))
        # the names are written last: the two layers above re-read and rewrite this file, so a name decided before
        # the write is a name they can drop without ever meaning to
        _names_again = reapply_names(feed.get('matches') or [], _centre_rows, _shared, _split)
        if _names_again['from_table'] or _names_again['from_centre'] or _names_again['qualified']:
            print('names re-applied on the file as it stands after the layers: %d from the table, %d from the '
                  'centre, %d qualified' % (_names_again['from_table'], _names_again['from_centre'],
                                            _names_again['qualified']))
        filled, corrected = fill_channel_kinds(feed)
        # Owner 2026-12-14 (parent): a row that names the fixture carried no way to reach the transponder published in
        # channels_frequencies.json, so a channel with a recorded frequency reached the screen with nothing under it.
        # Runs before every write of this file, so a row the layers below add carries it too.
        _sats = channel_merge.attach_satellites(feed.get('matches') or [])
        print('satellites attached to match_channels.json: by id %d, by name %d, channel known but no transponder %d, '
              'channel not in the registry %d (null, never invented)'
              % (_sats['by_id'], _sats['by_name'], _sats['empty'], _sats['absent']))
        _changed, _stamp = _save_feed(path, feed, scope={'merged': False, 'by': 'refresh_channels'})
        print('channel_kind filled on %d pairs, corrected on %d, version marker %s' % (filled, corrected, _stamp))
    except Exception as e:
        print('channel_kind fill failed: %s' % e)
    # the channel-name layer is downstream of this file, so it is rebuilt here, in this process, right after the
    # write. Nothing else may write channel_alias_ar.json or match_satellite_verified.json: one writer, one order.
    try:
        import build_match_sat_verified
        build_match_sat_verified.main()      # channel_alias_ar.json only; it refuses to write the match layer
    except Exception as e:  # a broken alias rebuild must not lose the channel rows that were just written
        print('alias rebuild failed: %s' % e)
    # Only the publishing lane requests the satellite derive. Other callers still
    # build their channel evidence without rewriting a different lane's output.
    if os.getenv('PUBLISH_MATCH_SATELLITE') == '1':
        # Owner 2026-12-07 (parent): the satellite layer is derived from the registry by derive_match_satellite.py, its
        # only writer, and it has to run after match_channels.json moved or the layer describes the previous cycle.
        try:
            import subprocess
            r = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'derive_match_satellite.py'),
                                '--matches', os.path.join(ROOT, 'match_channels.json'),
                                '--frequencies', os.path.join(ROOT, 'channels_frequencies.json'),
                                '--channel-map', os.path.join(ROOT, 'data', 'channel_id_map.json'),
                                '--out', os.path.join(ROOT, 'match_satellite_verified.json')],
                               capture_output=True, text=True)
            if r.returncode != 0:
                print('satellite derive refused (%d): %s' % (r.returncode, (r.stderr or r.stdout or '')[-600:]))
        except Exception as e:  # a broken derive must not lose the channel rows that were just written
            print('satellite derive failed: %s' % e)
    print(json.dumps(report, ensure_ascii=False, indent=1))
    # One line every run, so a quiet merge is explained by the log. Owner 2026-12-08 (parent).
    _layer_rows = 0
    try:
        _layer_rows = len(json.load(open(os.path.join(ROOT, 'pipeline', 'ys_day_layer.json'),
                                         encoding='utf-8')).get('rows') or [])
    except Exception:
        _layer_rows = 0
    _merge_rc = 1 if (_dl_error is not None or _fl_error is not None) else 0
    _written = len(feed.get('matches') or [])
    _day_seen = (_dl.get('appended', 0) + _dl.get('skipped', 0) + _dl.get('refused', 0)) if _dl else 0
    print('refresh_channels counters: channels rows %d (was %d) | day layer fixtures %d (accounted %d) | '
          'written %d | merge rc %d' % (_written, _rows_before, _layer_rows, _day_seen, _written, _merge_rc))
    if _fl_error is not None:
        print('::error::fixture layer not merged - %s: %s' % (type(_fl_error).__name__, _fl_error))
        return 1
    if _dl and not _dl.get('absent') and _layer_rows and _day_seen < _layer_rows:
        print('::error::day layer has %d rows and the merge accounted for %d (appended+skipped+refused): rows went '
              'missing between the layer and the file' % (_layer_rows, _day_seen))
        return 1
    if _dl_error is not None:
        # Owner 2026-12-08 (parent): a swallowed exception here is how six green runs published a channels file with
        # none of the day layer's fixtures in it. The file on disk is complete and consistent - every row that was
        # computed is in it - so this is not a corrupt publish, it is a publish quietly missing a whole source.
        # Failing the run is the only thing that shows that on the run page instead of in an audit a week later, and
        # the line carries the row count and the source error, because a red line that only says "0" sends whoever
        # reads it to the wrong file.
        try:
            _dl_rows = len(json.load(open(os.path.join(ROOT, 'pipeline', 'ys_day_layer.json'),
                                         encoding='utf-8')).get('rows') or [])
        except Exception:
            _dl_rows = 0
        print('::error::day layer not merged (%d rows in layer, 0 written) - %s: %s; source: %s'
              % (_dl_rows, type(_dl_error).__name__, _dl_error,
                 SOURCE_ERRORS[-1] if SOURCE_ERRORS else 'no source error recorded'))
        return 1
    if _ew_error is not None:
        print('::error::elgoal weekly not applied (the channel name from pipeline/elgoal_weekly.json is missing from '
              'this file) - %s: %s' % (type(_ew_error).__name__, _ew_error))
        return 1
    return layer_exit_code(LAYER_FAILURES)


def _save_feed(path, feed, scope=None):
    """Write match_channels.json, and say when this cycle read its sources.

    Owner 2026-12-09 (parent 12:52): `updated_at` on this file is a content stamp, so a cycle that found nothing new
    and a lane that was cancelled before it pushed published the same bytes - the file stood at 09:06:57Z for three
    hours today and nobody could tell which of the two it was. `last_read_at` moves on every cycle; the content
    marker still moves only when the rows do, because the comparison is narrowed to leave the read time out of it.
    """
    feed['last_read_at'] = feed_stamp.now_z()
    # 2026-12-15 (parent): a two-legged tie is two rows and one key is one row. The pass runs here, on the body this
    # writer is about to publish, so match_channels.json never leaves this process with a return leg hidden inside
    # another row's legacy_keys - and it stays one writer, one write.
    import split_two_legged_ties  # noqa: PLC0415  the pass that owns this rule
    _ties = split_two_legged_ties.apply(feed)
    if _ties['over_limit']:
        raise RuntimeError('split_two_legged_ties: over the limit, nothing written: %s' % _ties)
    return feed_stamp.save_feed(path, feed, scope=scope,
                                content=lambda d: {k: v for k, v in d.items() if k != 'last_read_at'})


if __name__ == '__main__':
    sys.exit(main(sys.argv))
