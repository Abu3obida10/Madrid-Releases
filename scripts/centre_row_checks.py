"""The per-row rules the served match_center.json has to satisfy, as data.

Owner 2026-12-09 (parent 10:22). Two tests asserted these rules over the whole file and stopped the publish on one bad
row, and the quarantine that sat beside them found the row by reading the test's printed output with a regular
expression - which stops finding anything the day the message changes. The rules live here once, return the rows
that break them as dicts, and are read by the quarantine (to hold a row back) and by the tests (to prove the file
is clean). Nothing in this module prints, parses text or touches the disk beyond the files it is handed.

Each failure is {match_key, test, wanted, missing_evidence}: the test that refused the row, the state the build wanted
to publish for it, and the evidence that was missing.
"""
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP_STATUSES = ('live', 'finished', 'not_started', 'postponed')

STATUS_VOCABULARY = 'status_vocabulary'
STATUS_LABEL = 'status_label'
STATUS_UNRESOLVED_REASON = 'status_unresolved_reason'
BROADCASTS_ARRAY = 'broadcasts_array'
EMPTY_CHANNEL = 'empty_channel_ar'
FAMILY_ROW = 'family_row_shape'
PLATFORM_LABEL = 'platform_label_channel'
LATIN_CHANNEL = 'latin_channel'
TESTS = (STATUS_VOCABULARY, STATUS_LABEL, STATUS_UNRESOLVED_REASON, BROADCASTS_ARRAY, EMPTY_CHANNEL, FAMILY_ROW,
         PLATFORM_LABEL, LATIN_CHANNEL)

_LABELS = ('single-source', 'two-source', 'scheduled', 'confirmed', 'no-source', 'conflict')


def has_channel(m):
    if any((p.get('channel') or '').strip() for p in m.get('pairs') or []):
        return True
    if any((b.get('channel') or '').strip() for b in m.get('broadcasts') or []):
        return True
    return bool((m.get('channel') or '').strip())


def channel_index(channels_doc):
    src = {}
    for m in (channels_doc or {}).get('matches') or []:
        for k in [m.get('match_key') or ''] + list(m.get('legacy_keys') or []):
            if k:
                src.setdefault(k, m)
    return src


def load_family_keys(root=ROOT):
    try:
        with open(os.path.join(root, 'data', 'family_only_rows.json'), encoding='utf-8') as fh:
            return {r['match_key'] for r in (json.load(fh).get('rows') or []) if r.get('match_key')}
    except (OSError, ValueError):
        return set()


def row_failures_of(r, src, family):
    """Every rule one row breaks, as a list of failures. Empty when the row is publishable."""
    key = r.get('match_key')
    out = []

    def bad(test, wanted, missing):
        out.append({'match_key': key, 'test': test, 'wanted': wanted, 'missing_evidence': missing})

    status = r.get('status')
    reason = str(r.get('status_unresolved') or '').strip()
    if status not in APP_STATUSES and not r.get('status_unresolved'):
        bad(STATUS_VOCABULARY, {'status': status}, 'a status the app knows, or a reason the row has none')
    if str(status or '').lower() in _LABELS:
        bad(STATUS_LABEL, {'status': status}, 'a state: a corroboration label belongs in kickoff_state')
    if status is None and not reason:
        bad(STATUS_UNRESOLVED_REASON, {'status': None}, 'the reason the status is null')
    if 'broadcasts' in r:
        bad(BROADCASTS_ARRAY, {'broadcasts': True}, 'the flat channel fields the app reads')
    ch = (r.get('channel_ar') or '').strip()
    unresolved = str(r.get('channel_name_unresolved') or '').strip()
    if not ch and unresolved:
        # The channel is known and its Arabic name is not: the row says so and carries the name it does have, so an
        # empty field here is a stated fact, not a missing one. A row that says it is unresolved without the name is
        # still a failure - the evidence has to be on the row.
        pass
    elif not ch:
        if key in family:
            if r.get('channel_state') != 'family_only' or not r.get('channel_lead'):
                bad(FAMILY_ROW, {'channel_state': r.get('channel_state')},
                    'channel_state family_only and the lead naming the family')
        else:
            s = src.get(key)
            if s and has_channel(s):
                bad(EMPTY_CHANNEL, {'channel_ar': ch}, 'channel_ar: match_channels knows a channel for this row')
    if ch == 'ثمانية' or (r.get('channel_alt') or '').strip() == 'ثمانية':
        bad(PLATFORM_LABEL, {'channel_ar': ch}, 'a channel name, not the platform name')
    if re.search(r'[A-Za-z]', ch):
        bad(LATIN_CHANNEL, {'channel_ar': ch}, 'the Arabic channel name')
    return out


def row_failures(doc, channels_doc, family):
    src = channel_index(channels_doc)
    out = []
    for r in (doc or {}).get('matches') or []:
        out.extend(row_failures_of(r, src, family))
    return out
