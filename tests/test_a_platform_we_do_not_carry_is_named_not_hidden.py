"""A platform this run does not carry is named on the file, not used to refuse the whole file.

Owner 2026-12-15 (parent 15:35 Cairo). `channel_merge.py --write` refused `match_channels.json` on six platform
values whose matches this run still carried: 5 x `MBC شاهد` (read back on the source at 13:35Z through this lane's
own extractor, all five still naming it) and `قنوات الكأس`. The refusal committed a red `channel_merge` record, the
next run failed on that record before it could rewrite it, and 1208 rows stayed on an old screen while the six they
were refused over sat unread.

The rule now: the values are written into the file as `not_carried_this_run` with their names, printed every cycle,
and the floor is lowered by exactly those values so the count guard still closes on the arithmetic. What the guard
must not do is call the file unpublishable for a loss it can name.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import channel_merge as cm  # noqa: E402


def _missing(*rows):
    return [{'match_key': mk, 'identity': ident, 'platform': plat, 'match_left': False}
            for mk, ident, plat in rows]


def _blocking(*rows):
    return [{'match_key': mk, 'channel': ch, 'channel_id': None, 'platform': plat, 'channel_kind': kind}
            for mk, ch, plat, kind in rows]


def test_the_six_are_named_on_the_file():
    rec = cm.not_carried_marks(
        _missing(('2026-12-15|18:00|ys:189639|ys:9864', 'name:mbcشاهد', 'MBC'),
                 ('2026-12-15|20:00|ys:8394|ys:8634', 'name:mbcشاهد', 'MBC')),
        [])
    assert rec['count'] == 2
    names = [(r['match_key'], r['platform']) for r in rec['rows']]
    assert ('2026-12-15|18:00|ys:189639|ys:9864', 'MBC') in names
    assert all(r['reason'] for r in rec['rows'])


def test_the_count_is_derived_from_the_names():
    """A count carried beside its own list is the counter that lies; this one is len(rows)."""
    rec = cm.not_carried_marks(_missing(('k1', 'name:a', 'MBC'), ('k2', 'name:a', 'MBC')), [])
    assert rec['count'] == len(rec['rows']) == 2


def test_one_value_named_twice_is_one_row():
    """The same loss reaches here from the floor list and from the fill list; two names for one value is not two."""
    rec = cm.not_carried_marks(_missing(('k1', 'name:mbcشاهد', 'MBC')),
                               _blocking(('k1', 'MBC شاهد', 'MBC', 'app')))
    assert rec['count'] == 1
    assert rec['rows'][0]['how'] == 'lost'


def test_a_value_that_a_fill_would_empty_is_recorded_too():
    rec = cm.not_carried_marks([], _blocking(('k9', 'قنوات الكأس', 'الكأس', 'app')))
    assert rec['count'] == 1
    assert rec['rows'][0]['how'] == 'filled_would_empty'
    assert rec['rows'][0]['platform'] == 'الكأس'


def test_the_floor_closes_on_the_arithmetic_and_still_refuses_a_real_drop():
    """The tolerance is the subtraction, not a silenced guard.

    With the six subtracted, a run that carries 94 of the 100 values this file carried publishes. A run that carries
    93 with no name for the seventh still refuses, because nothing lowered the floor for it.
    """
    named = cm.not_carried_marks(_missing(*[('k%d' % i, 'name:x', 'MBC') for i in range(6)]), [])
    floor_after = 100 - named['count']
    assert cm.platform_refusal(entries=94, value=94, null=0, floor=floor_after, comparable=94) is None
    refusal = cm.platform_refusal(entries=93, value=93, null=0, floor=floor_after, comparable=93)
    assert refusal and 'would fall to 93' in refusal


def test_an_empty_record_still_says_so():
    """Zero is a number: a record that vanishes on a clean cycle cannot be told from one that never ran."""
    rec = cm.not_carried_marks([], [])
    assert rec['count'] == 0 and rec['rows'] == []
    assert rec['rule']
