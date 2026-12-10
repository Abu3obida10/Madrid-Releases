#!/usr/bin/env python3
"""One display rule for a competition label, shared by every path that publishes one.

The feed glues a stage onto the competition name with a pipe ("الدوري الإنجليزي | الدرجة الأولى").
That pipe is not a separator the app splits on (the launcher has no pipe handling at all), it is just
two names joined into one string, so it is mapped to the single readable Arabic name before it can
reach a screen. The centre, the tables and the scorers alias all read this map instead of keeping
their own copy of the rule.
"""

DISPLAY_AR = {
    'الدوري الإنجليزي | الدرجة الأولى': 'دوري الدرجة الأولى الإنجليزي',
    # Owner 2026-12-08 (parent 13:56Z): the centre prints the second tier as a transliteration of the English
    # ("تشامبيون شيب"), which is a pronunciation, not an Arabic name. The feed and the centre both print
    # «دوري الدرجة الأولى الإنجليزي» elsewhere, so the source read maps it here and every path that publishes a
    # competition name - the centre, the tables, the scorers alias - gets the same name instead of each keeping
    # its own copy of the rule.
    'تشامبيون شيب': 'دوري الدرجة الأولى الإنجليزي',
    'تشامبيونز شيب': 'دوري الدرجة الأولى الإنجليزي',
}


def display_ar(label):
    """The name to show for a competition label. Unknown labels pass through untouched."""
    v = (label or '').strip()
    return DISPLAY_AR.get(v, label)

# The two names a published match row can carry for the same fact, and which one wins.
AR_NAME = 'competition_ar'
PLAIN_NAME = 'competition'
DISAGREE_NOTE = 'competition_names_disagree'


def competition_of(row, record=True):
    """The competition a match row publishes, read from one place instead of two.

    2026-12-10: the published files split in two - eight carried `competition_ar` and nine carried `competition`,
    so whichever name a reader picked, a whole camp of files read empty. Every writer now publishes both with the
    same value; this is the read side of that rule, so a reader stops choosing.

    `competition_ar` wins when the two disagree: it is the canonical Arabic name, and the other one is a copy of
    it that something failed to keep in step. The disagreement is not silently resolved - it is written on the
    row under `competition_names_disagree` with both values, so a row that carried two different names says so
    instead of quietly picking one. Measured on the published files at 2026-12-10 07:06Z: 0 rows carry both, so
    the rule has no live case yet and the first row that has one is its first real test.
    """
    if not isinstance(row, dict):
        return ''
    ar = (row.get(AR_NAME) or '').strip() if isinstance(row.get(AR_NAME), str) else ''
    plain = (row.get(PLAIN_NAME) or '').strip() if isinstance(row.get(PLAIN_NAME), str) else ''
    if ar and plain and ar != plain and record:
        row[DISAGREE_NOTE] = {AR_NAME: ar, PLAIN_NAME: plain}
    return ar or plain
