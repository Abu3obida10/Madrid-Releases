#!/usr/bin/env python3
"""One competition name per row, never a separator the generator left behind.

Owner 2026-12-06 04:08Z: a card read "الدوري الإنجليزي | الدرجة الأولى" - two names joined by a pipe, straight from
the feed into the screen. The rule: a competition carries one readable name. Where the feed glued a stage onto it
("كأس ملك إسبانيا - دور الـ 32"), the stage moves to round_ar if round_ar is empty, and the competition keeps the
name alone. Anything still carrying a separator is cut at the separator and reported, never published as it came.

Known pairs are mapped explicitly; everything else falls back to the cut, and every change is printed so the cycle
can record it in cycle_decisions.
"""
import json
import re
import sys

CH = '/downloads/match_channels.json'
NOTES = '/tmp/competition_notes.txt'
SEPS = ('|', ' - ', ' – ', ' — ', ' / ')
MAP = {
    'الدوري الإنجليزي | الدرجة الأولى': ('دوري الدرجة الأولى الإنجليزي', None),
}


def split(v):
    for s in SEPS:
        if s in v:
            head, _, tail = v.partition(s)
            return head.strip(), tail.strip()
    return None, None


def main():
    doc = json.load(open(CH, encoding='utf-8'))
    rows = doc.get('matches') or []
    notes = []
    for m in rows:
        comp = (m.get('competition') or '').strip()
        if not comp:
            continue
        if comp in MAP:
            new, rnd = MAP[comp]
            m['competition'] = new
            if rnd and not m.get('round_ar'):
                m['round_ar'] = rnd
            m['competition_note'] = 'was "%s" in the feed' % comp
            notes.append('%s: "%s" -> "%s"' % (m.get('match_key'), comp, new))
            continue
        head, tail = split(comp)
        if head is None:
            continue
        m['competition'] = head
        if tail and not m.get('round_ar'):
            m['round_ar'] = tail
        m['competition_note'] = 'was "%s" in the feed' % comp
        notes.append('%s: "%s" -> "%s" (stage -> round_ar "%s")' % (m.get('match_key'), comp, head, tail))
    if not notes:
        print('fix_competition_names: no separator in any competition')
        open(NOTES, 'w', encoding='utf-8').write('')
        return 0
    json.dump(doc, open(CH, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('fix_competition_names: %d row(s) renamed' % len(notes))
    for n in notes:
        print('   ' + n)
    open(NOTES, 'w', encoding='utf-8').write('; '.join(notes))
    return 0


if __name__ == '__main__':
    sys.exit(main())
