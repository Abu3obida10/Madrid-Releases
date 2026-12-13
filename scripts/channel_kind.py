"""One place decides a channel's kind, and it decides it from the row.

Owner 2026-12-13 (parent): a channel that is broadcast terrestrially and carried on a satellite too is not an
exception, it is a fact - `الجزائرية السادسة`, `الوطنية 1` and `الوطنية 2` are all three. The registry used to call
them `terrestrial` while carrying their transponders, and the schema test refused the file for it, so the hourly lane
that writes this file had been red since 2026-12-12 18:17 and the served copy sat still.

The kinds:
  * `tv`          - carried on a satellite line and not terrestrial
  * `satellite`   - the same thing under the older name a few rows still carry
  * `terrestrial` - received on the ground and no line at all
  * `both`        - received on the ground and carried on a satellite, at least one line with a named source
  * `app`         - a platform with no line, and it says so with `app_only`
  * `discovered`  - the guide listed the channel and the registry cannot say what it is

The kind is computed, never typed: a hand-written kind is a field that goes stale the moment a line is added, which is
exactly what happened to these three.
"""
KINDS = ('tv', 'satellite', 'terrestrial', 'both', 'app', 'discovered')

# Kinds that describe where the channel is received and therefore may carry a satellite line.
ON_SATELLITE = ('tv', 'satellite', 'both')
# Kinds whose own value is the answer: an app has no line by definition, and a discovered row states its own gap.
SELF_DECLARED = ('app', 'discovered')


def _names_a_source(entry):
    """Whether one entry of a line's `sources` names where it came from. Older rows carry a plain citation string
    instead of a record, and a string that is not empty names a source just as well as a `url` field does."""
    if isinstance(entry, str):
        return bool(entry.strip())
    if isinstance(entry, dict):
        return bool(entry.get('url') or entry.get('what'))
    return False


def sourced_lines(channel):
    """The satellite lines that carry a named source - the only lines a kind may be derived from."""
    return [s for s in (channel.get('satellites') or [])
            if isinstance(s, dict) and any(_names_a_source(x) for x in s.get('sources') or [])]


def kind_for(channel):
    """The kind this row's own content supports."""
    kind = channel.get('kind')
    if kind in SELF_DECLARED:
        return kind
    if channel.get('app_only'):
        return 'app'
    terrestrial = kind in ('terrestrial', 'both')
    if sourced_lines(channel):
        return 'both' if terrestrial else 'tv'
    return 'terrestrial' if terrestrial else 'tv'


def normalise(document):
    """Put every row's kind where its content says it belongs, and recount the kinds in the counts block.

    The counts block is the file's own summary and it drifted twice before (see `counts_note`), because a kind moved
    and the number beside it did not. Recounting here means a kind can only be counted by the same rule that assigned
    it. Returns the names whose kind moved.
    """
    rows = document.get('channels') or []
    moved = []
    for ch in rows:
        want = kind_for(ch)
        if ch.get('kind') != want:
            moved.append((ch.get('channel_ar'), ch.get('kind'), want))
            ch['kind'] = want
    counts = document.get('counts')
    if isinstance(counts, dict):
        before = {k: counts.get(k) for k in ('terrestrial', 'both', 'discovered', 'tv')}
        for k in ('terrestrial', 'both', 'discovered', 'tv'):
            n = sum(1 for ch in rows if ch.get('kind') == k)
            if k in counts or n:
                counts[k] = n
        after = {k: counts.get(k) for k in before}
        if after != before:
            note = ('2026-12-13: `both` is the fifth kind - a channel received on the ground and carried on a '
                    'satellite at the same time. The three that are: %s. terrestrial %s->%s, both ->%s. Counted by '
                    'scripts/channel_kind.py on the way to the file, so the number beside a kind can only come from '
                    'the rule that assigned it.' % (
                        '، '.join(m[0] for m in moved) or 'none moved',
                        before.get('terrestrial'), after.get('terrestrial'), after.get('both')))
            document['counts_note'] = ((document.get('counts_note') or '') + ' ' + note).strip()
    return moved
