#!/usr/bin/env python3
"""The early channel read: one page read per fixture, days before kickoff, channel and read time only.

the channel was known for 16 of 162 followed fixtures because every read we made
sat inside the ten minutes before kickoff. A page carries its channel box days early, so a separate lane reads each
fixture's own page once, well ahead, and records what the box said. Three rules come with it and all three are
enforced here rather than trusted to the writer:

  * the lane writes `channel_ar` and the read time and NOTHING ELSE. A commentator name is not its to publish: the
    sweep stores the page's commentator block as evidence, and this module never reads that key. A test asserts the
    set of keys the module can touch, so a later edit cannot quietly widen it.
  * a page that said «غير مدرج» writes no value. An empty channel box is not the channel named "not listed", and
    writing it would put a value on the card that no broadcaster ever said.
  * the window read is the verdict and this is a head start. A row that already holds a channel is left alone, and
    the state that said "not announced yet" is cleared where a channel is now written, because a row cannot both
    name a channel and say none was announced.

What it does NOT decide: whether the channel is right. The row names the page it came from and the time it was read,
so a later window read can confirm it or replace it, and a reader can re-check the page.
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
READS = os.path.join(ROOT, 'pipeline', 'channel_early_reads.json')

SOURCE = 'early_page_read'
SOURCE_LABEL = 'pipeline/channel_early_reads.json'

# The only keys this module may write on a row. Everything else on the row is somebody else's, including every
# commentator field: the sweep stores what the page printed, and none of it becomes a published name here.
WRITABLE = ('channel_ar', 'channel_read_at_utc', 'channel_provenance',
            'channel_state', 'channel_state_note_ar')

# A state the sweep may record for a fixture's channel box. `named` is the only one that carries a value.
NAMED = 'named'
NOT_LISTED = 'not_listed'
READ_FAILED = 'read_failed'


def load(path=None):
    """match_key -> the sweep's row for that fixture, or {} when the file is absent."""
    try:
        with open(path or READS, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return {}
    rows = doc.get('rows') or doc.get('fixtures') or []
    if isinstance(rows, dict):
        return {k: v for k, v in rows.items() if isinstance(v, dict)}
    return {r['match_key']: r for r in rows if isinstance(r, dict) and r.get('match_key')}


def _provenance(row, read_at):
    """Where the value came from, and the source's own id for the channel it named.

    the page's channel id belongs in the chain of re-checking, not on the row as a
    field of its own - a published field needs a reader, and this one exists so the name can be re-resolved against
    the registry, which is what a provenance is for.
    """
    prov = {'source': SOURCE, 'source_label': SOURCE_LABEL,
            'source_url': row.get('source_url') or '', 'read_at_utc': read_at}
    if row.get('channel_id'):
        prov['channel_id'] = row['channel_id']
    return prov


def _same(a, b):
    """One channel written two ways is one channel: the registry's spelling differs from the page's."""
    def n(x):
        x = (x or '').strip().lower().replace('أ', 'ا').replace('إ', 'ا').replace('آ', 'ا')
        return x.replace('ى', 'ي').replace('ة', 'ه')
    return n(a) == n(b)


def _read_time(row):
    return (row.get('read_at_utc') or row.get('channel_read_at_utc') or '').strip()


def apply(rows, reads, resolve=None, now_utc=None):
    """Fill the channel on rows that have none. Returns the counts the build prints and the file carries.

    `resolve` is the registry's name for a channel (build_match_center passes registry_channel_name), so a name the
    registry knows is published under the registry's own spelling and a name it does not know is published as the
    page wrote it. Never a transliteration, never an invented Arabic name.
    """
    counts = {'rows': len(reads or {}), 'applied': 0, 'already_had_channel': 0, 'not_listed': 0,
              'read_failed': 0, 'no_read_time': 0, 'not_this_fixture': 0}
    if not reads:
        return counts
    for rec in rows or []:
        row = reads.get(rec.get('match_key'))
        if not row:
            continue
        state = (row.get('channel_state') or '').strip()
        if state == NOT_LISTED:
            counts['not_listed'] += 1
            read_at = _read_time(row)
            if read_at and not (rec.get('channel_ar') or '').strip():
                # Pipeline parent 2026-12-11: a page read as «غير مدرج» is a read, not silence. This lane still writes
                # no channel value - nothing was named - but the read and its verdict land on the row. Left as it was,
                # the row kept an older `not_published_yet` word and no read time, and the centre published it as
                # `not_checked`, which tells every reader behind this build that nobody looked at the fixture.
                # `not_listed` (read, the source named nothing) and `not_checked` (no read at all) are two different
                # facts and the row has to keep them apart.
                rec.setdefault('channel_read_at_utc', read_at)
                rec['channel_state'] = NOT_LISTED
            continue
        if state == READ_FAILED:
            counts['read_failed'] += 1
            continue
        if state != NAMED:
            counts['not_this_fixture'] += 1
            continue
        name = (row.get('channel_ar') or '').strip()
        if not name:
            counts['not_this_fixture'] += 1
            continue
        read_at = _read_time(row)
        if not read_at:
            # A value with no read behind it is the defect this lane exists to avoid: the sweep leaves read_at_utc
            # null on a failed fetch, so a row in that shape is a failed read that leaked a value.
            counts['no_read_time'] += 1
            continue
        published = resolve(name) if resolve else name
        if (rec.get('channel_ar') or '').strip():
            counts['already_had_channel'] += 1
            # A row already holding this lane's own value keeps it, but a provenance that only says
            # carried_forward is lifted to the page read that actually produced it. A provenance another lane owns
            # is left alone: the value agreeing does not make this lane its author.
            if _same(rec.get('channel_ar'), published) and \
                    (rec.get('channel_provenance') or {}).get('source') in (None, 'carried_forward'):
                rec['channel_provenance'] = _provenance(row, read_at)
                rec.setdefault('channel_read_at_utc', read_at)
            continue
        rec['channel_ar'] = published
        rec['channel_read_at_utc'] = read_at
        rec['channel_provenance'] = _provenance(row, read_at)
        # A row cannot name a channel and still say none was announced. The state was a fact about an earlier build
        # and this read is newer than it.
        rec.pop('channel_state', None)
        rec.pop('channel_state_note_ar', None)
        counts['applied'] += 1
    return counts


def summary_line(counts):
    return ('channel early reads: filled %(applied)d of %(rows)d read row(s) '
            '(%(already_had_channel)d already had a channel, %(not_listed)d read as not listed, '
            '%(read_failed)d read failed, %(no_read_time)d without a read time, %(not_this_fixture)d no value)'
            % counts)
