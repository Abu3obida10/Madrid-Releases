"""Which pass may read which field, and in what order.

Owner 2026-12-13 (parent): the score marking read `score_source_state` eleven lines before the pass that computes it,
so it judged every row by the value the previous build had left in the document. Measured on the same code and the
same live file at 16:44Z, starting from one published document it hid 55 numbers and from another it hid 6 - the
count followed the document, not the data.

Two things are recorded here, and only one of them is allowed:

  * a pass that reads a field ANOTHER pass computes in this build must run after that pass. Reading it earlier is
    reading the previous document's value, and the build refuses instead of publishing a decision one build behind.
  * a pass that reads a field NO pass computes in this build is reading the previous document on purpose - the row
    base is the previous published row. That is allowed, and it is counted and printed so the number is visible.

The declaration is the pass's own statement of its input, so a pass that reads a computed field without declaring it
is not caught here. What is caught is the case that happened: a pass whose input is a field this build computes, run
above the pass that computes it.
"""
RUN = []


def reset():
    RUN.clear()


def ran(name, reads_computed=(), reads_previous=(), writes=()):
    """Register a pass in call order. reads_computed must be computed by an earlier pass or the build refuses."""
    RUN.append({'name': str(name), 'reads_computed': tuple(reads_computed),
                'reads_previous': tuple(reads_previous), 'writes': tuple(writes)})


def audit():
    """(refused, from_previous). Refused: (pass, field, the pass that computes it). From_previous: (pass, field)."""
    writers = {}
    for i, p in enumerate(RUN):
        for f in p['writes']:
            writers.setdefault(f, []).append(i)
    refused, from_previous = [], []
    for i, p in enumerate(RUN):
        for f in p['reads_computed']:
            first = (writers.get(f) or [None])[0]
            if first is None:
                refused.append((p['name'], f, None))
            elif first > i:
                refused.append((p['name'], f, RUN[first]['name']))
        for f in p['reads_previous']:
            if not writers.get(f):
                from_previous.append((p['name'], f))
    return refused, from_previous


def refuse_a_read_before_the_write():
    """Print what was read and from where, and raise if a pass read a field this build computes later."""
    refused, from_previous = audit()
    computed = sorted({f for p in RUN for f in p['writes']})
    print('pass order: %d pass(es) registered, %d field(s) computed in this build, %d declared read(s) of a field '
          'only the previous document carries' % (len(RUN), len(computed), len(from_previous)))
    if from_previous:
        print('  from the previous document: %s'
              % ', '.join('%s reads %s' % (n, f) for n, f in from_previous))
    if refused:
        raise RuntimeError('a pass read a field this build computes later, so it judged the previous document: %s'
                           % '; '.join('%s reads %s, computed by %s' % (n, f, w or 'no pass in this build')
                                       for n, f, w in refused))
    return refused, from_previous
