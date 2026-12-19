"""The served file must say how old its source is, in the file the app reads.

Owner 2026-12-19 14:39 EET (parent): «العمر لازم يبقى على الملف عشان أي قارئ — التطبيق أو أنا — يشوفه من غير ما
يسأل حد». Measured that day: match_channels.json stood at 11:28:02Z for 70 minutes while every input was healthy,
and nothing in the file could tell a reader whether the channels behind it were 2 minutes old or 70.

The block is written on every run of the publishing lane, so the number ages with the file:
  source_generated_utc · source_age_minutes · channels_lane_stale (> 20 min) · stale_reason
  channels_unusable (> 6 h) · channels_unusable_reason
"""
import datetime
import importlib.util
import json
import os
import sys

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, 'scripts', 'stamp_feed_freshness.py')
WORKFLOW = os.path.join(ROOT, '.github', 'workflows', 'match-channels-file.yml')
NOW = datetime.datetime(2026, 12, 19, 13, 0, tzinfo=datetime.timezone.utc)


def _load():
    sys.path.insert(0, os.path.join(ROOT, 'scripts'))
    spec = importlib.util.spec_from_file_location('stamp_feed_freshness_under_test', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_fresh_source_is_not_flagged():
    block = _load().staleness(NOW, '2026-12-19T12:55:00Z')
    assert block['source_age_minutes'] == 5
    assert block['channels_lane_stale'] is False
    assert block['stale_reason'] is None
    assert block['channels_unusable'] is False


def test_past_twenty_minutes_the_file_says_so_and_says_why():
    block = _load().staleness(NOW, '2026-12-19T12:35:00Z')
    assert block['source_age_minutes'] == 25
    assert block['channels_lane_stale'] is True
    assert '25 minutes' in block['stale_reason']
    assert '20 minutes' in block['stale_reason'], 'the ceiling has to be in the sentence'
    assert block['source_generated_utc'] == '2026-12-19T12:35:00Z'
    assert block['channels_unusable'] is False


def test_past_six_hours_the_channels_are_marked_unusable():
    block = _load().staleness(NOW, '2026-12-19T05:00:00Z')
    assert block['source_age_minutes'] == 480
    assert block['channels_unusable'] is True
    assert block['channels_unusable_reason'] and '6' in block['channels_unusable_reason']


def test_a_source_with_no_stamp_is_stale_not_silent():
    block = _load().staleness(NOW, None)
    assert block['source_age_minutes'] is None
    assert block['channels_lane_stale'] is True
    assert block['stale_reason']


def test_the_stamp_writes_the_block_into_the_file(tmp_path):
    module = _load()
    path = tmp_path / 'match_channels.json'
    path.write_text(json.dumps({'generated_utc': '2026-12-19T12:35:00Z', 'matches': []}), encoding='utf-8')
    module.stamp(str(path), checked_at='2026-12-19T13:00:00Z',
                 source_stamp='2026-12-19T12:35:00Z', now=NOW)
    doc = json.loads(path.read_text(encoding='utf-8'))
    assert doc['checked_at'] == '2026-12-19T13:00:00Z'
    assert doc['source_age_minutes'] == 25
    assert doc['channels_lane_stale'] is True
    assert doc['stale_reason']


def test_the_publisher_has_its_own_clock_and_refreshes_an_old_file():
    doc = yaml.safe_load(open(WORKFLOW, encoding='utf-8'))
    on = doc.get(True) or doc.get('on')
    crons = [entry['cron'] for entry in on['schedule']]
    assert crons == ['*/15 * * * *'], crons
    assert 'refresh-centre' in on['workflow_run']['workflows']
    gate = doc['jobs']['channels-file']['steps'][2]['run']
    assert 'REFRESH_AFTER_MIN = 15' in gate
    assert 'served_age_min > REFRESH_AFTER_MIN' in gate
