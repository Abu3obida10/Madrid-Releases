"""Every number the files publish is written in Latin digits.

Owner 2026-12-15 (parent 16:22): the owner's rule is Latin digits everywhere and Arabic-Indic digits only in the
Qur'an. `channels_frequencies.json` carried «١١٩٢٠٫٢» inside a verification note and `match_channels.json` carried
315 Arabic-Indic characters, and the app's font has no glyph for U+066B, so the card drew «11116□5» - a number that
is not there. Converting at read time would leave the file wrong for the next reader; this rewrites the text where
it is written, and `arabic_indic_left` refuses a document that still carries one.

The mapping is the one `build_match_sat_verified.py` already used for the same reason, plus the two Arabic
separators, which are the ones the font is missing.
"""
import re

DIGITS = {
    '٠': '0', '١': '1', '٢': '2', '٣': '3', '٤': '4',
    '٥': '5', '٦': '6', '٧': '7', '٨': '8', '٩': '9',
    '۰': '0', '۱': '1', '۲': '2', '۳': '3', '۴': '4',
    '۵': '5', '۶': '6', '۷': '7', '۸': '8', '۹': '9',
    '٫': '.',   # U+066B arabic decimal separator
    '٬': ',',   # U+066C arabic thousands separator
}
LEFT = re.compile('[\u0660-\u0669\u06f0-\u06f9\u066b\u066c]')


def latin_digits(text):
    """The same string with every Arabic-Indic digit and separator written in Latin."""
    if not isinstance(text, str):
        return text
    return text.translate(str.maketrans(DIGITS))


def latin_digits_everywhere(doc):
    """Rewrite every string in the document in place. Returns (strings changed, characters changed)."""
    strings = chars = 0
    stack = [doc]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            for k, v in list(node.items()):
                if isinstance(v, str):
                    fixed = latin_digits(v)
                    if fixed != v:
                        node[k] = fixed
                        strings += 1
                        chars += sum(1 for a, b in zip(v, fixed) if a != b)
                elif isinstance(v, (dict, list)):
                    stack.append(v)
        elif isinstance(node, list):
            for i, v in enumerate(node):
                if isinstance(v, str):
                    fixed = latin_digits(v)
                    if fixed != v:
                        node[i] = fixed
                        strings += 1
                        chars += sum(1 for a, b in zip(v, fixed) if a != b)
                elif isinstance(v, (dict, list)):
                    stack.append(v)
    return strings, chars


def arabic_indic_left(doc):
    """[(path, char)] for every Arabic-Indic character still in the document, so the guard can name its rows."""
    out = []
    stack = [(doc, '')]
    while stack:
        node, path = stack.pop()
        if isinstance(node, dict):
            for k, v in node.items():
                if isinstance(v, str):
                    if LEFT.search(v):
                        out.append((path + '/' + str(k), LEFT.search(v).group(0)))
                elif isinstance(v, (dict, list)):
                    stack.append((v, path + '/' + str(k)))
        elif isinstance(node, list):
            for i, v in enumerate(node):
                if isinstance(v, str):
                    if LEFT.search(v):
                        out.append((path + '[%d]' % i, LEFT.search(v).group(0)))
                elif isinstance(v, (dict, list)):
                    stack.append((v, path + '[%d]' % i))
    return out
