"""No field named `_ar` carries a Latin spelling.

Owner rule 2026-12-11 (parent): "الحقل اللي اسمه `_ar` ممنوع يحتوي لاتيني؛ لو مفيش عربي يتكتب `null` + السبب". A
mechanical rule, not a decision per row, and it is the same rule on every document this tree publishes: a value
written in Latin under a field named Arabic is a value in the wrong field, and the screen draws what it is handed.

A value in the wrong field moves to the field for its script when that field is empty, is dropped when the other
field already states it, and is dropped with a reason when there is nowhere to move it. Two different values for one
thing stay a question for a person: they are reported as conflicts and left alone.

**Every run reports how many fields it looked at.** A guard that walks a collection and says "fine" without saying
how many rows it saw cannot tell "nothing to fix" from "I never reached a row" - and on 2026-12-11 one guard in this
tree had been green for a day while reading `players.<side>` as a list, so it never reached a single star row and
2,699 Latin names stayed under `name_ar`.
"""
import re

from name_script import script_of

# The Latin field that carries the same value as an `_ar` field, where the document has one. A pair that is not here
# has no Latin home, and its value is dropped with a reason instead of being written into a field the app does not read.
PAIRS = {
    'name_ar': 'name_latin', 'player_ar': 'player_latin', 'assist_ar': 'assist_latin',
    'player_out_ar': 'player_out_latin', 'city_ar': 'city', 'country_ar': 'country',
    'team_ar': 'team_name_latin', 'venue_ar': 'venue_latin', 'stadium_ar': 'stadium',
    'competition_ar': 'competition_latin', 'competition_full_ar': 'competition_full_latin',
    'status_label_ar': 'status_label_latin', 'label_ar': 'label_latin', 'position_ar': 'position_latin',
    'group_name_ar': 'group_name_latin', 'alt_ar': 'alt_latin', 'round_ar': 'round_latin',
    'channel_ar': 'channel_latin', 'city_name_ar': 'city_name_latin', 'name_full_ar': 'name_full_latin',
    'coach_ar': 'coach_latin',
}
# Fields that end in `_ar` and are not names: `no_source_ar` states that no Arabic source exists, and emptying it
# would delete the information it carries. The parent drew this line on 2026-12-11.
EXEMPT = {'no_source_ar'}
# Subtrees that record what a document used to say, or what a source is called: not values the screen draws, and a
# Latin word inside one of them is a record, not a name.
SKIP = {'absent', 'absent_dropped', 'coverage', 'provenance', 'sources', 'note', 'rule', 'reason', 'renderings',
        'values', 'stopped_removed', 'rekey', 'key_map', 'counts', 'source_urls'}

_WS = re.compile(r'\s+')


def _fold(value):
    return _WS.sub(' ', str(value or '').strip()).casefold()


def field_pairs(doc):
    """Every (path, dict, `_ar` key, Latin key) in the document, bookkeeping subtrees excluded."""
    out = []
    stack = [('', doc)]
    while stack:
        path, node = stack.pop()
        if isinstance(node, dict):
            for k, v in list(node.items()):
                sub = '%s.%s' % (path, k) if path else str(k)
                if isinstance(v, str):
                    if k.endswith('_ar') and k not in EXEMPT:
                        out.append((sub, node, k, PAIRS.get(k)))
                elif k not in SKIP:
                    stack.append((sub, v))
        elif isinstance(node, list):
            for i, x in enumerate(node):
                stack.append(('%s[%d]' % (path, i), x))
    return out


def scrub(doc, absent=None):
    """Apply the rule to the whole document. Returns the counts, including how many fields were looked at."""
    absent = absent if absent is not None else {}
    moved, removed, dropped, conflicts = [], [], [], []
    scanned = 0
    for path, blk, ar_key, latin_key in field_pairs(doc):
        value = blk.get(ar_key)
        scanned += 1
        if script_of(value) != 'latin':
            continue
        other = blk.get(latin_key) if latin_key else None
        if other and script_of(other) == 'latin':
            if _fold(other) == _fold(value):
                blk[ar_key] = None
                absent[path] = ('the same value is already published under %s in the script it is written in'
                                % latin_key)
                dropped.append(path)
            else:
                conflicts.append(path)
            continue
        if latin_key and not other:
            blk[latin_key] = value
            blk[ar_key] = None
            absent[path] = ('the source states this field in Latin script, so the value is published under %s and '
                            'no Arabic spelling is invented' % latin_key)
            moved.append(path)
            continue
        blk[ar_key] = None
        blk[ar_key + '_absent'] = 'no_arabic_reading: the source states this field in Latin script only'
        absent[path] = ('the source states this field in Latin script and there is no field for that script here, '
                        'so it is published empty with this reason')
        dropped.append(path)
    return {'moved': moved, 'removed': removed, 'dropped': dropped, 'conflicts': conflicts, 'scanned': scanned}


def report(label, counts):
    """One line per document set: how many fields were looked at, and what the rule did to them."""
    print('%s: %d field(s) ending in _ar looked at | %d moved to the Latin field | %d dropped (already stated or '
          'nowhere to move) | %d conflict(s) left for a person'
          % (label, counts.get('scanned', 0), len(counts.get('moved') or []),
             len(counts.get('dropped') or []) + len(counts.get('removed') or []),
             len(counts.get('conflicts') or [])))
    return counts


# Letters an Arabic keyboard produces and the app's font does not draw. Android falls back to the system face for
# the one glyph, so the letter prints at a different weight inside a name that is otherwise one face.
#
# 2026-12-11 (parent): two of them are the same letter written on a Persian keyboard and are pure normalisation -
# U+06A9 ARABIC LETTER KEHEH is the same letter as U+0643 ARABIC LETTER KAF, U+06CC FARSI YEH the same as U+064A
# YEH. The other two are not: U+06AF GAF and U+0686 TCHEH are different letters from غ and تش, and turning one into
# the other is a decision about a name, which belongs in a name table and not in a normalisation pass.
ARABIC_LETTER_MAP = {
    '\u06a9': '\u0643',  # ک -> ك
    '\u06cc': '\u064a',  # ی -> ي
}
WITHOUT_GLYPH = {
    '\u06a9': 'ک',
    '\u06cc': 'ی',
    '\u06af': 'گ',
    '\u0686': 'چ',
}


def arabic_chars_without_glyph(doc):
    """How many letters the app's font cannot draw, per letter, in the fields that are published as Arabic.

    Counted over the same field set the rule runs on, so the number and the pass cannot drift apart. It is printed
    before and after the pass, because "we normalised them" is a claim and two numbers are the evidence.
    """
    out = {}
    for path, blk, ar_key, _latin in field_pairs(doc):
        value = blk.get(ar_key)
        if not isinstance(value, str):
            continue
        for ch, label in WITHOUT_GLYPH.items():
            n = value.count(ch)
            if n:
                out[label] = out.get(label, 0) + n
    return out


def normalise_arabic_letters(doc):
    """Write the two letters that only differ by keyboard into the letter the font has. Returns the counts.

    A normalisation, not a translation: the word is unchanged and so is the meaning. Only the two letters in
    ARABIC_LETTER_MAP are touched; گ and چ stay exactly where they are, because changing those changes the name.
    """
    before = arabic_chars_without_glyph(doc)
    changed = 0
    for path, blk, ar_key, _latin in field_pairs(doc):
        value = blk.get(ar_key)
        if not isinstance(value, str):
            continue
        fixed = value
        for src, dst in ARABIC_LETTER_MAP.items():
            if src in fixed:
                fixed = fixed.replace(src, dst)
        if fixed != value:
            blk[ar_key] = fixed
            changed += 1
    after = arabic_chars_without_glyph(doc)
    return {'changed_strings': changed, 'before': before, 'after': after}
