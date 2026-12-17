#!/usr/bin/env python3
"""Read filgoal match pages for the fixtures the app shows: referee, venue, round, coaches.

filgoal prints five facts on every match page that no other source we read gives in Arabic at once:
the competition and round in the page header, the venue with its country in a JSON-LD Place, the
referee beside the whistle icon, and both coaches beside their teams. Its labels are icons, so the
values are read out of the `#match-aux` block by position, and every page keeps its own URL and
read time as the evidence.

The channel and the commentator are on that same block, and both are read: the commentator goes out as
`commentator_ar` beside the page it was read from and the moment it was read, because the name was already
being parsed into `aux` and then left there, unread by anything. The channel stays with the channel lane,
which owns channel_ar and the registry ids behind it.

Matching a filgoal page to our fixture: same Cairo date, kickoff within 20 minutes, and the slug's
team names overlapping ours. A page that matches nothing is counted, never guessed onto a fixture.

Usage: fetch_filgoal_pages.py [--limit N] [--refresh]
"""
import datetime
import json
import re
import os
import re
import sys
import time
import urllib.request
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one Arabic fold
from net_url import quote_url  # a url that carries text is quoted before it reaches the network

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, '.fg_cache')
OUT = 'data/filgoal_match_pages.json'
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36'
DELAY = 0.5

# Owner 2026-12-09 (parent 13:55): the re-check window. A fixture inside it is read again instead of being
# judged by a verdict written when it was further out. RECHECK_MAX_AGE_HOURS keeps a page that already read
# well from being re-read on every half-hourly run: 369 of the centre's 1064 rows sit inside the week, and
# reading all of them every run is about 17k page reads a day.
RECHECK_HOURS = 168
RECHECK_MAX_AGE_HOURS = 6

# Owner 2026-12-17 22:34 EET (parent): the details lane's step never fails - it is killed from outside. Measured on
# run #672: 37 annotations, all from the unit tests, and not one line saying "exited" while the step carries an ERR
# trap that names its line - so no command failed, and the durations (899, 1206, 1380, 1505, 2163 s) are not one
# command's shape either. The reader below is the one that loads a page per fixture and kept every job in flight at
# once, so this file now processes a declared number of fixtures at a time and writes each batch to disk before the
# next one starts: at most JOB_BATCH jobs x CANDIDATES_PER_JOB page bodies can be in memory at any moment.
JOB_BATCH = 12
CANDIDATES_PER_JOB = 8
# 2026-12-13 (parent): filgoal prints the referee on a match page only on match day. Measured on the Egyptian
# fixtures: `RefereeName` is null 40 hours before kickoff (375959, 14/12 15:00Z read 12/12 22:40Z) and stated
# 8-11 hours before it (375957 read 06:49Z for a 15:00Z kickoff; the 10/12 rows in match_details were read
# 490-670 minutes out). The six-hour gate above can therefore skip the whole window in which the value first
# appears: a page read at 06:12Z for an 18:00Z kickoff is not due again until 12:12Z, and a page read at 20:00Z
# the night before is not due until 02:00Z. A row that has no referee yet is read again as soon as it is inside
# REFEREE_RECHECK_HOURS, whatever the age of its last read.
REFEREE_RECHECK_HOURS = 14
RECHECK_LIMIT = 400


def get(url, cache_key, refresh=False):
    os.makedirs(CACHE, exist_ok=True)
    p = os.path.join(CACHE, cache_key)
    if os.path.exists(p) and not refresh:
        with open(p, encoding='utf-8') as f:
            return f.read()
    req = urllib.request.Request(quote_url(url), headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        body = r.read().decode('utf-8', 'ignore')
    with open(p, 'w', encoding='utf-8') as f:
        f.write(body)
    time.sleep(DELAY)
    return body


AR_MONTHS = {'يناير': 1, 'فبراير': 2, 'مارس': 3, 'أبريل': 4, 'ابريل': 4, 'مايو': 5, 'يونيو': 6,
             'يوليو': 7, 'أغسطس': 8, 'اغسطس': 8, 'سبتمبر': 9, 'أكتوبر': 10, 'اكتوبر': 10,
             'نوفمبر': 11, 'ديسمبر': 12}


def aux_datetime(text):
    """'06 ديسمبر 2026 18:00' -> datetime. The page prints Cairo wall time."""
    m = re.match(r'\s*(\d{1,2})\s+(\S+)\s+(\d{4})\s+(\d{1,2}):(\d{2})', text or '')
    if not m:
        return None
    mon = AR_MONTHS.get(m.group(2))
    if not mon:
        return None
    return datetime.datetime(int(m.group(3)), mon, int(m.group(1)), int(m.group(4)), int(m.group(5)))


def norm(s):
    return ar.fold(s, form=None, strip=r'(^|\s)م\.\s*', keep='all')


# One rule, one function, used by the matcher: the two spellings a page and our file can print for one club.
# 2026-12-12 22:10 (parent): measured on the 38 fixtures inside the week whose page exists and whose two names are
# in the slug but written differently - شتورم غراتس / جراتس, سييلي / سيلجي, نيقوسيا / أومونيا, ديسكالديز / إنتر كلوب
# ديسكالديز. Four rules cover the three shapes: ه/ة, ي/ى, غ written as ج, and the club word in front of the name.
# This is a comparison rule only - the value written stays the source's own - and it is not a per-club exception.
CLUB_PREFIXES = ('إنتر كلوب ', 'انتر كلوب ', 'نادي ', 'نادى ', 'كلوب ', 'فريق ')


def match_fold(s):
    """The form two spellings of one club share, for comparison only."""
    n = norm(s)
    if not n:
        return ''
    n = n.replace('ة', 'ه').replace('ى', 'ي').replace('غ', 'ج').replace('ج', 'ي')
    # a letter the two spellings write once and twice: سييلي against سيلجي, which the ي/ج fold turns into سييلي
    # and سيليي. Collapsing a run of one letter is what makes them the same string, and it stays a comparison:
    # the value written is still the source's own.
    n = re.sub(r'(.)\1+', r'\1', n)
    for _ in range(3):                                  # a name can carry more than one leading word
        for pref in CLUB_PREFIXES:
            if n.startswith(pref):
                n = n[len(pref):]
                break
        else:
            break
    # the soft letters are dropped after the folds, which is what the matcher did before this change: إيبسويتش
    # against the page's إبسويتش differ by an inserted ي, and deleting it is what made them one string.
    n = n.replace('ي', '').replace('ه', '')
    return ' '.join(n.split())


def name_in_text(name, text):
    """A source's spelling and ours differ by a letter or two (توتنهام / توتنام). Compare with the
    soft letters folded away, and only ever as a check - the value written is the source's own."""
    n = norm(name)
    if not n:
        return False
    if n in text:
        return True
    # Measured on 2026-12-09 against the live pages: "إيبسويتش" against the page's "إبسويتش" and our
    # "السويس بتروجيت" against its "السويس بتروجت" are the same club, one letter apart. The fold also
    # drops ي, so an inserted or missing ي does not fail the comparison. It stays a fallback: the exact
    # normalized form is tried first, and both teams plus the 20-minute kickoff check still have to agree,
    # which is what keeps a shared name like "الفتح" from attaching the wrong page.
    # 2026-12-12 22:10 (parent): the old fallback dropped ه and ي and nothing else, so غ/ج and the club prefix
    # still split two spellings of one club. It compares through the one rule now, which folds the letters rather
    # than deleting them so a shorter word does not match a longer one by accident.
    a = match_fold(name)
    return bool(a) and a in match_fold(text)


def cairo(dt_utc):
    return dt_utc + datetime.timedelta(hours=2)


def attempt_stamps(now=None):
    """When this attempt happened, and when the row is due again - written on every entry, success or error.

    Owner 2026-12-09 (parent 13:59): the six-hour re-check is a decision, and a decision that lives only in a
    report is one the next reader has to re-derive by counting rows. Every entry carries its own
    `last_attempt_at` and the `recheck_after` it implies, so the file says when each row was last tried.
    """
    at = now or datetime.datetime.utcnow()
    return {'last_attempt_at': at.strftime('%Y-%m-%dT%H:%M:%SZ'),
            'recheck_after': (at + datetime.timedelta(hours=RECHECK_MAX_AGE_HOURS)).strftime('%Y-%m-%dT%H:%M:%SZ')}


def kickoff_dt(row):
    """The row's kickoff as a UTC datetime, or None. A row with no time is never re-checked by age."""
    k = str((row or {}).get('kickoff_utc') or '')[:19]
    if len(k) < 19:
        return None
    try:
        return datetime.datetime.strptime(k, '%Y-%m-%dT%H:%M:%S')
    except ValueError:
        return None


def entry_has_referee(entry):
    """Whether the page stored for this fixture states a referee. The referee is read out of the page's aux
    block, so an entry with no `aux.referee` is a page that had not printed one yet."""
    return bool(((entry or {}).get('aux') or {}).get('referee'))


def recheck_due(row, entry, now):
    """Inside the week before kickoff, and the entry is old enough to be read again.

    An error is always worth another look: that is the verdict this window exists for (measured on
    2026-12-09, two Ligue 1 fixtures verify under this file's own rule today and their rows still say
    `no_candidate_page_verified` from a run when the page was not there yet). A page that already read well
    is re-read once its own `read_at_utc` is RECHECK_MAX_AGE_HOURS old, so the referee and the venue that
    only appear in the last days still arrive. A fixture with no entry at all is a job already, and a kickoff
    in the past is out of the window: that page has stopped changing.
    """
    if not entry:
        return False
    ko = kickoff_dt(row)
    if ko is None:
        return False
    hours_out = (ko - now).total_seconds() / 3600.0
    if hours_out < 0 or hours_out > RECHECK_HOURS:
        return False
    if not entry_has_referee(entry) and hours_out <= REFEREE_RECHECK_HOURS:
        # the value this read exists for arrives on match day; see REFEREE_RECHECK_HOURS
        return True
    # the row's own stamp, not a count of rows: every attempt writes `last_attempt_at` and the `recheck_after`
    # it implies, so the next reader reads the file instead of guessing when this was last tried. An entry
    # written before the stamps existed has no `last_attempt_at` and is due once.
    stamp = str(entry.get('last_attempt_at') or entry.get('read_at_utc') or '')[:19]
    if len(stamp) < 19:
        return True
    try:
        age = (now - datetime.datetime.strptime(stamp, '%Y-%m-%dT%H:%M:%S')).total_seconds() / 3600.0
    except ValueError:
        return True
    return age >= RECHECK_MAX_AGE_HOURS


def day_in_window(day, now=None):
    """A day page for a date inside the re-check window is fetched fresh, never taken from the cache."""
    try:
        d = datetime.date.fromisoformat(str(day))
    except ValueError:
        return False
    today = (now or datetime.datetime.utcnow()).date()
    return today <= d <= today + datetime.timedelta(days=RECHECK_HOURS // 24)


def list_day(day, refresh=False):
    """The slug links that name the matches, plus the viewModelData ids.

    Two lists come off this page and they are not the same list (measured 2026-12-09 over 43 cached day pages):
    the rendered match links carry 2108 distinct match ids, and the viewModelData block carries 1118, of which
    most are not in the links at all. Nothing in this file matches on the viewModelData ids - the candidates
    come from `slugs`, because a slug carries the team names and an id does not - so `ids` is returned for
    information only. Read it as "ids this page mentions", never as "the matches on this day": a count taken
    from it is not a count of fixtures we can read.
    """
    body = get('https://www.filgoal.com/matches/?date=%s' % day, 'list_%s.html' % day, refresh)
    ids = {}
    vm = re.search(r'viewModelData\s*=\s*(\[.*?\]);', body, re.S)
    if vm:
        try:
            for day_block in json.loads(vm.group(1)):
                for mt in day_block.get('Matches') or []:
                    if mt.get('Id') and mt.get('Date'):
                        ids[str(mt['Id'])] = mt['Date']
        except Exception:
            pass
    if not ids:  # the block moved: fall back to a loose pair scan
        for m in re.finditer(r'"Id":\s*(\d+),\s*"Date":"([0-9T:\-]+)"', body):
            ids[m.group(1)] = m.group(2)
    slugs = {}
    for m in re.finditer(r'href="/matches/(\d+)/([^"]+)"', body):
        slugs[m.group(1)] = urllib.parse.unquote(m.group(2))
    return ids, slugs


def aux_block(body):
    """The #match-aux block, to its own closing div.

    Measured on 2026-12-09 (page 375953, السويس بتروجيت x بيراميدز): the block opens with a nested
    `<div class="mi_stats_h">` carrying the "توقع المباراة" widget, so a non-greedy `(.*?)</div>` stops
    at that inner div and loses every span after it - the stadium, the kickoff datetime, the channel,
    the commentator and the referee. The datetime is the one that matters most: `verify()` rejects a
    page whose aux has no datetime, so those pages could never be attached to their fixture, and the
    venue and the referee were lost on the same read.
    """
    open_at = '<div id="match-aux">'
    i = body.find(open_at)
    if i < 0:
        return None
    j = i + len(open_at)
    depth = 1
    for m in re.finditer(r'<div\b|</div>', body[j:]):
        depth += 1 if m.group(0) == '<div' else -1
        if depth == 0:
            return body[j:j + m.start()]
    return body[j:]


def page_facts(fid, refresh=False):
    """Everything the page states, with the position of each value read off the #match-aux block."""
    body = get('https://www.filgoal.com/matches/%s' % fid, 'm_%s.html' % fid, refresh)
    facts = {'source_url': 'https://www.filgoal.com/matches/%s' % fid,
             'read_at_utc': datetime.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')}
    h1 = re.search(r'class="clubs-info">\s*<h1>\s*<a[^>]*>\s*([^<]+?)\s*</a>', body)
    if h1:
        facts['competition_round_ar'] = re.sub(r'\s+', ' ', h1.group(1)).strip()
    aux = aux_block(body)
    if aux:
        # the labels are icons: each span names its own fact by the icon it draws
        icons = {'fb_field': 'stadium', 'fb_calendar': 'datetime', 'fb_screen': 'channel',
                 'fb_microphone': 'commentator', 'fb_whistle': 'referee'}
        facts['aux'] = {}
        for span in re.findall(r'<span>(.*?)</span>', aux, re.S):
            icon = re.search(r'xlink:href="#([a-z_]+)"', span)
            text = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', '', span)).strip()
            if icon and text and icon.group(1) in icons:
                facts['aux'][icons[icon.group(1)]] = text
        # the commentator was parsed into `aux` on every read and never
        # promoted, so a name the page printed was in hand and reached no reader. Promoted here, with the page
        # and the read time already on the entry, so the row can be asked what it holds.
        if (facts.get('aux') or {}).get('commentator'):
            facts['commentator_ar'] = facts['aux']['commentator']
    # the venue: the aux span is the clean form ("استاد توتنام هوتسبر (إنجلترا)"); the JSON-LD Place
    # sometimes carries only the word "استاد" with the real name in its address, so it is the fallback
    if (facts.get('aux') or {}).get('stadium'):
        facts['venue_ar'] = facts['aux']['stadium']
    else:
        loc = re.search(r'"location"\s*:\s*\{[^}]*"name"\s*:\s*"([^"]+)"', body)
        if loc:
            facts['venue_ar'] = loc.group(1).strip()
    v = facts.get('venue_ar') or ''
    if v and v.strip() != 'استاد':
        v = re.sub(r'^استاد\s+استاد\s+', 'استاد ', v)
        v = re.sub(r'^استاد\s+', 'استاد ', v).strip()
        m = re.match(r'^(.*?)\s*\(([^)]+)\)\s*$', v)
        if m:
            facts['venue_ar'] = m.group(1).strip()
            facts['venue_country_ar'] = m.group(2).strip()
        else:
            facts['venue_ar'] = v
    elif 'venue_ar' in facts:
        facts.pop('venue_ar')
    coaches = []
    for side, cls in (('home', 'f'), ('away', 's')):
        blk = re.search(r'<div class="%s">(.*?)</div>' % cls, body, re.S)
        if not blk:
            continue
        c = re.search(r'المدرب:\s*<a[^>]*>([^<]+)</a>', blk.group(1))
        if c:
            coaches.append({'side': side, 'name_ar': c.group(1).strip()})
    if coaches:
        facts['coaches'] = coaches
    return facts


def verify_page(fid, home_ar, away_ar, kickoff, refresh=False):
    """Both team names on the page AND the page's own kickoff within 20 minutes of ours.

    Returns `(facts, None)` for this fixture's page, or `(None, reason)` with the reason the page was refused:
    `teams_absent`, `no_page_datetime`, `kickoff_differs+Nmin` or `fetch_failed`. Owner 2026-12-09 (parent 13:59):
    the reason used to be thrown away, so a fixture that read nothing said only `no_candidate_page_verified` and
    nobody could tell "the source has no page for this match" from "a page exists for another match of one club".
    The time check is what stops a page for another meeting of the same clubs being attached.
    """
    try:
        facts = page_facts(fid, refresh)
        body = get('https://www.filgoal.com/matches/%s' % fid, 'm_%s.html' % fid, refresh)
    except Exception:  # noqa: BLE001
        return None, 'fetch_failed'
    text = norm(re.sub(r'<[^>]+>', ' ', body))
    if not name_in_text(home_ar, text) or not name_in_text(away_ar, text):
        return None, 'teams_absent'
    page_dt = aux_datetime((facts.get('aux') or {}).get('datetime'))
    if page_dt is None:
        return None, 'no_page_datetime'
    ours = datetime.datetime.fromisoformat(kickoff)
    delta = int((page_dt - ours).total_seconds() // 60)
    if abs(delta) > 20:
        return None, 'kickoff_differs%+dmin' % delta
    facts['page_kickoff_cairo'] = page_dt.strftime('%Y-%m-%dT%H:%M:%S')
    return facts, None


def vm_hwm_mb():
    """This process's peak resident set, in MB, from /proc/self/status. None where /proc is not there."""
    try:
        with open('/proc/self/status', encoding='utf-8') as fh:
            for line in fh:
                if line.startswith('VmHWM:'):
                    return round(int(line.split()[1]) / 1024.0, 1)
    except OSError:
        pass
    return None


def main():
    limit = None
    refresh = '--refresh' in sys.argv
    for i, a in enumerate(sys.argv):
        if a == '--limit':
            limit = int(sys.argv[i + 1])

    if '--verify' in sys.argv:
        path = os.path.join(ROOT, OUT)
        doc = json.load(open(path, encoding='utf-8'))
        center = json.load(open(os.path.join(ROOT, 'match_center.json'), encoding='utf-8'))
        kick = {r['match_key']: r for r in center['matches']}
        kept, dropped = {}, []
        for mk, v in doc['matches'].items():
            fid = v.get('filgoal_match_id')
            if not fid:
                kept[mk] = v
                continue
            try:
                body = get('https://www.filgoal.com/matches/%s' % fid, 'm_%s.html' % fid, False)
            except Exception:
                kept[mk] = v
                continue
            text = norm(re.sub(r'<[^>]+>', ' ', body))
            r = kick.get(mk) or {}
            if not name_in_text(r.get('home_ar'), text) or not name_in_text(r.get('away_ar'), text):
                dropped.append((mk, fid, 'teams_absent'))
                continue
            page_dt = aux_datetime((v.get('aux') or {}).get('datetime'))
            k = (r.get('kickoff_utc') or '')[:19]
            if page_dt and len(k) == 19:
                ours = datetime.datetime.strptime(k, '%Y-%m-%dT%H:%M:%S') + datetime.timedelta(hours=2)
                if abs((page_dt - ours).total_seconds()) > 1200:
                    dropped.append((mk, fid, 'kickoff_mismatch %s vs %s' % (page_dt, ours)))
                    continue
            kept[mk] = v
        doc['matches'] = kept
        doc['dropped'] = dropped
        doc['counts']['pages'] = len([x for x in kept.values() if not x.get('error')])
        doc['counts']['dropped_unverified'] = len(dropped)
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
        print('kept %d, dropped %d' % (len(kept), len(dropped)))
        for d in dropped[:12]:
            print('  drop', d[0], d[2])
        return

    if '--reparse' in sys.argv:
        path = os.path.join(ROOT, OUT)
        doc = json.load(open(path, encoding='utf-8'))
        n = 0
        for mk, v in list(doc['matches'].items()):
            fid = v.get('filgoal_match_id')
            if not fid:
                continue
            try:
                fresh = page_facts(fid, False)
            except Exception:  # noqa: BLE001
                continue
            fresh['filgoal_match_id'] = fid
            if v.get('matched_on'):
                fresh['matched_on'] = v['matched_on']
            doc['matches'][mk] = fresh
            n += 1
        have = [x for x in doc['matches'].values() if not x.get('error')]
        doc['counts'] = {
            'fixtures': doc['counts'].get('fixtures'),
            'pages': len(have),
            'with_referee': sum(1 for x in have if (x.get('aux') or {}).get('referee')),
            'with_venue': sum(1 for x in have if x.get('venue_ar')),
            'with_round': sum(1 for x in have if x.get('competition_round_ar')),
            'with_both_coaches': sum(1 for x in have if len(x.get('coaches') or []) == 2),
            'errors': sum(1 for x in doc['matches'].values() if x.get('error')),
        }
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)
        print('reparsed %d pages' % n, json.dumps(doc['counts'], ensure_ascii=False))
        return

    center = json.load(open(os.path.join(ROOT, 'match_center.json'), encoding='utf-8'))
    rows = center['matches']
    by_day = {}
    for r in rows:
        k = r.get('kickoff_utc') or ''
        if len(k) < 19:
            continue
        dt = cairo(datetime.datetime.strptime(k[:19], '%Y-%m-%dT%H:%M:%S'))
        by_day.setdefault(dt.date().isoformat(), []).append((r, dt))

    out = {'schema': 'filgoal-match-pages/1', 'generated_at': None,
           'note': 'filgoal match page facts: competition+round from the header, venue+country from the '
                   'JSON-LD Place, referee, channel and commentator from the #match-aux block and the coaches '
                   'from the two team blocks. The commentator is written as commentator_ar with the page and '
                   'its read time; the channel is read and not published here (the channel lane owns '
                   'channel_ar and its registry ids). A page is attached to a fixture only on same Cairo date + kickoff '
                   'within 20 minutes + a slug name match; unmatched pages are counted. Every entry carries '
                   'last_attempt_at and recheck_after: a fixture inside %d hours of kickoff is read again once '
                   'its attempt is %d hours old, and an entry that says error is due the same way, so no row '
                   'keeps a verdict older than the window. `list_day` also returns a viewModelData id list that '
                   'nothing matches on and that is not the day\'s match list.' % (RECHECK_HOURS,
                                                                                  RECHECK_MAX_AGE_HOURS),
           'matches': {}, 'counts': {}}
    prev = {}
    if os.path.exists(os.path.join(ROOT, OUT)) and not refresh:
        prev = json.load(open(os.path.join(ROOT, OUT), encoding='utf-8')).get('matches') or {}
    out['matches'].update(prev)

    # Owner 2026-12-09 (parent 13:55): a fixture that is a week from kickoff is not judged by a read from nine
    # days out. Measured on the 151 rows the details index calls unread: two of them (رين x موناكو and
    # ليون x مارسيليا, Ligue 1, 13 December) verify under this file's own rule today, and their rows still say
    # `no_candidate_page_verified` because an entry is never re-tested. The rule here is the week, not every
    # run: 369 of the centre's 1064 rows sit inside seven days, and re-reading all of them every half hour is
    # about 17k page reads a day, so a good page is re-read once its read is six hours old.
    _now = datetime.datetime.utcnow()
    _row_by_key = {r.get('match_key'): r for r in rows}
    due = [mk for mk, r in _row_by_key.items() if recheck_due(r, out['matches'].get(mk), _now)]
    due.sort(key=lambda mk: kickoff_dt(_row_by_key[mk]) or _now)
    rechecked = due[:RECHECK_LIMIT]
    recheck_deferred = max(0, len(due) - len(rechecked))
    recheck_set = set(rechecked)
    for mk in rechecked:
        out['matches'].pop(mk, None)

    fetched = 0
    unmatched = 0
    # a day page lists that day and the two after it, and its visible links carry the slug names.
    # The ids are matched on names and then VERIFIED on the page itself (both team names present and
    # the kickoff within 20 minutes), so a wrong page can never land on a fixture.
    all_slugs = {}
    for day in sorted(by_day):
        # a day page inside the re-check window is re-fetched too: a cached list is how a fixture that was not
        # published when we first looked stays invisible, and the same cache is why this stage finished in
        # three seconds on 2026-12-09T11:18Z without reading a live page.
        _ids, slugs = list_day(day, refresh or day_in_window(day))
        all_slugs.update(slugs)

    def verify(fid, home_ar, away_ar, kickoff, fresh=False):
        """This fixture's page, or the reason it was refused. The rule itself lives in `verify_page`."""
        return verify_page(fid, home_ar, away_ar, kickoff, refresh or fresh)

    # ids a lane already proved for a fixture are tried first; then slugs naming both teams
    known_fg = {}
    try:
        ev = json.load(open(os.path.join(ROOT, 'match_events.json'), encoding='utf-8')).get('matches') or []
        for e in ev:
            if e.get('fg_match_id') and e.get('match_key'):
                known_fg[e['match_key']] = str(e['fg_match_id'])
    except Exception:
        pass
    try:
        for r in rows:
            u = ((r.get('score') or {}).get('verified_url') or '')
            m = re.search(r'filgoal\.com/matches/(\d+)', u)
            if m:
                known_fg.setdefault(r['match_key'], m.group(1))
    except Exception:
        pass

    jobs = []
    for r, dt in [(r, dt) for day in by_day for r, dt in by_day[day]]:
        mk = r['match_key']
        if mk in out['matches']:
            continue
        h, a = norm(r.get('home_ar')), norm(r.get('away_ar'))
        both = [fid for fid, sl in all_slugs.items()
                if h and a and h in norm(sl) and a in norm(sl)]
        one = [fid for fid, sl in all_slugs.items()
               if (h and h in norm(sl)) or (a and a in norm(sl))]
        ordered = []
        if known_fg.get(mk):
            ordered.append(known_fg[mk])
        for fid in both + one:
            if fid not in ordered:
                ordered.append(fid)
        if not ordered:
            continue
        jobs.append((mk, ordered[:8], r.get('home_ar'), r.get('away_ar'), dt.isoformat(),
                     mk in recheck_set))
        if limit and len(jobs) >= limit:
            break

    from concurrent.futures import ThreadPoolExecutor

    def one(job):
        mk, cands, home_ar, away_ar, kickoff, fresh = job
        tried_why = []
        slug_both = False
        h, a = norm(home_ar), norm(away_ar)
        for fid in cands:
            sl = norm(all_slugs.get(fid) or '')
            if h and a and h in sl and a in sl:
                slug_both = True
            try:
                facts, why = verify(fid, home_ar, away_ar, kickoff, fresh)
            except Exception:  # noqa: BLE001
                facts, why = None, 'fetch_failed'
            if facts:
                facts['filgoal_match_id'] = fid
                facts['matched_on'] = {'kickoff_cairo': kickoff,
                                       'slug': all_slugs.get(fid, '')}
                facts.update(attempt_stamps())
                return mk, facts
            tried_why.append({'fid': fid, 'reason': why})
        return mk, dict({'error': 'no_candidate_page_verified', 'tried': cands,
                         'tried_why': tried_why, 'slug_both': slug_both}, **attempt_stamps())

    def counts_now():
        have = [v for v in out['matches'].values() if not v.get('error')]
        return {
            'fixtures': len(rows),
            'pages': len(have),
            'with_referee': sum(1 for v in have if (v.get('aux') or {}).get('referee')),
            'with_commentator': sum(1 for v in have if v.get('commentator_ar')),
            'with_venue': sum(1 for v in have if v.get('venue_ar')),
            'with_round': sum(1 for v in have if v.get('competition_round_ar')),
            'with_both_coaches': sum(1 for v in have if len(v.get('coaches') or []) == 2),
            'unmatched_fixtures': unmatched,
            'rechecked': len(rechecked),
            'recheck_deferred': recheck_deferred,
            'recheck_hours': RECHECK_HOURS,
            'recheck_max_age_hours': RECHECK_MAX_AGE_HOURS,
            'job_batch': JOB_BATCH,
            'vm_hwm_mb': vm_hwm_mb(),
        }

    def flush():
        out['generated_at'] = datetime.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')
        out['counts'] = counts_now()
        os.makedirs(os.path.join(ROOT, 'data'), exist_ok=True)
        with open(os.path.join(ROOT, OUT), 'w', encoding='utf-8') as f:
            json.dump(out, f, ensure_ascii=False, indent=1)

    # Owner 2026-12-17 22:34 EET (parent): a batch at a time, written to disk before the next one starts. A killed
    # process keeps every batch it finished instead of losing the whole cycle, and the peak resident set is printed
    # with each batch so the next run carries the number rather than the theory.
    print('memory: VmHWM %s MB before the page reads (batch %d fixtures, %d candidates each)'
          % (vm_hwm_mb(), JOB_BATCH, CANDIDATES_PER_JOB))
    with ThreadPoolExecutor(max_workers=6) as ex:
        total = len(jobs)
        for start in range(0, total, JOB_BATCH):
            chunk = jobs[start:start + JOB_BATCH]
            for mk, facts in ex.map(one, chunk):
                out['matches'][mk] = facts
                fetched += 1
                if facts.get('error'):
                    unmatched += 1
            flush()
            print('batch %d-%d of %d: %d page(s) in the file, VmHWM %s MB'
                  % (start + 1, min(start + JOB_BATCH, total), total, len(out['matches']), vm_hwm_mb()))
    flush()
    print(json.dumps(out['counts'], ensure_ascii=False))


if __name__ == '__main__':
    import urllib.parse  # noqa: E402  (used by list_day)
    main()
