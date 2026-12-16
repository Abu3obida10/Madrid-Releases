"""A row that announces a channel carries the name the card reads.

Parent 2026-12-16 14:53 (Cairo): measured on origin/main:match_center.json at 12:46:11Z - 872 rows, 93 keys - 12
rows carried channel_state 'announced' with a real channel_primary and an empty channel_ar. The card reads
channel_ar; channel_state is not among its 27 keys. So the card said "no channel" on a row that knew the channel.
One of them was 2026-12-16|14:30|ys:177356|ys:1523706, a fixture that day.

The state was settled from channel_primary and the name was not - the same fact written in two places, one of them
the one nobody reads. It is written in one place now, and a row that still announces a channel with no name refuses
the build instead of publishing.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_center as B  # noqa: E402

SOURCE = os.path.join(ROOT, 'scripts', 'build_match_center.py')


def row(key, primary, ar=''):
    return {'match_key': key, 'channel_primary': primary, 'channel_ar': ar}


def test_a_primary_with_no_name_fills_the_name_the_card_reads():
    rows = [row('2026-12-16|14:30|ys:177356|ys:1523706', 'تطبيق ثمانية')]
    B.settle_channel_state_from_the_primary(rows)
    assert rows[0]['channel_state'] == 'announced'
    assert rows[0]['channel_ar'] == 'تطبيق ثمانية', 'the card still reads an empty channel_ar: %r' % (
        rows[0].get('channel_ar'),)
    assert rows[0].get('channel_ar_from') == 'channel_primary'


def test_a_row_that_already_names_its_channel_keeps_its_name():
    rows = [row('k2', 'بي إن سبورت HD', 'beIN 1')]
    B.settle_channel_state_from_the_primary(rows)
    assert rows[0]['channel_ar'] == 'beIN 1', 'a written name was overwritten by the primary'
    assert 'channel_ar_from' not in rows[0]


def test_a_row_with_no_channel_is_left_alone():
    rows = [row('k3', '', '')]
    B.settle_channel_state_from_the_primary(rows)
    assert not rows[0].get('channel_ar')
    assert rows[0].get('channel_state') in (None, '')


def test_the_build_refuses_a_row_that_announces_a_channel_with_no_name():
    src = open(SOURCE, encoding='utf-8').read()
    assert '_cname_conf' in src, 'the build has no check for announced + channel_primary + empty channel_ar'
    assert 'refused_channel_ar' in src, 'the check does not refuse the build'
    i = src.index('_cname_conf = [')
    block = src[i:i + 2000]
    assert 'return 2' in block, 'the check prints but does not refuse'


if __name__ == '__main__':
    for name, fn in sorted(globals().items()):
        if name.startswith('test_') and callable(fn):
            fn()
            print('ok  %s' % name)
    sys.exit(0)
