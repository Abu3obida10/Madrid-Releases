#!/usr/bin/env python3
"""Merge one commentator fill into pipeline/commentator_fill.json without losing an older read.

2026-12-13 (parent 22:44): "ملف أسماء معلقين جاهز للدمج ... ضمه في أول بناء للمركز". A fill arrives as its own
document (commentator-fill/2) carrying the rows the lane just read; the pipeline keeps one file, keyed by
match_key, and the centre reads that file. Merging by hand is how a name gets lost: the incoming document is a
window of the fixtures the lane visited, not the whole set.

The rule: a row the file does not carry is appended; a row it does carry takes the incoming read only when that
read is NEWER (`read_at`), and only its non-null fields. A null in the incoming row never erases a name the file
already has, because "the lane did not look at this field" and "the page printed nothing" are different facts.
"""
import argparse
import datetime
import json
import os


def _stamp(row):
    return str(row.get('read_at') or '')


def _one_shape(row):
    """The name reaches `commentator_ar`, whichever of the three shapes the fill wrote it in.

    2026-12-19 (parent 01:22): the batch read `«MBC Action => محمد الخامسي»` - the page prints the channel and the
    commentator on one line. The fill document puts the name in `commentators[]` and repeats it in `primary`, and
    carries no `commentator_ar` key at all; an older shape carried `primary` as an object. The merge copies fields,
    so nothing lifted the name into the field the centre reads, and two rows that were read served as unread.
    Measured before this change: pipeline/commentator_fill.json held 169 rows, 155 with `commentator_ar`, while the
    incoming batch's two named rows had `commentator_ar: null` and the name in `primary`.

    A name is a name: it is lifted into `commentator_ar` here, once, and the shape it came in stays on the row.
    """
    if row.get('commentator_ar'):
        return row
    primary = row.get('primary')
    if isinstance(primary, dict):
        if primary.get('commentator_ar'):
            row['commentator_ar'] = primary['commentator_ar']
        if row.get('channel_ar') is None and primary.get('channel_ar'):
            row['channel_ar'] = primary['channel_ar']
        return row
    if isinstance(primary, str) and primary.strip():
        row['commentator_ar'] = primary.strip()
    for entry in row.get('commentators') or []:
        if isinstance(entry, dict) and entry.get('commentator_ar'):
            row['commentator_ar'] = entry['commentator_ar']
            if row.get('channel_ar') is None and entry.get('channel_ar'):
                row['channel_ar'] = entry['channel_ar']
            break
    return row


# The fields that describe the read rather than carry its value. A state is a description of the same read, so a
# correction that arrives with the same `read_at` is the same read described better, and it may move. A value never
# moves on an equal stamp: only a newer read replaces a name.
STATE_FIELDS = ('state', 'commentator_state', 'note_state', 'reason', 'why', 'note_ar', 'name_on_the_row',
                'read_evidence', 'commentator_page_state', 'state_reason')


# a word that says the source printed no name cannot sit beside a name
SAYS_NOBODY = ('not_published_yet', 'not_announced_yet', 'not_listed', 'source_page_has_no_field')


def _name_and_state_agree(row):
    """A row that carries a name says `announced`, whatever a read that had no name left on it.

    2026-12-19: the name for 2026-12-19|14:30|ys:8178|ys:9810 was filled from an older read into a row whose
    `state` still said `not_published_yet` from a newer read that had no name. The centre derives the state from the
    name and would have served it right, but the file itself then held two answers about the same row, and the next
    lane to read it takes whichever one it looks at first. The word the row replaced is kept in `state_was`.
    """
    if not row.get('commentator_ar'):
        return row
    for field in ('state', 'commentator_state'):
        if str(row.get(field) or '').strip() in SAYS_NOBODY:
            row.setdefault('state_was', row.get(field))
            row[field] = 'announced'
    return row


def _one_absence_one_word(row):
    """`state` and `commentator_state` are two words for one fact, so they may not disagree about a page.

    2026-12-19: the state batch carries `commentator_state: source_page_has_no_field` and `state: null`, so the
    correction landed on one field and the row then held `state: not_published_yet` beside
    `commentator_state: source_page_has_no_field` - one says the source has not announced, the other says the source
    has no such field. The two lead a reader to opposite next steps. `commentator_state` is the word the centre
    reads, so `state` follows it when both are describing an absence.
    """
    word = str(row.get('commentator_state') or '').strip()
    if word in SAYS_NOBODY and str(row.get('state') or '').strip() in SAYS_NOBODY \
            and row.get('state') != word:
        row.setdefault('state_was', row.get('state'))
        row['state'] = word
    return row


def merge(current, incoming, merged_at=None):
    # every stored row is flattened once, not only the ones this fill happens to name: a name that sat inside
    # `primary` is on the row the centre reads from the moment the file is merged, whether or not this fill
    # touches that row.
    rows = [_one_absence_one_word(_name_and_state_agree(_one_shape(dict(r)))) if isinstance(r, dict) else r
            for r in (current.get('rows') or [])]
    index = {r.get('match_key'): r for r in rows if isinstance(r, dict)}
    added, updated, kept, filled_from_older, states_corrected = 0, 0, 0, 0, 0
    for new in incoming.get('rows') or []:
        if not isinstance(new, dict):
            continue
        key = new.get('match_key')
        if not key:
            continue
        _one_shape(new)
        _name_and_state_agree(new)
        old = index.get(key)
        if old is None:
            rows.append(dict(new))
            index[key] = rows[-1]
            added += 1
            continue
        same_read = bool(_stamp(new)) and _stamp(new) == _stamp(old)
        if _stamp(new) <= _stamp(old):
            # An older read is not a worse read for a field the newer one never filled. The rule that a newer read
            # wins protects a name from being overwritten by a stale one; it must not let a newer read that has no
            # name delete one an older read did read. Only null fields are filled, and nothing non-null moves.
            #
            # 2026-12-19 (parent 03:19): "the names merge and the states do not". A batch that carries only a
            # correction of a row's state is a real batch, and its stamp is the stamp of the read that produced the
            # state - the same read the stored row describes. A state is a description of that read, not a value a
            # newer read replaces, so at the same stamp it may be corrected. Nine rows kept saying
            # `not_published_yet` after their page had been read and carried no commentator field at all.
            filled = corrected = 0
            for field, value in new.items():
                if value is None:
                    continue
                if old.get(field) is None:
                    old[field] = value
                    filled += 1
                elif same_read and field in STATE_FIELDS and old.get(field) != value:
                    old[field] = value
                    corrected += 1
            if filled or corrected:
                _one_absence_one_word(_name_and_state_agree(old))
                if filled:
                    filled_from_older += 1
                if corrected:
                    states_corrected += 1
            else:
                kept += 1
            continue
        merged = dict(old)
        for field, value in new.items():
            if value is not None:
                merged[field] = value
        old.clear()
        old.update(merged)
        updated += 1
    doc = dict(current)
    doc['rows'] = rows
    summary = dict(current.get('summary') or {})
    summary['rows'] = len(rows)
    summary['named'] = sum(1 for r in rows if isinstance(r, dict) and r.get('commentator_ar'))
    doc['summary'] = summary
    doc['merged_at_utc'] = merged_at or datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    doc.setdefault('merged_fills', [])
    doc['merged_fills'] = list(doc['merged_fills']) + [{
        'generated_at': incoming.get('generated_at'),
        'rows': len(incoming.get('rows') or []),
        'added': added, 'updated': updated, 'kept': kept, 'filled_from_older': filled_from_older,
        'states_corrected': states_corrected,
        'merged_at_utc': doc['merged_at_utc'],
    }]
    return doc, {'added': added, 'updated': updated, 'kept': kept, 'filled_from_older': filled_from_older,
                 'states_corrected': states_corrected, 'rows': len(rows), 'named': summary['named']}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--fill', required=True, help='the incoming commentator-fill/2 document')
    ap.add_argument('--into', default=os.path.join('pipeline', 'commentator_fill.json'))
    ap.add_argument('--merged-at', default=None)
    a = ap.parse_args(argv)
    current = json.load(open(a.into, encoding='utf-8'))
    incoming = json.load(open(a.fill, encoding='utf-8'))
    doc, counts = merge(current, incoming, a.merged_at)
    with open(a.into, 'w', encoding='utf-8') as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
        fh.write('\n')
    print('merged %s into %s: added %d updated %d kept %d filled_from_older %d states_corrected %d | '
          'rows %d named %d'
          % (a.fill, a.into, counts['added'], counts['updated'], counts['kept'],
             counts['filled_from_older'], counts['states_corrected'], counts['rows'], counts['named']))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
