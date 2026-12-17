"""The channels lane stages its own file by name, never the tree.

Owner 2026-12-17 (parent 06:45 EET). Measured on run 371 (49973961804): ten CONFLICT (content) lines on rebase -
channel_merge_log.json, channel_ys_layer.json, data/channel_input_stale.json and seven data/lane_steps/*.json -
the push was refused with `retrying cannot change the answer`, and match_channels.json was never published. Those
files are written by more than one lane, so a commit that carries them collides for ever. The lane publishes
match_channels.json and nothing else; a broader `git add` is the defect, not the fix.
"""
import io
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
WORKFLOW = os.path.join(HERE, '..', '.github', 'workflows', 'match-channels-file.yml')

SHARED = (
    'channel_merge_log.json', 'channel_ys_layer.json', 'data/channel_input_stale.json',
    'data/lane_steps/apply_kickoff_contract.json', 'data/lane_steps/build_broadcasts.json',
    'data/lane_steps/channel_merge.json', 'data/lane_steps/channels_side_order.json',
    'data/lane_steps/merge_channel_fill.json', 'data/lane_steps/merge_log_last_writer.json',
    'data/lane_steps/one_spelling_last.json', 'data/lane_steps/refresh_channels.json',
    'data/scope_dropped_channels.json', 'health/write_attempts/match_satellite_verified.json',
    'pipeline/ys_fetch_log.json', 'pipeline/ys_fetch_state.json',
)


def _workflow():
    with io.open(WORKFLOW, encoding='utf8') as f:
        return f.read()


def _staged_paths(text):
    """Every path named by a `git add` line in the workflow."""
    out = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith('git add'):
            continue
        out.append(stripped)
    return out


def test_no_git_add_all_anywhere_in_the_lane():
    adds = _staged_paths(_workflow())
    assert adds, 'no git add line found; the test is measuring nothing'
    for line in adds:
        assert not re.search(r'git add\s+(-A|--all|\.)\b', line), (
            'the channels lane stages the whole tree: %r' % line)
        assert '-- . ' not in line and not line.endswith('-- .'), (
            'the channels lane stages the whole tree: %r' % line)


def test_no_shared_path_is_staged():
    text = _workflow()
    for line in _staged_paths(text):
        for path in SHARED:
            assert path not in line, (
                'the lane stages %s, which more than one lane writes; that commit conflicts for ever: %r'
                % (path, line))


def test_the_served_file_is_staged_by_name():
    adds = ' '.join(_staged_paths(_workflow()))
    assert 'match_channels.json' in adds, (
        'the lane does not stage the file it exists to publish: %r' % adds)
