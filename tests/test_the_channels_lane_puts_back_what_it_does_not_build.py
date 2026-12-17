"""The channels lane puts back the five paths it does not build, before it stages anything.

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
    assert body.index('git checkout -- "$f"') < body.index('git add -A')


def test_the_staging_line_excludes_all_five():
    body = text()
    start = body.index('git add -A')
    end = body.index('pipeline/ys_fetch_state.json', start)
    line = body[start:body.index('\n', end)]
    for path in FOREIGN:
        assert "':(exclude)%s'" % path in line, path


def test_the_existing_exclusions_are_still_there():
    body = text()
    assert "':(exclude)pipeline/lineup_candidates.json'" in body
    assert "':(exclude)state.json'" in body
