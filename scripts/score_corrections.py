#!/usr/bin/env python3
"""One corrections file, read by every builder that writes a score.

Owner 2026-12-08 (parent 08:47): the centre published 3-2 while match_scorers.json published 1-1 for the same match,
and both reach the screen. A correction that only one builder reads is how that happens, so the file, the refusal and
the record shape live here and the builders import them instead of carrying their own copy.

A record is applied only when it carries the page it was read from, the time it was read and the values it replaces.
A correction with no page behind it is the same thing as a guess, and a correction that does not say what it replaced
cannot be read afterwards.
"""
import json
import os

SCHEMA = 'score-corrections/1'
DEFAULT_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            'data', 'score_corrections.json')


def load(path=None):
    """({match_key: record}) from the corrections file. Unusable records are dropped, never applied."""
    out = {}
    try:
        with open(path or DEFAULT_PATH, encoding='utf-8') as fh:
            doc = json.load(fh)
    except Exception:  # noqa: BLE001 - no corrections file is not an error, it corrects nothing
        return out
    if doc.get('schema') != SCHEMA:
        return out
    for rec in doc.get('corrections') or []:
        if not isinstance(rec, dict):
            continue
        key = rec.get('match_key')
        if not key:
            continue
        if not (isinstance(rec.get('home'), int) and isinstance(rec.get('away'), int)):
            continue
        if not rec.get('source_url') or not rec.get('read_at_utc'):
            continue
        if not isinstance(rec.get('superseded'), dict):
            continue
        out[key] = rec
    return out
