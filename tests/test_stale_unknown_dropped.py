"""A fixture long over that cannot say what happened leaves the centre, and the drop is named.

Owner 2026-12-14 (parent): "صف كيكوفه عدّى أكتر من ٣ ساعات، ومفيش سكور، وstatus مش في قاموس التطبيق -> يتشال من المركز،
ويتكتب في health.json باسم stale_unknown_dropped مع عدّاد وأسماء الصفوف." The rule is over every row, so the tests are
written on the rule and not on the two rows that were caught.
"""
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import build_match_center as b  # noqa: E402

NOW = dt.datetime(2026, 12, 14, 15, 0, tzinfo=dt.timezone.utc)


def drop(rows):
    return b.drop_rows_the_app_cannot_place(rows, now=NOW)


def test_a_word_the_app_cannot_place_on_a_fixture_long_over_is_dropped_and_named():
    # no explanation on the row: this is the stray word a source dropped in, which is what the rule refuses
    rows = [{'match_key': 'k1', 'kickoff_utc': '2026-12-10T17:45:00Z', 'status': 'unknown'},
            {'match_key': 'k2', 'kickoff_utc': '2026-12-14T20:00:00Z', 'status': 'not_started'}]
    dropped = drop(rows)
    assert [d['match_key'] for d in dropped] == ['k1']
    assert [r['match_key'] for r in rows] == ['k2']
    assert dropped[0]['status_raw'] == 'unknown'
    assert 'three hours' in dropped[0]['reason']
    assert b.STALE_UNKNOWN_DROPPED['count'] == 1


def test_a_null_status_that_names_its_reason_stays_in_the_file():
    """179 rows like this were taken out of the published centre on 2026-12-14T15:44Z by a condition that read
    "not in the vocabulary" as "not a word". The gate keeps this shape legal: a row that says why it has no state."""
    rows = [{'match_key': 'k1', 'kickoff_utc': '2026-12-10T17:45:00Z', 'status': None,
             'status_unresolved': 'kickoff passed more than three hours ago and no result was read'}]
    assert drop(rows) == []
    assert len(rows) == 1


def test_a_postponed_row_stays_because_the_source_said_so():
    rows = [{'match_key': 'k1', 'kickoff_utc': '2026-12-10T17:45:00Z', 'status': 'postponed'}]
    assert drop(rows) == []
    assert len(rows) == 1


def test_a_finished_row_stays():
    rows = [{'match_key': 'k1', 'kickoff_utc': '2026-12-10T17:45:00Z', 'status': 'finished',
             'score': {'home': 2, 'away': 1}}]
    assert drop(rows) == []
    assert len(rows) == 1


def test_a_row_inside_the_play_window_stays_with_its_reason():
    rows = [{'match_key': 'k1', 'kickoff_utc': '2026-12-14T14:30:00Z', 'status': None,
             'status_unresolved': 'in play and not started cannot be told apart'}]
    assert drop(rows) == []
    assert len(rows) == 1


def test_a_row_with_a_score_is_never_dropped_for_its_status_word():
    rows = [{'match_key': 'k1', 'kickoff_utc': '2026-12-10T17:45:00Z', 'status': 'unknown',
             'score': {'home': 0, 'away': 0}}]
    assert drop(rows) == []
    assert len(rows) == 1


def test_a_dropped_row_hands_its_fields_to_the_coverage_guard():
    """The guard refuses a field that shrinks with no reason. A row dropped on purpose takes its channel with it, so
    the guard has to be told which rows left, or the whole centre build stops - it did, at 15:30:35Z."""
    rows = [{'match_key': 'k1', 'kickoff_utc': '2026-12-10T17:45:00Z', 'status': 'unknown',
             'channel_primary': 'beIN 1'}]
    drop(rows)
    assert [r['match_key'] for r in b.STALE_UNKNOWN_DROPPED['full']] == ['k1']
    assert b.STALE_UNKNOWN_DROPPED['full'][0].get('channel_primary') == 'beIN 1'


def test_the_record_is_reset_when_nothing_is_dropped():
    drop([{'match_key': 'k1', 'kickoff_utc': '2026-12-10T17:45:00Z', 'status': 'unknown'}])
    assert b.STALE_UNKNOWN_DROPPED['count'] == 1
    drop([{'match_key': 'k2', 'kickoff_utc': '2026-12-14T20:00:00Z', 'status': 'not_started'}])
    assert b.STALE_UNKNOWN_DROPPED['count'] == 0 and b.STALE_UNKNOWN_DROPPED['rows'] == []


def test_the_gate_reports_the_drop_with_its_count_and_keys():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts' / 'feed_gate'))
    import validate_feeds as vf

    res = {'errors': [], 'warnings': [], 'metrics': {}}
    vf.check_stale_unknown_dropped(res, [], {'doc': {'stale_unknown_dropped': {
        'count': 1, 'rows': [{'match_key': 'k1', 'status_raw': 'unknown'}]}}})
    checks = {c['check']: c for c in res['errors']}
    assert 'stale_unknown_dropped' in checks, res
    assert 'k1' in str(checks['stale_unknown_dropped'])
    assert 'stale_unknown_dropped' not in vf.BLOCKING_CHECKS


def test_the_gate_reports_a_centre_that_stopped_naming_its_drops():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts' / 'feed_gate'))
    import validate_feeds as vf

    res = {'errors': [], 'warnings': [], 'metrics': {}}
    vf.check_stale_unknown_dropped(res, [], {'doc': {'matches': []}})
    checks = {c['check']: c for c in res['errors']}
    assert 'stale_unknown_dropped' in checks
    assert checks['stale_unknown_dropped']['count'] == 1


def test_a_drop_over_the_ceiling_stops_the_build_instead_of_publishing():
    """The 179-row drop on 2026-12-14T15:44Z was published because nothing compared the count with what was approved."""
    rows = [{'match_key': 'k%d' % i, 'kickoff_utc': '2026-12-10T17:45:00Z', 'status': 'unknown'} for i in range(11)]
    try:
        drop(rows)
    except RuntimeError as exc:
        assert 'refusing to publish' in str(exc)
    else:
        raise AssertionError('a drop of 11 rows over a ceiling of 10 must stop the build')
    assert len(rows) == 11   # nothing was removed before the refusal


def test_a_word_the_build_explained_on_the_row_stays():
    """Run 3023: restoring the word `unknown` for a passed kickoff made 185 rows droppable and the ceiling stopped the
    publish. A word with status_absent beside it is this build saying it does not know, not a stray word."""
    rows = [{'match_key': 'k1', 'kickoff_utc': '2026-12-10T17:45:00Z', 'status': 'unknown',
             'status_absent': {'state': 'unknown', 'reason': 'nothing was read and the kickoff passed'}},
            {'match_key': 'k2', 'kickoff_utc': '2026-12-10T17:45:00Z', 'status': 'unknown',
             'status_unresolved': 'kickoff passed more than three hours ago and no result was read'}]
    assert drop(rows) == []
    assert len(rows) == 2
