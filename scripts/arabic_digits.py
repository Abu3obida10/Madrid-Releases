#!/usr/bin/env python3
"""Latin digits in every published file; Arabic-Indic only in the Quran files, by name.

Owner rule (Mostafa, via parent 2026-12-19 19:29 EET): "أرقام لاتينية في كل حاجة، والعربية-الهندية في محتوى القرآن بس."
Measured on the served set that day: 3448 Arabic-Indic digits in 7 files - 3435 of them inside names the source
prints ("يوتلسات ٨ غرب ب", "فيليم ٢") and 13 inside sentences we wrote. The owner's screen shows both, so both are the
same defect: the source is not the one reading it.

One function, applied where the file is written, and one whitelist by NAME - never a test on the content, because a
file that is not in the list must be converted even when nobody remembered to call this.
"""
import json
import os
import re

ARABIC_DIGITS = re.compile('[\\u0660-\\u0669\\u06F0-\\u06F9]')
_LATIN = {}
for _i, _c in enumerate('٠١٢٣٤٥٦٧٨٩'):
    _LATIN[ord(_c)] = str(_i)
for _i, _c in enumerate('۰۱۲۳۴۵۶۷۸۹'):
    _LATIN[ord(_c)] = str(_i)

# The only files that may keep Arabic-Indic digits: the Quran and what belongs with it. Named here once.
QURAN_FILES = ('waaz.json', 'athkar.json', 'azkar.json', 'quran.json', 'tilawat.json', 'quran_audio.json')


def is_quran_file(path):
    return os.path.basename(str(path)) in QURAN_FILES


def to_latin(value):
    """The same value with every Arabic-Indic digit written as a Latin one. Keys are left alone."""
    if isinstance(value, str):
        return value.translate(_LATIN) if ARABIC_DIGITS.search(value) else value
    if isinstance(value, list):
        return [to_latin(v) for v in value]
    if isinstance(value, dict):
        return {k: to_latin(v) for k, v in value.items()}
    return value


def count(value):
    if isinstance(value, str):
        return len(ARABIC_DIGITS.findall(value))
    if isinstance(value, list):
        return sum(count(v) for v in value)
    if isinstance(value, dict):
        return sum(count(v) for v in value.values())
    return 0


def occurrences(value, path=''):
    """(path, text) for every string that carries an Arabic-Indic digit - what a refusal must name."""
    out = []
    if isinstance(value, str):
        if ARABIC_DIGITS.search(value):
            out.append((path or '.', value))
    elif isinstance(value, list):
        for v in value:
            out.extend(occurrences(v, path + '[]'))
    elif isinstance(value, dict):
        for k, v in value.items():
            out.extend(occurrences(v, path + '.' + str(k)))
    return out


def sweep_file(path, write=True):
    """Convert one published file in place. A Quran file is left exactly as it is. Returns (before, after)."""
    if is_quran_file(path):
        return 0, 0
    with open(path, encoding='utf-8') as handle:
        raw = handle.read()
    before = len(ARABIC_DIGITS.findall(raw))
    if not before:
        return 0, 0
    doc = json.loads(raw)
    doc = to_latin(doc)
    after = count(doc)
    if write and after != before:
        with open(path, 'w', encoding='utf-8') as handle:
            json.dump(doc, handle, ensure_ascii=False, indent=1, sort_keys=False)
            handle.write('\n')
    return before, after
