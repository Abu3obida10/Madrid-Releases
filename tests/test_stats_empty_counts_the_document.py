"""stats_empty measures the file it is written into.

Owner 2026-12-14 (parent): the published match_stats.json said stats_empty 127 while 46 rows carried no `stats` at all,
and stats_empty_unrecorded 24 while 1 empty row named no reason. The counters were computed when `counts` was built and
the passes after that point fill and reshape `stats`, so the number described a state the file no longer had.
"""
import re
from pathlib import Path

SRC = (Path(__file__).resolve().parents[1] / 'scripts' / 'build_match_stats.py').read_text(encoding='utf-8')


def test_the_counters_are_measured_just_before_the_write():
    m = re.search(r"_shipped = doc\.get\('matches'\) or \[\]", SRC)
    assert m, 'the document-level measurement is gone'
    tail = SRC[m.start():]
    # it must be the last thing that sets the two counters
    assert tail.count("doc['counts']['stats_empty'] =") == 1
    assert tail.count("doc['counts']['stats_empty_unrecorded'] =") == 1


def test_the_definition_travels_with_the_number():
    assert 'stats_empty_definition' in SRC
    assert 'carries no stats_absent' in SRC


def test_the_unrecorded_rows_are_named():
    assert 'stats_empty_unrecorded_rows' in SRC
