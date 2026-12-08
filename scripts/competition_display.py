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
}


def display_ar(label):
    """The name to show for a competition label. Unknown labels pass through untouched."""
    v = (label or '').strip()
    return DISPLAY_AR.get(v, label)
