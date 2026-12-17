"""A name on the row keeps `announced`, and a precise state is not traded for `unknown`.

Owner 2026-12-17 (parent 06:47 EET). Measured on the 04:42Z build of match_channels.json: 6 rows went
`announced` -> `unknown` while `commentator_ar` was present and unchanged, and 13 went `not_published_yet` ->
`unknown`. Both are the writer saying less than the file already knew. The 58 `not_listed -> not_announced_yet`
and the 2 `not_published_yet -> not_announced_yet` are a finer vocabulary for a fixture nobody announced yet and
are left alone.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))
import channel_merge  # noqa: E402


def _state(row, reads=None, box=None):
    key = row['match_key']
    channel_merge.write_commentator_state([row], {key: reads or {}}, {key: box or {}})
    return row.get('commentator_state')


def test_a_name_keeps_announced_without_a_recorded_witness():
    row = {'match_key': 'k1', 'commentator_ar': 'حازم عبدالسلام', 'commentator_state': 'announced'}
    assert _state(row) == 'announced', row.get('commentator_state')


def test_a_name_that_is_gone_does_not_keep_announced():
    row = {'match_key': 'k2', 'commentator_ar': None, 'commentator_state': 'announced'}
    assert _state(row) != 'announced', row.get('commentator_state')


def test_not_published_yet_is_not_traded_for_unknown():
    row = {'match_key': 'k3', 'commentator_ar': None, 'commentator_state': 'not_published_yet'}
    assert _state(row) == 'not_published_yet', row.get('commentator_state')
