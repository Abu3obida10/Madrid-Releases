"""The channels lane puts back the paths it does not build, before it stages its own.

2026-12-17 (parent 16:57): the lane stopped staging the tree - `git add -A` with `:(exclude)` entries became
`git add -- match_channels.json`, one named path. The three tests below asked for the old shape, so they failed on
a lane that had got stricter. They now ask for the contract the lane actually keeps: every foreign path is put
back from HEAD, and the only thing staged is the file this lane builds.

Owner 2026-12-17 (parent 06:00 EET). `match-channels-file` was refused on push attempt 1 of every run from
2026-12-16T20:43:54Z with CONFLICT (content) in data/lane_steps/refresh_channels.json,
data/scope_dropped_channels.json, health/write_attempts/match_satellite_verified.json, pipeline/ys_fetch_log.json
and pipeline/ys_fetch_state.json - none of them this lane's. The cost was not a red run: match_channels.json stayed
at 2026-12-16T19:54:40Z while its readers kept reading, so refresh-channels-30 step 15 measured the served file 7.69
hours old against a 2 hour limit.
"""
import io
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW = os.path.join(ROOT, '.github', 'workflows', 'match-channels-file.yml')

FOREIGN = ('data/lane_steps/refresh_channels.json', 'data/scope_dropped_channels.json',
           'health/write_attempts/match_satellite_verified.json', 'pipeline/ys_fetch_log.json',
           'pipeline/ys_fetch_state.json')


def text():
    return io.open(WORKFLOW, encoding='utf-8').read()


def test_every_foreign_path_is_named_and_restored():
    body = text()
    for path in FOREIGN:
        assert path in body, path
    assert 'git checkout -- "$f"' in body


def test_the_restore_happens_before_anything_is_staged():
    body = text()
    assert body.index('git checkout -- "$f"') < body.index('git add -- match_channels.json')


def test_the_only_thing_staged_is_the_file_this_lane_builds():
    body = text()
    assert 'git add -- match_channels.json' in body, 'the lane stages its own file by name'
    # the comments name the old command on purpose, to say what was wrong with it; the code must not run it
    code = '\n'.join(line for line in body.splitlines() if not line.strip().startswith('#'))
    assert 'git add -A' not in code, 'staging the tree is what published eleven files this lane does not build'
    tail = body.split('git add -- match_channels.json')[1][:200]
    for path in FOREIGN:
        assert path not in tail, path


def test_the_paths_that_were_excluded_are_still_put_back():
    # the exclusions became restores: a path this lane does not build is put back from HEAD rather than filtered
    body = text()
    assert 'pipeline/lineup_candidates.json' in body
    assert 'state.json' in body
