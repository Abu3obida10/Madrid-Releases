"""A field is named by its file and its full path, never by its last segment.

Owner 2026-12-13: three times in one night a number "changed" because two fields with similar names were being counted
by different readers - `commentator` against `commentator_ar`, and `commentator_read_at_utc` (flat) against
`commentator_provenance.read_at_utc` (nested). Every one of those was a report or a counter that printed a bare name,
so the reader could not tell which field it meant and neither could the next person.

    path('match_center.json', 'commentator_provenance.read_at_utc')
    -> 'match_center.json:commentator_provenance.read_at_utc'

The rule for anything that prints a count: name the file and the whole path. A counter that says `read_at_utc: 517`
is a number without a subject.
"""
import os


def path(file, field):
    """`<file>:<dotted field>`, with the directory kept only when it is not the repo root."""
    f = str(file or '').strip()
    d = str(field or '').strip()
    if not d:
        raise ValueError('a count needs the field it counted, not an empty name')
    return '%s:%s' % (f, d) if f else d


def in_doc(doc_path, field, value):
    """`<file>:<field> = <value>`: the shape a printed counter should take."""
    return '%s = %r' % (path(doc_path, field), value)


def same_last_segment(a, b):
    """Whether two field names collide on their last segment - the shape that made three numbers look like
    contradictions. `commentator_read_at_utc` and `commentator_provenance.read_at_utc` collide, because one name ends
    with the other's last segment; `commentator_ar` and `commentator_provenance.source` do not."""
    la = str(a or '').rsplit('.', 1)[-1]
    lb = str(b or '').rsplit('.', 1)[-1]
    if not la or not lb:
        return False
    return la == lb or la.endswith(lb) or lb.endswith(la)
