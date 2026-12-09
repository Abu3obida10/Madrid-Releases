#!/usr/bin/env python3
"""A placeholder is not a value.

Owner 2026-12-09 (parent 19:05): eight rows on tomorrow's list carried «غير مدرج» in the commentator field and
it was counted as a name in a report, and nine rows in the served `match_center.json` carry the same word in
`commentator_ar` right now. The shape is always the same: a source prints a word where a value would go, the
word is a sentence about absence, and every counter downstream reads it as data - a match with a commentator,
a filled field, a covered fixture.

One barrier, one list. A field that reads as a placeholder becomes `None`, and `None` is the only thing the
counters and the screen are allowed to treat as absent.
"""
import re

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
    """The value when it says something, `None` when it is a word for having nothing."""
    if value is None:
        return None
    if not isinstance(value, str):
        return value
    value = value.strip()
    if not value or PLACEHOLDER.match(value):
        return None
    return value
