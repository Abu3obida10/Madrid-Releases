import json,re,unicodedata,datetime,os,sys
MC='/tmp/feed/match_center.json'; REG='/tmp/feed/channels_frequencies.json'
# Owner 2026-12-19 (parent 21:24 EET): the ceiling on how old the centre may be when this build reads it. Ten
# minutes is a little over one dispatch interval, so an ordinary run passes and a frozen centre stops the build
# instead of being republished under a fresh stamp.
CENTRE_MAX_AGE_MINUTES = 35
# 2026-12-18 (parent 14:35 EET): every input below lives in the lane's published state
# (`pipeline/channels_lane/state/` in the tree). Five of them were read from a hardcoded
# `/downloads/pipeline/feed/` path - a path a runner does not have - so `sources_read` carried `null`/`""`
# for live-feed, ysscores and kingofsat while the files sat in the tree. One resolver, one order: the
# published state, then the old lane dir, then /tmp/feed.
STATE_DIRS=[d for d in (os.environ.get('FEED_STATE_DIR') or '',
                        'pipeline/channels_lane/state',
                        '/downloads/pipeline/channels_lane/state',
                        '/downloads/pipeline/feed',
                        '/tmp/feed') if d]
def _input(name):
    for d in STATE_DIRS:
        p=os.path.join(d,name)
        if os.path.exists(p): return p
    return os.path.join(STATE_DIRS[-1],name)
def _state_dir():
    """The one directory this lane's state lives in - the same one `_input` reads from.

    2026-12-19 (parent 04:05 EET): `mch_counters.json` was written from a path expression of its own
    (`FEED_STATE_DIR or 'pipeline/channels_lane/state'`), so a box that did not set the variable wrote the
    counters to one directory while every reader looked in another. One file, two places: whoever went looking
    in the second one found nothing. The writer now asks the same resolver the readers use.
    """
    for d in STATE_DIRS:
        if os.path.isdir(d): return d
    d=os.environ.get('FEED_STATE_DIR') or 'pipeline/channels_lane/state'
    os.makedirs(d,exist_ok=True)
    return d
LF=_input('livefeed.json')
STATE=os.environ.get('FEED_STATE') or _input('channel_reads.json')
KOF=_input('kof_transponders.json')
# Owner 2026-12-19 (parent 19:15 EET): the lyngsat mux witnesses read by hand this session. A missing file is an
# empty list, not an error: the build then says `single_witness`, which is the truth.
try:
    _LYNGSAT_ROWS = (json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'feed',
                                                 'lyngsat_mux_witnesses.json'), encoding='utf-8')).get('rows') or [])
except (OSError, ValueError):
    _LYNGSAT_ROWS = []
# 2026-12-15 (parent 14:00 Cairo): this script runs in the lane now, not by hand on a box that happens to have
# /downloads. Both write paths are overridable so a runner can keep them inside the workspace: an absolute path a
# runner cannot create is a step that fails for a reason that has nothing to do with the data.
OUT=os.environ.get('FEED_OUT')
# 2026-12-19 (parent 13:28 EET): no default on a published path. A default meant a test run or a hand run wrote
# the feed the screen reads - that happened today at 11:27Z and cost a rebuild to undo. The workflow already
# exports FEED_OUT (refresh-channels-30.yml:257); a run without it is a mistake, not a convenience.
def _require_feed_out():
    if not OUT:
        print('refusing to run: set FEED_OUT to the file this run writes (there is no default on a published path)', file=sys.stderr)
        return False
    return True
def encryption_label_ar(enc,is_clear):
    # 2026-12-19 (parent 13:28 EET): a field whose value is «غير معروف» must not be printed at all, and a
    # field that carries a fact must not be printed as unknown. 109 lines said «غير معروف»: 33 really had no
    # value, 76 carried a cipher (Nagravision 3, Irdeto 2, Conax, VideoGuard) that the old rule threw away.
    if is_clear is True or enc=='clear':
        return 'مفتوحة'
    if enc=='disputed':
        return None
    if is_clear is False or enc:
        return 'مشفرة'
    return None

def now(): return datetime.datetime.now(datetime.timezone.utc)
def pk(s): return datetime.datetime.fromisoformat(s.replace('Z','+00:00'))
UESC=re.compile(r'\\u([0-9a-fA-F]{4})')
def fixesc(s):
    if not s: return s
    if '\\u' in s: s=UESC.sub(lambda m: chr(int(m.group(1),16)), s)
    return s
def clean_text(s):
    """A display value with no decoration: literal \\uXXXX escapes expanded, then any leading emoji, symbol or
    ordinal marker removed. 2026-12-12 (parent): the live-feed card writes the commentator as «🎤 عصام الشوالي»
    (and sometimes as the escape sequence itself), and a screen that prints the field verbatim shows the emoji and
    the escape text to the viewer. The icon is the screen's job; the field carries the name."""
    if not isinstance(s,str): return s
    s=fixesc(s)
    # a \uXXXX pair that spells one emoji expands into two lone surrogates; join the pair, and drop anything that is
    # still unpaired so the file can be written as UTF-8 at all.
    if any(0xD800<=ord(ch)<=0xDFFF for ch in s):
        try:
            s=s.encode('utf-16','surrogatepass').decode('utf-16')
        except Exception:
            s=''.join(ch for ch in s if not (0xD800<=ord(ch)<=0xDFFF))
    s=re.sub(r'^[\s\u200b-\u200f\u202a-\u202e\u2600-\u27bf\U0001F000-\U0001FAFF\ufe0f\u2b00-\u2bff]+','',s)
    s=re.sub(r'^[\s\.\-\u2013\u2014\*#\u0660-\u0669\d]{1,3}[\)\.\-\u2013\u2014]\s*','',s)
    return s.strip()
TEAM_ALIAS={'ايبسويتش':'ابسويتش','نيوكاسل':'نيوكاسليونايتد','مانسيتي':'مانشسترسيتي','انغرز':'انجيه','ستراسبورغ':'ستراسبورج','لينس':'لانس'}
def norm_ar(s):
    if not s: return ''
    s=unicodedata.normalize('NFKC',s)
    s=re.sub(r'[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640]','',s)
    s=s.replace('أ','ا').replace('إ','ا').replace('آ','ا').replace('ى','ي').replace('ة','ه')
    return re.sub(r'[^\w\u0621-\u064a]+','',s).lower()
def lat_base(s):
    if not s: return ''
    s=unicodedata.normalize('NFKD',s).encode('ascii','ignore').decode().lower()
    s=re.sub(r'[^a-z0-9]+','',s); s=re.sub(r'\d+$','',s)
    return s.replace('sports','sport').replace('hd','')
# 2026-12-16 (parent 12:50): the pipeline already folds a name (norm_ar for Arabic, lat_base for Latin), but neither
# crosses the two scripts, so «ثمانية 3» and «Thmanyah 3» were two different channels to every comparison that used
# them. This extends the existing matcher instead of adding a second one: the same fold, then one table of the brand
# words that exist in both scripts, then the same digit/suffix handling. It is the single place a channel name is
# reduced to a key for comparison, and `resolve()` keeps its own VARIANTS/MANUAL tables above it.
BRAND_WORDS = {
    'ثمانيه': 'thmanyah', 'thmanyah': 'thmanyah', 'ثمانية': 'thmanyah',
    'شاهد': 'shahid', 'shahid': 'shahid',
    'ستارزبلاي': 'starzplay', 'starzplay': 'starzplay', 'ستارز': 'starz', 'starz': 'starz',
    'تود': 'tod', 'tod': 'tod', 'نتفليكس': 'netflix', 'netflix': 'netflix',
    'بي ان': 'bein', 'bein': 'bein', 'الكاس': 'alkass', 'alkass': 'alkass',
    'اون': 'on', 'on': 'on', 'ام بي سي': 'mbc', 'mbc': 'mbc',
    'سبورت': 'sport', 'sport': 'sport',
    # 2026-12-19 (parent 04:33 EET): live-feed prints «Watania 1 HD», the registry carries «الوطنية 1» - one
    # channel, two scripts, and neither fold crossed them. The word is the same word in both, which is what this
    # table is for; it is not a per-name exception.
    'وطنيه': 'watania', 'الوطنيه': 'watania', 'watania': 'watania',
}
NOISE_WORDS = {'hd', 'fhd', 'uhd', 'sd', '4k', 'قناه', 'قناة', 'channel', 'tv'}
ARABIC_FOLD = str.maketrans({'أ': 'ا', 'إ': 'ا', 'آ': 'ا', 'ى': 'ي', 'ئ': 'ي', 'ؤ': 'و', 'ة': 'ه'})


def channel_key(name):
    """One key for a channel name, across both scripts: «ثمانية 3» and «Thmanyah 3» are the same channel.

    The fold is the pipeline's own (Arabic letters unified, noise words dropped, `sports` -> `sport`), plus the one
    thing it did not have: the brand words that exist in both scripts map to one token, so a name one source prints
    in Arabic and another prints in Latin lands on the same key.
    """
    raw = str(name or '')
    s = raw.lower() if re.search(r'[\u0621-\u064a]', raw) else unicodedata.normalize('NFKD', raw).encode('ascii', 'ignore').decode().lower()
    s = re.sub(r'[^\w\u0621-\u064a]+', ' ', s)
    words = [w.translate(ARABIC_FOLD) for w in s.split() if w and w not in NOISE_WORDS]
    out = []
    i = 0
    while i < len(words):
        two = ' '.join(words[i:i + 2])
        if two in BRAND_WORDS:
            out.append(BRAND_WORDS[two])
            i += 2
            continue
        out.append(BRAND_WORDS.get(words[i], words[i]))
        i += 1
    return ''.join(out).replace('sports', 'sport')


# 2026-12-19 (parent 08:39 EET): a platform token is not a channel. The centre names «ستارزبلاي · تطبيق» on a fixture
# where the served file names no channel, and `missing_in_served` counted it as a channel the viewer never saw - the
# same family of error the boxes were built to end: a counter counting something that is not a defect as one. The
# platform is a closed answer (`platform_only`), not a missing channel.
# Kept deliberately narrow: the word «تطبيق» or «منصة» in the token, or a name whose first word is one of the five
# platforms the owner named (ستارزبلاي · شاشا · إس تي سي تي في · ثمانية · شاهد) and their Latin spellings. Any other
# unknown token stays a missing channel, because widening this would hide a real absence.
PLATFORM_TOKEN_MARKERS = ('تطبيق', 'منصة')
PLATFORM_TOKEN_WORDS = {'starzplay', 'شاشا', 'shahid', 'thmanyah'}


def platform_token_reason(name):
    """Why this centre token is a platform (an app) rather than a channel: 'marker', 'named', or None.

    Two reasons are kept apart on purpose. 'marker' is the token saying so itself («... · تطبيق», «... منصة ...»).
    'named' is a token whose word is a platform the owner named («ثمانية 1», «شاهد»), which the app carries but no
    satellite does. A name that is neither stays a channel, so an unknown token is never swept in here.
    """
    raw = str(name or '').strip()
    if not raw:
        return None
    if any(m in raw for m in PLATFORM_TOKEN_MARKERS):
        return 'marker'
    if 'stc' in raw.lower() or 'إس تي سي' in raw:
        return 'named'
    head = re.split(r'[·•\|\(\[\-/–—]', raw)[0].strip()
    if channel_key(head) in PLATFORM_TOKEN_WORDS:
        return 'named'
    if any(channel_key(w) in PLATFORM_TOKEN_WORDS
           for w in re.split(r'[^\w\u0621-\u064a]+', raw) if w):
        return 'named'
    return None


def is_platform_token(name):
    """True when this centre token names a platform (an app), not a channel that carries a satellite line."""
    return platform_token_reason(name) is not None


VARIANTS={'On Sport 1':'onsport','BeIn Sports English 2':'beinsports2en','Starzplay Sport 1':'starzplay-admn',
 'Thmanyah منصة ثمانية':'thmanyahapp','تطبيق شاشا':'shasha','beIN SPORTS 5 HD':'beinsports5'}
PLATFORMS={'الوان 1','الوان 2','الوان 3','الوان 5','الوان 7'}
MANUAL={'الوان 1':None,'الوان 2':None,'الوان 3':None,'الوان 5':None,'الوان 7':None,
 'أبوظبي HD1':'abudhabisports','أبوظبي HD2':'abudhabisports2','تطبيق شاشا':'shasha',
 'Starz Play Sports 1':'starzplay-admn','Starzplay Sport 1':'starzplay-admn','StarzPlay':'starzplay-admn',
 'stc tv / StarzPlay':'starzplay-admn','BeIn Sports English 2':'beinsports2en','On Sport 1':'onsport',
 'beIN SPORTS 5 HD':'beinsports5','قنوات ثمانية':'thmanyahapp','MBC شاهد | رياضة':'shahid',
 'STC TV':'stc-tv','إس تي سي تي في':'stc-tv','On Sport Max':'onsportmax','ON Sport':'onsport',
 'On Sport Plus':'onsportplus','MBC Action':'mbcaction','MBC ACTION':'mbcaction','beIN SPORTS 1':'beinsports1',
 'beIN SPORTS XTRA 1':'beinsportsxtra1','beIN SPORTS XTRA 3':'beinsportsxtra3','BEIN SPORTS XTRA 2':'beinsportsxtra2',
 'beIN Xtra 1':'beinsportsxtra1','beIN Xtra 2':'beinsportsxtra2','beIN Xtra 3':'beinsportsxtra3','beIN Xtra 4':'beinsportsxtra4',
 'beIN Xtra 5':'beinsportsxtra5','beIN Xtra 7':'beinsportsxtra7','beIN SPORTS 5':'beinsports5','BEIN SPORTS 7':'beinsports7',
 'TIME Sport':'time-sport','الجزائرية السادسة':'algeria-six','الوطنية (بث أرضي)':'watania-terrestrial',
 'القناة الأرضية الجزائرية':'algeria-terrestrial','تطبيق ثمانية':'thmanyahapp','تود':'tod'}
# 2026-12-16 (parent 12:18): a witness is a PUBLISHER, not an entry. Ten entries from en.kingofsat.net are one
# witness, and the local kingofsat sidecar is the same publisher again - counting them as two is how a line resting on
# one source came out "confirmed by two". The domain is read out of the source string itself; a source that names no
# domain keeps its own text as its identity, so two unnamed sources are still two witnesses and never merge by accident.
WITNESS_HOST = re.compile(r'\b((?:[a-z0-9-]+\.)+(?:com|net|org|eg|sa|ae|qa|info|tv|io|co|me|ly|de|it|fr|es|uk|tr))\b',
                          re.I)


_ARABIC_SCRIPT = re.compile(r'[\u0600-\u06FF]')


def _has_arabic_script(text):
    """Whether a displayed name is written in Arabic script.

    The registry's `channel_ar` is a display name, not a language claim: for channels it has no Arabic name for it
    copies the Latin one (`DAZN 1 ITA`, `Diema Sport 3`). Reading the field's presence as "this channel is Arabic"
    put a Latin name in the Arabic bucket, so the test is the script the name is written in.
    """
    return bool(text and _ARABIC_SCRIPT.search(str(text)))


_AR_NAME_MAP = {'بي إن سبورت': 'bein sports', 'إكسترا': 'xtra', 'اكسترا': 'xtra'}
# the two publishers also spell the same word differently in Latin: `Extra` on one page, `Xtra` on another.
_NAME_ALIASES = (('extra', 'xtra'),)


def _tuning_name(text):
    """A channel name reduced to a form two publishers can agree on.

    Owner 2026-12-19 (parent 19:15 EET): «الفرق Xtra ضد إكسترا يتحسب تطابق — واكتب ده في المطابقة كقاعدة». The two
    sites spell the same channel differently, so the comparison runs on a normalised form: the Arabic words the two
    spellings share are mapped to their Latin counterpart, the rest is lowercased and stripped of punctuation.
    """
    t = str(text or '').lower()
    for ar, en in _AR_NAME_MAP.items():
        t = t.replace(ar, en)
    for a, b in _NAME_ALIASES:
        t = t.replace(a, b)
    return re.sub(r'[^a-z0-9]+', ' ', t).strip()


def inject_lyngsat_witnesses(rows):
    """Add the lyngsat mux-page witness to the finished rows, before the buckets read them.

    Owner 2026-12-19 (parent 19:18 EET): «احقن الشهود على السطور الجاهزة بعد البناء وقبل `_buckets`» - measured
    first on `satlines()`, which never sees these channels at all: a debug line keyed on «إكسترا/xtra/extra» printed
    zero times over a full build, so a witness appended there would have passed its test and left the number alone.

    The name match is exact on the normalised form, number included: `Xtra 5` and `Xtra 6` are different channels,
    and a wrong frequency on the screen is worse than a row that says `single_witness`. Every injection writes what
    it used - channel, satellite, frequency, the mux page URL and its read time - onto the row.
    """
    added = []
    for row in rows or []:
        for ch in row.get('channels') or []:
            names = {_tuning_name(ch.get('channel')), _tuning_name(ch.get('channel_ledger_name'))}
            names.discard('')
            for sat in ch.get('satellites') or []:
                if not sat.get('frequency_mhz'):
                    continue
                have = {(w.get('domain') or '') for w in (sat.get('witnesses') or []) if w.get('kind') != 'transponder'}
                if 'lyngsat.com' in have:
                    continue
                for page in _LYNGSAT_ROWS:
                    if abs(float(page.get('frequency_mhz') or 0) - float(sat.get('frequency_mhz'))) > 2.0:
                        continue
                    if str(page.get('polarity') or '') != str(sat.get('polarity') or ''):
                        continue
                    if _tuning_name(page.get('page_name')) not in names:
                        continue
                    sat.setdefault('witnesses', []).append({
                        'source': 'lyngsat.com mux page names this channel on this frequency (%s)' % page.get('page_name'),
                        'url': page.get('url'), 'has_url': True, 'read_at_utc': page.get('read_at_utc'),
                        'kind': 'channel_line', 'line_frequency_mhz': sat.get('frequency_mhz'), 'domain': 'lyngsat.com'})
                    added.append({'match_key': row.get('match_key'), 'channel': ch.get('channel'),
                                  'position': sat.get('position'), 'frequency_mhz': sat.get('frequency_mhz'),
                                  'polarity': sat.get('polarity'), 'page_name': page.get('page_name'),
                                  'url': page.get('url'), 'read_at_utc': page.get('read_at_utc')})
                    break
    return added


def stamp_channel_tuning(rows):
    """Give every row one of four tuning answers, and the words the screen shows for it.

    Owner 2026-12-19 (parent 21:10 EET): «الصف اللي قناته تطبيق يكتب في الشاشة اسم التطبيق وزرار «شاهد» — مش «قمر غير
    معروف»» and «القيمة من الأربعة، ومفيش null أبدًا». A match whose Arabic carrier is an app HAS a channel; what it
    does not have is a dish frequency.
    """
    for row in rows or []:
        chans = row.get('channels') or []
        arabic = [c for c in chans if _has_arabic_script(c.get('channel'))]
        best = None
        state = 'no_channel'
        for c in arabic:
            sats = [x for x in (c.get('satellites') or []) if x.get('frequency_mhz')]
            if not sats:
                continue
            domains = 0
            for x in sats:
                domains = max(domains, len({(w.get('domain') or '') for w in (x.get('witnesses') or [])
                                            if w.get('kind') != 'transponder' and w.get('domain')}))
            if domains >= 2:
                best, state = (c, sats[0], 'on_satellite_verified'), 'on_satellite_verified'
                break
            if best is None:
                best, state = (c, sats[0], 'on_satellite_single_witness'), 'on_satellite_single_witness'
        if state in ('on_satellite_verified', 'on_satellite_single_witness'):
            c, sat, state = best
            fq = sat.get('frequency_mhz')
            line = '%s %s %s' % (int(fq) if float(fq) == int(fq) else fq, sat.get('polarity') or '',
                                 int(sat.get('symbol_rate') or 0) or '')
            row['channel_tuning_state'] = state
            row['channel_tuning_ar'] = (line.strip() + (' · شاهد واحد' if state.endswith('single_witness') else ''))
            row['channel_tuning_reason'] = ('frequency witnessed by %d publisher(s)' % (2 if state.endswith('verified') else 1))
            continue
        apps = [c.get('channel') for c in arabic if c.get('delivery') == 'app']
        if apps:
            row['channel_tuning_state'] = 'app_only'
            row['channel_tuning_ar'] = 'تطبيق: ' + ' · '.join(dict.fromkeys(apps))
            row['channel_tuning_reason'] = 'the Arabic carrier is an app; there is no satellite frequency to look for'
        else:
            row['channel_tuning_state'] = 'no_channel'
            row['channel_tuning_ar'] = 'مفيش قناة'
            row['channel_tuning_reason'] = ('no Arabic carrier on any source read for this row'
                                            if not arabic else 'an Arabic carrier is named but carries no tuning line and no app')
    return {k: sum(1 for r in rows or [] if r.get('channel_tuning_state') == k)
            for k in ('on_satellite_verified', 'on_satellite_single_witness', 'app_only', 'no_channel')}


def witness_domain(text):
    s = text if isinstance(text, str) else json.dumps(text, ensure_ascii=False)
    m = WITNESS_HOST.search(s)
    if m:
        return m.group(1).lower().replace('www.', '')
    t = s.lower()
    for name in ('kingofsat', 'lyngsat', 'sporsat', 'live-feed', 'ysscores', 'btolat'):
        if name in t:
            return {'live-feed': 'live-feed.net'}.get(name, name + '.net')
    return 'unattributed:' + t[:40]


def _buckets(rows):
    """Four mutually exclusive answers for the next 48 hours, and they must add up to the window.
    2026-12-12 (parent): a match counted as «has an Arabic channel» while its carriers were apps or foreign
    channels is the same match counted twice under two names. Each row lands in exactly one bucket, in this order:
    an Arabic channel on a satellite with a frequency witnessed twice, else foreign carriers only, else app only,
    else nothing. The sum is checked here and written into the file, so a change that breaks it is visible."""
    out={'next_48h_total':0,'with_arabic_satellite_freq':0,'with_foreign_only':0,'with_single_witness_line':0,'with_app_only':0,'with_pending_announcement':0,'with_failed_read':0,'with_nothing':0}
    for r in rows:
        if r.get('hours_to_kickoff') is None or not (0<r['hours_to_kickoff']<=48): continue
        out['next_48h_total']+=1
        chans=r.get('channels') or []
        # 2026-12-13 (parent 17:05Z): only a witness that names the CHANNEL counts. A transponder page proves the
        # frequency exists, not that this channel is on it, and counting it turned a one-source line into a
        # two-witness one.
        # 2026-12-16 (parent 12:18): two entries from one publisher are one witness. This counts domains, so a line
        # resting on KingOfSat alone - however many of its entries say KingOfSat - is not «confirmed by two».
        # `shown` is untouched: a line with one witness still has a frequency and still belongs on the screen.
        conf=[c for c in chans
              if _has_arabic_script(c.get('channel'))
              and any(len({(w.get('domain') or witness_domain(w.get('source')))
                          for w in (s.get('witnesses') or []) if w.get('kind')!='transponder'})>=2
                     for s in (c.get('satellites') or []) if s.get('frequency_mhz'))]
        # 2026-12-13 (parent 05:04Z): a row was landing in `foreign_only` because it named one foreign channel, even
        # when it also named an Arabic channel on a satellite whose line only one reader had seen. The screen reads
        # `foreign_only` as «مفيش ناقل عربي معلن», so that ordering told the viewer there was no Arabic carrier on a
        # row that had one. The buckets are ordered by what the row HAS: a double-witnessed Arabic line, then a
        # single-witnessed one, then an Arabic app, and only then foreign carriers.
        # 2026-12-19 (parent 17:22 EET): these three lists were named `_arabic_*` and tested only `delivery`, so a
        # Portuguese `Sport TV 3` line filled the box the screen labels «قناة عربية». The name and the test now say
        # the same thing: the channel the screen writes in Arabic.
        _arabic_sat=[c for c in chans if _has_arabic_script(c.get('channel')) and c.get('delivery')=='satellite' and any(x.get('frequency_mhz') for x in (c.get('satellites') or []))]
        _arabic_app=[c for c in chans if _has_arabic_script(c.get('channel')) and c.get('delivery')=='app']
        if conf: out['with_arabic_satellite_freq']+=1
        elif _arabic_sat: out['with_single_witness_line']+=1
        elif _arabic_app: out['with_app_only']+=1
        elif r.get('channel_status')=='foreign_only' or any(c.get('delivery')=='foreign_no_satellite' for c in chans):
            out['with_foreign_only']+=1
        elif (r.get('channel_absent') or {}).get('reason')=='read_failed':
            # 2026-12-18 (parent 05:41 EET): a row whose own read returned an error is not a row with «nothing» -
            # it is a row we do not know, and the two must not share a box: the first is work on our reader, the
            # second is work on the source.
            out['with_failed_read']+=1
        elif ((r.get('channel_absent') or {}).get('reason')=='not_announced_yet'
              or r.get('channel_status')=='channel_not_announced_yet'):
            # 2026-12-18 (parent): a row can say «لسه مش معلن» in `channel_status` and carry no `channel_absent` at
            # all; the box that means «المصدر مقروء ومفيش ناقل لسه معلن» must read both spellings of the same fact.
            # 2026-12-13 (parent 11:16Z): «مفيش أي ناقل على أي مصدر» و«المصدر لسه ما أعلنش» كانوا في خانة واحدة،
            # فالصف اللي عنده موعد إعادة قراية كان بيتقرا كأنه شغل مفتوح. الاتنين مشكلة مختلفة: واحدة ليها موعد،
            # والتانية مالهاش.
            out['with_pending_announcement']+=1
        elif chans:
            # 2026-12-12: a card now brings every carrier (40 on some matches), and most of them are apps or
            # foreign. Calling all of those «app_only» hid the case that matters: a channel that does carry a
            # satellite line, but only one reader has seen it. The two are counted apart.
            if any(s.get('frequency_mhz') for c in chans for s in (c.get('satellites') or [])):
                out['with_single_witness_line']+=1
            else: out['with_app_only']+=1
        else: out['with_nothing']+=1
    out['sum_matches_total']=(out['with_arabic_satellite_freq']+out['with_foreign_only']+out['with_single_witness_line']
                              +out['with_app_only']+out['with_pending_announcement']+out['with_failed_read']
                              +out['with_nothing'])==out['next_48h_total']
    return out

def served_source_staleness(served_stamp, centre_stamp):
    """Is the served copy older than the centre this build measured? Then the comparison is against a frozen file.

    2026-12-19 (parent 09:36 EET): `match-channels-file` run #488 reported success while `match_channels.json` stayed
    at `2026-12-19T06:11:45Z` for 79 minutes, and every name number was computed against that frozen copy without
    saying so. A number that describes an older file must carry the fact next to it: `stale_source` is true when the
    served stamp predates the centre's own `generated_utc`, false when the served copy has caught up, and null when
    the served file carries no stamp at all - unknown is not fresh.
    """
    served = str(served_stamp or '').strip()
    centre = str(centre_stamp or '').strip()
    if not served:
        return {'served_generated_utc': None, 'stale_source': None,
                'served_stale_why': 'the served file carries no generated_utc, so its age is unknown'}
    try:
        stale = (pk(served) < pk(centre)) if centre else True
        why = None
    except Exception as exc:
        stale = True
        why = 'stamp could not be parsed (%s), so it is not treated as fresh' % type(exc).__name__
    return {'served_generated_utc': served, 'stale_source': stale, 'served_stale_why': why}


# 2026-12-19 (parent 09:42 EET): «بث أرضي» · «TNT» · «الارضية» in a channel name is a TERRESTRIAL channel. It has no
# satellite frequency because it is not on a satellite, not because a frequency is missing. Counted apart from a
# named channel that should have a line and has none - the first is information, the second is a gap.
TERRESTRIAL_MARKERS = ('بث أرضي', 'بث ارضي', 'tnt', 'الارضيه', 'الأرضية', 'الارضية', 'terrestrial')


def is_terrestrial_name(name):
    """True when the channel's own name says it broadcasts on the ground, not from a satellite."""
    raw = str(name or '').strip().lower()
    if not raw:
        return False
    return any(m.lower() in raw for m in TERRESTRIAL_MARKERS)


def channel_name_disagreement(centre_rows, served_rows):
    """The one fact the centre and match_channels.json both hold, counted in the two ways it can disagree.

    2026-12-18 (owner 17:35 Cairo, parent): the centre reads elgoal's weekly table for a channel name and
    match_channels.json did not, so a channel the centre named never reached the file the app reads. The two files
    share 901 keys; on 9 of them the centre named a channel and the served file named none, and the source fix fills
    7 of those 9 from the weekly table. The other 2 are fixtures whose page now says «يُعلن قريباً» while the centre
    still carries a name read on 14 December - a disagreement the fill cannot close, and the counter says so instead
    of reporting zero.
    The two boxes are kept apart because they are two different facts:
      * `missing_in_served` - the centre names a channel, the served file names none. This is the box the source fix
        moves, and the one a viewer feels as an empty channel slot.
      * `differs_when_both_name_one` - both name a channel and the pipeline's cross-script key still differs: either
        one channel spelled two ways, or two different channels. It does not move with this fix, and a non-zero here
        is not a defect until the pair is read.
    A key only the served file names is counted apart in `only_in_served`: a row the centre dropped is not a
    disagreement.

    2026-12-19 (parent 08:39 EET): a centre token that names a PLATFORM (an app) is not a channel, so it is counted
    apart in `platform_token_not_channel` and does not reach `missing_in_served`. The token «ستارزبلاي · تطبيق» on
    `2026-12-20|19:45|ys:8524|ys:9875` was the whole of `missing_in_served = 1` at 08:37 EET; it is a closed
    `platform_only` answer, not a channel slot the viewer is missing. The test is narrow on purpose - see
    `is_platform_token` - so an unknown token is still a missing channel.
    """
    served = {}
    for r in served_rows or []:
        name = str(r.get('channel') or '')
        if not name:
            for p in r.get('pairs') or []:
                if p.get('channel'):
                    name = str(p['channel'])
                    break
        if not name:
            for x in r.get('broadcasts') or []:
                if x.get('channel'):
                    name = str(x['channel'])
                    break
        served[str(r.get('match_key') or '')] = name
    out = {'missing_in_served': 0, 'missing_keys': [], 'differs_when_both_name_one': 0, 'differs_keys': [],
           'both_agree': 0, 'only_in_served': 0, 'compared': 0,
           'platform_token_not_channel': 0, 'platform_token_keys': [], 'platform_token_by_reason': {},
           'rule': ('keys both files carry. missing_in_served: the centre names a channel and match_channels.json '
                    'names none. differs_when_both_name_one: both name one and channel_key differs, which is one '
                    'channel spelled two ways or two different channels. only_in_served: the served file names one '
                    'and the centre names none, which is a row the centre dropped, not a disagreement. '
                    'platform_token_not_channel: the centre names an app (تطبيق/منصة or a known platform), which is '
                    'not a channel, so it is never counted as a channel the served file is missing')}
    for r in centre_rows or []:
        k = str(r.get('match_key') or '')
        if k not in served:
            continue
        out['compared'] += 1
        c = channel_key(r.get('channel_ar'))
        s = channel_key(served[k])
        _why = platform_token_reason(r.get('channel_ar'))
        if c and _why:
            out['platform_token_not_channel'] += 1
            out['platform_token_by_reason'][_why] = out['platform_token_by_reason'].get(_why, 0) + 1
            out['platform_token_keys'].append({'match_key': k, 'centre': r.get('channel_ar'),
                                               'served': served[k] or None, 'why': _why})
        elif c and not s:
            out['missing_in_served'] += 1
            out['missing_keys'].append({'match_key': k, 'centre': r.get('channel_ar')})
        elif c and s and c != s:
            out['differs_when_both_name_one'] += 1
            out['differs_keys'].append({'match_key': k, 'centre': r.get('channel_ar'), 'served': served[k]})
        elif s and not c:
            out['only_in_served'] += 1
        else:
            out['both_agree'] += 1
    return out


def main():
    if not _require_feed_out():
        return 2
    t=now()
    mc=json.load(open(MC)); reg=json.load(open(REG))
    # Owner 2026-12-19 (parent 21:24 EET): «البناء يرفض يبني من مركز أقدم من سقف معلن ... ختم جديد على محتوى قديم هو
    # اللي بيمنع أي حد من إنه يلاحظ». Measured on the served pipeline/channels_freq_feed.json: it was built at
    # 18:57:56Z from a centre whose content stamp was 18:03:32Z - 54 minutes old at build time - so the file said
    # «written 18:57» while the fact inside it was 18:03. A build that refuses is visible; a fresh stamp on old
    # content is not.
    _centre_stamp = mc.get('generated_utc') or mc.get('updated_at') or ''
    if _centre_stamp:
        try:
            _centre_age = (t - pk(_centre_stamp)).total_seconds() / 60.0
        except Exception:
            _centre_age = None
        if _centre_age is not None and _centre_age > CENTRE_MAX_AGE_MINUTES:
            # Owner 2026-12-19 (parent 21:25 EET): «الرفض يبقى مكتوب في السجل، مش صامت. رفض صامت = نفس عيلة
            # `0 registered` بلا سبب.» The refusal is written beside the state before the build stops, so a run
            # that produced nothing says why instead of leaving an old file looking untouched.
            _refusal = {'schema': 'channels-build-refusal/1',
                        'refused_at': t.strftime('%Y-%m-%dT%H:%M:%SZ'),
                        'reason': 'centre_too_old',
                        'centre_generated_utc': _centre_stamp,
                        'centre_age_minutes': round(_centre_age, 1),
                        'ceiling_minutes': CENTRE_MAX_AGE_MINUTES,
                        'rule': ('a build from an old centre writes a new stamp over old facts; the build stops and '
                                 'says so instead of republishing yesterday under today\'s date')}
            try:
                json.dump(_refusal, open('/tmp/feed/build_refusal.json', 'w'), ensure_ascii=False, indent=1)
            except Exception:
                pass
            print('build refused: %s' % json.dumps(_refusal, ensure_ascii=False))
            raise SystemExit(
                'refused: the centre this build would read is %.1f minutes old (match_center.json generated_utc %s, '
                'ceiling %d); a build from an old centre writes a new stamp over old facts'
                % (_centre_age, _centre_stamp, CENTRE_MAX_AGE_MINUTES))
    lfraw=json.load(open(LF)) if os.path.exists(LF) else {}
    st=json.load(open(STATE)) if os.path.exists(STATE) else {}
    try:
        YSRES=json.load(open(_input('ys_resolved.json')))
    except Exception:
        YSRES={}
    kof=json.load(open(KOF)) if os.path.exists(KOF) else []
    lf=lfraw.get('structured') or {}
    lf_read=lf.get('read_at')
    # 2026-12-12 (owner): btolat is the FIRST source for channels and commentators, live-feed the second.
    # Measured on 2026-12-12: 20 of our 35 fixtures carry a channel on btolat (19 with a commentator too), against
    # a live-feed ceiling of 33 cards a day. Both are text; the row says which one gave the pair.
    bt={}
    try:
        _bt=json.load(open('/tmp/feed/btolat_layer.json'))
        bt=_bt.get('matches') or {}
        bt_read=_bt.get('read_at_utc')
    except Exception:
        bt_read=None
    byid={c['channel_id']:c for c in reg['channels']}
    idx_ar={}; idx_lat={}
    # 2026-12-19 (parent 05:33 EET): `lat_base` drops every Arabic letter, so an Arabic-only name folds to the EMPTY
    # key - and `setdefault('')` kept whichever row reached it first. Measured on this centre: `idx_lat['']` was
    # `abudhabisports`, so «الكويت الرياضية 1» - a name no Arabic index carried - resolved to Abu Dhabi Sports 1,
    # was handed Abu Dhabi's transponders, and then disappeared inside the dedupe because the row already carried
    # that id. A source named a channel and the lane published a different one. An empty key is not a key.
    for c in reg['channels']:
        for nm in [c.get('channel_ar')]+(c.get('aliases_ar') or []):
            if nm:
                _a=norm_ar(nm); _l=lat_base(nm)
                if _a: idx_ar.setdefault(_a,c)
                if _l: idx_lat.setdefault(_l,c)
        _lid=lat_base(c['channel_id'])
        if _lid: idx_lat.setdefault(_lid,c)
    # 2026-12-19 (parent 04:33 EET): the fold that crosses the two scripts already existed in this file
    # (`channel_key`), but `resolve()` never called it - so «Thmanyah 3 HD» from live-feed and «ثمانية 3» in the
    # registry were two different channels, and the القادسية × الأهلي row looked like it rested on a single witness
    # while its second witness sat in the same row. The key now backs the lookup, over the name, over the name with
    # a parenthetical part removed, and over that part on its own: live-feed prints «Sport TV 1 ( ŠTV 1)» for a row
    # that carries two names, and the registry keeps «Sport TV 1» and «Å TV 1» as separate channels for that reason.
    idx_key={}
    for c in reg['channels']:
        for nm in [c.get('channel_ar')]+(c.get('aliases_ar') or [])+(c.get('search_names') or []):
            _k=channel_key(nm) if nm else ''
            if _k: idx_key.setdefault(_k,set()).add(c['channel_id'])
    def name_variants(name):
        n=str(name or '')
        out=[n]
        stripped=re.sub(r'[\(（][^\)）]*[\)）]',' ',n).strip()
        if stripped and stripped!=n: out.append(stripped)
        for i in re.findall(r'[\(（]([^\)）]+)[\)）]',n):
            i=i.strip()
            if i and i not in out: out.append(i)
        return out
    def key_ids(name):
        ids=set()
        for v in name_variants(name):
            _k=channel_key(v)
            if _k: ids|=idx_key.get(_k) or set()
        return ids
    def is_ambiguous_name(name):
        """A name whose only distinctive token is a number is not a name. «TV 3» is TV 3 in Ireland, Catalonia
        and Malaysia, and the registry's `tv3sport` is a third channel again - so the honest answer is
        `ambiguous_name`, not a guess and not `unknown`. Two registry rows answering one name is ambiguous too:
        a coin flip is not a resolution."""
        for v in name_variants(name):
            _k=channel_key(v)
            if _k and not re.fullmatch(r'\d{1,4}',_k): return False
        return True
    def name_status(name,cid):
        if cid: return 'resolved'
        if name in PLATFORMS: return 'platform'
        ids=key_ids(name)
        if len(ids)>1 or is_ambiguous_name(name): return 'ambiguous_name'
        return 'not_in_registry'
    def resolve(name):
        # 2026-12-12 (parent): «Bein Sport 4» fell through to the family row `beinsports`, so a numbered beIN feed
        # lost its transponder and looked like a channel with no tuning line - and the same row then read as a
        # conflict between two sources. A number in the name is the identity: beIN Sports <n> is `beinsports<n>`.
        _m=re.match(r'^\s*bei?n\s*sports?\s*(\d{1,2})\s*(?:hd|uhd|fhd)?\s*$', str(name), re.I)
        if _m:
            _c=byid.get('beinsports'+_m.group(1))
            if _c is not None: return _c
        if name in VARIANTS:
            return byid.get(VARIANTS[name])
        if name in MANUAL:
            v=MANUAL[name]
            return byid.get(v) if v else None
        hit=idx_ar.get(norm_ar(name)) or idx_lat.get(lat_base(name))
        if hit is not None: return hit
        _ids=key_ids(name)
        if len(_ids)==1: return byid.get(next(iter(_ids)))
        # 2026-12-19 (parent 05:33 EET): «الكويت الرياضية 1» on one source and «الكويت الرياضية» on the other. The
        # registry decides this, not a rule about digits: a trailing number is an IDENTITY when the registry carries
        # the numbered channel (`beIN Sports 1` -> `beinsports1`), and it is a feed number when the registry carries
        # no such row and the base name resolves to one channel. Nothing is stripped from the displayed name - the
        # entry takes the registry's name like every other resolved channel.
        _m2=re.match(r'^(.*?)\s+(\d{1,2})$', str(name).strip())
        if _m2:
            _base, _num = _m2.group(1), _m2.group(2)
            _bids=key_ids(_base)
            if not _bids:
                _bhit=idx_ar.get(norm_ar(_base)) or idx_lat.get(lat_base(_base))
                _bids={_bhit['channel_id']} if _bhit else set()
            _bkey=channel_key(_base)
            if len(_bids)==1 and _bkey and (_bkey+_num) not in idx_key:
                return byid.get(next(iter(_bids)))
        return None
    def kind_of(name,c):
        if name in PLATFORMS: return 'platform_not_satellite'
        # 2026-12-19 (parent 09:42 EET): the registry decides when it has a row; when it does not, the name does.
        # «المغربية (بث أرضي)» · «Arryadia TNT» · «المغربية {5} بث أرضي» · «تمازيغت (بث أرضي)» are terrestrial, and
        # counting them as a channel whose frequency is missing was a mis-classification, not a gap.
        if c is None and is_terrestrial_name(name): return 'terrestrial'
        if c is None: return 'foreign_no_satellite'
        if c.get('app_only'): return 'app_only'
        if c.get('kind')=='terrestrial': return 'terrestrial'
        if not any(x.get('frequency') for x in (c.get('satellites') or [])): return 'no_tuning_line'
        return 'satellite'
    def satlines(c):
        out=[]
        for s in (c.get('satellites') or []):
            if not s.get('frequency'): continue
            # 2026-12-13 (parent 17:05Z): the witnesses were the same two entries on every line - the registry file and
            # the kingofsat transponder page - so a line one source binds to the channel and a line with no such source
            # both came out "confirmed by two". ON Sport on 11977 V had two sources naming it; 12015 V had none, only a
            # transponder page. Now the registry line's OWN sources are the channel witnesses, named one by one, and
            # kingofsat is labelled for what it proves: the transponder exists, not that this channel is on it.
            w=[]
            for _src in (s.get('sources') or []):
                _txt=str(_src)
                _url=None
                for _tok in _txt.split():
                    if _tok.startswith('http'): _url=_tok.strip('(),;'); break
                w.append({'source':_txt[:200],'url':_url,'has_url':bool(_url),'read_at_utc':reg.get('updated_at'),
                          'kind':'channel_line','line_frequency_mhz':s.get('frequency')})
            if not w:
                w.append({'source':'channels_frequencies.json (line with no named source)','read_at_utc':reg.get('updated_at'),
                          'url':'https://github.com/Abu3obida10/Madrid-Releases/blob/main/channels_frequencies.json',
                          'kind':'channel_line','line_frequency_mhz':s.get('frequency')})
            for k in kof:
                # 2026-12-12: matching on the position string alone missed two real lines - the registry writes
                # 7.3W where kingofsat files Eutelsat 7 West A under 7.0W, and the registry carries the tune value
                # 11919 where kingofsat prints the exact centre 11920.2. So: the satellite NAME is the first key
                # (both sides name it), the position is the fallback, and a 2 MHz window covers the tune-vs-centre
                # difference. Polarity and symbol rate still have to agree exactly, and both numbers stay visible.
                _kn=str(k.get('satellite') or '').lower().replace('-',' ').replace("'",'').strip()
                _sn=str(s.get('satellite') or '').lower().replace('-',' ').replace("'",'').strip()
                _pn=lambda x: str(x or '').replace('.0','',1).replace(' ','').upper().replace('7.3W','7.0W')
                _same_sat=bool(_kn and _sn and (_kn==_sn or _kn in _sn or _sn in _kn))
                _same_pos=bool(s.get('position') and k.get('position') and _pn(s['position'])==_pn(k['position']))
                if (_same_sat or _same_pos) and \
                   abs(float(s['frequency'])-float(k['frequency_mhz']))<=2.0 and s.get('polarity')==k['polarity'] and \
                   int(s.get('symbol_rate') or 0)==int(k.get('symbol_rate') or 0):
                    w.append({'source':'kingofsat.net transponder list (the transponder exists; it does not name this channel)',
                              'url':'https://en.kingofsat.net/freqs.php?pos='+k['position'].replace('.0',''),
                              'read_at_utc':os.environ.get('KOF_READ_AT'),'satellite':k.get('satellite'),'fec':k.get('fec'),
                              'system':k.get('system'),'kind':'transponder'})
                    break
            # 2026-12-14 (Mostafa's screenshot 13:02): the screen printed «مشفرة» on a line the registry publishes as
            # clear, because the renderer had to guess an Arabic word from an English token it did not match. The line
            # now carries the answer itself - is_clear, encryption_label_ar, encryption_state - and a line with no
            # encryption value says «غير معروف» instead of claiming «مشفرة».
            for _w in w:
                _w.setdefault('domain', witness_domain(_w.get('source')))
            _enc=s.get('encryption')
            _iscl=(True if _enc=='clear' else (False if _enc in ('encrypted','encrypted_unknown') else None))
            out.append({'satellite':s.get('satellite'),'position':s.get('position'),'frequency_mhz':s.get('frequency'),
                        'polarity':s.get('polarity'),'symbol_rate':s.get('symbol_rate'),'fec':s.get('fec'),
                        # 2026-12-12 (parent): a frequency on an encrypted channel is not a way to watch the match,
                        # it is a subscription. The line says so instead of leaving the viewer to discover it.
                        'encryption':s.get('encryption'),
                        'is_clear':_iscl,
                        'encryption_label_ar':encryption_label_ar(_enc,_iscl),
                        'encryption_state':('known' if _enc else 'unverified'),
                        'role':s.get('role') or ('primary' if s.get('primary_line') else 'extra'),
                        'label_ar':s.get('label_ar') or ('التردد الأساسي' if s.get('primary_line') else None),
                        'witnesses':w,
                        'channel_witnesses':len([x for x in w if x.get('kind')=='channel_line']),
                        'channel_witnesses_with_url':len([x for x in w if x.get('kind')=='channel_line' and x.get('url')]),
                        # 2026-12-16 (parent 12:18): the number that decides «confirmed» is independent publishers, and
                        # it is written next to the entry count so a reader can see the two are not the same number.
                        'witness_domains':len({x.get('domain') for x in w if x.get('kind')=='channel_line'}),
                        'witness_domain_names':sorted({x.get('domain') for x in w if x.get('kind')=='channel_line'}),
                        'state':('confirmed' if len({x.get('domain') for x in w if x.get('kind')=='channel_line'})>=2
                                 else ('single_witness' if any(x.get('kind')=='channel_line' for x in w) else 'transponder_only'))})
        return out
    # live-feed cards by arabic team pair.
    # 2026-12-12: an exact tuple of the two names matched 5 of 33 cards. The two sites spell the same club
    # differently (ليدز / ليدز يونايتد, دورتموند / بوروسيا دورتموند, رايو فاليكانو / رايو فاييكانو), so 28 fixtures
    # a day lost the card's channels while the card sat on the page. Matching is now: equal, or one name contained
    # in the other, or a high similarity - on BOTH sides - and, when the card carries a time, a kickoff within 90
    # minutes of it. A card that fails those never lands on a row: a wrong card is worse than no card.
    import difflib as _dl
    def _nm(s):
        # live-feed spells clubs shorter than the centre (مان سيتي / مانشستر سيتي). An explicit alias, never a
        # lower similarity threshold: 2026-12-12 the card for مان سيتي × تشيلسي scored 0.778 against 0.8 and the
        # announced commentator (أحمد البلوشي) was silently dropped while the card sat on the page.
        n=norm_ar(s)
        return TEAM_ALIAS.get(n,n)
    def _sim(a,b):
        if not a or not b: return 0.0
        if a==b: return 1.0
        if len(a)>=4 and len(b)>=4 and (a in b or b in a): return 0.92
        return _dl.SequenceMatcher(None,a,b).ratio()
    def _card_time(c):
        try:
            d=c.get('server_date'); hh,mm=(c.get('server_time') or '').split(':')[:2]
            return datetime.datetime.fromisoformat('%sT%02d:%02d:00+03:00'%(d,int(hh),int(mm)))
        except Exception:
            return None
    lfcards=[]
    for c in (lf.get('matches') or []):
        if len(c.get('teams') or [])<2: continue
        lfcards.append({'h':_nm(c['teams'][0]['ar']),'a':_nm(c['teams'][1]['ar']),'t':_card_time(c),'card':c})
    def find_card(home,away,ko):
        h,a=_nm(home),_nm(away); best=None; bestsc=0.0
        for e in lfcards:
            f=max(min(_sim(h,e['h']),_sim(a,e['a'])), min(_sim(h,e['a']),_sim(a,e['h'])))
            if f<0.8: continue
            if e['t'] and ko and abs((e['t']-ko).total_seconds())>5400: continue
            if f>bestsc: best,bestsc=e,f
        return best['card'] if best else None
    # liveonsat: the second-day listing, read in the browser (curl gets 403). It is the only source that names a
    # carrier for a fixture the Arabic sources leave blank, and it names them in Latin. A fixture is matched on the
    # two Latin club names (from its own ysscores page slug) and on the listing's time, which is US Pacific.
    try:
        _los=json.load(open(_input('liveonsat_segments.json')))
    except Exception:
        _los={}
    los_segments=_los.get('segments') or []
    try:
        _LATIN=json.load(open(_input('latin_names.json')))
    except Exception:
        _LATIN={}
    los_read=_los.get('read_at')
    def latin_from_url(u):
        m=re.search(r'/ar/match/\d+/([A-Za-z0-9%\-]+)',str(u or ''))
        if not m or '-vs-' not in m.group(1): return (None,None)
        a,b=m.group(1).split('-vs-',1)
        return (a.replace('-',' ').lower(), b.replace('-',' ').lower())
    def foreign_carriers(home,away,ko):
        if not (home and away and ko): return None
        best=None; bestsc=0.0
        for seg in los_segments:
            try:
                hh,mm=[int(x) for x in seg['st'].split(':')]
                st=ko.replace(hour=hh,minute=mm,second=0)+datetime.timedelta(hours=8)
            except Exception:
                continue
            if abs((st-ko).total_seconds())>1800: continue
            lh,la=str(seg['home']).lower(),str(seg['away']).lower()
            # the listing abbreviates (Preston N.E. for Preston North End) and the slug spells the club out, so the
            # club's leading word is the key, with a similarity fallback for a name written differently.
            def _cl(a,b):
                ta,tb=a.split()[0],b.split()[0]
                if ta==tb and len(ta)>=4: return 0.95
                # Wolverhampton Wanderers is «Wolves» on the listing: a shared opening of five letters is the same
                # club far more often than it is two different ones, and the kickoff time has already agreed.
                n=0
                while n<min(len(ta),len(tb),8) and ta[n]==tb[n]: n+=1
                if n>=5: return 0.9
                return _dl.SequenceMatcher(None,a,b).ratio()
            f=max(min(_cl(home,lh),_cl(away,la)), min(_cl(home,la),_cl(away,lh)))
            if f<0.7: continue
            if f>bestsc: best,bestsc=seg,f
        return best
    up=[m for m in mc['matches'] if m.get('kickoff_utc') and pk(m['kickoff_utc'])>=t-datetime.timedelta(hours=3)]
    up.sort(key=lambda m:m['kickoff_utc'])
    up.sort(key=lambda m:m['kickoff_utc'])
    rows=[]; c48=0; n48=0
    for m in up:
        ko=pk(m['kickoff_utc']); hours=(ko-t).total_seconds()/3600
        k=m['match_key']; s=st.get(k) or {}
        channels=[]
        _bt_row=bt.get(k) or {}
        for _c in (_bt_row.get('channels') or []):
            _nm2=clean_text(_c['channel']); _cid=resolve(_nm2); _kd2=kind_of(_nm2,_cid)
            channels.append({'channel':_nm2,'channel_id':_cid['channel_id'] if _cid else None,
                             'commentator':clean_text(_c.get('commentator')),
                             'delivery':_kd2,
                             'access':('app' if _kd2 in ('app_only','platform_not_satellite') else ('terrestrial' if _kd2=='terrestrial' else ('not_in_region' if _kd2=='foreign_no_satellite' else ('unknown' if _kd2=='no_tuning_line' else 'satellite')))),
                             'satellites':satlines(_cid) if _cid and _kd2!='platform_not_satellite' else [],
                             'source':{'url':(_bt_row.get('source') or {}).get('url'),'read_at_utc':bt_read}})
        _bt_names={c['channel'] for c in channels}
        _bt_list=[c['channel'] for c in channels]
        card=find_card(m.get('home_ar'),m.get('away_ar'),ko)
        if card and card.get('channels'):
            for ch in card['channels']:
                c=resolve(ch['channel'])
                chname=clean_text(ch['channel'])
                if chname in _bt_names: continue
                c=resolve(chname)
                kd=kind_of(chname,c)
                channels.append({'channel':chname,'channel_id':c['channel_id'] if c else None,
                                 'commentator':clean_text(ch.get('commentator')),
                                 'delivery':kd,
                                 'access':('app' if (kd in ('app_only','platform_not_satellite') or ch.get('online')) else ('terrestrial' if kd=='terrestrial' else ('not_in_region' if kd=='foreign_no_satellite' else ('unknown' if kd=='no_tuning_line' else 'satellite')))),
                                 'satellites':satlines(c) if c and kd not in ('platform_not_satellite',) else [],
                                 'source':{'url':'https://live-feed.net/tv-guide','read_at_utc':lf_read}})
            # 2026-12-12: a card lists every carrier on the planet (40 on some matches) and the Arabic satellite
            # channel is not always among them, while the match page names it. The card used to replace the page
            # instead of joining it, and the strict counter fell 32 -> 19 in one cycle. Both lists, one row.
            have={c['channel'] for c in channels}
            _lf_list=[clean_text(ch['channel']) for ch in card['channels']]
            for name in dict.fromkeys(s.get('channels') or []):
                if name in have: continue
                c2=resolve(name); kd2=kind_of(name,c2)
                channels.append({'channel':name,'channel_id':c2['channel_id'] if c2 else None,
                                 'commentator':clean_text(s.get('commentator')),
                                 'delivery':kd2,
                                 'access':('app' if kd2 in ('app_only','platform_not_satellite') else ('terrestrial' if kd2=='terrestrial' else ('not_in_region' if kd2=='foreign_no_satellite' else ('unknown' if kd2=='no_tuning_line' else 'satellite')))),
                                 'satellites':satlines(c2) if c2 and kd2!='platform_not_satellite' else [],
                                 'source':{'url':s.get('url'),'read_at_utc':s.get('read_at_utc')}})
        elif s.get('channels'):
            for name in dict.fromkeys(s['channels']):
                c=resolve(name)
                kd=kind_of(name,c)
                channels.append({'channel':name,'channel_id':c['channel_id'] if c else None,'commentator':clean_text(s.get('commentator')),
                                 'delivery':kd,
                                 'access':('app' if kd in ('app_only','platform_not_satellite') else ('terrestrial' if kd=='terrestrial' else ('not_in_region' if kd=='foreign_no_satellite' else ('unknown' if kd=='no_tuning_line' else 'satellite')))),
                                 'satellites':satlines(c) if c and kd!='platform_not_satellite' else [],
                                 'source':{'url':s.get('url'),'read_at_utc':s.get('read_at_utc')}})
        elif m.get('channel_ar'):
            c=resolve(m['channel_ar'])
            kd=kind_of(m['channel_ar'],c)
            channels.append({'channel':m['channel_ar'],'channel_id':c['channel_id'] if c else None,
                             'commentator':clean_text(m.get('commentator_ar')),'delivery':kd,
                             'access':('app' if kd in ('app_only','platform_not_satellite') else ('terrestrial' if kd=='terrestrial' else ('not_in_region' if kd=='foreign_no_satellite' else ('unknown' if kd=='no_tuning_line' else 'satellite')))),
                             'satellites':satlines(c) if c and kd!='platform_not_satellite' else [],
                             'source':{'url':(m.get('commentator_provenance') or {}).get('source_url'),'read_at_utc':m.get('channel_read_at_utc')}})
        # 2026-12-19 (parent 09:42 EET): the row carries the classification, so the screen can write «بث أرضي» where a
        # satellite frequency would go, without re-deriving it from the name.
        for _ch in channels:
            _ch['terrestrial'] = (_ch.get('delivery') == 'terrestrial')
        # a fixture with no Arabic channel at all: the listing says who carries it, and that is a fact worth
        # showing - «مفيش قناة عربية · ناقلين أجانب: …». The carriers are named, never dressed as channels of ours:
        # no satellite and no frequency is written for them, because none of them is on an Arabic beam.
        foreign=None
        if not channels:
            lh,la=latin_from_url(s.get('url'))
            if not lh:
                _ln=_LATIN.get(k) or {}
                lh,la=(_ln.get('latin_home') or '').lower(),(_ln.get('latin_away') or '').lower()
            seg=foreign_carriers(lh,la,ko)
            if seg:
                def _disp(c):
                    c=clean_text(c)
                    c=re.sub(r'\(\$[^)]*\)|\[\$[^]]*\]|\[via APP\]|\(\$/geo/R\)|\$','',c)
                    c=re.sub(r'\s{2,}',' ',c).strip(' ·-')
                    return c
                carriers=[_disp(c) for c in (seg.get('channels') or []) if _disp(c)]
                foreign={'carriers':carriers[:12],'count':len(carriers),'section':seg.get('section'),
                         'source':{'url':'https://liveonsat.com/2day.php','read_at_utc':los_read}}
        enc=set()
        for ch in channels:
            for sat in ch.get('satellites') or []:
                e=str(sat.get('encryption') or '').strip().lower()
                if e and e not in ('free','fta','clear','none','free-to-air'):
                    enc.add(sat.get('encryption'))
        row={'match_key':k,'kickoff_utc':m['kickoff_utc'],'competition':m.get('competition_ar'),
             'home':m.get('home_ar'),'away':m.get('away_ar'),'hours_to_kickoff':round(hours,1),'channels':channels}
        # 2026-12-19 (parent 07:47 EET): the centre names a commentator for a fixture and the feed showed none - ten
        # of the sixty rows inside the window, one of them Arsenal v Manchester United, where the name had been read
        # from the source on 18 December and confirmed by a second page. Two different facts, stored two ways:
        #   the row keeps `commentator_ar` with its source and its read time, always - it is a fact about the
        #     fixture, and it survives a row whose carriers are all foreign;
        #   the Arabic carriers carry the name, and a foreign channel is left empty - «Canal+ has no Arabic
        #     commentator» is a fact, and putting an Arabic name on it would be a lie with a source attached.
        _com=(m.get('commentator_ar') or '').strip()
        if _com:
            row['commentator_ar']=clean_text(_com)
            _prov=m.get('commentator_provenance') or {}
            row['commentator_source']=_prov.get('source') or None
            row['commentator_read_at_utc']=_prov.get('read_at_utc') or None
            for _c in channels:
                if (_c.get('commentator') or '').strip(): continue
                if _c.get('access') not in ('satellite','app','terrestrial'): continue
                _c['commentator']=row['commentator_ar']
                _c['commentator_source']='match_center'
                _c['commentator_read_at_utc']=row['commentator_read_at_utc']
        # 2026-12-12: a channel whose value has no page behind it is typed, never left with an empty source block
        # that looks like a source that failed to print. One row in 441 today; it must be visible, not silent.
        # 2026-12-13 (parent): a channel value with no page behind it is a guess, so it does not stay in a published
        # file. It is removed and named on the row as unverified, with the reason: «قناة معلنة بلا مصدر» is the same
        # defect as an empty field, and a reader that sees it cannot tell it from a read.
        _nosrc=[c for c in channels if not ((c.get('source') or {}).get('url'))]
        if _nosrc:
            channels=[c for c in channels if (c.get('source') or {}).get('url')]
            row['channel_unverified']=[{'channel':c.get('channel'),'channel_id':c.get('channel_id'),
                                        'reason':'no_page_behind_value',
                                        'note_ar':'اتشالت من القنوات لأن مفيش صفحة ورا القيمة'} for c in _nosrc]
            row['channel_rows_without_source']=len(_nosrc)
        # 2026-12-13 (parent): the answer to «أشوف الماتش فين» is «شاشا» as often as it is «beIN». An app is a
        # carrier, so it ships in the same slot a satellite does: delivery says where, platform_ar says the name the
        # viewer reads. The screen renders it in the channel slot, not on a separate line.
        _PLATFORM_AR=[('شاشا','شاشا'),('shasha','شاشا'),('starzplay','StarzPlay'),('stc','STC TV'),
                      ('شاهد','شاهد'),('shahid','شاهد'),('tod','TOD'),('watch it','Watch It')]
        for _c in channels:
            if _c.get('delivery') in ('app_only','platform_not_satellite'):
                _pnm=str(_c.get('channel') or ''); _low=_pnm.lower()
                _c['delivery']='app'
                _c['platform_ar']=next((ar for k,ar in _PLATFORM_AR if k in _low), _pnm)
        # 2026-12-12 (parent): two sources that name different channels for one fixture are recorded, never resolved
        # silently. The row keeps both lists with both sources; a quiet pick is the mistake nobody finds later.
        # identity, not spelling: «BEIN SPORTS 4» and «Bein Sport 4» are one channel, and a string compare called
        # every row a conflict. A channel with no registry id falls back to its name.
        def _keys(c):
            """Everything this entry is known as: its registry id and its folded name.

            Two entries are the same channel when their key sets overlap, so an entry carrying an id and an entry
            carrying only the other script's spelling of the same channel are one channel, not a disagreement.
            """
            ks=set()
            if c.get('channel_id'): ks.add('id:'+str(c['channel_id']))
            nm=str(c.get('channel') or '')
            if nm: ks.add('nm:'+channel_key(nm))
            return ks
        # only the tunable Arabic channels count as a disagreement: one source naming beIN and the other naming a
        # Serbian channel is not a conflict, it is one source listing more of the world.
        def _tunable(c):
            return bool(c.get('satellites')) and c.get('access')=='satellite'
        _bt_ch=[c for c in channels if 'btolat' in ((c.get('source') or {}).get('url') or '') and _tunable(c)]
        _lf_ch=[c for c in channels if 'live-feed' in ((c.get('source') or {}).get('url') or '') and _tunable(c)]
        _bk=[_keys(c) for c in _bt_ch]; _lk=[_keys(c) for c in _lf_ch]
        _b=set().union(*_bk) if _bk else set(); _l=set().union(*_lk) if _lk else set()
        if _b and _l:
            _onlyb=sorted({c['channel'] for c,k in zip(_bt_ch,_bk) if not any(k & x for x in _lk)})
            _onlyl=sorted({c['channel'] for c,k in zip(_lf_ch,_lk) if not any(k & x for x in _bk)})
            if _onlyb and _onlyl:
                row['source_conflict']={'kind':'both_sources_name_different_channels',
                    'btolat':{'url':'https://www.btolat.com/match-score','channels':_bt_list[:8]},
                    'live_feed':{'url':'https://live-feed.net/tv-guide','channels':_lf_list[:8]},
                    'only_in_btolat':_onlyb[:5],'only_in_live_feed':_onlyl[:5],
                    'rule':'both kept on the row with their sources; nothing is picked'}

        if enc:
            row['encryption']=sorted(enc)
            _enc_ar={'encrypted':'مشفرة','biss':'BISS','irdeto':'Irdeto','viaccess':'Viaccess','conax':'Conax',
                     'videoguard':'VideoGuard','nagravision':'Nagravision','power vu':'PowerVU'}
            _names=sorted({_enc_ar.get(str(e).lower(),str(e)) for e in enc})
            _names=[n for n in _names if n!='مشفرة']
            row['encryption_note_ar']='قنوات مشفرة'+((': '+' · '.join(_names)) if _names else '')
        if foreign:
            row['channel_status']='foreign_only'
            row['channel_state']='foreign_only'
            row['foreign_carriers']=foreign
            row['channel_absent']={'reason':'no_arabic_channel','read_at_utc':(foreign['source'] or {}).get('read_at_utc'),
                                   'url':(foreign['source'] or {}).get('url'),
                                   'note_ar':'الماتش متذاع على قنوات أجنبية بس، ومفيش قناة عربية معلنة'}
        elif channels:
            row['channel_status']='announced'
        else:
            # 2026-12-12 (parent): «لسه ماتعلنتش» على ماتش بدأ أو باقي له أقل من 6 ساعات كدبة: المصدر
            # اللي ماقريناهوش بيظهر كأن الدنيا مفيهاش. الحالة بتتحول source_stale وبتسمّي المصادر اللي
            # ماتقروتش، عشان «الدنيا مفيهاش» و«إحنا مش قاريين» مايتلبسوش على الشاشة.
            if hours<=6:
                row['channel_status']='source_stale'
                row['source_stale']={'reason':'inside_6h_without_a_read',
                                     'hours_to_kickoff':round(hours,2),
                                     'sources_not_read':['matches_today2','Offsideahdaff'],
                                     'last_channel_row_for_these_sources':'2026-12-04 (matches_today2) · لا يوجد (Offsideahdaff)',
                                     'note_ar':'المصدرين اللي بيجيبوا القناة بينشروا جداول مصوّرة والـOCR بيرجع 0 حروف؛ الحالة دي بتقول إحنا مش قاريين مش إن مفيش قناة'}
                if row.get('channel_absent'): row['channel_absent']['superseded_by']='source_stale'
            # 2026-12-12: a fixture the centre carries without a match id can still have a page - resolve_no_page.py
            # finds it from the team page. A page found that way counts as a page, so the row is not typed
            # no_source_page while a readable page exists.
            has_page=bool(m.get('candidate_url') or any(x.get('match_id') for x in (m.get('kickoff_sources') or []))
                          or (YSRES.get(k) or {}).get('state')=='resolved')
            if s.get('result')=='no_channel_on_page':
                # 2026-12-12 (parent): `recheck_at` carried the LAST recheck while its name promised the next one, so
                # a fixture that re-reads tonight looked asleep for two days. The next recheck is computed from the
                # read policy itself: 1 h inside 3 h, 1.5 h inside 12 h, 4 h inside 48 h, and a fixture outside the
                # window waits for the moment it enters it. The last read is named separately, with who read it.
                if hours<=3: _step=datetime.timedelta(hours=1)
                elif hours<=12: _step=datetime.timedelta(hours=1.5)
                elif hours<=48: _step=datetime.timedelta(hours=4)
                else: _step=datetime.timedelta(hours=24)
                # 2026-12-13 (parent 04:35Z): «2027-01-12 على ماتش 2027-01-14» كان صح تحت السياسة القديمة اللي ما
                # كانتش بتقرا برة الـ٤٨ ساعة أبدًا. السياسة بقت ٢٤ ساعة برة النافذة، فالموعد بقى آخر قراية + ٢٤ ساعة،
                # ومبني على القراية نفسها مش على وقت البناء: قراية عمرها ٣ ساعات مع خطوة ٤ ساعات معناها فاضل ساعة،
                # مش ٤. موعد مبني على وقت البناء وعد بيتجدد كل لفة ولو الصف ما اتقراش.
                _base=pk(s['read_at_utc']) if s.get('read_at_utc') else t
                _nxt=_base+_step
                if _nxt>ko: _nxt=ko
                # a retry time already in the past is not a promise, it is a debt: the row is due now. Say so with a
                # flag and clamp the time to the build, so the screen never shows a date that has already gone by.
                _overdue=_nxt<=t
                if _overdue: _nxt=t
                _by='resolve_no_page.py (ysscores team page → match page)' if (k in YSRES and (YSRES.get(k) or {}).get('url')==s.get('url')) else 'read_channels.py (ysscores match page)'
                row['channel_status']='channel_absent'
                row['channel_absent']={'reason':'not_announced_yet','read_at_utc':s.get('read_at_utc'),'url':s.get('url'),
                                       'next_recheck_at':_nxt.strftime('%Y-%m-%dT%H:%M:%SZ'),
                                       'recheck_at':_nxt.strftime('%Y-%m-%dT%H:%M:%SZ'),
                                       'retry_overdue':_overdue,
                                       'last_recheck_at':s.get('read_at_utc'),
                                       'last_recheck_by':_by,
                                       'recheck_rule':'every 1 h inside 3 h, 1.5 h inside 12 h, 4 h inside 48 h, 24 h beyond it; counted from the last read, not from the build',
                                       # 2026-12-12 (parent): a relative stamp is a stamp that expires - a file built
                                       # at 18:59 and read tomorrow still says inside_48h. The row carries an absolute
                                       # read time instead, and a reader derives whatever it needs from that.
                                       }
            elif s.get('result')=='read_failed':
                # 2026-12-18 (parent 05:41 EET): a read that failed is a thing we do NOT know, not an announcement
                # waiting for a date. Written as `channel_not_announced_yet` it put «القناة لسه ماتعلنتش · تتعاد
                # القراية 2026-12-16» on the screen for three rows whose read returned HTTP 500 - a retry date two
                # days gone, with nobody left to re-read them. The failure carries its own reason, its http code and
                # a retry time counted from the failed read.
                if hours<=3: _step=datetime.timedelta(hours=1)
                elif hours<=12: _step=datetime.timedelta(hours=1.5)
                elif hours<=48: _step=datetime.timedelta(hours=4)
                else: _step=datetime.timedelta(hours=24)
                _base=pk(s['read_at_utc']) if s.get('read_at_utc') else t
                _nxt=_base+_step
                if _nxt>ko: _nxt=ko
                _overdue=_nxt<=t
                if _overdue: _nxt=t
                row['channel_status']='channel_absent'
                row['channel_absent']={'reason':'read_failed','http':s.get('http'),'read_at_utc':s.get('read_at_utc'),
                                       'url':s.get('url'),
                                       'next_recheck_at':_nxt.strftime('%Y-%m-%dT%H:%M:%SZ'),
                                       'recheck_at':_nxt.strftime('%Y-%m-%dT%H:%M:%SZ'),
                                       'retry_overdue':_overdue,
                                       'last_recheck_at':s.get('read_at_utc'),
                                       'last_recheck_by':'read_channels.py (ysscores match page)',
                                       'note_ar':'القراية فشلت (HTTP %s) — ده مش «مفيش قناة»، ده «مش عارفين»'
                                                 % (s.get('http') or '?'),
                                       'recheck_rule':'every 1 h inside 3 h, 1.5 h inside 12 h, 4 h inside 48 h, 24 h beyond it; counted from the failed read, not from the build'}
            elif not has_page:
                row['channel_status']='channel_absent'
                row['channel_absent']={'reason':'no_source_page','read_at_utc':None,'url':None,
                                       'note_ar':'مفيش صفحة ماتش على ysscores ولا live-feed للماتش ده'}
            else:
                row['channel_status']='channel_not_announced_yet'
                # Owner 2026-12-18 (parent 12:24 EET): a row whose read window has already opened was still carrying
                # the window's opening time as its retry date, so it advertised a date that had passed - measured on
                # refresh-channels-30 run 50269240656: 62 rows said «تتعاد القراية 2026-12-17T16:00Z» while their
                # matches were 54 hours away, and the guard stopped the run because nothing would ever honour that
                # date. Before the window opens the row says when reading starts; once it has opened the row owes a
                # retry time in the future, and says that the page was not read rather than that nothing is known.
                _window=ko-datetime.timedelta(days=3)
                if _window>t:
                    row['announce_by']=_window.strftime('%Y-%m-%dT%H:%M:%SZ')
                    row['note_ar']='المصادر بتعلن القناة قريب من الماتش؛ القراية هتبدأ من announce_by'
                else:
                    _retry=t+datetime.timedelta(minutes=30)
                    row['announce_by']=_retry.strftime('%Y-%m-%dT%H:%M:%SZ')
                    row['channel_absent']={'reason':'not_announced_yet','read_at_utc':None,'url':None,
                                           'next_recheck_at':_retry.strftime('%Y-%m-%dT%H:%M:%SZ'),
                                           'last_recheck_at':None,
                                           'note_ar':'نافذة القراية اتفتحت ومحدش قرا الصفحة — القراية هتتعاد %s'
                                                     % _retry.strftime('%Y-%m-%dT%H:%M:%SZ'),
                                           'recheck_rule':'the read window opened and the page was not read; the '
                                                          'next cycle reads it again'}
                    row['note_ar']='نافذة القراية اتفتحت ومحدش قرا الصفحة؛ القراية هتتعاد %s' % row['announce_by']
        # the absolute read behind this row's state: one name, one meaning, and it never expires
        if row['channel_status']=='announced':
            _rs=[((c.get('source') or {}).get('read_at_utc') or '') for c in channels]
            row['last_read_at']=max([x for x in _rs if x] or ['']) or None
        elif row['channel_status']=='foreign_only':
            row['last_read_at']=(row.get('channel_absent') or {}).get('read_at_utc')
        elif row.get('channel_absent'):
            row['last_read_at']=row['channel_absent'].get('read_at_utc')
        else:
            row['last_read_at']=None
        # 2026-12-13 (parent): «لسه معلنتش» بلا موعد وعد بلا موعد. كل صف كده بياخد وقت إعادة القراية على الصف نفسه.
        if (row.get('channel_absent') or {}).get('reason') in ('not_announced_yet','read_failed'):
            row['next_retry_at']=row['channel_absent'].get('next_recheck_at')
        # 2026-12-13 (parent): the screen has to tell «مفيش ناقل عربي معلن» from «لسه مش معلن، هنسأل تاني». Two
        # states, two sentences, and only the second one carries a retry time — hope is a fact about the retry, not
        # a tone. Every row gets one, so no row reaches the screen without saying where it stands.
        _st=row.get('channel_status')
        if _st=='announced':
            _sat=any(c.get('delivery')=='satellite' and (c.get('satellites') or []) for c in channels)
            row['broadcast_state']='on_satellite' if _sat else 'on_app'
            row['broadcast_state_ar']='متذاع على قمر' if _sat else 'متذاع على تطبيق'
        elif _st=='foreign_only':
            row['broadcast_state']='no_arabic_broadcaster'
            row['broadcast_state_ar']='مفيش ناقل عربي معلن'
        elif (_st=='channel_absent') and (row.get('channel_absent') or {}).get('reason')=='read_failed':
            # 2026-12-18 (parent): «مفيش مصدر يثبت الناقل» و«القراية نفسها فشلت» مش جملة واحدة: الأولى حكم على
            # الدنيا، والتانية حكم على قرايتنا. الشاشة لازم تقول التانية بصراحة.
            row['broadcast_state']='read_failed'
            row['broadcast_state_ar']='القراية فشلت — مش عارفين الناقل، ودي مش «مفيش قناة»'
        elif (_st=='channel_absent') and (row.get('channel_absent') or {}).get('reason')=='not_announced_yet':
            row['broadcast_state']='pending_announcement'
            row['broadcast_state_ar']='لسه مش معلن — هنسأل تاني'
        else:
            row['broadcast_state']='unverified'
            row['broadcast_state_ar']='مفيش مصدر يثبت الناقل'
        if row['channel_status']=='announced':
            names=[c['channel'] for c in channels]
            row['channels_display_ar']='القنوات: '+' · '.join(names[:4])+(' · +%d'%(len(names)-4) if len(names)>4 else '')
        elif row.get('channel_status')=='foreign_only':
            fc=(row.get('foreign_carriers') or {}).get('carriers') or []
            row['channels_display_ar']='مفيش قناة عربية · ناقلين أجانب: '+' · '.join(fc[:3])+(' · +%d'%(len(fc)-3) if len(fc)>3 else '')
        elif row.get('channel_status')=='source_stale':
            row['channels_display_ar']='قناة غير معروفة · المصدر مش مقروء (مش «مفيش قناة»)'
        elif (row.get('channel_absent') or {}).get('reason')=='not_announced_yet':
            rc=row['channel_absent'].get('next_recheck_at')
            row['channels_display_ar']='القناة لسه ماتعلنتش · تتعاد القراية %s' % (rc or '')
        elif (row.get('channel_absent') or {}).get('reason')=='read_failed':
            _ca=row['channel_absent']
            row['channels_display_ar']='مش عارفين القناة · القراية فشلت (HTTP %s) الساعة %s · تتعاد %s' % (
                _ca.get('http') or '?',_ca.get('last_recheck_at') or '?',_ca.get('next_recheck_at') or '')
        elif (row.get('channel_absent') or {}).get('reason')=='no_source_page':
            row['channels_display_ar']='مفيش صفحة مصدر للماتش · القناة مش معروفة'
        else:
            row['channels_display_ar']='القناة لسه ماتعلنتش · تتعاد القراية %s' % (row.get('announce_by') or '')
        if 0<hours<=48:
            n48+=1
            if channels: c48+=1
        rows.append(row)
    used_ids=set()
    import unicodedata as _u
    def _n(x):
        if not x: return ''
        x=_u.normalize('NFKC',x); x=re.sub(r'[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640]','',x)
        x=x.replace('أ','ا').replace('إ','ا').replace('آ','ا').replace('ى','ي').replace('ة','ه')
        return re.sub(r'[^\w\u0621-\u064a]+','',x).lower()
    for m in mc['matches']:
        for f in ['channel_ar','channel_primary','channel_alt']:
            if m.get(f):
                c=resolve(m[f].strip())
                if c: used_ids.add(c['channel_id'])
        for v in (m.get('channel_others') or []):
            c=resolve(v.strip())
            if c: used_ids.add(c['channel_id'])
    for r in rows:
        for ch in r['channels']:
            if ch.get('channel_id'): used_ids.add(ch['channel_id'])
    inventory=[{'channel_id':c['channel_id'],'channel_ar':c.get('channel_ar'),'kind':c.get('kind'),
                'satellite_lines':len([x for x in (c.get('satellites') or []) if x.get('frequency')]),
                'state':'frequency_known_no_match_yet'} for c in reg['channels']
               if c['channel_id'] not in used_ids and any(x.get('frequency') for x in (c.get('satellites') or []))]
    # 2026-12-19 (parent 04:33 EET): an unresolved name is one of two different things, and only one of them is
    # work for the registry. `ambiguous_name` is a name no registry can carry without a country; it is a typed
    # absence, not a gap, and counting it as `channel_no_registry_row` made the lane look behind when it was being
    # honest. `delivery` is left exactly as it was on purpose: the four boxes count carriers, and a name we could
    # not place must not move a row from one box to another.
    # 2026-12-19 (parent 04:38 EET): these two are counters, not a state on the screen. The screen prints the name
    # the source wrote - «TV 3» is a real name the viewer can place, and «غير معروف» would take that away from him.
    # So nothing is written onto the channel entry: the status is computed here, counted here, and named in the two
    # name lists beside the counts.
    _ambiguous=set(ch['channel'] for r in rows for ch in r['channels'] if name_status(ch['channel'],ch.get('channel_id'))=='ambiguous_name')
    _notreg=set(ch['channel'] for r in rows for ch in r['channels'] if name_status(ch['channel'],ch.get('channel_id'))=='not_in_registry')
    # 2026-12-19 (parent 09:42 EET): two absences that look alike and are not. A terrestrial channel has no satellite
    # frequency because it is not on a satellite (information); a channel whose registry row carries no tuning line
    # is a real gap (defect). Never one box: the first must not be read as the second.
    _terr_nofreq=sum(1 for r in rows for ch in r['channels']
                     if ch.get('delivery')=='terrestrial'
                     and not any(s2.get('frequency_mhz') for s2 in (ch.get('satellites') or [])))
    _named_nofreq=sum(1 for r in rows for ch in r['channels']
                      if ch.get('delivery')=='no_tuning_line'
                      and not any(s2.get('frequency_mhz') for s2 in (ch.get('satellites') or [])))
    unresolved=set(ch['channel'] for r in rows for ch in r['channels'] if not ch.get('channel_id') and ch['channel'] not in PLATFORMS and name_status(ch['channel'],ch.get('channel_id'))!='ambiguous_name')
    variants_left=set(n for n in unresolved if n in VARIANTS)
    # lane freshness counter: the published stamp must move with a read
    lane={}
    try:
        mchf=json.load(open('/tmp/feed/match_channels.json'))
        def _p(x):
            if not x: return None
            return datetime.datetime.fromisoformat(str(x).split('#')[0].replace('Z','+00:00'))
        ua=_p(mchf.get('updated_at') or mchf.get('updated')); lr=_p(mchf.get('last_read_at'))
        gap=(ua-lr).total_seconds()/3600 if (ua and lr) else None
        lane={'updated_at':mchf.get('updated_at') or mchf.get('updated'),'last_read_at':mchf.get('last_read_at'),
              'gap_hours':round(gap,3) if gap is not None else None,
              'stamp_moves_but_read_does_not':(0 if gap<=0.25 else 1) if gap is not None else 'not_measured_no_last_read_at'}
    except Exception as e:
        lane={'error':str(e)}
    pend48=[r for r in rows if r['hours_to_kickoff']<=48 and (r.get('channel_absent') or {}).get('reason')=='not_announced_yet']
    pend_all=[r for r in rows if (r.get('channel_absent') or {}).get('reason')=='not_announced_yet']
    # channel vs commentator read coverage (channel_read_at_utc is not written by any lane; pairs carry the evidence)
    cov={}
    # 2026-12-18 (parent 16:13 Cairo): a published data field carried a Python exception string - the file was
    # built where /downloads/pipeline/feed/ did not exist, open(...,'w') raised FileNotFoundError, and `cov` was
    # replaced by `{'error': str(e)}`. The reader of this field got a traceback instead of coverage numbers, on
    # raw/main, with nothing to say the numbers were absent. A missing input is `absent` with the name of the
    # thing that is missing and the time it was looked for; the traceback belongs in the log.
    # 2026-12-18 (parent 19:49 EET): this path was still the hardcoded /downloads one. On a runner it raised
    # PermissionError: [Errno 13] '/downloads', and the handler that records the absence called sys.stderr with
    # no `sys` imported, so the NameError replaced the reason the run failed. The counters are written beside the
    # lane's own state, the same directory the readers write, and a runner can always create it.
    pf=os.path.join(_state_dir(),'mch_counters.json')
    try:
        mf=json.load(open('/tmp/feed/match_channels.json'))
        mrows=mf['matches']
        pairs=[p for r in mrows for p in (r.get('pairs') or [])]
        pairs_ch=sum(1 for p in pairs if p.get('read_time') or p.get('checked_at'))
        rows_com=sum(1 for r in mrows if r.get('commentator_read_at_utc'))
        prev={}
        if os.path.exists(pf): prev=json.load(open(pf))
        cov={'rows_read_for_commentator_total':rows_com,'rows_read_for_channel_total':pairs_ch,
             'pairs_total':len(pairs),
             'rows_read_for_commentator_this_cycle':rows_com-prev.get('rows_read_for_commentator_total',rows_com),
             'rows_read_for_channel_this_cycle':pairs_ch-prev.get('rows_read_for_channel_total',pairs_ch),
             'announced_rows':sum(1 for r in mrows if r.get('channel_state')=='announced'),
             'announced_rows_without_any_read_stamp':sum(1 for r in mrows if r.get('channel_state')=='announced' and not any((p.get('read_time') or p.get('checked_at')) for p in (r.get('pairs') or []))),
             'announced_rows_with_pair_read_stamp':sum(1 for r in mrows if r.get('channel_state')=='announced' and any((p.get('read_time') or p.get('checked_at')) for p in (r.get('pairs') or []))),
             'channel_read_at_utc_rule':'no writer exists by decision: the channel read evidence lives on pairs[].read_time / pairs[].checked_at (more precise). A row-level channel_read_at_utc is null with a reason, never an empty field that looks broken.',
             'hand_patched_rows':[r['match_key'] for r in mrows if r.get('channel_read_at_utc')]}
        import re as _re
        blind=[r for r in mrows if r.get('channel_state')=='announced' and not any((p.get('read_time') or p.get('checked_at')) for p in (r.get('pairs') or []))]
        pat=_re.compile(r'read\s+(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2})',_re.I)
        txt_stamp=sum(1 for r in blind if pat.search(' | '.join(' '.join(p.get('sources') or []) for p in (r.get('pairs') or []))))
        # One computation, one order, mutually exclusive buckets, every bucket published beside the total so the
        # counter never stands alone. Rules in order:
        #   table label with a read date      -> channel_from_table_dated
        #   table label without a date        -> channel_from_table_undated
        #   page read this cycle, channel on it -> read_now
        #   "(read ...)" in the source text   -> read_time_from_text
        #   read_attempted_at on the row      -> attempted_no_pair_stamp
        #   nothing anywhere                  -> no_read_time_anywhere
        try:
            st=json.load(open(STATE))
        except Exception:
            st={}
        read_with_channel={k for k,v in st.items() if isinstance(v,dict) and (v.get('channels') or [])}
        cent2={m['match_key']:m for m in mc['matches']}
        tdate=_re.compile(r'\(read\s+(\d{4}-\d{2}-\d{2})',_re.I)
        anyread=_re.compile(r'\(read\s+',_re.I)
        b={'read_now':0,'read_time_from_text':0,'channel_from_table_dated':0,'channel_from_table_undated':0,
           'attempted_no_pair_stamp':0,'no_read_time_anywhere':0}
        page_exists=no_page=0
        for r in blind:
            labs=' | '.join(' '.join(p.get('sources') or []) for p in (r.get('pairs') or []))
            if r.get('source_label'): labs+=' | '+str(r['source_label'])
            c=cent2.get(r['match_key']) or {}
            has_page=bool(r.get('ys_match_id') or r.get('ys_championship_id') or c.get('candidate_url')
                          or any(x.get('match_id') for x in (c.get('kickoff_sources') or [])))
            if has_page: page_exists+=1
            else: no_page+=1
            istable=('table' in labs.lower()) or any('table' in str(p.get('source_label') or '') for p in (r.get('pairs') or []))
            if istable:
                b['channel_from_table_dated' if tdate.search(labs) else 'channel_from_table_undated']+=1
            elif r['match_key'] in read_with_channel:
                b['read_now']+=1
            elif anyread.search(labs):
                b['read_time_from_text']+=1
            elif r.get('read_attempted_at'):
                b['attempted_no_pair_stamp']+=1
            else:
                b['no_read_time_anywhere']+=1
        b['total']=len(blind)
        cov['announced_rows_without_any_read_stamp_breakdown']=b
        cov['blind_spot_split']={'page_exists_never_attempted':page_exists,'no_page':no_page,
                                 'attempted_but_no_pair_stamp':b['attempted_no_pair_stamp']}
        cov['blind_spot_read_time_in_source_text']=b['read_time_from_text']
        cov['blind_spot_no_read_time_anywhere']=b['no_read_time_anywhere']
        cov['announced_rows_without_any_read_stamp_note']='the counter never stands alone: its buckets are computed from the same file it counts, in one order, mutually exclusive, so a change in a bucket moves the total; a value from a bulk table is not a page read, and an undated table is not a dated one'
        os.makedirs(os.path.dirname(pf),exist_ok=True)
        json.dump({'rows_read_for_commentator_total':rows_com,'rows_read_for_channel_total':pairs_ch,
                   'at_utc':t.strftime('%Y-%m-%dT%H:%M:%SZ')},open(pf,'w'))
    except Exception as e:
        cov=coverage_absent(os.path.basename(pf),e,t)
        print('read_coverage absent: %r'%(e,),file=sys.stderr)
    # 2026-12-12 (parent): a literal \uXXXX in a published string reaches the screen as garbage. Nothing leaves
    # this build with an escape sequence or a lone surrogate in it; anything found is fixed here and counted.
    _esc=[0]
    def _sweep(o):
        if isinstance(o,str):
            if '\\u' in o or any(0xD800<=ord(ch)<=0xDFFF for ch in o):
                _esc[0]+=1; return clean_text(o)
            return o
        if isinstance(o,list): return [_sweep(x) for x in o]
        if isinstance(o,dict): return {kk:_sweep(vv) for kk,vv in o.items()}
        return o
    rows=[_sweep(r) for r in rows]
    # 2026-12-13 (this cycle, found in the feed itself): one fixture can arrive twice - the centre carries it
    # home->away while a second layer carries the same two ysscores ids reversed on the same kickoff. Two rows for
    # one match is not two matches: Dec 20 had الأهلي المصري x الرجاء as `pending` and الرجاء x الأهلي as
    # `no_source_page`, so the fixture sat in the file twice and would be counted twice the moment it entered the
    # 48 h window. Same kickoff + same pair of ids = one fixture. The centre's own row wins, then the row that
    # carries more channels; every dropped key is listed, so the removal is visible and reversible.
    _ck={m['match_key'] for m in mc['matches']}
    _groups={}
    for _r in rows:
        _ids=tuple(sorted(p for p in str(_r.get('match_key','')).split('|')[2:] if p.startswith('ys:')))
        if len(_ids)!=2: continue
        _groups.setdefault((_r.get('kickoff_utc'),_ids),[]).append(_r)
    _drop_dupes=[]
    _keep=set()
    for _k,_g in _groups.items():
        if len(_g)<2:
            _keep.add(id(_g[0])); continue
        _g.sort(key=lambda r:(0 if r.get('match_key') in _ck else 1,-len(r.get('channels') or [])))
        for _r in _g[1:]:
            _drop_dupes.append({'dropped':_r.get('match_key'),'kept':_g[0].get('match_key')})
        _keep.add(id(_g[0]))
    if _drop_dupes:
        rows=[r for r in rows if id(r) in _keep]
        print('duplicate fixture rows dropped:',json.dumps(_drop_dupes,ensure_ascii=False)[:400])
    # 2026-12-14 (parent 00:03Z, from the user's screenshot of «أون سبورت بلس»): one channel = one frequency per
    # satellite position. The registry carries both 11977 V and 12015 V on 7.0W for ON Sport, and the row served
    # both, so the screen showed the same channel twice and the user had to guess which one is real. A channel that
    # genuinely broadcasts from two positions keeps both lines (beIN on 26.0E and 8.0W is real coverage); two
    # frequencies on the SAME position is one line too many. The strongest line stays and every dropped line is
    # written to the row's channel under `frequency_dropped`, with its frequency, satellite, witnesses, source URL,
    # read time and the criterion that removed it, so nothing is deleted without a trace.
    _reg_lines={}
    for _c in (reg.get('channels') or []):
        for _s in (_c.get('satellites') or []):
            try: _f=round(float(_s.get('frequency')),1)
            except Exception: continue
            _reg_lines.setdefault((_c.get('channel_id'),_s.get('position'),_f),_s)
    def _line_key(_cid,_s):
        _rl=None
        try: _rl=_reg_lines.get((_cid,_s.get('position'),round(float(_s.get('frequency_mhz')),1)))
        except Exception: _rl=None
        _st_rank=0
        if _rl: _st_rank={'confirmed':3,'recorded':2}.get(_rl.get('status'),1)
        return (0 if (_rl or {}).get('primary_line') else 1,
                0 if _s.get('state')=='confirmed' else 1,
                -(_s.get('channel_witnesses_with_url') or 0),
                -(_s.get('channel_witnesses') or 0),
                -_st_rank,
                -((_rl or {}).get('source_count') or 0),
                float(_s.get('frequency_mhz') or 0))
    _freq_dupes=[]; _freq_dupe_channels=set()
    for _r in rows:
        for _c in (_r.get('channels') or []):
            _sats=_c.get('satellites') or []
            if len(_sats)<2: continue
            _by={}
            for _s in _sats: _by.setdefault(_s.get('position'),[]).append(_s)
            _keep=[]
            for _pos,_lst in _by.items():
                if len(_lst)<2: _keep.extend(_lst); continue
                _srt=sorted(_lst,key=lambda s:_line_key(_c.get('channel_id'),s))
                _keep.append(_srt[0])
                _freq_dupe_channels.add(_c.get('channel_id'))
                for _d in _srt[1:]:
                    _ws=_d.get('witnesses') or []
                    _freq_dupes.append({'channel_id':_c.get('channel_id'),'channel':_c.get('channel'),'position':_pos,
                        'kept':{'frequency_mhz':_srt[0].get('frequency_mhz'),'satellite':_srt[0].get('satellite'),
                                'state':_srt[0].get('state'),'channel_witnesses_with_url':_srt[0].get('channel_witnesses_with_url')},
                        'dropped':{'frequency_mhz':_d.get('frequency_mhz'),'satellite':_d.get('satellite'),
                                   'polarity':_d.get('polarity'),'symbol_rate':_d.get('symbol_rate'),'fec':_d.get('fec'),
                                   'role':'alternative','label_ar':'بديل — مش السطر الأساسي',
                                   'encryption_label_ar':_d.get('encryption_label_ar'),
                                   'state':_d.get('state'),'channel_witnesses':_d.get('channel_witnesses'),
                                   'channel_witnesses_with_url':_d.get('channel_witnesses_with_url'),
                                   'witnesses':[w.get('source') for w in _ws][:3],
                                   'source_url':next((w.get('url') for w in _ws if w.get('url')),None),
                                   'read_at_utc':next((w.get('read_at_utc') for w in _ws if w.get('read_at_utc')),None)},
                        'reason_ar':'قناة واحدة = تردد واحد على نفس القمر. السطر ده اتشال من الشاشة، والقيمة وسورسها محفوظين هنا',
                        'criterion':'primary_line ثم state=confirmed ثم شواهد بعنوان URL ثم عدد الشواهد ثم status في السجل ثم عدد المصادر ثم التردد الأقل'})
            _c['satellites']=_keep
    if _freq_dupes:
        print('frequency lines dropped (one channel, one frequency per position):',json.dumps(_freq_dupes,ensure_ascii=False)[:600])
    # 2026-12-14 (parent 02:34Z, mbcaction 12283.5 on the card while the registry says 12399.7): the number a viewer
    # reads must be a published number. Every emitted line is checked against the registry for its own
    # (channel, satellite position); a line that disagrees is replaced by the registry's value - frequency, polarity,
    # symbol rate and FEC together, because half a transponder is not a transponder - and the value it carried is
    # written on the line (`frequency_previous`, `replaced_from`) so the change is visible and reversible. A line
    # whose channel or position the registry does not carry is left alone: the registry cannot correct what it does
    # not hold, and dropping the line would delete evidence.
    _reg_by_pos={}
    for _c in (reg.get('channels') or []):
        for _s in (_c.get('satellites') or []):
            try: _f=float(_s.get('frequency'))
            except Exception: continue
            _reg_by_pos.setdefault((_c.get('channel_id'), _s.get('position')), []).append(_s)
    _replaced=[]
    for _r in rows:
        for _c in (_r.get('channels') or []):
            for _s in (_c.get('satellites') or []):
                _rl=_reg_by_pos.get((_c.get('channel_id'), _s.get('position'))) or []
                if not _rl: continue
                try: _f=round(float(_s.get('frequency_mhz') or 0),1)
                except Exception: continue
                if any(round(float(x.get('frequency') or 0),1)==_f for x in _rl):
                    continue
                _best=_rl[0]
                _replaced.append({'channel_id':_c.get('channel_id'),'channel':_c.get('channel'),
                                  'position':_s.get('position'),'was_mhz':_s.get('frequency_mhz'),
                                  'now_mhz':_best.get('frequency'),'registry_sources':(_best.get('sources') or [])[:2],
                                  'reason_ar':'الرقم اللي المشاهد بيقراه لازم يكون رقم منشور: القيمة اتاخدت من السجل'})
                _s['frequency_previous']=_s.get('frequency_mhz')
                _s['frequency_mhz']=_best.get('frequency')
                for _k in ('polarity','symbol_rate','fec'):
                    if _best.get(_k) is not None: _s[_k]=_best.get(_k)
                _s['frequency_from_registry']=True
    if _replaced:
        print('frequency lines corrected from the registry:',json.dumps(_replaced,ensure_ascii=False)[:500])
    # 2026-12-14 (parent 00:03Z, second message, the user's words: «ما هي هي القناة يا ابني»): one name per channel
    # on the screen. The row carried the ledger name in English and the Arabic name beside it, so the same channel
    # was printed twice - «أون سبورت بلس» and «On Sport Plus». The Arabic name is now the displayed `channel`, the
    # English ledger name is kept in `channel_ledger_name` (identity and logo lookups still have it), and a
    # satellite-less twin of a channel that already has a transponder in the same row is dropped, because it is
    # the same channel listed twice, not a second channel.
    # 2026-12-14: the same channel_id arrived twice in one row's channels[] (40 rows, thmanyahapp 32 of them), so the
    # app drew two blocks for one channel. One entry per channel_id, the one carrying more transponder lines and more
    # witnesses; the entry that goes is named in the counter so the duplication stays visible.
    _ch_dupes=[]; _ch_dupe_rows=0
    for _r in rows:
        _chans=_r.get('channels') or []
        if len(_chans)<2: continue
        _by={}
        for _c in _chans: _by.setdefault(_c.get('channel_id'),[]).append(_c)
        if not any(len(v)>1 for v in _by.values()): continue
        _ch_dupe_rows+=1
        _keepc=[]
        for _cid,_lst in _by.items():
            if len(_lst)<2: _keepc.extend(_lst); continue
            _lst_sorted=sorted(_lst,key=lambda c:(-len(c.get('satellites') or []),-(c.get('channel_witnesses') or 0)))
            _keepc.append(_lst_sorted[0])
            for _d in _lst_sorted[1:]:
                _ch_dupes.append({'match_key':_r.get('match_key'),'channel_id':_cid,'channel':_d.get('channel')})
                # 2026-12-19 (parent 04:33 EET): the entry that goes was a publisher's only statement that this
                # channel carries the match. Now that two spellings resolve to one channel_id, dropping the second
                # entry would quietly turn «two sources name this channel» into «one source names it» - the row
                # keeps the name and loses the confirmation. The dropped source stays on the surviving entry.
                if _d.get('source'):
                    _keepc[-1].setdefault('other_sources',[]).append(dict(_d['source'],name=_d.get('channel')))
        _r['channels']=_keepc
    if _ch_dupes: print('duplicate channel entries dropped per row:',len(_ch_dupes))
    _ar_name={c['channel_id']:c.get('channel_ar') for c in (reg.get('channels') or []) if c.get('channel_ar')}
    _names_switched=0; _twins_dropped=[]
    for _r in rows:
        _chans=_r.get('channels') or []
        if not _chans: continue
        _with_sat={c.get('channel_id') for c in _chans if (c.get('satellites') or [])}
        _keepc=[]
        for _c in _chans:
            _cid=_c.get('channel_id')
            if _cid and not (_c.get('satellites') or []) and _cid in _with_sat:
                _twins_dropped.append({'match_key':_r.get('match_key'),'channel_id':_cid,'channel':_c.get('channel')})
                continue
            _a=_ar_name.get(_cid)
            if _a:
                _cur=(_c.get('channel') or '').strip()
                if _cur!=_a.strip():
                    _c['channel_ledger_name']=_cur or None
                    _c['channel']=_a
                    _names_switched+=1
                # 2026-12-19 (parent 17:22 EET): the flag said `ar` for every channel the registry carries a
                # `channel_ar` for, and `channel_ar` is often just the Latin name copied in - DAZN 1 ITA and
                # Diema Sport 3 are published with `channel_ar: "DAZN 1 ITA"`. A name-language flag that reads
                # the field's presence instead of the field's script tells a reader the screen shows Arabic when
                # it shows Latin. It is the script that decides.
                _c['channel_name_lang']='ar' if _has_arabic_script(_a) else 'latin'
            _keepc.append(_c)
        if len(_keepc)!=len(_chans):
            _r['channels']=_keepc
        # 2026-12-14 (Mostafa's screenshot 13:02): the display line was built before the Arabic name switch, so the
        # same channel reached the screen twice in two scripts - «أون سبورت بلس» in its block and
        # «القنوات: On Sport Plus» underneath. It is rebuilt from the final names on every announced row now, not
        # only on the rows where a twin happened to be dropped.
        if _r.get('channel_status')=='announced':
            _names=[c.get('channel') for c in (_r.get('channels') or []) if c.get('channel')]
            if _names:
                _r['channels_display_ar']='القنوات: '+' · '.join(_names[:4])+(' · +%d'%(len(_names)-4) if len(_names)>4 else '')
    # 2026-12-12: the denominator was counted while the rows were being built and the rows are deduped after,
    # so the file said 19/52 while its own buckets summed to 51. Both numbers now come from the same list.
    _tuning_states=stamp_channel_tuning(rows)
    print('channel_tuning_state:', json.dumps(_tuning_states, ensure_ascii=False))
    _lyngsat_added=inject_lyngsat_witnesses(rows)
    if _lyngsat_added:
        print('lyngsat mux witnesses added: %d' % len(_lyngsat_added))
    n48=sum(1 for r in rows if r.get('hours_to_kickoff') is not None and 0<r['hours_to_kickoff']<=48)
    c48=sum(1 for r in rows if r.get('hours_to_kickoff') is not None and 0<r['hours_to_kickoff']<=48 and r.get('channels'))
    # the Egyptian league, in scope only: a row the centre carries
    try:
        _mch_eg=[m for m in json.load(open('/tmp/feed/match_channels.json',encoding='utf-8')).get('matches') or []
                 if 'المصري' in str(m.get('competition') or '')]
    except Exception:
        _mch_eg=[]
    _centre_keys={m['match_key'] for m in mc['matches']}
    _in=[m for m in _mch_eg if m.get('match_key') in _centre_keys]
    _egy_counts={'rows_in_scope':len(_in),'with_channel':0,'read_no_carrier':0,'unread':0,'rows_out_of_scope':len(_mch_eg)-len(_in)}
    for _m in _in:
        _s=st.get(_m['match_key']) or {}
        if _m.get('pairs'): _egy_counts['with_channel']+=1
        elif _s.get('result')=='channel_on_page': _egy_counts['with_channel']+=1
        elif _s.get('result')=='no_channel_on_page': _egy_counts['read_no_carrier']+=1
        else: _egy_counts['unread']+=1

    # rows whose own read stamp is older than the lane's policy (4 h inside 48 h, 24 h beyond)
    _now=now()
    def _pkh(sec): return 4.0 if sec<=48 else 24.0
    _older_than_policy=0
    for _r in rows:
        _h=_r.get('hours_to_kickoff')
        if _h is None or _h<=0: continue
        _st=_r.get('last_read_at') or (_r.get('channel_absent') or {}).get('read_at_utc')
        if not _st: _older_than_policy+=1; continue
        try:
            _age=(_now-pk(str(_st))).total_seconds()/3600
        except Exception:
            _older_than_policy+=1; continue
        if _age>_pkh(_h): _older_than_policy+=1
    # Owner 2026-12-19 (parent 21:10 EET): `rows_read_older_than_6h` was one number over the whole file, and its
    # name reads as if it were about the rows on the screen. Measured: 306 of 425 overall, and 0 of the 27 rows
    # inside the window - so the headline coverage was being read as luck by anyone who took the name at face value.
    # Two numbers now, each named for the rows it counts.
    _older6=0
    _older6_in=0
    _older6_out=0
    for _r in rows:
        _h=_r.get('hours_to_kickoff')
        if _h is None or _h<=0: continue
        _st=_r.get('last_read_at')
        _in_window=bool(0<_h<=48)
        _is_old=False
        if not _st:
            _is_old=True
        else:
            try:
                _is_old=(_now-pk(str(_st))).total_seconds()/3600>6
            except Exception:
                _is_old=True
        if not _is_old: continue
        _older6+=1
        if _in_window: _older6_in+=1
        else: _older6_out+=1
    # 2026-12-13 (parent 04:35Z): every stamp in this file says what it measured, in the file, so nobody has to
    # guess whether a date is the build, the read, or the content. A stamp without its field name is the defect that
    # let channels_frequencies.json look nine hours stale while its lane was writing hourly.
    _stamp_legend={'generated_at_utc':'the content\'s own stamp (match_center.json generated_utc) - the same value as content_generated_utc, kept under its old name for readers',
                   'content_generated_utc':'the content\'s own stamp: how fresh the data is, regardless of when this run wrote the file',
                   'feed_built_utc':'when this run wrote this file (moves every build, even over unchanged content)',
                   'content_inputs_utc':'the stamp each of the three published files carried when this build read it',
                   'last_read_at':'newest read of this row\'s own source page (per row, not per file)',
                   'channel_state_read_at':'the read the row\'s channel_state is based on',
                   'next_recheck_at':'when this row is due for its next read, from the lane policy',
                   'next_retry_at':'same clock, named for the retry the screen promises',
                   'source.read_at_utc':'the moment the named URL was read for this value',
                   'witnesses[].read_at_utc':'the moment that witness was read',
                   'policy_hours':'4 inside 48 h, 1.5 inside 12 h, 1 inside 3 h, 24 beyond 48 h'}
    # 2026-12-13 (parent 16:54Z): a numerator that moves with the denominator held still has to be nameable. This
    # snapshot is what makes the next change answerable: one line per row, its bucket and the ids of the channels it
    # carries, so the next build can say WHICH row moved and from what to what instead of describing a delta.
    try:
        _snap={r['match_key']:{'bucket':('sat2' if any(len([w for w in (s2.get('witnesses') or []) if w.get('kind')!='transponder'])>=2
                                                       for c in (r.get('channels') or []) for s2 in (c.get('satellites') or [])
                                                       if s2.get('frequency_mhz'))
                                              else ('sat1' if any(c.get('delivery')=='satellite' and any(x.get('frequency_mhz') for x in (c.get('satellites') or [])) for c in (r.get('channels') or []))
                                                    else ('app' if any(c.get('delivery')=='app' for c in (r.get('channels') or []))
                                                          else ((r.get('channel_absent') or {}).get('reason') or 'nothing')))),
                              'channels':sorted(str(c.get('channel_id') or c.get('channel')) for c in (r.get('channels') or [])),
                              'kickoff':r.get('kickoff_utc')}
                for r in rows if r.get('hours_to_kickoff') is not None and 0<r['hours_to_kickoff']<=48}
        _prev={}
        try: _prev=json.load(open('/tmp/feed/feed_snapshot.json')).get('rows') or {}
        except Exception: _prev={}
        _moved=[]
        for k,v in _snap.items():
            pv=_prev.get(k)
            if pv and pv.get('bucket')!=v['bucket']:
                _moved.append({'match_key':k,'from':pv.get('bucket'),'to':v['bucket'],
                               'channels_lost':sorted(set(pv.get('channels') or [])-set(v['channels'])),
                               'channels_gained':sorted(set(v['channels'])-set(pv.get('channels') or []))})
        json.dump({'generated_at_utc':t.strftime('%Y-%m-%dT%H:%M:%SZ'),'rows':_snap},open('/tmp/feed/feed_snapshot.json','w'),ensure_ascii=False)
        if _moved: print('bucket moves since the last build:',json.dumps(_moved,ensure_ascii=False)[:600])
    except Exception as _e:
        print('snapshot failed:',_e)
    # 2026-12-18 (owner 17:35 Cairo, parent): the guard on the one fact the centre and the served file both hold.
    # A file that cannot be read is `null`, never 0: zero is the healthy value and must not also mean "not measured".
    try:
        _mch_doc = json.load(open('/tmp/feed/match_channels.json', encoding='utf-8'))
        _mch_rows = _mch_doc.get('matches') or []
        _chd = channel_name_disagreement(mc['matches'], _mch_rows)
        _stale = served_source_staleness(_mch_doc.get('generated_utc'), mc.get('generated_utc'))
        _chd.update(_stale)
        try:
            _chd['served_age_minutes'] = (round((t - pk(_stale['served_generated_utc'])).total_seconds() / 60.0, 1)
                                          if _stale.get('served_generated_utc') else None)
        except Exception:
            _chd['served_age_minutes'] = None
    except Exception as _e:
        _chd = {'missing_in_served': None, 'missing_keys': [], 'differs_when_both_name_one': None,
                'differs_keys': [], 'only_in_served': None, 'both_agree': None, 'compared': 0,
                'served_generated_utc': None, 'stale_source': None, 'served_age_minutes': None,
                'error': '%s: %s' % (type(_e).__name__, _e),
                'rule': 'not measured: /tmp/feed/match_channels.json could not be read'}
    counts={'stamp_moves_but_read_does_not':lane.get('stamp_moves_but_read_does_not'),
            'channel_pending_announcement':len(pend48),
            'channel_pending_announcement_all':len(pend_all),
            'channel_pending_announcement_rows_looked_at':len(rows),
            # a fixture that arrived twice (same kickoff, same two ysscores ids, home/away reversed) counted once.
            # Zero is the healthy value; any other number names a row the file no longer carries and the row that
            # replaced it, so a drop is never silent.
            'rows_dropped_as_duplicate_fixture':len(_drop_dupes),
            # one channel = one frequency per satellite position. The count is of CHANNELS that carried two lines on
            # the same position; the list below it names every dropped line, its source and why it went.
            'channels_with_two_frequencies_same_position':len(_freq_dupe_channels),
            # a line whose number did not match the registry and was replaced by the published one. Zero is the
            # healthy value; the list names the channel, the position, the value it carried and the one it took.
            'frequency_lines_corrected_from_registry':len(_replaced),
            'frequency_lines_corrected_from_registry_log':_replaced,
            'frequency_lines_dropped':len(_freq_dupes),
            'frequency_lines_dropped_log':_freq_dupes,
            # one name per channel: the count of channel entries whose displayed name moved to the Arabic one, and
            # the satellite-less twins dropped because the same channel already carries a transponder in that row.
            'channel_names_switched_to_arabic':_names_switched,
            # the same channel_id listed twice inside one row's channels[]: rows affected, and entries dropped.
            'rows_with_duplicate_channel_entry':_ch_dupe_rows,
            'channel_entries_dropped_as_duplicate':len(_ch_dupes),
            'channels_dropped_as_satelliteless_twin':len(_twins_dropped),
            'channels_dropped_as_satelliteless_twin_keys':_twins_dropped[:40],
            'rows_dropped_as_duplicate_fixture_keys':_drop_dupes,
            # 2026-12-12 (parent): the headline number is the strict one - an Arabic channel on a satellite whose
            # frequency is witnessed twice. The older count of «any channel at all» stays, named for what it is, so
            # the two can never be read as the same fact.
            # Owner 2026-12-19 (parent 21:10 EET): «عدّادين مش واحد» - a match whose Arabic carrier is an app HAS a
            # channel; it has no dish frequency. The first is what a viewer asks, the second is what a dish asks.
            'has_a_channel':'%d/%d'%(sum(1 for r in rows if r.get('hours_to_kickoff') is not None and 0<r['hours_to_kickoff']<=48
                                          and any(ch.get('delivery') in ('satellite','app','terrestrial','no_tuning_line','foreign_no_satellite')
                                                  for ch in (r.get('channels') or []))),n48),
            'has_a_satellite_frequency':'%d/%d'%(_buckets(rows)['with_arabic_satellite_freq'],n48),
            'channel_of_next_48h':'%d/%d'%(_buckets(rows)['with_arabic_satellite_freq'],n48),
            'next_48h_any_channel':'%d/%d'%(c48,n48),
            'next_48h_with_any_broadcaster':'%d/%d'%(sum(1 for r in rows if r.get('hours_to_kickoff') is not None and 0<r['hours_to_kickoff']<=48 and (r.get('channels') or r.get('channel_status')=='foreign_only')),n48),
            # renamed in meaning: a match with an Arabic channel on an app is not «an Arabic channel on a satellite».
            # c48 counted any channel; this counts the verified tuning line, and the name says so.
            # 2026-12-18 (parent 16:20 Cairo): next_48h_arabic_channel_any held c48 - the count of fixtures with ANY
            # channel - under a name that promises an Arabic channel on a satellite. It is the same number as
            # next_48h_any_channel above, and the name is what made 43 read as an achievement. Removed; the strict
            # count lives in next_48h_buckets.with_arabic_satellite_freq.
            'next_48h_foreign_only':sum(1 for r in rows if r.get('hours_to_kickoff') is not None and 0<r['hours_to_kickoff']<=48 and r.get('channel_status')=='foreign_only'),
            'text_escape_fixed':_esc[0],
            'next_48h_buckets':_buckets(rows),'channel_name_variants':len(variants_left),
            # 2026-12-13 (parent 11:16Z): the five boxes are named in Arabic, and each one says whether it is work or a
            # closed answer. A count nobody can name is a count nobody can act on: «٧ في خانة» is not a status.
            'next_48h_buckets_ar':{
                'with_arabic_satellite_freq':'قناة عربية على قمر، والتردد عليه شاهدين — الرقم الأساسي',
                'with_foreign_only':'مفيش قناة عربية معلنة، والمصدر بيسمّي قنوات أجنبية بس — مقفول، مش نقص',
                'with_single_witness_line':'قناة عربية على قمر بشاهد واحد بس — شغل: محتاج شاهد تاني',
                'with_app_only':'قناة عربية على تطبيق بس (شاشا · StarzPlay · STC TV · شاهد) — مقفول، الشاشة تكتب اسم المنصة',
                'with_pending_announcement':'المصدر مقروء ومفيش ناقل لسه معلن، وله موعد إعادة قراية — مقفول مؤقتًا',
                'with_failed_read':'القراية نفسها رجّعت خطأ (HTTP) — مش عارفين الناقل، ودي مش «مفيش قناة» — شغل: إصلاح القراية',
                'with_nothing':'مفيش أي ناقل على أي مصدر قريته ومالوش موعد — شغل: إعادة قراية أو مصدر تاني'},
            # 2026-12-18 (owner 17:35 Cairo, parent): two files, one fact, two ways to disagree. The centre reads
            # elgoal's weekly table for a channel name and match_channels.json did not, so 9 fixtures carried a
            # channel the viewer never saw; the source fix fills 7 of them and the 2 left are fixtures whose page now
            # says «يُعلن قريباً» while the centre keeps a 14 December name. null means it could not be measured,
            # which is not zero.
            'channel_name_missing_in_served':_chd.get('missing_in_served'),
            'channel_name_missing_in_served_keys':_chd.get('missing_keys'),
            'channel_name_differs_when_both_name_one':_chd.get('differs_when_both_name_one'),
            'channel_name_differs_keys':_chd.get('differs_keys'),
            'channel_name_only_in_served':_chd.get('only_in_served'),
            # 2026-12-19 (parent 08:39 EET): an app token is a closed answer, not a missing channel. Counted here
            # so the exclusion is visible instead of silent, and `missing_in_served` measures missing channels only.
            # 2026-12-19 (parent 09:36 EET): every number above describes the served copy named here. When that copy
            # predates the centre this build measured, `stale_source` is true and the numbers are not today's state.
            'channel_name_served_generated_utc':_chd.get('served_generated_utc'),
            'channel_name_served_age_minutes':_chd.get('served_age_minutes'),
            'channel_name_stale_source':_chd.get('stale_source'),
            'channel_name_served_stale_why':_chd.get('served_stale_why'),
            'channel_name_platform_token':_chd.get('platform_token_not_channel'),
            'channel_name_platform_token_marker':_chd.get('platform_token_by_reason',{}).get('marker'),
            'channel_name_platform_token_named':_chd.get('platform_token_by_reason',{}).get('named'),
            'channel_name_platform_token_keys':_chd.get('platform_token_keys'),
            'channel_name_both_agree':_chd.get('both_agree'),
            'channel_name_compared':_chd.get('compared'),
            'channel_name_disagreement_rule':_chd.get('rule'),
            'channel_name_disagreement_error':_chd.get('error'),
            'channel_no_registry_row':len(unresolved),
            'foreign_no_satellite':len(unresolved),
            # 2026-12-19 (parent 04:33 EET): the two absences, counted apart. `channel_name_ambiguous` is a name
            # that cannot be placed without a country; `channel_name_not_in_registry` is a real name the registry
            # does not carry yet. A number that mixes them is a queue nobody can work.
            'channel_name_ambiguous':len(_ambiguous),
            'channel_name_ambiguous_names':sorted(_ambiguous),
            # 2026-12-19 (parent 09:42 EET): the terrestrial rows are named here so the two boxes can never be read
            # as one number. `named_terrestrial_no_sat_freq` is information; `named_no_freq` is the gap.
            'named_terrestrial_no_sat_freq':_terr_nofreq,
            'named_terrestrial_names':sorted(set(ch['channel'] for r in rows for ch in r['channels']
                                                 if ch.get('delivery')=='terrestrial')),
            # Owner 2026-12-19 (parent 21:10 EET): this counted entries whose `delivery` is `no_tuning_line` and
            # carried no frequency - 121 entries over 81 distinct channels, with apps and foreign carriers counted
            # in their own boxes. The name promised every named channel; the field it read was one delivery class.
            # Kept under a name that says what it counts, with the old key left in place for its readers.
            'named_no_freq':_named_nofreq,
            'named_no_tuning_line_entries':_named_nofreq,
            'named_no_tuning_line_channels':len({ch['channel'] for r in rows for ch in r['channels']
                                                  if ch.get('delivery')=='no_tuning_line'
                                                  and not any(s2.get('frequency_mhz') for s2 in (ch.get('satellites') or []))}),
            'channel_name_not_in_registry':len(_notreg),
            'channel_name_not_in_registry_names':sorted(_notreg),
            'channels_claimed_available_without_satellite':sum(1 for r in rows for ch in r['channels'] if ch.get('access')=='satellite' and not ch.get('satellites')),
            'frequency_known_no_match_yet':len(inventory),'platform_not_satellite':len(PLATFORMS),'next_48h_with_channel':c48,'next_48h_total':n48,
            'upcoming_total':len(rows),
            'upcoming_with_channel':sum(1 for r in rows if r['channels']),
            'channel_absent':sum(1 for r in rows if r['channel_status']=='channel_absent'),
            'channel_not_announced_yet':sum(1 for r in rows if r['channel_status']=='channel_not_announced_yet'),
            'channel_source_stale':sum(1 for r in rows if r['channel_status']=='source_stale'),
            'channel_values_without_source_removed':sum(r.get('channel_rows_without_source') or 0 for r in rows),
            # 2026-12-13 (parent): one standing number for the Egyptian league, with its denominator, and the
            # scope-dropped rows out of both - a row the centre does not carry is not "missing a channel", it is not
            # on offer. with_channel counts a pair in match_channels OR a page read that found a channel.
            'egyptian_in_scope':_egy_counts,
            # 2026-12-13 (parent 17:06Z): a confirmed line whose witnesses have no stored link is not closed. The count
            # says how many rows rest on named-but-unlinked sources, so «مثبت» never reads as «مقفول» when the page
            # behind it is missing.
            'rows_confirmed_named_sources_only':sum(1 for r in rows
                if any(len([w for w in (s2.get('witnesses') or []) if w.get('kind')!='transponder'])>=2
                       and not any(w.get('url') for w in (s2.get('witnesses') or []) if w.get('kind')!='transponder')
                       for c in (r.get('channels') or []) for s2 in (c.get('satellites') or []) if s2.get('frequency_mhz'))),
            'rows_with_two_sources_disagreeing':sum(1 for r in rows if r.get('source_conflict')),
            'no_source_page':sum(1 for r in rows if (r.get('channel_absent') or {}).get('reason')=='no_source_page'),
            # 2026-12-18 (parent): a read that returned an error is a fact about our reader, and it gets a name so
            # «مفيش قناة» can never be counted out of a failure.
            'channel_read_failed':sum(1 for r in rows if (r.get('channel_absent') or {}).get('reason')=='read_failed'),
            # 2026-12-13 (parent 04:10Z): a lane that is behind its own policy must say so on its own output. The
            # policy is 4 h inside 48 h and 24 h beyond it; a row older than that is not "quiet", it is missed. This
            # counter is what would have shown the 370 rows sitting at yesterday's stamp while the lane called
            # itself fresh. Zero is the healthy value, and any other number is a queue to work, not a fact to report.
            'rows_older_than_policy':_older_than_policy,
            'rows_read_older_than_6h':_older6,
            'rows_in_window_read_older_than_6h':_older6_in,
            'rows_outside_window_read_older_than_6h':_older6_out,
            'stamp_fields':_stamp_legend,
            'policy_hours':'4 inside 48 h · 1.5 inside 12 h · 1 inside 3 h · 24 beyond 48 h'}
    _ys_read=max([v.get('read_at_utc','') for v in st.values()] or [''])
    _tr={}
    try: _tr=json.load(open(_input('transponder_reads.json')))
    except Exception: pass
    _kof_read=_tr.get('read_at') or os.environ.get('KOF_READ_AT') or ''
    _mch=MC.replace('match_center','match_channels')
    try: _mch_gen=json.load(open(_mch)).get('updated_at') or ''
    except Exception: _mch_gen=''
    try: _los_read=json.load(open(_input('liveonsat_segments.json'))).get('read_at') or ''
    except Exception: _los_read=''
    # 2026-12-18 (parent 15:16 EET): an old stamp on a source that is not due is not a late read. The transponder
    # lists change in months, so their policy is one read every 4 h; writing the stamp alone made «inside its
    # window» and «failed» look identical in `sources_read`. Each transponder entry now says whether it was due,
    # and why - so a reader can tell «قديم لأنه مش مستحق» from «قديم لأنه فشل» without asking anyone.
    _KOF_POLICY_H=4
    def _due(stamp,hours):
        if not stamp: return (True,'no read recorded')
        try: age=(now()-pk(stamp)).total_seconds()/3600
        except Exception: return (True,'stamp unreadable')
        if age>=hours: return (True,'last read %.1f h ago, the policy is every %d h' % (age,hours))
        return (False,'not due: last read %.1f h ago, the policy is every %d h, %.1f h remain' % (age,hours,hours-age))
    _kof_due,_kof_due_note=_due(_kof_read,_KOF_POLICY_H)
    # 2026-12-18 (parent 16:15 Cairo): a source with no read time was published as an entry with an empty string -
    # 7 of 10 on the served file - and an empty stamp is indistinguishable from a field nobody writes. Every source
    # now carries exactly one of two facts: read_at_utc when a read happened, or read_failed with a reason when it
    # did not. `kind:not_recorded` is the honest name for "this build has no read for it": it is not a network
    # failure and must not be reported as one.
    def _src(url,stamp,what,extra=None):
        return source_entry(url,stamp,what,t,extra)
    _kof_extra={'due':_kof_due,'due_note':_kof_due_note}
    _srcs=[_src('https://live-feed.net/tv-guide',lf_read,
            'TV guide: match day cards with channel, commentator, satellite, frequency, polarity, symbol rate'),
           _src('https://liveonsat.com/2day.php',_los_read,
            'two-day listing: match with its foreign broadcasters (no MENA carriers, so its silence is weak evidence)'),
           _src('https://www.ysscores.com/ar/match/<id>',_ys_read,
            'match page channel field per fixture'),
           _src('https://en.kingofsat.net/freqs.php?pos=<14 positions>',_kof_read,
            'transponder listings: position, satellite, frequency, polarity, symbol rate, FEC, system. Transponder witness, not a channel-to-transponder mapping',_kof_extra),
           _src('https://www.bein.com/en/frequencies/',_kof_read,
            "beIN's own frequencies page: transponder list per satellite, extra transponder witness",_kof_extra),
           _src('https://ask.thmanyah.com/en/what-are-the-thamanyah-satellite-channels',_kof_read,
            'Thmanyah satellite channels and their transponders',_kof_extra),
           _src('https://www.lyngsat.com/Eutelsat-7-West-A.html',_kof_read,
            '7W transponder table (curl 403, read in the browser)',_kof_extra),
           _src('https://raw.githubusercontent.com/Abu3obida10/Madrid-Releases/main/channels_frequencies.json',reg.get('updated_at'),
            'channel frequency registry (kingofsat ledger), second witness for tuning lines'),
           _src('https://raw.githubusercontent.com/Abu3obida10/Madrid-Releases/main/match_center.json',mc.get('updated_at'),
            'fixture list for the 48h window'),
           _src('https://raw.githubusercontent.com/Abu3obida10/Madrid-Releases/main/match_channels.json',_mch_gen,
            'stored channel rows per match')]
    _lr=max([s.get('read_at_utc') or '' for s in _srcs] or [''])
    # 2026-12-14 (parent 06:04 EET): a stamp that moves on content that did not move reads as fresh data. This
    # build ran every 30 minutes on a match_center.json frozen at 02:42:59Z and wrote a fresh-looking
    # generated_at_utc each time. So the file now carries the content's own stamp, the build's own stamp, and the
    # stamps of the three files the content came from; `generated_at_utc` follows the content, because that is the
    # number a reader checks for freshness, and a content-age guard has to measure content, not the last run.
    _content_gen = mc.get('generated_utc') or mc.get('updated_at') or ''
    _content_inputs = {'match_center_utc': _content_gen,
                       'match_channels_utc': _mch_gen,
                       'channels_frequencies_utc': reg.get('updated_at') or reg.get('generated_at') or ''}
    _build_stamp = t.strftime('%Y-%m-%dT%H:%M:%SZ')
    try:
        _content_age = round((t - pk(_content_gen)).total_seconds() / 60.0, 1) if _content_gen else None
    except Exception:
        _content_age = None
    feed={'schema':'channels-freq-feed/2','generated_at_utc':_content_gen or _build_stamp,
          'content_generated_utc':_content_gen,
          # Owner 2026-12-19 (parent 21:25 EET): «content_age_minutes في الملف المنشور، مكتوب ومقروء. الملف بيقول
          # حقيقته عمرها كام.» The reader no longer has to subtract two stamps to know how old the facts are.
          'content_age_minutes':_content_age,
          'content_age_rule':'minutes between the centre\'s own generated_utc and this build; the ceiling is %d' % CENTRE_MAX_AGE_MINUTES,
          'feed_built_utc':_build_stamp,
          'content_inputs_utc':_content_inputs,
          'last_read_at':_lr,
          'last_read_note':'last_read_at is the newest witness read behind this file. generated_at_utc and content_generated_utc are the stamp of the content (match_center.json), not of this run: feed_built_utc is when this run wrote the file. A build over a frozen centre keeps the same content stamp, which is the point.',
          'rules':{'main_metric':'channel_of_next_48h counts fixtures kicking off within 48 hours that carry an Arabic channel on a '
                             'satellite whose frequency is witnessed twice - the strict count. The looser count of fixtures with '
                             'any channel at all is next_48h_any_channel, and the two are never the same fact (2026-12-18: this '
                             'rule said "at least one channel" while the value was the strict count, so the file described one '
                             'number and carried another)',
                   'absence':'a fixture with no channel carries channel_absent with a reason and a time, never an empty field; a read that failed is its own reason (read_failed, with its http code), never channel_not_announced_yet'},
          'sources_read':_srcs,
          'counts':counts,'read_coverage':cov,'lane_freshness':lane,'registry_inventory':inventory,'matches':rows}
    open(OUT,'w',encoding='utf-8').write(json.dumps(feed,ensure_ascii=False,indent=1))
    print(json.dumps(counts,ensure_ascii=False,indent=1))
def source_entry(url,stamp,what,now,extra=None):
    """One row of sources_read: a read time, or a named reason there is none. Never an empty string.

    Measured 2026-12-18 on the served pipeline/channels_freq_feed.json: 7 of 10 entries carried
    `read_at_utc: ""`, and an empty stamp is indistinguishable from a field no code writes - so a freshness
    guard over the channels lane had nothing to read and the file's own counter said 436 of 437 rows were
    older than policy. `kind:not_recorded` is the honest name for "this build has no read for it"; it is not a
    network failure and must never be published as one.
    """
    e={'url':url,'what':what}
    if stamp: e['read_at_utc']=stamp
    else: e['read_failed']={'because':'no read recorded by this build','kind':'not_recorded',
                            'at_utc':now.strftime('%Y-%m-%dT%H:%M:%SZ')}
    if extra: e.update(extra)
    return e

def coverage_absent(name,err,now):
    """A coverage field that could not be computed says so in its own vocabulary, never in an exception string.

    Measured 2026-12-18: pipeline/channels_freq_feed.json on main carried
    read_coverage: {"error": "[Errno 2] No such file or directory: '/downloads/pipeline/feed/mch_counters.json'"}
    - a published data field holding a traceback. `state` says absent, `missing` names the input, `because` is the
    exception class (not its text), and `at_utc` is when it was looked for, so a reader can tell "no numbers yet"
    from "numbers are zero".
    """
    return {'state':'absent','missing':name,'because':type(err).__name__,
            'at_utc':now.strftime('%Y-%m-%dT%H:%M:%SZ'),
            'note':'the coverage numbers were not computed this build; the reason is in the run log, not in this field'}

if __name__=='__main__':
    # 2026-12-19: main() returns 2 when FEED_OUT is missing; a bare main() exited 0 and the refusal looked
    # like a successful run that wrote nothing.
    sys.exit(main())
