#!/usr/bin/env python3
"""One key for a channel name, and one index of the names the registry publishes.

Owner 2026-12-10 (parent): the same channel is written more than one way - «BEIN SPORTS XTRA 1»,
«beIN SPORTS XTRA 1» and the row's own `beinsportsxtra1` are one channel - and every consumer that
compares names by hand makes its own decision about which spellings are one name. Two spellings that
differ only in case, spacing or punctuation were reaching the screen as separate channels.

The rule is the repo's own fold, `ar_text.fold` with the wide letter map: no spaces, no punctuation, and the
hamza carriers folded (`الجزائرية` and `الجزايرية` are one name - measured: the resolver's index and this key
agree on all 197 keys the registry publishes today). This module does not add a second rule; it says where a
channel name is read from (the display name, the ledger name, the aliases) and what key each of them has, so
the registry, the resolver and the guard all answer "which channel is this name" the same way.

`index()` is the shape a consumer wants: normalised name -> channel_id, and the keys two rows both claim.
A key two rows claim is never resolved here - it is returned as a conflict, because a name that could be
two channels is exactly the case that must not be guessed at.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ar_text as ar  # noqa: E402  the one fold

# The fields a registry row publishes a spelling of its channel in. `channel_ar` is the display name, the
# one the card prints; `ledger_name` and `aliases_ar` are other spellings of the same channel.
DISPLAY_FIELD = 'channel_ar'
NAME_FIELDS = ('channel_ar', 'ledger_name')

# A row another row absorbed is not a channel: `merged_into` names the row that is, and the tombstone stays in the
# file only so a reader who finds it sees where it went (owner 2026-12-15: one channel, one row, nothing deleted).
# It publishes no name, because the name it carries is the other row's now - a tombstone that keeps its key is a
# key two rows claim, which `index()` refuses to guess at, and it would leave the channel resolving to a row with
# no satellite line, which is the defect the merge exists to close.
MERGED_FIELD = 'merged_into'


def is_merged(row):
    """True for a tombstone: a row marked as merged into another row."""
    return bool(str(row.get(MERGED_FIELD) or '').strip())


# A page writes the platform into the channel name - «MBC Shahid منصة شاهد», «Shasha منصة شاشا» - while the
# registry keeps the platform in its own `platform` field. Folded as written, the two spellings of one channel
# became two names: on 2026-12-12 the TV guide offered «MBC Shahid منصة شاهد» for five fixtures, it folded to
# mbcshahidمنصهشاهد, the registry held mbcshahid, and the apply recorded five conflicts against a channel the
# file had already published. Owner 2026-12-12 (parent): strip the platform segment, do not learn its spellings.
PLATFORM_SUFFIX = 'منصة'


def without_platform_suffix(name):
    """The name with a trailing «منصة ...» segment removed, or the name itself when there is nothing left.

    Only at the end, and only when a name survives the strip: «منصة شاهد» alone stays as it is, because a
    channel with no name is worse than a name carrying its platform.
    """
    s = (name or '').strip()
    i = s.rfind(PLATFORM_SUFFIX)
    if i <= 0:
        return s
    head = s[:i].strip()
    return head or s


def key(name):
    """The comparison form of a channel name: the repo's fold, no spaces, no punctuation, no platform suffix."""
    return ar.fold(without_platform_suffix(name), letters=ar.LETTERS_WIDE)


def published_names(row):
    """Every spelling this row publishes for its channel, as (field, name), display name first."""
    if is_merged(row):
        return []
    out = []
    for field in NAME_FIELDS:
        value = row.get(field)
        if isinstance(value, str) and value.strip():
            out.append((field, value))
    for i, alias in enumerate(row.get('aliases_ar') or []):
        if isinstance(alias, str) and alias.strip():
            out.append(('aliases_ar[%d]' % i, alias))
    return out


def index(rows):
    """(key -> channel_id, {key: [channel_ids]} for the keys two rows both claim)."""
    by_key, conflicts = {}, {}
    for row in rows:
        cid = row.get('channel_id')
        for _, name in published_names(row):
            k = key(name)
            if not k:
                continue
            if k in by_key and by_key[k] != cid:
                conflicts.setdefault(k, sorted({by_key[k], cid}))
            else:
                by_key[k] = cid
    return by_key, conflicts


def resolve(name, by_key):
    """The channel a name names, or None when the index does not hold it."""
    return by_key.get(key(name))
