"""One key for a club name, and the cases where the key refuses to decide.

Owner 2026-12-09 (parent 09:00). 459 centre rows looked like "the published table has no such club". 277 of the
missing club names were the same club under a different spelling - نيوكاسل against نيوكاسل يونايتد, توتنهام against
توتنهام هوتسبر, الشباب السعودي against الشباب, and a table that spells بولتون وانديررز where the centre spells
بولتون واندررز. The defect was the comparison, not the data, and a number built on it would have sent someone to
look for tables that were never missing.

This module answers one question - do these two strings name the same club - and it answers in three words:

  same       equal after the folds below: tashkeel and tatweel dropped, أ إ آ ٱ folded to ا, ة to ه, ى ئ to ي,
             ؤ to و, the article ال dropped from a word, club-type words dropped (يونايتد / هوتسبر / واندررز and
             their spellings / كلوب / إف سي), and the words put in one order so "ريال مدريد" and "مدريد ريال" key
             alike.
  ambiguous  one name is the other plus a qualifier - a nationality or a city. «الشباب» alone is claimed by more
             than one club, so «الشباب» and «الشباب السعودي» are not the same club and are not different clubs
             either: the answer needs someone who knows which one the fixture is. Guessing here would put the
             Saudi table's rows on an Egyptian club's screen.
  different  anything else. «الأهلي» and «شباب الأهلي» are two clubs; «شباب» is a name word, not a qualifier, so
             it never folds into a bare «الأهلي».

It is standalone on purpose: no import from this repo, no file read, no network, no shared state. The centre is
becoming the single source of a club name in a separate change; when that lands this module is called from there
and nowhere else. A second caller before then would rebuild the defect it exists to remove, one copy per builder -
which is how the same normalisation ended up written 44 times.

Out of scope here, deliberately: phonetic transliteration (إيبسويتش / إبسويتش, برمنجام / برمنغهام, جاكومو /
جياكومو). That is a letter map with a decision behind every entry, not a fold, and a wrong entry merges two real
clubs the first time a pair collides. It belongs in an alias table with the pairs named, not in a key function.
"""

import re
import unicodedata

SAME = 'same'
AMBIGUOUS = 'ambiguous'
DIFFERENT = 'different'

# Tashkeel, superscript alef and Quranic marks: they are pronunciation, not identity.
_DROP = dict.fromkeys([c for c in range(0x064B, 0x0653)] + [0x0670, 0x0653, 0x0654, 0x0655])

# Letters that are the same letter written another way. Nothing phonetic here: أ إ آ ٱ are alef, ة is ه, ى and ئ
# are ي, ؤ is و.
_FOLD = str.maketrans({
    'أ': 'ا', 'إ': 'ا', 'آ': 'ا', 'ٱ': 'ا',
    'ة': 'ه',
    'ى': 'ي', 'ئ': 'ي',
    'ؤ': 'و',
})

TATWEEL = '\u0640'
def _fold_only(word):
    """The fold on its own, for the tables below: they are written the way a person writes a name and compared
    the way the key compares one, so an entry typed with a hamza is not silently a different entry."""
    text = unicodedata.normalize('NFKC', str(word))
    text = ''.join(ch for ch in text if ch != TATWEEL and ord(ch) not in _DROP)
    return text.translate(_FOLD)


# Club-type words: a club that carries one of these is the same club without it. Every spelling seen in the two
# published files is here, including the table's own وانديررز, because a key that only knows the correct spelling
# would have kept exactly the mismatch this module exists to remove.
def _noise_form(word):
    """A club-type word as the token loop will see it: folded, with the article already stripped."""
    w = _fold_only(word)
    return w[2:] if w.startswith('ال') and len(w) > 3 else w


NOISE = frozenset(_noise_form(w) for w in (
    'يونايتد',
    'هوتسبر', 'هوتسبرز',
    'واندررز', 'واندرر', 'واندريرز', 'وانديررز', 'واندررز',
    'كلوب',
    # Owner 2026-12-09 (parent 09:08): ألبيون / كاونتي / أتليتك join the list, seen in the published files as
    # وست بروميتش ألبيون against وست بروميتش, ديربي كاونتي, تشارلتون أتليتك against تشارلتون اثلتيك. «سيتي» does
    # not join them: dropping it would key «مانشستر سيتي» and «مانشستر يونايتد» to the same club - two clubs in one
    # city, which is the difference between simplifying a name and erasing one. تاون and فورست were seen in the
    # same read (إيبسويتش against إبسويتش تاون, نوتينغهام against نوتنجهام فورست).
    'ألبيون', 'كاونتي', 'أتليتك', 'اتلتيك', 'اثلتيك', 'تاون', 'فورست',
))

# Transliteration is a table, never a rule.
#
# Owner 2026-12-09 (parent 09:08): Arabic writes a foreign name several ways and there is no correct general rule -
# a letter map that "usually" works merges two real clubs the first time a pair collides. So every entry below is
# one pair that was seen in the two published files, written by hand, with the pair it came from in the tests. A new
# entry is added because a row showed it, never because two words look alike: the search for near matches in the
# same read offered «نوتينغهام» next to «توتنهام هوتسبر» and «لاسك» next to «لانس», and both are different clubs.
#
# Keys and values are already folded (see _FOLD) and already have the article stripped, because the map is applied
# to a folded word.
_SEEN = {
    'نوتينغهام': 'نوتنجهام',      # نوتينغهام (centre) / نوتنجهام فورست (table)
    'برمنجام': 'برمنغهام',        # برمنجام سيتي / برمنغهام
    'ابسويتش': 'ايبسويتش',        # ابسويتش / إيبسويتش تاون
    'ديربي': 'دربي',              # ديربي كاونتي / دربي كاونتي
    'ميلوول': 'ميلوال',           # ميلوول / ميلوال
    'نوريتش': 'نورويتش',          # نوريتش سيتي / نورويتش سيتي
    'فينيسيا': 'فينيزيا',
    'سيلتك': 'سيلتيك',
    'فيغو': 'فيجو',               # سيلتا فيغو / سيلتا فيجو
    'فرايبورغ': 'فرايبورج',
    'اوجسبورغ': 'اوغسبورغ',
    'هامبورغ': 'هامبورج',
    'ستراسبورغ': 'ستراسبورج',
    'فيرسبيرج': 'فيرسبيرغ',        # إلفيرسبيرج / إلفيرسبيرغ (the article is stripped before the map is asked)
    'هارثبيرغ': 'هارتبرغ',
    'نيميجين': 'نيميخين',
    'هيرينفين': 'هيرنفين',
    'اوترخت': 'اوتريخت',
    'باناثينايكوس': 'باناثينيكوس',
    'لوجانو': 'لوغانو',
    'تلستار': 'تيلستار',
    'غرونينغن': 'غرونينغين',
    'يانغ': 'يانج',
    'اوليسوند': 'اوليسوندس',
    'غراتزر': 'غرازير',
    'كولومب': 'كولومبي',
    'سبورتنج': 'سبورتينج',
    'براجا': 'براغا',
    'اروز': 'اروس',               # ريد أروز / ريد أروس
    'اوجوستو': 'اجوستو',          # بريميرو دي أجوستو / بريميرو دي اوجوستو
    'بيترو': 'بترو',              # بيترو أتلتيكو / بترو اتليتكو
    'اتلتيكو': 'اتليتكو',          # أتلتيكو (in بيترو أتلتيكو) / اتليتكو
}

# Folded at import so an entry typed with a hamza matches the folded word it will be compared with. The article is
# not stripped from these: a club-type word that begins with ال is not an article («الأهلي» is a name).
TRANSLIT = {_fold_only(k): _fold_only(v) for k, v in _SEEN.items()}

# «واندررز» is transliterated four ways in the two files - واندررز, واندريرز, وانديررز, وانديريرز - and the pair of
# letters that moves is the same pair. Matched as a shape so the next spelling of it does not open the gap again.
_WANDERERS = re.compile(r'^واند[ا-ي]{0,4}رز?$')

# «إف سي» is two words and drops as a pair, so a name that merely contains «سي» keeps it.
_FC = re.compile(r'(?:^|\s)(?:اف|إف|ايف)\s+(?:سي|اس)(?=\s|$)|(?:^|\s)(?:fc|f\.c\.?)(?=\s|$)', re.I)

# Words that qualify a name without making it another name: a nationality or a city. A bare name plus one of these
# is ambiguous, never the same club - two countries field a «الأهلي» and two clubs are called «الشباب».
QUALIFIERS = frozenset((
    'سعودي', 'مصري', 'اماراتي', 'عماني', 'قطري', 'كويتي', 'بحريني', 'اردني', 'عراقي', 'سوري', 'لبناني',
    'فلسطيني', 'ليبي', 'تونسي', 'جزائري', 'مغربي', 'سوداني', 'يمني', 'تركي', 'ايراني', 'هندي',
    'دبي', 'الرياض', 'جده', 'القاهره', 'الاسكندريه', 'المحله', 'بورسعيد', 'السويس',
))

_PUNCT = '.,،؛;:"\'`()[]{}«»-–—_/\\|'



def folded_tokens(name):
    """The name as folded words, before the transliteration map, in the order it was written."""
    if name is None:
        return []
    text = unicodedata.normalize('NFKC', str(name))
    text = ''.join(ch for ch in text if ch != TATWEEL and ord(ch) not in _DROP)
    text = text.translate(_FOLD)
    text = _FC.sub(' ', text)
    out, dropped = [], []
    for raw in re.split(r'[\s\u00a0\u200f\u200e]+', text):
        word = raw.strip(_PUNCT)
        if not word:
            continue
        # The article is not part of a name. Kept on a two-letter stem so «ال» alone is not emptied.
        if word.startswith('ال') and len(word) > 3:
            word = word[2:]
        if word in NOISE or _WANDERERS.match(word):
            dropped.append(word)
            continue
        out.append(word)
    # A club can be called by nothing but a club-type word - «يونايتد» is on the screen as a name of its own - so a
    # name that loses every word to the fold keeps them: an empty key would say the club has no name at all.
    return out or dropped


def tokens(name):
    """The name as the words the key compares: folded, article and club-type words gone, transliteration applied."""
    return [TRANSLIT.get(w, w) for w in folded_tokens(name)]


def key(name):
    """The one string two spellings of the same club share. Word order does not matter; the words do."""
    return ' '.join(sorted(tokens(name)))


def compare(a, b):
    """SAME, AMBIGUOUS or DIFFERENT - see the module docstring for what each one licenses."""
    ta, tb = tokens(a), tokens(b)
    if not ta or not tb:
        return DIFFERENT
    if sorted(ta) == sorted(tb):
        return SAME
    sa, sb = set(ta), set(tb)
    if sa < sb and sb - sa <= QUALIFIERS:
        return AMBIGUOUS
    if sb < sa and sa - sb <= QUALIFIERS:
        return AMBIGUOUS
    return DIFFERENT


def collisions(by_id):
    """{key: [club id, ...]} for every key more than one id claims.

    A name five ids answer to cannot pick a club, and no fold is allowed to break the tie: this is the list a
    caller has to look at before it treats a name as an identity.
    """
    seen = {}
    for cid, name in (by_id or {}).items():
        k = key(name)
        if not k:
            continue
        seen.setdefault(k, []).append(cid)
    return {k: sorted(v) for k, v in seen.items() if len(v) > 1}
