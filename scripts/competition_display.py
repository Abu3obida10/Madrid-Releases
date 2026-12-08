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
