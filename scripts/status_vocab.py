"""One status vocabulary, for every lane that writes a status and every check that compares two of them.

Owner 2026-12-13 (parent): "قاموس حالة واحد، والمقارنة بيه". The tick lane writes the words in
scripts/live_job.py:360 (`TICK_STATUS = {'finished': 'FT', 'live': 'LIVE', 'not_started': 'NS', 'postponed':
'POSTPONED'}`), the centre writes lowercase words, and the app has four states of its own. Every comparison that
mixed the two was asking for a word the other side never writes:

  * `apply_live` asked for ('scheduled', 'not_started', 'delayed') and the lane writes 'NS', so the guard that keeps
    a verified result from being demoted by a schedule word never fired once. Measured on this tree: a row carrying a
    verified 2-1 whose tick says 'NS' came out of the centre as status 'NS' - a word the app has no state for.
  * A comparison of the centre's 'FINISHED' with the tick's 'FT' reported 240 disagreements on one served pair where
    the only difference was the spelling.

One mapping, in one file, used by both sides. A word nobody has seen maps to 'unknown' and never to 'finished':
an unlisted word is a word we cannot read, and reading it as a result is the failure this file exists to stop.
"""

# The states the app has a shape for, plus the two the centre records without drawing.
STATES = ('not_started', 'live', 'finished', 'postponed', 'cancelled', 'delayed', 'unknown')

_WORDS = {
    # the tick lane (scripts/live_job.py TICK_STATUS, and what the worker publishes)
    'ft': 'finished', 'aet': 'finished', 'pen': 'finished', 'finished': 'finished',
    'live': 'live', 'ht': 'live',
    'ns': 'not_started', 'not_started': 'not_started', 'scheduled': 'not_started',
    'postponed': 'postponed', 'postponement': 'postponed',
    'cancelled': 'cancelled', 'canceled': 'cancelled', 'abandoned': 'cancelled',
    'delayed': 'delayed',
    'unknown': 'unknown',
}


def canonical(word):
    """The state a lane's word names. An unlisted or empty word is 'unknown', never 'finished'."""
    return _WORDS.get(str(word if word is not None else '').strip().lower(), 'unknown')


def is_finished(word):
    return canonical(word) == 'finished'


def is_upcoming(word):
    """A fixture that has not been played. 'scheduled' and 'NS' are the same fact in two spellings."""
    return canonical(word) == 'not_started'


def same_state(a, b):
    """Two files may spell one state two ways; this is the comparison that says whether they agree."""
    return canonical(a) == canonical(b)
