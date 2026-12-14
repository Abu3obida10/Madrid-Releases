"""A referee's source is the page the row names, and nothing else.

Owner 2026-12-15 (parent 00:08 Cairo): twelve rows on match_center carried `source: youm7.com` beside a `source_url`
on ysscores. The source had been defaulted by the code that filled the name. The repair inside `apply()` only reaches
a row a crew record still matches, and those twelve have no record - so the correction never reached them. These tests
hold the independent pass: the host of the row's own `source_url` becomes the source, the old value is kept verbatim
in `source_repaired_from`, a row with no `source_url` gets `null` rather than a default, and the name never changes.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))

import apply_efa_referee_crews as m  # noqa: E402


def _row(**prov):
    return {'match_key': 'k', 'referee_ar': 'إبراهيم محمد', 'referee_ar_provenance': prov}


def test_a_defaulted_source_is_replaced_by_the_host_of_the_page_the_row_names():
    row = _row(source='youm7.com', source_label='data/youm7_referee_crews.json',
               source_url='https://www.ysscores.com/ar/match/6532338/Manchester-City-vs-Bradford-City',
               read_at_utc='2026-12-14T10:28:53Z')
    counts = {}
    assert m.repair_provenance_sources([row], counts) == 1
    assert row['referee_ar_provenance']['source'] == 'ysscores'
    assert row['referee_ar_provenance']['source_repaired_from'] == 'youm7.com'
    assert counts['repaired_to_host'] == 1


def test_a_row_with_no_source_url_gets_null_and_never_a_default():
    row = _row(source='youm7.com', source_label='data/youm7_referee_crews.json')
    counts = {}
    assert m.repair_provenance_sources([row], counts) == 1
    assert row['referee_ar_provenance']['source'] is None
    assert row['referee_ar_provenance']['source_repaired_from'] == 'youm7.com'
    assert row['referee_ar_provenance']['source_absent_reason'] == 'no_source_url'
    assert counts['repaired_to_null'] == 1


def test_the_name_is_never_touched_by_the_repair():
    row = _row(source='youm7.com', source_url='https://www.ysscores.com/ar/match/1/x-vs-y')
    before = row['referee_ar']
    m.repair_provenance_sources([row])
    assert row['referee_ar'] == before


def test_a_row_that_already_agrees_is_left_alone():
    row = _row(source='ysscores', source_url='https://www.ysscores.com/ar/match/1/x-vs-y')
    assert m.repair_provenance_sources([row]) == 0
    assert 'source_repaired_from' not in row['referee_ar_provenance']


def test_a_row_without_a_provenance_is_skipped():
    assert m.repair_provenance_sources([{'match_key': 'k'}]) == 0
    assert m.repair_provenance_sources([None, 3, 'x']) == 0
