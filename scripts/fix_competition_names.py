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
import os
import re
import sys

CH = '/downloads/match_channels.json'
CT = '/downloads/match_center.json'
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


def round_shape(v):
    """Round text keeps the source's words, only the separator becomes brackets: الجولة 14 - مباراة الذهاب
    becomes الجولة 14 (مباراة الذهاب). Owner 2026-12-06 04:09Z: change the shape, never the meaning."""
    head, tail = split(v)
    if head is None or not tail:
        return None
    return '%s (%s)' % (head, tail)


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
    # round text: the stage stays exactly as the source wrote it, only the separator becomes brackets
    rounds = 0
    for m in rows:
        rnd = (m.get('round_ar') or '').strip()
        if not rnd:
            continue
        shaped = round_shape(rnd)
        if shaped and shaped != rnd:
            m['round_ar'] = shaped
            m['round_note'] = 'was "%s" in the feed' % rnd
            rounds += 1
    if rounds:
        print('fix_competition_names: %d round_ar value(s) reshaped (brackets, same words)' % rounds)
        notes.append('%d round_ar value(s) reshaped to brackets, same words' % rounds)
    # the centre carries its own competition name, and the app reads it there too: clean it the same way
    cdoc = json.load(open(CT, encoding='utf-8'))
    cfixed = 0
    for r in cdoc.get('matches') or []:
        comp = (r.get('competition_ar') or '').strip()
        if not comp:
            continue
        head, tail = split(comp)
        if head is None:
            continue
        r['competition_ar'] = head
        if tail and not r.get('round_ar'):
            r['round_ar'] = tail
        r['competition_note'] = 'was "%s" in the feed' % comp
        notes.append('centre %s: "%s" -> "%s"' % (r.get('match_key'), comp, head))
        cfixed += 1
    if cfixed:
        json.dump(cdoc, open(CT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print('fix_competition_names: %d centre competition_ar value(s) renamed' % cfixed)
    if not notes:
        print('fix_competition_names: no separator in any competition')
        open(NOTES, 'w', encoding='utf-8').write('')
        return 0
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import feed_stamp
    feed_stamp.save_feed(CH, doc, scope=feed_stamp.scope_for(CH, 'fix_competition_names'))
    print('fix_competition_names: %d row(s) renamed' % len(notes))
    for n in notes:
        print('   ' + n)
    open(NOTES, 'w', encoding='utf-8').write('; '.join(notes))
    return 0


if __name__ == '__main__':
    sys.exit(main())
