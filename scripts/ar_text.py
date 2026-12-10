#!/usr/bin/env python3
"""The Arabic spelling rule, in one place.

Owner 2026-12-09 (parent). The same fold - hamza forms to alef, ta marbuta to heh, alef maqsura to yeh, the
harakat and the tatweel off - was written out again and again across the pipeline, each copy its own answer.
Measured on the tree at 192d89e: 70 functions carry one of the fold names, 61 of them were probed behaviourally
and answered 41 different ways - 41 opinions that happen to agree until one of them does not. Two disagreed
inside one night: the scorers lane read «جاكومو» where the page printed «جياكومو» and the goals split, and the
club lane read «العُماني» without the damma and appended a second qualifier to «العماني».

What the rule is:
  * NFKC first, because a source can send a lam-alef ligature or a presentation form and the letter is still
    the letter;
  * the harakat, the tatweel and - where the caller asks for them - the Quranic marks come off;
  * the hamza forms fold onto the bare letter: أ إ آ -> ا, ى -> ي, ة -> ه, and where the caller asks, ؤ -> و and
    ئ -> ي;
  * and then one decision the caller owns, because it is a different question: are the words kept, or is this a
    key with no spaces in it?

What the rule is not: it never drops a word, never renames, never decides which of two spellings is right. The
leading `ال`, the noise words (`نادي`, `فريق`, `club`), the age tokens (`تحت 17`) and the digits stay at the call
site, because they change what the name means and a fold that ate them would make two different clubs one key.

The three shapes almost every caller needs:

    key('البنك الأهلي')     -> 'البنكالاهلي'    the comparison form: no spaces, no punctuation
    spaced('البنك الأهلي')  -> 'البنك الاهلي'   the same fold with the words kept
    loose('العُماني')       -> 'العماني'        the widest marks, for a name read off a page

Everything else is `fold()` with the options the old copy actually used. The options are not decoration: each one
is a difference that exists in the data today, and each one is named here so the next person does not have to
read 70 functions to find out what the rule is.
"""
import re
import unicodedata

# The harakat: fathatan .. sukun. Stripped by every copy in the repo.
MARKS = '\u064b-\u0652'
# The marks that only a page carries: madda/hamza above, the superscript alef, the Quranic annotation marks.
MARKS_WIDE = MARKS + '\u0653-\u065f\u0670\u06d6-\u06ed'
# The mark range the news and the referee lanes read, which stops short of the Quranic annotation marks.
MARKS_LONG = MARKS + '\u0653-\u065f\u0670'
# The range the name tables read: every haraka, none of the Quranic annotation marks.
MARKS_FULL = MARKS + '\u0653-\u065f'
TATWEEL = '\u0640'

# The letters that print two ways. `LETTERS` is the fold every name comparison in this repo already used.
LETTERS = ('\u0623\u0625\u0622\u0649\u0629', '\u0627\u0627\u0627\u064a\u0647')
# The same, with the two hamza carriers: a copy that folded those would bind «مسؤول» to «مسوول».
LETTERS_WIDE = ('\u0623\u0625\u0622\u0649\u0629\u0624\u0626', '\u0627\u0627\u0627\u064a\u0647\u0648\u064a')
# `LETTERS_WIDE` plus alef wasla (U+0671), which only a Quranic or a scraped page prints.
LETTERS_WASLA = ('\u0623\u0625\u0622\u0671\u0649\u0629\u0624\u0626', '\u0627\u0627\u0627\u0627\u064a\u0647\u0648\u064a')
# The same without ta marbuta: the broadcast lane prints «سبورت» and «سبورته» as two channels on purpose.
LETTERS_NO_TA = ('\u0623\u0625\u0622\u0649', '\u0627\u0627\u0627\u064a')
# The two Farsi letters a Persian keyboard sends for ك/ي.
FARSI = ('\u06a9\u06cc', '\u0643\u064a')

# The Arabic-Indic and the extended Arabic-Indic digits.
DIGITS = ('\u0660-\u0669', '\u06f0-\u06f9')

# The characters that carry no meaning and still split a name in two: the zero-width space and joiner, the marks
# that only order a line, the byte-order mark. a name pasted from a page can carry any
# of them, and a comparison that keeps them reports two clubs where there is one.
INVISIBLE = '\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff'

# A numeral in a club's name is part of the name: Willem II is not Willem 2 and it is not Willem ٢ either. Owner
# 2026-12-09 (parent): the scorers lane merged `فيلم تيلبورغ II` away against `فيلم تيلبورغ ٢`, so a search for
# either spelling returned nothing. The three digit systems and the Roman token are one number here.
ROMAN = re.compile(r'(?<![A-Za-z])(VIII|VII|VI|IX|X|IV|V|III|II|I)(?![A-Za-z])')
ROMAN_VALUE = {'I': 1, 'II': 2, 'III': 3, 'IV': 4, 'V': 5, 'VI': 6, 'VII': 7, 'VIII': 8, 'IX': 9, 'X': 10}


def numerals_to_ascii(text):
    """Every way this repo has seen a number written, as the same digits: ٢, ۲, II and 2 all read `2`."""
    s = re.sub('[%s]' % DIGITS[0], lambda m: str(ord(m.group(0)) - 0x0660), text or '')
    s = re.sub('[%s]' % DIGITS[1], lambda m: str(ord(m.group(0)) - 0x06f0), s)
    return ROMAN.sub(lambda m: str(ROMAN_VALUE[m.group(1)]), s)


def _table(letters):
    """A translation table from the (source, target) pair this module documents."""
    if isinstance(letters, dict):
        return letters
    src, dst = letters
    return str.maketrans(src, dst)


def fold(text, *, form='NFKC', marks=MARKS, tatweel=True, combining=False, letters=LETTERS, lower=True,
         numerals=False, invisible=True,
         keep='none', digits=None, strip=None, strip_after=None):
    """The fold. One call, the options the caller actually needs, nothing hidden.

    form          'NFKC' (default), 'NFKD', or None for a caller whose input is already normalised.
    marks         the char-class body of the marks to strip: `MARKS` (default), `MARKS_LONG`, `MARKS_WIDE`.
    tatweel       strip U+0640 (default True).
    combining     drop the combining characters a decomposition leaves behind (needs form='NFKD').
    letters       `LETTERS` (default), `LETTERS_WIDE`, `LETTERS_WASLA`, `LETTERS_NO_TA`, `FARSI`, or a pair.
    lower         fold the case: True (default) before the filter, 'after' for the copies that filtered first
                  and lowercased the result, False to keep it (a few compare a printed label).
    keep          what happens to everything that is not a letter or a digit:
                    'none'  drop it          -> the joined key          ('البنكالاهلي')
                    'word'  make it a space  -> the words, spaced       ('البنك الاهلي')
                    'all'   keep it, collapse the whitespace only       ('م. صلاح' stays 'م. صلاح')
                    or a regex: the runs it matches are removed          (r'\\s+' -> one word)
    digits        None keeps them, 'ascii' rewrites ٠-٩ and ۰-۹ to 0-9, 'arabic' only ٠-٩, 'drop' removes them.
    strip         a regex replaced by a space before the fold, for a caller that drops one known word first.
    strip_after   the same, applied after the letters folded - for the copies whose pattern carries a hamza and
                  therefore only ever matched before the fold.

    A name that is None, empty or not a string folds to '' - every copy in the repo answered '' and every caller
    depends on that.
    """
    s = '' if text is None else str(text)
    if strip is not None:
        s = re.sub(strip, ' ', s)
    if form:
        s = unicodedata.normalize(form, s)
    if marks:
        s = re.sub('[%s]' % marks, '', s)
    if combining:
        s = ''.join(c for c in s if not unicodedata.combining(c))
    if tatweel:
        s = s.replace(TATWEEL, '')
    if invisible:
        s = re.sub('[%s]' % INVISIBLE, '', s)
    if numerals:
        s = numerals_to_ascii(s)
    if digits in ('ascii', 'arabic'):
        for rng, base in ((DIGITS[0], 0x0660), (DIGITS[1], 0x06f0)):
            if digits == 'arabic' and rng != DIGITS[0]:
                continue
            s = re.sub('[%s]' % rng, lambda m, b=base: str(ord(m.group(0)) - b), s)
    elif digits == 'drop':
        s = re.sub('[%s%s]' % DIGITS, '', s)
    if letters:
        s = s.translate(_table(letters))
    if lower is True:
        s = s.lower()
    if strip_after is not None:
        s = re.sub(strip_after, ' ', s)
    if keep == 'all':
        out = re.sub(r'\s+', ' ', s).strip()
    elif keep == 'word':
        out = re.sub(r'\s+', ' ', re.sub(r'[^\w]+', ' ', s)).strip()
    elif keep == 'none':
        out = re.sub(r'[^\w]+', '', s)
    else:
        out = re.sub(keep, '', s)
    return out.lower() if lower == 'after' else out


def key(text):
    """The comparison form: one string, no spaces, no punctuation."""
    return fold(text)


def name_key(text):
    """The comparison form for a name a person reads, where a numeral is a numeral: `Willem II` and `Willem ٢`.

    Separate from `key()` on purpose, and it carries the letters `match_identity.norm_team` folds - the two hamza
    carriers, ؤ and ئ - because that is the form the published keys were built with, and a comparison that missed
    them would split what the published fold already joined: `الطائي` and `الطايي` are one club there. What this
    adds on top is the numerals and the invisible characters, which the published form leaves alone.
    """
    return fold(text, numerals=True, letters=LETTERS_WIDE)


def spaced(text):
    """The same fold with the words kept - for a name that is printed, not keyed."""
    return fold(text, keep='word')


def loose(text):
    """The widest marks and the full letter map: for a name read off a page that carries Quranic annotation."""
    return fold(text, marks=MARKS_WIDE, letters=LETTERS_WASLA)


def loose_spaced(text):
    """`loose()` with the words kept."""
    return fold(text, marks=MARKS_WIDE, letters=LETTERS_WASLA, keep='word')


def same_name(a, b):
    """Are these two spellings the same word? The question every copy was answering for itself."""
    fa, fb = name_key(a), name_key(b)
    return bool(fa) and fa == fb
