"""The channels lane stages its own file by name, never the tree.

Owner 2026-12-17 (parent 06:45 EET). Measured on run 371 (49973961804): ten CONFLICT (content) lines on rebase -
channel_merge_log.json, channel_ys_layer.json, data/channel_input_stale.json and seven data/lane_steps/*.json -
the push was refused with `retrying cannot change the answer`, and match_channels.json was never published. Those
files are written by more than one lane, so a commit that carries them collides for ever. The lane publishes
match_channels.json and nothing else; a broader `git add` is the defect, not the fix.

2026-12-17 (parent 19:42 EET): `channel_merge_log.json` leaves that list, and the reason is a measurement rather than
a preference. The rule the owner set is that the log ships in the same commit as the file it describes, and the writer
records the move; on origin/main the log described fc5e832a... at describes_updated_at 17:38:15Z while the served
file was e1b97e10... at 18:09:47Z, so the served file had moved twice and no commit recorded either move. It could
not ship from this lane while it was in the list above: the restamp writes describes_sha256 for the file this run
commits, `git checkout --` put the previous cycle's log back, and the commit staged two paths. The other lane that
committed it (refresh-channels-30) restamps against a copy of the served file it then throws away, so the log it
publishes describes bytes nobody serves. One writer is what makes the staging safe, so the two tests at the bottom
hold that shape: this lane stages the log, and no other lane does.
"""
import io
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
WORKFLOW = os.path.join(HERE, '..', '.github', 'workflows', 'match-channels-file.yml')

SHARED = (
    'channel_ys_layer.json', 'data/channel_input_stale.json',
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


def test_the_merge_log_is_staged_beside_the_file_it_describes():
    adds = ' '.join(_staged_paths(_workflow()))
    assert 'channel_merge_log.json' in adds, (
        'the lane publishes match_channels.json and leaves the log that describes it behind: %r' % adds)


def test_no_other_lane_stages_the_merge_log():
    """One writer, or the commit that carries it collides for ever - the rule this file already applies to the file.

    refresh-channels-30 builds a copy of match_channels.json and discards it, so a log restamped against that copy
    describes bytes nobody serves. It names the log as excluded instead, and puts it back from HEAD before the push.
    """
    lane = os.path.join(HERE, '..', '.github', 'workflows', 'refresh-channels-30.yml')
    with io.open(lane, encoding='utf8') as f:
        text = f.read()
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith('git add'):
            assert "':(exclude)channel_merge_log.json'" in stripped, (
                'a lane that does not publish match_channels.json stages the log that describes it: %r' % stripped)
    assert '--own channel_merge_log.json' not in text, (
        'refresh-channels-30 still claims the merge log as its own to publish')
