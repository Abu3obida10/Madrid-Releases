#!/usr/bin/env python3
"""How many Arabic-Indic digits each published file carries, with the Qur'an excluded by name.

Owner 2026-12-19 (parent): "Latin digits everywhere; Arabic-Indic only in Qur'anic content." Measured on the served
files that day: match_satellite_verified 1825, match_satellite 1086, competition_scorers 378, channels_frequencies
65, player_names_ar 29, news 4, competition_standings 2, channel_alias_ar 1, match_table 1 - and match_center zero,
so the defect lives in particular generators, not everywhere.

The exclusion is by name, not by guessing: a file whose name or one of whose top-level keys names the Qur'an keeps
its digits. Everything else answers with a number, and the number a reader acts on is the one printed per file.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

ARABIC_INDIC = re.compile('[\u0660-\u0669\u06F0-\u06F9]')

# the one exception, named rather than inferred
QURAN_NAMES = ('quran', 'qur_an', 'القرآن', 'قرآن')


def is_quran(name, doc=None):
    if any(marker in str(name).lower() for marker in QURAN_NAMES):
        return True
    if isinstance(doc, dict):
        return any(any(marker in str(k).lower() for marker in QURAN_NAMES) for k in doc)
    return False


def count_in(text):
    return len(ARABIC_INDIC.findall(text or ''))


def count_in_file(path):
    try:
        with open(path, encoding='utf-8') as handle:
            text = handle.read()
    except (OSError, UnicodeDecodeError):
        return None
    return count_in(text)


def report(paths, root=None):
    """{file: count} for every file, with the Qur'an named apart. A file that cannot be read is `None`, not 0."""
    root = root or ROOT
    out = {}
    for name in paths:
        path = name if os.path.isabs(name) else os.path.join(root, name)
        try:
            with open(path, encoding='utf-8') as handle:
                doc = json.load(handle)
        except (OSError, ValueError):
            doc = None
        if is_quran(name, doc):
            out[name] = 'quran_excluded'
            continue
        out[name] = count_in_file(path)
    return out


def main(argv):
    paths = argv or sorted(os.path.basename(p) for p in
                           (os.path.join(ROOT, n) for n in os.listdir(ROOT))
                           if p.endswith('.json'))
    counts = report(paths)
    dirty = {k: v for k, v in counts.items() if isinstance(v, int) and v}
    for name in sorted(counts, key=lambda n: (counts[n] if isinstance(counts[n], int) else -1), reverse=True):
        print('%-42s %s' % (name, counts[name]))
    print('files with Arabic-Indic digits: %d of %d (Qur\'an excluded by name)'
          % (len(dirty), len([v for v in counts.values() if v != 'quran_excluded'])))
    return 1 if dirty else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
