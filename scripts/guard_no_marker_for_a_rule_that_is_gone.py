#!/usr/bin/env python3
"""No row of a published document may carry the marker of a rule that no longer exists.

Owner 2026-12-18 (parent 07:52 Cairo): «حارس: صف فيه أي من `value_source_banned_*` / `banned_domain` /
`not_permitted_source` و`BANNED_HOSTS == ()` → أحمر. ماركر بيوصّف قرار ملغي بيكدب.»

The rule it pins: `publish_guard.BANNED_HOSTS` is empty, so nothing is forbidden, and a row that still says
"this source was banned" is describing a decision the owner cancelled. A marker that lies is worse than no marker,
because it reads as somebody having decided.

Measured on the served `match_h2h.json` (2026-12-18T05:39:17Z, 462 rows): 0 rows carry any of the four. The 226 rows
that carried `value_source_banned_host` + `value_source_banned_was` at 2026-12-17T08:51Z lost them when the rows were
rebuilt with real URLs, not because anything removed them: `build_match_h2h.py` never called
`strip_banned_residue.strip` until this guard's commit, which is the hole this file is the net under.

Exit 0 when the file carries none; 1 when a row carries one, naming the key, the count and the first rows. A file
that cannot be read is not a pass - it exits 1 and says so.

usage: guard_no_marker_for_a_rule_that_is_gone.py [FILE ...]   (default: match_h2h.json)
"""
import json
import os
import sys

ROOT = os.environ.get('MR_ROOT') or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import publish_guard  # noqa: E402  BANNED_HOSTS is the decision this guard asks about

RESIDUE_KEYS = publish_guard.BANNED_RESIDUE  # one list: the three keys the write is supposed to clear
PLACEHOLDER = publish_guard.NOT_PERMITTED_SOURCE
PLACEHOLDER_VALUE = PLACEHOLDER + ' (as a value)'
# the word a `reason` carries while it describes the cancelled rule: the record that says the value was dropped
# because its host was forbidden. `policy_changed_source_allowed` is not in this list on purpose - it is a true
# sentence about today (the rule changed and the value could not be put back), not a claim that a ban exists, so it
# is counted as `restore: failed` and printed with every run instead of colouring the lane red for a second defect
REASONS_OF_A_CANCELLED_RULE = ('banned_domain',)
# a record that says a value was dropped and does not say why is counted too, as its own number: it is a gap in the
# document, not a marker of the cancelled rule, and a guard that fails on both would keep the lane red for the
# second defect while the first is the one it was written for
REASONS_THAT_SAY_NOTHING = ('unrecorded', '', None)


def markers(doc):
    """{key: [path, ...]} for every residue key present, and for every value that is the placeholder.

    The key and the value are both asked: the three `value_source_banned_*` keys record a removal, and the
    placeholder records one as a word. A row that carries either says the field is forbidden.
    """
    out = {}

    def walk(node, path):
        if isinstance(node, dict):
            for key, value in node.items():
                here = path + '/' + str(key)
                if key in RESIDUE_KEYS or key == PLACEHOLDER:
                    out.setdefault(key, []).append(path or '/')
                if isinstance(value, str) and value == PLACEHOLDER:
                    out.setdefault(PLACEHOLDER_VALUE, []).append(here)
                # Owner 2026-12-18 (parent 15:48 Cairo): «الحارس يعدّ القيمة كمان مش المفتاح بس. `banned_domain` كقيمة
                # جوه `reason` لازم يبان. عدّاد بيقول ٠ و٢٤٣ مستند شايلين الكلمة هو أسوأ من مفيش عدّاد.» Measured on
                # origin/main at 00e51a0: 474 `<field>_dropped` records carried `reason: banned_domain` as a VALUE
                # while this walk found nothing, because it asked for the key `banned_domain` and never for the word.
                if key == 'reason' and value in REASONS_OF_A_CANCELLED_RULE:
                    out.setdefault(str(value), []).append(path or '/')
                walk(value, here)
        elif isinstance(node, list):
            for index, value in enumerate(node):
                walk(value, path + '/%d' % index)

    walk(doc, '')
    return out


def records_without_a_reason(doc):
    """How many `<field>_dropped` records say a value was dropped and never say why.

    Owner 2026-12-18 (parent 15:48 Cairo): «١٦٢ من ٦٣٦ عندهم `reason: null`. سجل بيقول اتشال من غير ما يقول ليه هو سجل
    مالهوش قيمة.» Measured on origin/main at 00e51a0: 162 of 636. Counted here and printed with every run, and it is
    deliberately not what this guard fails on: the red belongs to the marker of a cancelled rule, and a guard that
    also fails on a missing reason keeps the lane red for a defect it was not written to catch. The number is in the
    output so it cannot go quiet.
    """
    count = 0

    def walk(node):
        nonlocal count
        if isinstance(node, dict):
            for key, value in node.items():
                if key.endswith('_dropped') and isinstance(value, dict) and value.get('dropped'):
                    if value.get('reason') in REASONS_THAT_SAY_NOTHING:
                        count += 1
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(doc)
    return count


def records_that_could_not_be_put_back(doc):
    """How many records say the policy changed and the value still is not there.

    Counted and printed, not failed on: the row is telling the truth - the rule changed and the page it came from
    cannot be rebuilt from what the record kept. It is the size of the remaining work, and a number that only appears
    when it is zero is not a measurement.
    """
    count = 0

    def walk(node):
        nonlocal count
        if isinstance(node, dict):
            for key, value in node.items():
                if key.endswith('_dropped') and isinstance(value, dict) and value.get('restore') == 'failed':
                    count += 1
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(doc)
    return count


def match_key_at(doc, path):
    """The `match_key` of the row a path sits in, so a red names a row and not a slash-path."""
    node = doc
    for part in [p for p in path.split('/') if p]:
        try:
            node = node[int(part)] if isinstance(node, list) else node.get(part)
        except (ValueError, IndexError, AttributeError):
            return path
        if isinstance(node, dict) and node.get('match_key'):
            return str(node['match_key'])
    return path


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    paths = argv or [os.path.join(ROOT, 'match_h2h.json')]
    failed = 0
    for path in paths:
        try:
            with open(path, encoding='utf-8') as handle:
                doc = json.load(handle)
        except (OSError, ValueError) as e:
            print('::error::marker guard: %s could not be read (%r) - a file that cannot be checked is not a pass'
                  % (path, e))
            failed += 1
            continue
        if publish_guard.BANNED_HOSTS:
            # the marker describes a rule that exists: nothing here to judge, and saying so is the measurement
            print('%s: BANNED_HOSTS names %d host(s), so the marker describes a live rule - nothing to judge'
                  % (path, len(publish_guard.BANNED_HOSTS)))
            continue
        rows = len((doc or {}).get('fixtures') or [])
        found = markers(doc or {})
        total = sum(len(v) for v in found.values())
        detail = ', '.join('%s %d' % (k, len(v)) for k, v in sorted(found.items())) or 'none'
        print('%s: %d marker(s) of a rule that is gone on %d fixture row(s) (%s); %d dropped-field record(s) with '
              'no reason; %d record(s) say the policy changed and the value could not be put back'
              % (path, total, rows, detail, records_without_a_reason(doc or {}),
                 records_that_could_not_be_put_back(doc or {})))
        if not total:
            continue
        for key, places in sorted(found.items()):
            named = [match_key_at(doc, p) for p in places]
            print('  %s: %d, first %s' % (key, len(places), ', '.join(str(n) for n in named[:5])))
        print('::error::marker guard: %s carries %d marker(s) while publish_guard.BANNED_HOSTS is empty - a marker '
              'that describes a cancelled decision is a marker that lies; build_match_h2h.ready_to_publish strips it '
              'at the write' % (path, total))
        failed += 1
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
