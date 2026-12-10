#!/usr/bin/env python3
"""A placeholder is not a value.

2026-12-09: eight rows on tomorrow's list carried «غير مدرج» in the commentator field and
it was counted as a name in a report, and nine rows in the served `match_center.json` carry the same word in
`commentator_ar` right now. The shape is always the same: a source prints a word where a value would go, the
word is a sentence about absence, and every counter downstream reads it as data - a match with a commentator,
a filled field, a covered fixture.

One barrier, one list. A field that reads as a placeholder becomes `None`, and `None` is the only thing the
counters and the screen are allowed to treat as absent.

2026-12-10: this module used to keep a record as well - every value the barrier turned, with the
word that caused it, the field it was going to, the row it came from and whether a later read could undo it,
written to `health/placeholder_refusals.json`. The record had no reader: the writer and the reader were this
module, no guard and no screen opened the file, and the signal it carried was already on the centre row as its
own state (`not_listed` on 48 played fixtures with no name). A file that says somebody is watching while nobody
opens it is worse than no file, so the record is gone and the barrier stays. What went with it: the printed word
is no longer kept anywhere, and it can still be read off the page when a row needs looking at.
"""
import re
from datetime import datetime

# the words sources print where a value would go. Matched on the whole value, or as the head of it, because a
# page that has nothing to say often says it and then carries the next block's label with it
# («غير مدرج المزيد معلومات اللقاء»).
PLACEHOLDER = re.compile(
    r'^\s*(?:'
    r'غير\s*مدرج|غير\s*معروف|غير\s*متاح|غير\s*محدد|غير\s*مذكور|لم\s*يعلن(?:\s*بعد)?|لم\s*يُعلن(?:\s*بعد)?'
    r'|لا\s*معلق|لا\s*يوجد|بدون\s*معلق|فارغ'
    r'|unknown|undefined|null|none|n/?a|tbd|tba|-|—|–'
    r')\s*(?:\s|$)',
    re.I,
)


def not_a_placeholder(value):
    """The value when it says something, `None` when it is a word for having nothing.

    The arguments that used to travel with this call - the field, the row, the lane and the writer's log - existed
    only to fill the record, and the record is gone. A parameter kept and ignored would tell the next caller that
    something is being written down.
    """
    if value is None:
        return None
    if not isinstance(value, str):
        return value
    value = value.strip()
    if not value:
        return None
    if PLACEHOLDER.match(value):
        return None
    return value


_OFFSET_WITHOUT_COLON = re.compile(r'([+-]\d{2})(\d{2})$')


def is_a_time(value):
    """True when the value is a moment, `False` when it is a sentence, a word, or nothing.

    A field named for a moment promises one, and two rows carried a sentence in `read_at_utc` instead
    («منصتان على نفس الماتش بنفس المعلق؛ لا قناة أرضية معلنة»). A non-empty string is truthy, so every
    condition written as `if row.get('read_at_utc')` read the sentence as the time the page was read, and the
    join that should have replaced it skipped the row because the field looked full.

    ISO 8601 accepts an offset written `+0200` as well as `+02:00`, so both are a time here; Python 3.10's
    `fromisoformat` refuses the first, and a check that refused it would report 27 good values as defects.
    `2026-12-05 10:30 Cairo` is not a time: a zone name is not an offset.
    """
    if not isinstance(value, str):
        return False
    s = value.strip()
    if not s:
        return False
    if s.endswith('Z'):
        s = s[:-1] + '+00:00'
    m = _OFFSET_WITHOUT_COLON.search(s)
    if m and ':' not in s[-6:]:
        s = s[:m.start()] + m.group(1) + ':' + m.group(2)
    try:
        datetime.fromisoformat(s)
        return True
    except ValueError:
        return False
