#!/usr/bin/env python3
"""A field that stops being written is not a smaller number: it is a fact that left the file.

Parent 2026-12-11 07:00: "الحارس يقارن present و non-null كرقمين منفصلين، مش رقم واحد. اللى ورّطنى هو إن الاتنين
اتكتبوا كأنهم حاجة واحدة. حارس بيدّى رقم واحد هيعمل نفس الغلط تانى." and "moving=False — مفتاح اختفى يفشل دايماً."

Why it exists: on 2026-12-11 a rebuild of match_center.json was read as having dropped `state_origin` from 459 rows.
It had not - the key was still on 460 of 799 rows before and 467 of 806 after, and the value was null on 798 of them
both times. The two numbers that were compared were a key-presence count and a non-null count, and one number for
two different facts is what turned a correct file into an alarm. This guard keeps them apart on purpose: every line
prints `present` and `non-null` as two numbers with their names, and a fall in either one fails.

What fails the run, always and at any size:
  * a key the previous file carried on any row and this one does not carry at all (GONE) - unless it is an absence
    record whose value arrived: a key named `X_absent` that is gone while `X` non-null rose is CURED, which is the
    file working, and it is reported by name without failing. The 2026-12-11 rebuild did exactly this:
    `stadium_ar_absent` went 205 -> 0 because `stadium_ar` non-null went 594 -> 681.
What fails only under --strict:
  * a key whose `present` count fell (FEWER);
  * a key whose `non-null` count fell (EMPTIER).
Measured 2026-12-11 on the two published centres either side of the 04:49Z rebuild, strict mode fired four times and
all four were legitimate: `stadium_ar` non-null rose 594 -> 681 while `stadium_ar_absent` fell 205 -> 125, because
eighty rows gained a stadium and their absence marker went with it. A marker that disappears when the value arrives
is the file working, so that is not the default verdict - but both numbers are printed on every line, so the reader
sees the movement whether or not it fails.

There is no `moving` flag. A field that vanishes is never an improvement, so GONE fails at any size - this is the
opposite of a baseline guard, where a number that tracks the data may come down.

A field that is present on every row and empty on most of them never shows up in a diff: it was already like that
last time. `THIN` is printed for it on every run, no comparison needed. On 2026-12-11 `kickoff_source` was on 763 of
806 rows and non-null on 330: `present` was complete, `non-null` had been falling for days, and no comparison of two
consecutive files could see it. `THIN` is how a standing gap gets said instead of accumulating quietly.

THIN only looks at fields that are on THIN_MIN_PRESENT of the rows. A field written on one kind of row - a
correction, a postponement, a pin - is specialised, not short, and 114 of 197 fields on the served centre were THIN
when the rule asked for half: the alert said nothing because it said everything. A field on most rows with most of
its values empty is a field writing itself short.

A fall that is not a failure is still a thing to say out loud. Every run writes its full table to --report, that
report rides with every upload, and --previous-report names which EMPTIER lines are new since the last one: a field
that was already emptier last time is STANDING, one that is emptier for the first time is NEW and gets named in the
message that carries the upload. Reporting is not failing - the difference between a guard that closes the lane and
a guard that works.

Usage: field_set_guard.py --current FILE --previous FILE [--json] [--report OUT] [--previous-report IN] [--strict]
       field_set_guard.py --current FILE --previous-rev REV[:PATH] [--path match_center.json] [same]
Exit 0 when no field was lost, 1 when one was, 2 when a file could not be read.
"""
import argparse
import collections
import json
import subprocess
import sys


def load(path=None, rev=None, rel='match_center.json'):
    if rev:
        out = subprocess.run(['git', 'show', '%s:%s' % (rev, rel)], capture_output=True, text=True)
        if out.returncode != 0:
            raise OSError(out.stderr.strip() or 'git show failed')
        return json.loads(out.stdout)
    with open(path, encoding='utf-8') as fh:
        return json.load(fh)


SHOW = 15  # THIN is a standing list, not an alarm: the text shows the worst, the report keeps all
THIN_MIN_PRESENT = 0.80  # a field on fewer rows than this is specialised, not short


def field_counts(doc):
    """({key: rows carrying the key}, {key: rows whose value is not None}, row count)."""
    rows = doc.get('matches') or doc.get('rows') or []
    present, nonnull = collections.Counter(), collections.Counter()
    for r in rows:
        for k, v in r.items():
            present[k] += 1
            if v is not None:
                nonnull[k] += 1
    return present, nonnull, len(rows)


def cured(k, p_nonnull, c_nonnull):
    """An absence record that is gone because the value arrived. `X_absent` gone while `X` non-null rose."""
    if not k.endswith('_absent'):
        return False
    base = k[:-len('_absent')]
    return c_nonnull.get(base, 0) > p_nonnull.get(base, 0)


def compare(prev_doc, cur_doc, out=print, strict=False, standing=()):
    """standing: field names already reported as emptier by the previous run's report."""
    p_present, p_nonnull, p_rows = field_counts(prev_doc)
    c_present, c_nonnull, c_rows = field_counts(cur_doc)
    out('rows: previous %d, current %d' % (p_rows, c_rows))
    out('%-34s %8s %8s   %8s %8s' % ('field', 'present', '', 'non-null', ''))
    out('%-34s %8s %8s   %8s %8s' % ('', 'prev', 'now', 'prev', 'now'))
    lost = []
    for k in sorted(set(p_present) | set(c_present)):
        before, now = p_present.get(k, 0), c_present.get(k, 0)
        nbefore, nnow = p_nonnull.get(k, 0), c_nonnull.get(k, 0)
        if cured(k, p_nonnull, c_nonnull) and (now < before or nnow < nbefore):
            out('CURED    %-34s %8d %8d   %8d %8d' % (k, before, now, nbefore, nnow))
        elif before and not now:
            out('GONE     %-34s %8d %8d   %8d %8d' % (k, before, now, nbefore, nnow))
            lost.append((k, 'gone'))
        elif before and now < before:
            out('FEWER    %-34s %8d %8d   %8d %8d' % (k, before, now, nbefore, nnow))
            if strict:
                lost.append((k, 'present fell'))
        elif nbefore and nnow < nbefore:
            tag = 'STANDING' if k in standing else 'NEW'
            out('EMPTIER  %-34s %8d %8d   %8d %8d   %s' % (k, before, now, nbefore, nnow, tag))
            if strict:
                lost.append((k, 'non-null fell'))
        elif not before and now:
            out('NEW      %-34s %8d %8d   %8d %8d' % (k, before, now, nbefore, nnow))
        else:
            out('ok       %-34s %8d %8d   %8d %8d' % (k, before, now, nbefore, nnow))
    thin = [k for k in sorted(c_present)
            if c_present.get(k, 0) >= THIN_MIN_PRESENT * max(c_rows, 1)
            and c_nonnull.get(k, 0) * 2 < c_present.get(k, 0)]
    if thin:
        ranked = sorted(thin, key=lambda k: -100.0 * (c_present[k] - c_nonnull.get(k, 0)) / c_present[k])
        out('')
        out('THIN %d field(s) on %d%%+ of rows and empty on more than half of them (standing, not a change):'
            % (len(thin), round(THIN_MIN_PRESENT * 100)))
        for k in ranked[:SHOW]:
            out('THIN     %-34s %8s %8s   %8d %8d   %d%% empty'
                % (k, '', '', c_present[k], c_nonnull.get(k, 0),
                   round(100.0 * (c_present[k] - c_nonnull.get(k, 0)) / c_present[k])))
        if len(thin) > SHOW:
            out('THIN     ... %d more in the report' % (len(thin) - SHOW))
    return lost


def write_report(path, prev_doc, cur_doc, lost, strict, standing=()):
    p_present, p_nonnull, p_rows = field_counts(prev_doc)
    c_present, c_nonnull, c_rows = field_counts(cur_doc)
    keys = sorted(set(p_present) | set(c_present))
    cured_ = [k for k in keys if cured(k, p_nonnull, c_nonnull)
              and (c_present.get(k, 0) < p_present.get(k, 0) or c_nonnull.get(k, 0) < p_nonnull.get(k, 0))]
    gone = [k for k in keys if p_present.get(k, 0) and not c_present.get(k, 0) and k not in cured_]
    fewer = [k for k in keys if p_present.get(k, 0) and c_present.get(k, 0) < p_present.get(k, 0) and k not in cured_]
    emptier = [k for k in keys if p_nonnull.get(k, 0) and c_nonnull.get(k, 0) < p_nonnull.get(k, 0)]
    thin = [k for k in keys if c_present.get(k, 0) >= THIN_MIN_PRESENT * max(c_rows, 1)
            and c_nonnull.get(k, 0) * 2 < c_present.get(k, 0)]
    doc = {
        'rows': {'previous': p_rows, 'current': c_rows},
        'thin': thin,
        'thin_detail': {k: {'present': c_present[k], 'non_null': c_nonnull.get(k, 0),
                            'percent_empty': round(100.0 * (c_present[k] - c_nonnull.get(k, 0)) / c_present[k])}
                        for k in thin},
        'fields': {k: {'present': [p_present.get(k, 0), c_present.get(k, 0)],
                       'non_null': [p_nonnull.get(k, 0), c_nonnull.get(k, 0)]} for k in keys},
        'gone': gone, 'cured': cured_, 'fewer': fewer, 'emptier': emptier,
        'emptier_new': [k for k in emptier if k not in standing and k not in cured_],
        'emptier_standing': [k for k in emptier if k in standing and k not in cured_],
        'strict': bool(strict),
        'lost': [{'field': k, 'why': w} for k, w in lost],
    }
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
    return doc


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--current', required=True)
    ap.add_argument('--previous', default=None)
    ap.add_argument('--previous-rev', default=None)
    ap.add_argument('--path', default='match_center.json')
    ap.add_argument('--strict', action='store_true', help='also fail when a per-row count falls')
    ap.add_argument('--report', default=None, help='write the full table here, for attaching to the upload')
    ap.add_argument('--previous-report', default=None,
                    help="the last upload's report: an EMPTIER line in both is STANDING, a new one is NEW")
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    try:
        prev = load(a.previous, a.previous_rev, a.path)
        cur = load(a.current)
    except (OSError, ValueError) as e:
        sys.stderr.write('field_set_guard: %s\n' % e)
        return 2
    if a.json:
        p_present, p_nonnull, p_rows = field_counts(prev)
        c_present, c_nonnull, c_rows = field_counts(cur)
        print(json.dumps({'rows': {'previous': p_rows, 'current': c_rows},
                          'present': {k: [p_present.get(k, 0), c_present.get(k, 0)]
                                      for k in sorted(set(p_present) | set(c_present))},
                          'non_null': {k: [p_nonnull.get(k, 0), c_nonnull.get(k, 0)]
                                       for k in sorted(set(p_nonnull) | set(c_nonnull))}},
                         ensure_ascii=False, indent=1))
        return 1 if compare(prev, cur, out=lambda *x: None, strict=a.strict) else 0
    standing = set()
    if a.previous_report:
        try:
            with open(a.previous_report, encoding='utf-8') as fh:
                standing = set(json.load(fh).get('emptier') or [])
        except (OSError, ValueError):
            print("WARN field_set_guard: an input could not be read; nothing measured here, and the run continues")
            standing = set()
    lost = compare(prev, cur, strict=a.strict, standing=standing)
    if a.report:
        write_report(a.report, prev, cur, lost, a.strict, standing)
    if lost:
        print('FAIL %d field(s) lost: %s' % (len(lost), ', '.join('%s (%s)' % x for x in lost)))
        return 1
    print('OK no field was lost')
    return 0


if __name__ == '__main__':
    sys.exit(main())
