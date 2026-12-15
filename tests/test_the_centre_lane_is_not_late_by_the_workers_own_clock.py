"""The guard that fails on the worker's own measurement, and only for this lane's file.

Owner 2026-12-15 (parent 15:18 Cairo). `/debug` read `match_center.json` as `LATE` for 1.7 hours while the centre
lane's runs were failing, and nothing failed on it.
"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import centre_lane_is_not_late as guard  # noqa: E402


def _doc(own_state, own_hours=1.7, others=None):
    lanes = {'match_center.json': {'stamp': '2026-12-15T11:34:47Z', 'hours': own_hours, 'max_h': 1,
                                   'state': own_state}}
    for k, st in (others or {}).items():
        lanes[k] = {'stamp': '2026-12-15T00:05:07Z', 'hours': 13.2, 'max_h': 3, 'state': st}
    return {'state': {'lane_ages': {'at': '2026-12-15T13:18:36.772Z', 'lanes': lanes}}}


def _run(tmp_path, doc, capsys):
    p = tmp_path / 'debug.json'
    p.write_text(json.dumps(doc), encoding='utf-8')
    rc = guard.main(['--file', str(p)])
    return rc, capsys.readouterr().out


def test_a_late_centre_fails_the_run(tmp_path, capsys):
    rc, out = _run(tmp_path, _doc('LATE'), capsys)
    assert rc == 1, out
    assert '::error::CENTRE LANE' in out
    assert '1.7 h of 1' in out


def test_a_centre_inside_its_ceiling_passes(tmp_path, capsys):
    rc, out = _run(tmp_path, _doc('ok', own_hours=0.3), capsys)
    assert rc == 0, out
    assert 'own match_center.json is ok' in out


def test_another_lane_being_late_is_a_warning_not_a_failure(tmp_path, capsys):
    """The measured case: match_scorers.json 13.2 h of 3 and news.json late while the centre was the one to judge."""
    rc, out = _run(tmp_path, _doc('ok', own_hours=0.3, others={'match_scorers.json': 'LATE', 'news.json': 'LATE'}),
                   capsys)
    assert rc == 0, out
    assert out.count('::warning::another lane is late') == 2
    assert '::error::' not in out


def test_a_document_with_no_lane_ages_is_not_green(tmp_path, capsys):
    p = tmp_path / 'empty.json'
    p.write_text('{"state": {}}', encoding='utf-8')
    with pytest.raises(SystemExit) as exc:
        guard.main(['--file', str(p)])
    assert 'no lane_ages' in str(exc.value)
