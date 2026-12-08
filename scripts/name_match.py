"""Matching an Arabic name against a phrase: whole words, never a substring.

Owner 2026-12-09 (parent 00:40 EET): "أي مطابقة أسماء في المشروع ده ما تستخدمش `in` على نص عربي - التطبيع والحدود
بتاعة الكلمة قبل أي مقارنة."

`in` on an Arabic string is a substring test, and a substring test has no word boundary: «ثمانية» sits inside
«ثمانية 2» and inside «تطبيق ثمانية», so a platform table that names «ثمانية» claimed all three. That is how one field
ended up written by two lanes with different answers, and how three rows lost a value on the way out.

normalise() folds the spellings a reader does not distinguish (hamza forms, taa marbuta, alef maqsura, tatweel,
harakat, Arabic-Indic digits) and collapses everything that is not a letter or a digit into a single space. words()
then gives the name as a list of whole words, and find_phrase() asks whether a phrase sits at word boundaries. The
separators are kept as separators, so «بي إن» stays two words and still matches «بي إن سبورت 1» - the phrase is the
first two words, not a fragment of the third.
"""
import re

_ARABIC_DIGITS = {'٠': '0', '١': '1', '٢': '2', '٣': '3', '٤': '4', '٥': '5', '٦': '6', '٧': '7', '٨': '8', '٩': '9'}
_FOLD = (('أ', 'ا'), ('إ', 'ا'), ('آ', 'ا'), ('ٱ', 'ا'), ('ى', 'ي'), ('ة', 'ه'), ('ؤ', 'و'), ('ئ', 'ي'))


def normalise(text):
    """Lower case, folded letters, Arabic-Indic digits as ASCII, every run of separators as one space."""
    s = str(text or '').strip().lower()
    s = re.sub(r'[\u064b-\u0652\u0640]', '', s)          # harakat and tatweel
    for a, b in _FOLD:
        s = s.replace(a, b)
    for a, b in _ARABIC_DIGITS.items():
        s = s.replace(a, b)
    s = re.sub(r'[^0-9a-z\u0621-\u06ff]+', ' ', s)
    return ' '.join(s.split())


def words(text):
    """The name as whole words, normalised. 'ثمانية 2' -> ['ثمانيه', '2']."""
    n = normalise(text)
    return n.split(' ') if n else []


def find_phrase(name, phrase):
    """True when every word of `phrase` appears in `name` as consecutive whole words."""
    want = words(phrase)
    have = words(name)
    if not want or not have or len(want) > len(have):
        return False
    for i in range(len(have) - len(want) + 1):
        if have[i:i + len(want)] == want:
            return True
    return False
