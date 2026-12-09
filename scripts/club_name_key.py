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

# Club-type words: a club that carries one of these is the same club without it. Every spelling seen in the two
# published files is here, including the table's own وانديررز, because a key that only knows the correct spelling
# would have kept exactly the mismatch this module exists to remove.
NOISE = frozenset((
    'يونايتد',
    'هوتسبر', 'هوتسبرز',
    'واندررز', 'واندرر', 'واندريرز', 'وانديررز', 'واندررز',
    'كلوب',
))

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


def tokens(name):
    """The name as folded words, in the order it was written. Empty for a name that says nothing."""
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
