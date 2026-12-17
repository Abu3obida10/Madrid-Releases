"""A live-feed read that parsed nothing is a failure, not a zero.

Owner 2026-12-17 (parent 09:31 EET): live-feed.net changed its TV-guide markup and the old reader returned
`count: 0` with a success exit, which downstream reads as "no matches today" while the page carried 19. The guard
`pipeline/channels_lane/code/lf_write.py` writes only when the read says what it saw, and its exit code carries the
verdict: 0 written, 2 parse failure (nothing written), 3 the reader did not report a parse_state (nothing written).
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
GUARD = os.path.join(HERE, '..', 'pipeline', 'channels_lane', 'code', 'lf_write.py')


def _run(payload):
    with tempfile.TemporaryDirectory() as tmp:
        raw = os.path.join(tmp, 'raw.json')
        out = os.path.join(tmp, 'livefeed.json')
        with open(raw, 'w', encoding='utf-8') as f:
            json.dump(payload, f, ensure_ascii=False)
        p = subprocess.run([sys.executable, GUARD, raw, out], capture_output=True, text=True)
        written = os.path.exists(out)
        return p.returncode, p.stdout, written


def test_a_read_that_parsed_matches_writes():
    code, out, written = _run({'parse_state': 'read_ok', 'count': 19, 'total_channels': 207,
                               'candidates': {'li_fixture': 19}})
    assert code == 0, (code, out)
    assert written, out


def test_a_parse_failure_writes_nothing_and_is_red():
    code, out, written = _run({'parse_state': 'parse_failed', 'count': 0,
                               'candidates': {'li_fixture': 19, 'match_pair': 0}})
    assert code == 2, (code, out)
    assert not written, out


def test_an_old_reader_that_reports_no_parse_state_writes_nothing():
    code, out, written = _run({'count': 0})
    assert code == 3, (code, out)
    assert not written, out


def test_an_empty_page_is_a_real_zero_and_is_written():
    code, out, written = _run({'parse_state': 'empty_page', 'count': 0, 'candidates': {'li_fixture': 0}})
    assert code == 0, (code, out)
    assert written, out
