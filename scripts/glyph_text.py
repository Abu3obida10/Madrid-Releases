"""The one place that makes published Arabic text drawable in the font the launcher draws with.

Owner 2026-12-12 (parent): the glyph review measured the published data against the three Tajawal
faces the app draws with, and five codepoints the data actually shows have no glyph in any of them:
U+06A9 ک, U+06CC ی, U+06AF گ, U+0686 چ, U+066B ٫. Android fills a missing glyph from the platform
face (Noto Naskh), so one letter inside a name comes out in another weight and shape - the thing he
sees on the TV. The fix he chose is normalisation in the data, not a fourth font: the APK is 5.5 MB
against a 5.6 MB ceiling and there is no room for a face.

What is normalised, and why each one is safe:

  * U+06A9 ک -> U+0643 ك and U+06CC ی -> U+064A ي. The Persian form of the same letter: the name
    does not change, and neither does what it means.
  * U+066B ٫ -> `.` between two digits, else the Arabic comma ، U+060C. A separator, not a letter.

What is NOT normalised, and why:

  * Latin extended. `Lech Poznań` -> `Lech Poznan` and `Türksat 4A` -> `Turksat 4A` are not a
    normalisation, they are a misspelling: ń and ü are the correct letters of the name. A letter
    drawn in the platform face is a shape he may notice; a club name spelled wrong is a mistake he
    will read and blame the app for. Owner 2026-12-12 (parent): "كل حرف لاتيني موسّع: يتسايب زي ما
    هو. خط النظام بيرسمه، وشكله مختلف شوية - ده أرحم بكتير من اسم غلط."
  * U+06AF گ and U+0686 چ. `گل گهر سيرجان` is a real Iranian club and changing its گ would misspell
    the club. Kept, drawn by the fallback face, and held to a written ceiling by the app's test.
  * a URL. `source_url` carries the source's own spelling; the address is what the source answers
    at, not text a screen draws, and folding a letter in it breaks it.
  * a dictionary key. The screen draws values. `player_names_ar.json` is keyed by the Latin name
    exactly as the feed prints it, and the app looks it up as `state.value[name.trim()]`: the key
    and the printed name have to stay byte-identical, so neither side is touched.

`normalize_doc` returns what it changed, per rule, with before/after examples: a normalisation
nobody can count is a normalisation nobody can review.
"""
import re

# --- the rules ---------------------------------------------------------------------------------

#: Arabic letters that are the same letter in another form. Codepoint -> replacement.
ARABIC_MAP = {
    0x06A9: '\u0643',   # ک ARABIC LETTER KEHEH        -> ك ARABIC LETTER KAF
    0x06CC: '\u064A',   # ی ARABIC LETTER FARSI YEH    -> ي ARABIC LETTER YEH
}

#: Letters that stay: a real name decision, drawn by the platform's fallback face.
KEPT = {
    0x06AF: 'U+06AF گ kept: «گل گهر سيرجان» is a real Iranian club and folding the گ misspells it '
            '(parent 2026-12-12)',
    0x0686: 'U+0686 چ kept: it appears inside a transliterated ground name and a correction note, '
            'and there is no replacement letter that keeps the name (parent 2026-12-12)',
}

#: The Arabic decimal separator, which the font does not draw.
DECIMAL_SEPARATOR = 0x066B

_URL = re.compile(r'^[A-Za-z][A-Za-z0-9+.\-]*://')
_DIGITS = set(range(0x30, 0x3A)) | set(range(0x660, 0x66A))


def is_url(value):
    """An address, not text a screen draws. A source URL keeps the source's own spelling."""
    return bool(_URL.match(str(value or '').strip()))


def is_arabic_script(cp):
    return (0x0600 <= cp <= 0x06FF or 0x0750 <= cp <= 0x077F or 0x08A0 <= cp <= 0x08FF
            or 0xFB50 <= cp <= 0xFDFF or 0xFE70 <= cp <= 0xFEFF)


def is_latin_extended(cp):
    """Latin letters that carry an accent. Not normalised - counted, so the fallback stays visible."""
    return 0x00C0 <= cp <= 0x024F or 0x1E00 <= cp <= 0x1EFF


def normalize_string(value):
    """One string through the rules. Returns (text, {rule: hits}); no rule hit returns the same text."""
    text = str(value)
    hits = {}
    out = []
    for i, ch in enumerate(text):
        cp = ord(ch)
        if cp in ARABIC_MAP:
            out.append(ARABIC_MAP[cp])
            hits['arabic_letter_form'] = hits.get('arabic_letter_form', 0) + 1
        elif cp == DECIMAL_SEPARATOR:
            prev_digit = i > 0 and ord(text[i - 1]) in _DIGITS
            next_digit = i + 1 < len(text) and ord(text[i + 1]) in _DIGITS
            out.append('.' if prev_digit and next_digit else '\u060C')
            hits['decimal_separator'] = hits.get('decimal_separator', 0) + 1
        else:
            out.append(ch)
    if not hits:
        return text, {}
    return ''.join(out), hits


def _walk(node, path, report):
    """Rewrite every string value in place. Keys are never touched: the app joins on some of them."""
    if isinstance(node, dict):
        for k, v in list(node.items()):
            here = '%s.%s' % (path, k) if path else str(k)
            if isinstance(v, str):
                if is_url(v):
                    continue
                new, hits = normalize_string(v)
                if hits:
                    node[k] = new
                    report['values'] += 1
                    for rule, n in hits.items():
                        slot = report['rules'][rule]
                        slot['hits'] += n
                        slot['values'] += 1
                        if len(slot['examples']) < 5:
                            slot['examples'].append({'path': here, 'before': v, 'after': new})
            elif isinstance(v, (dict, list)):
                _walk(v, here, report)
    elif isinstance(node, list):
        for i, x in enumerate(node):
            _walk(x, '%s[%d]' % (path, i), report)


def _blank_report():
    return {
        'values': 0,
        'rules': {
            'arabic_letter_form': {'rule': 'U+06A9 -> U+0643, U+06CC -> U+064A', 'values': 0, 'hits': 0,
                                   'examples': []},
            'decimal_separator': {'rule': 'U+066B -> . between digits, else ، U+060C', 'values': 0, 'hits': 0,
                                  'examples': []},
        },
    }


def normalize_doc(doc, name=None):
    """Normalise every string value in a document. Returns {'values': n, 'rules': {...}}; empty means no change.

    `name` is accepted so the write path can pass the file it is saving; no rule reads it today.
    """
    report = _blank_report()
    _walk(doc, '', report)
    return report


def _values(doc):
    """Every string a screen can draw: values, not keys, and not a URL."""
    def visit(node, path):
        if isinstance(node, dict):
            for k, v in node.items():
                here = '%s.%s' % (path, k) if path else str(k)
                if isinstance(v, str):
                    if not is_url(v):
                        yield v, here
                elif isinstance(v, (dict, list)):
                    for item in visit(v, here):
                        yield item
        elif isinstance(node, list):
            for i, x in enumerate(node):
                for item in visit(x, '%s[%d]' % (path, i)):
                    yield item
    return visit(doc, '')


def missing_in_doc(doc, covered, name=None):
    """Arabic-script codepoints a document draws that the UI font does not, excluding the kept ones.

    `covered` is the set of codepoints every UI face maps (`scripts/glyph_coverage.json`). Returns
    {codepoint: [paths]} - the value's path, so a failure names where the letter is, not only that it
    exists. Latin extended is deliberately out of scope here: `latin_fallback_in_doc` counts it.
    """
    found = {}
    for value, path in _values(doc):
        for ch in value:
            cp = ord(ch)
            if is_arabic_script(cp) and cp not in covered and cp not in KEPT:
                found.setdefault(cp, []).append(path)
    return found


def latin_fallback_in_doc(doc, covered):
    """Accented Latin letters the font does not draw. Counted, never folded: the spelling is the name."""
    found = {}
    for value, path in _values(doc):
        for ch in value:
            cp = ord(ch)
            if is_latin_extended(cp) and cp not in covered:
                found.setdefault(cp, []).append(path)
    return found


def residue_in_doc(doc):
    """Occurrences of the letters kept on purpose, so a reviewer sees the size of the trade."""
    counts = {}
    for value, _path in _values(doc):
        for ch in value:
            if ord(ch) in KEPT:
                counts[ord(ch)] = counts.get(ord(ch), 0) + 1
    return counts
