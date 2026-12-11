#!/usr/bin/env python3
"""The weekly commentator table, read as ONE source and labelled as one source.

elgoal publishes a per-day table of every fixture with its channel and its
commentator, updated hourly, and the day's own table carries real names. It is a single aggregator, so it is
allowed to fill a pre-match commentator only where nothing else has one, only with the source named on the row, and
the window read still confirms or replaces it.

What the page makes easy to get wrong, and what this module refuses:

  * The page keeps a long archive of earlier weeks under the same table shapes, including fixtures from seasons
    that no longer exist. A row is dated from the section header it sits under and is matched to a fixture by that
    date plus both team names, so an archived row cannot land on a live fixture.
  * «لم يُعلن بعد», «يُعلن قريباً» and «يُعلن قبل المباراة بيوم» are the page saying it has no name. None of them is
    a commentator, and none of them is written as one.
  * The page writes its own team names («أندرلخت» for our «رويال أندرلخت»), so matching is on normalised token
    overlap, never on string equality.
"""
import datetime as dt
import html as html_lib
import difflib
import json
import os
import re
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SNAPSHOT = os.path.join(ROOT, 'pipeline', 'elgoal_weekly.json')

SOURCE = 'elgoal_weekly'
SOURCE_LABEL = 'pipeline/elgoal_weekly.json'
SOURCE_URL = 'https://elgoal.net/معلقين-مباريات-اليوم-ومعلقين-الاسبوع/'

MONTHS = {'يناير': 1, 'فبراير': 2, 'مارس': 3, 'ابريل': 4, 'أبريل': 4, 'مايو': 5, 'يونيو': 6, 'يوليو': 7,
          'اغسطس': 8, 'أغسطس': 8, 'سبتمبر': 9, 'اكتوبر': 10, 'أكتوبر': 10, 'نوفمبر': 11, 'ديسمبر': 12}
WEEKDAYS = ('السبت', 'الأحد', 'الاحد', 'الاثنين', 'الإثنين', 'الثلاثاء', 'الأربعاء', 'الاربعاء', 'الخميس',
            'الجمعة')

# The page's own ways of saying "no name yet". Compared after normalisation, because the page writes them with and
# without diacritics in the same document.
REFUSALS = ('لم يعلن بعد', 'يعلن قريبا', 'يعلن قبل المباراه بيوم', 'يعلن قبل المباراه', 'غير معروف', 'لم يعلن',
            'تعليق اجنبي', '-', '—', '')
COLUMNS = ('المباراة', 'القاهرة', 'مكة', 'القناة', 'المعلق', 'البطولة', 'اليوم', 'الملعب', 'الحالة')


def norm(s):
    """One spelling for a name: the same normalisation the channel and team tables merge on."""
    s = unicodedata.normalize('NFKC', s or '').strip()
    s = re.sub(r'[\u0640\u064b-\u065f]', '', s)
    s = s.replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا').replace('ى', 'ي').replace('ة', 'ه')
    return re.sub(r'\s+', ' ', s)


def _tokens(name):
    out = []
    for w in re.split(r'[\s\-–.()،,]+', norm(name)):
        w = w.strip()
        if not w:
            continue
        if w.startswith('ال') and len(w) > 3:
            w = w[2:]
        out.append(w)
    return out


def team_similarity(a, b):
    """How much two names name the same club, on tokens rather than on characters.

    The page drops sponsors and qualifiers ('أولمبيك ليون' for 'ليون'), so containment counts as much as overlap;
    two different clubs in one city ('مانشستر سيتي' / 'مانشستر يونايتد') stay apart because the shared token is a
    third of the union.
    """
    ta, tb = set(_tokens(a)), set(_tokens(b))
    if not ta or not tb:
        return 0.0
    inter = len(ta & tb)
    jaccard = inter / len(ta | tb)
    containment = inter / min(len(ta), len(tb))
    char = difflib.SequenceMatcher(None, norm(a), norm(b)).ratio()
    return max(jaccard, containment * 0.9, char * 0.95)


def anchored(a, b):
    """True when one name's words are all of the other's: the same club with a sponsor or a city added on one side.

    'ليون' against 'أولمبيك ليون' is one club. 'مانشستر سيتي' against 'مانشستر يونايتد' is not, and neither is a
    different opponent in the same slot, which is the case that must never be published over.
    """
    ta, tb = set(_tokens(a)), set(_tokens(b))
    if not ta or not tb:
        return False
    return ta <= tb or tb <= ta


def _last(name):
    """The last word of a name, which is the one that tells two clubs in one city apart."""
    tokens = _tokens(name)
    return tokens[-1] if tokens else ''


def is_refusal(value):
    return norm(value).strip(' .') in {norm(r) for r in REFUSALS}


def _cells(line):
    line = line.strip()
    if not line.startswith('|'):
        return None
    return [c.strip() for c in line.strip('|').split('|')]


def _date_from(text, ref_year):
    """(month, day) or None from a header such as 'الخميس 10 ديسمبر 2026' or 'الجمعة 11 ديسمبر'."""
    n = norm(text)
    m = re.search(r'(\d{1,2})\s+([^\s\d]+)', n)
    if not m:
        return None
    day = int(m.group(1))
    month = None
    for name, num in MONTHS.items():
        if norm(name) == m.group(2).strip():
            month = num
            break
    if not month or not (1 <= day <= 31):
        return None
    year = ref_year
    ym = re.search(r'(20\d\d)', n)
    if ym:
        year = int(ym.group(1))
    return (year, month, day)


def _cairo_time(cell):
    """'7:45 م ص' -> '19:45'. The page prints Cairo and Makkah side by side in one cell, so the first meridiem
    after the digits is Cairo's."""
    n = norm(cell)
    m = re.search(r'(\d{1,2})\s*:\s*(\d{2})\s*([صم]?)', n)
    if not m:
        return None
    hour, minute = int(m.group(1)), int(m.group(2))
    mark = m.group(3)
    if mark == 'م' and hour < 12:
        hour += 12
    if mark == 'ص' and hour == 12:
        hour = 0
    if hour > 23 or minute > 59:
        return None
    return '%02d:%02d' % (hour, minute)


def _plain(fragment):
    """The text inside an html cell: tags off, entities decoded, runs of space collapsed."""
    txt = re.sub(r'<[^>]+>', ' ', fragment or '')
    txt = html_lib.unescape(txt)
    return re.sub(r'\s+', ' ', txt).strip()


def _html_tables(text):
    """(the text before the table, its header cells, its body rows) for every table on the page."""
    out = []
    low = text.lower()
    for m in re.finditer(r'<table\b', text, re.I):
        start = m.start()
        before = _plain(text[max(0, start - 2000):start])
        end = low.find('</table>', start)
        body = text[start:end if end > 0 else len(text)]
        heads = [_plain(h) for h in re.findall(r'<th[^>]*>(.*?)</th>', body, re.S | re.I)]
        rows = []
        for tr in re.findall(r'<tr[^>]*>(.*?)</tr>', body, re.S | re.I):
            cells = [_plain(c) for c in re.findall(r'<td[^>]*>(.*?)</td>', tr, re.S | re.I)]
            if cells:
                rows.append(cells)
        out.append((before, heads, rows))
    return out


def _date_before(before, ref_year):
    """The date the page stated just above a table, or None.

    Each day's table is introduced by a line like «الأحد 13 ديسمبر» - a weekday, a day and a month, no year. The
    last such line before the table is the one the rows under it belong to.
    """
    cut = max(before.rfind(w) for w in WEEKDAYS) if any(w in before for w in WEEKDAYS) else -1
    if cut < 0:
        return None
    return _date_from(before[cut:cut + 40], ref_year)


def rows_from_html(text, now=None):
    """Every dated row the page states, read from its tables. Empty when the page carries no table.

    elgoal serves html; the markdown reader below was written against a table dump of the same page. Both run:
    html first, and the caller keeps the zero-row verdict when neither finds anything, because a page that
    answers 200 with 281 kB and eleven tables is not a week without football.
    """
    if not text or '<table' not in text.lower():
        return []
    now = now or dt.datetime.now(dt.timezone.utc)
    ref_year = now.year
    ym = re.search(r'20\d\d', text)
    if ym:
        ref_year = int(ym.group(0))
    wanted = {norm(c) for c in COLUMNS}
    rows, undated = [], []
    tables = _html_tables(text)
    for position, (before, heads, body) in enumerate(tables):
        header = {norm(h): i for i, h in enumerate(heads) if norm(h) in wanted}
        if len(header) < 3:
            continue
        current_date = _date_before(before, ref_year)
        date_source = 'page_heading' if current_date else None
        # 2026-12-12 (parent): the page's first block is titled «مباريات اليوم» and carries no date line, so its
        # date is the Cairo date at the moment of the read, written on the row with the rule that produced it. Any
        # other table with no date is dropped and counted; a date is never guessed.
        if not current_date and position == 0 and ('اليوم' in before or 'اليوم' in _plain(text[:20000])):
            _cairo = (now or dt.datetime.now(dt.timezone.utc)) + dt.timedelta(hours=2)
            current_date = (_cairo.year, _cairo.month, _cairo.day)
            date_source = 'page_today_block'
        competition = None

        def cell(cells, label):
            i = header.get(norm(label))
            return cells[i] if i is not None and i < len(cells) else ''

        for cells in body:
            comp = cell(cells, 'البطولة')
            if comp:
                competition = comp
            match_cell = cell(cells, 'المباراة')
            if not match_cell or '×' not in match_cell:
                continue
            # a table with no date stated above it (the page's "today" block) yields rows nobody can place on a
            # fixture. They are dropped here rather than published with a null date, and the fetch reports how
            # many rows the page stated against how many could be dated.
            if not current_date:
                undated.append(match_cell)
                continue
            home, away = [p.strip() for p in match_cell.split('×', 1)]
            if not home or not away:
                continue
            rows.append({
                'date_source': date_source,
                'date': current_date,
                'cairo_time': _cairo_time(cell(cells, 'القاهرة') or cell(cells, 'مكة')),
                'competition_ar': competition,
                'home_ar': home,
                'away_ar': away,
                'channel_ar': cell(cells, 'القناة'),
                'commentator_ar': cell(cells, 'المعلق'),
            })
    rows_from_html.undated = len(undated)
    return rows


def parse_page(text, now=None):
    """Every dated row the page states, with its channel and commentator as the page printed them.

    A row is only returned when its section carries a date and its match cell carries two teams. The values are
    returned as stated: refusing a placeholder happens in `stated()`, so the parse keeps what the page said and the
    application decides what may be published.
    """
    rows_from_markup = rows_from_html(text, now)
    if rows_from_markup:
        return rows_from_markup
    now = now or dt.datetime.now(dt.timezone.utc)
    ref_year = now.year
    ym = re.search(r'20\d\d', text or '')
    if ym:
        ref_year = int(ym.group(0))
    rows, current_date, competition, header = [], None, None, None
    for raw in (text or '').splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith('#'):
            d = _date_from(line, ref_year)
            if d:
                current_date = d
                competition = None
            continue
        # a standalone date line: 'الخميس 10 ديسمبر 2026 — آخر تحديث 00:20'
        if line.startswith(WEEKDAYS):
            d = _date_from(line, ref_year)
            if d:
                current_date = d
                competition = None
                continue
        cells = _cells(line)
        if cells is None:
            if 'يعلن معلقها بعد' in norm(line):
                competition = None
            continue
        heads = [c for c in cells if norm(c) in {norm(x) for x in COLUMNS}]
        if len(heads) >= 3:
            header = {norm(c): i for i, c in enumerate(cells) if norm(c) in {norm(x) for x in COLUMNS}}
            continue
        if set(''.join(cells).replace('-', '').strip()) == set():
            continue  # the '| --- | --- |' rule
        if not header:
            continue

        def cell(label):
            i = header.get(norm(label))
            return cells[i] if i is not None and i < len(cells) else ''

        # a day row inside the archive table: '| الأحد 27 سبتمبر | | | | |'
        day_cell = cell('اليوم')
        if day_cell:
            d = _date_from(day_cell, ref_year)
            if d:
                current_date = d
                competition = None
                continue
        comp_cell = cell('البطولة')
        if comp_cell:
            competition = comp_cell
        # a competition section row inside the day table: '| الدوري الأوروبي | | | | | | |' - it names the
        # competition for the fixtures under it and is not itself a fixture.
        if cells and cells[0] and not any(cells[1:]):
            competition = cells[0]
            continue
        match_cell = cell('المباراة')
        if not match_cell:
            continue
        if '×' not in match_cell:
            continue
        home, away = [p.strip() for p in match_cell.split('×', 1)]
        if not home or not away:
            continue
        rows.append({
            'date': current_date,
            'cairo_time': _cairo_time(cell('القاهرة') or cell('مكة')),
            'competition_ar': competition,
            'home_ar': home,
            'away_ar': away,
            'channel_ar': cell('القناة'),
            'commentator_ar': cell('المعلق'),
        })
    return rows


def stated(value):
    """The value the page stated, or None where the page said it has no value yet."""
    v = (value or '').strip()
    if not v or is_refusal(v):
        return None
    return v


def _date_iso(d):
    """The row's date as ISO. The parser hands back (year, month, day) and the committed snapshot stores the ISO
    string, so both shapes are read here rather than a second matcher existing for one table."""
    if not d:
        return None
    if isinstance(d, str):
        try:
            return dt.date.fromisoformat(d[:10]).isoformat()
        except ValueError:
            return None
    try:
        return dt.date(d[0], d[1], d[2]).isoformat()
    except (ValueError, TypeError):
        return None


def match(centre_rows, page_rows, sim_min=0.78):
    """match_key -> the page row that names the same fixture, and the similarity that decided it.

    Both team names must clear `sim_min` on the same date, and where both sides state a Cairo kickoff time it must
    agree. A page row that fits more than one fixture is dropped rather than given to the closest one: a commentator
    on the wrong card is the defect this whole lane is meant to prevent.
    """
    out, taken = {}, {}
    for prow in page_rows:
        pdate = _date_iso(prow.get('date'))
        if not pdate:
            continue
        best = []
        for rec in centre_rows:
            k = rec.get('kickoff_utc')
            if not k:
                continue
            try:
                ko = dt.datetime.fromisoformat(str(k).replace('Z', '+00:00'))
            except ValueError:
                continue
            cairo = (ko + dt.timedelta(hours=2))
            if cairo.date().isoformat() != pdate:
                continue
            h = team_similarity(prow.get('home_ar'), rec.get('home_ar'))
            a = team_similarity(prow.get('away_ar'), rec.get('away_ar'))
            time_agrees = bool(prow.get('cairo_time')) and prow['cairo_time'] == cairo.strftime('%H:%M')
            # One club can only play one fixture at one date and time, so two names that are the same club with a
            # qualifier on one side, on the same date and at the same Cairo minute, have identified the fixture
            # even where a transliteration splits the letters. Without that anchor both names must clear the bar:
            # two clubs in one city, or a different opponent in the same slot, must never be swapped.
            # The last word of a club's name is the noun that tells it apart ('مانشستر سيتي' / 'مانشستر يونايتد',
            # 'أوفي كريت' / 'اوميلوس ...'), so the anchor only counts when both last words agree: a qualifier on
            # one side is then the only difference left.
            strong = time_agrees and _last(prow.get('home_ar')) == _last(rec.get('home_ar')) \
                and _last(prow.get('away_ar')) == _last(rec.get('away_ar')) \
                and (anchored(prow.get('home_ar'), rec.get('home_ar'))
                     or anchored(prow.get('away_ar'), rec.get('away_ar')))
            if not (h >= sim_min and a >= sim_min) and not strong:
                continue
            if prow.get('cairo_time') and rec.get('kickoff_utc') and not time_agrees:
                continue
            best.append((min(h, a), rec.get('match_key')))
        if len(best) != 1:
            continue
        score, key = best[0]
        if key in taken:
            continue
        taken[key] = True
        out[key] = dict(prow, similarity=round(score, 3))
    return out


def _lift(rec, field, value, prov, read_at):
    """A row already holding this table's own value gets the table named as its source, unless another lane owns
    the provenance: a value two sources agree on is still the earlier lane's to claim."""
    if not _same(rec.get(field), value):
        return False
    if (rec.get(field[:-3] + '_provenance') or {}).get('source') not in (None, 'carried_forward'):
        return False
    rec[field[:-3] + '_provenance'] = dict(prov)
    rec.setdefault(field[:-3] + '_read_at_utc', read_at)
    return True


def _same(a, b):
    return bool(a) and bool(b) and norm(a) == norm(b)


def load(path=None):
    try:
        with open(path or SNAPSHOT, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def apply(rows, snapshot, resolve=None):
    """Fill an empty channel and an empty commentator from the one weekly source, with that source named.

    Nothing already published is replaced: the window read confirms this table or overrides it, and the row that
    holds a value from a read taken inside the fixture's own window keeps it. The two fields are decided
    separately, so a row may take a channel from here and keep the commentator another lane found.
    """
    counts = {'rows': len((snapshot or {}).get('rows') or []), 'matched': 0, 'channel_filled': 0,
              'commentator_filled': 0, 'already_had_channel': 0, 'already_had_commentator': 0}
    if not snapshot:
        return counts
    by_key = match(rows, snapshot.get('rows') or [])
    counts['matched'] = len(by_key)
    read_at = snapshot.get('read_at_utc') or ''
    for rec in rows or []:
        prow = by_key.get(rec.get('match_key'))
        if not prow:
            continue
        prov = {'source': SOURCE, 'source_label': SOURCE_LABEL,
                'source_url': snapshot.get('source_url') or SOURCE_URL, 'read_at_utc': read_at}
        channel = stated(prow.get('channel_ar'))
        if channel:
            if (rec.get('channel_ar') or '').strip():
                counts['already_had_channel'] += 1
                _lift(rec, 'channel_ar', resolve(channel) if resolve else channel, prov, read_at)
            else:
                rec['channel_ar'] = resolve(channel) if resolve else channel
                rec['channel_provenance'] = dict(prov)
                rec['channel_read_at_utc'] = read_at
                rec.pop('channel_state', None)
                rec.pop('channel_state_note_ar', None)
                counts['channel_filled'] += 1
        name = stated(prow.get('commentator_ar'))
        if name:
            if (rec.get('commentator_ar') or '').strip():
                counts['already_had_commentator'] += 1
                _lift(rec, 'commentator_ar', name, prov, read_at)
            else:
                rec['commentator_ar'] = name
                rec['commentator_provenance'] = dict(prov)
                rec['commentator_read_at_utc'] = read_at
                counts['commentator_filled'] += 1
    return counts


def summary_line(counts):
    return ('elgoal weekly: %(rows)d row(s) in the snapshot, %(matched)d matched a fixture, '
            'channel filled %(channel_filled)d (%(already_had_channel)d already had one), '
            'commentator filled %(commentator_filled)d (%(already_had_commentator)d already had one)' % counts)
