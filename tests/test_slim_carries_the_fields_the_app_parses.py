"""The app parses 21 fields off every row of /match_center.json, and the slim row carried 12.

2026-12-16 (parent 10:37 Cairo). The worker serves /match_center.json out of match_center.slim.json whenever the
tick's centre read is newer than the published file, so the slim row IS the row the cards read during a match. The
scorer list, the channel, the commentator, the stadium, the referee, the round and the competition were dropped by
the projection, so the cards lost them for the length of the window and got them back when the tick fell behind -
the shape changed under the app without the data changing at all.

Pinned here, against the projection itself:
  1. every field the app parses is on the slim row;
  2. each one is copied exactly as the full row states it, including a null the centre states;
  3. a field the full row does not carry is not invented - the projection copies, it does not decide.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import build_center_slim as slim  # noqa: E402

APP_FIELDS = [
    'match_key', 'legacy_keys', 'kickoff_utc', 'status', 'minute', 'home_ar', 'away_ar',
    'home_team_id', 'away_team_id', 'score_home', 'score_away', 'score_verified', 'scorers',
    'competition_ar', 'channel_ar', 'channel_alt', 'channel_others', 'commentator_ar',
    'stadium_ar', 'referee_ar', 'round_ar',
]


def test_every_field_the_app_parses_is_on_the_slim_row():
    doc = {'schema': 4, 'matches': [{'match_key': 'k', 'status': 'live'}]}
    row = slim.slim(doc)['matches'][0]
    missing = [f for f in APP_FIELDS if f not in row]
    assert missing == [], 'fields the app parses but the slim row does not carry: %s' % missing


def test_each_field_is_copied_as_the_full_row_states_it():
    full = {
        'match_key': '2026-12-16|20:00|ys:1|ys:2',
        'legacy_keys': ['old-key'],
        'kickoff_utc': '2026-12-16T18:00:00Z',
        'status': 'live',
        'minute': 63,
        'home_ar': 'الأهلي',
        'away_ar': 'الزمالك',
        'home_team_id': 101,
        'away_team_id': 102,
        'score_home': 2,
        'score_away': 1,
        'score_verified': True,
        'scorers': {'home': [{'player': 'محمد', 'minute': 12, 'type': 'goal'}], 'away': []},
        'competition_ar': 'الدوري المصري',
        'channel_ar': 'أون سبورت',
        'channel_alt': 'ON Sport',
        'channel_others': ['قناة 2'],
        'commentator_ar': 'مدحت شلبي',
        'stadium_ar': 'استاد القاهرة',
        'referee_ar': 'محمود البنا',
        'round_ar': 'الجولة 5',
    }
    row = slim.slim({'matches': [full]})['matches'][0]
    for f in APP_FIELDS:
        assert row[f] == full[f], '%s was not copied as the full row states it' % f


def test_a_field_the_full_row_does_not_carry_is_not_invented():
    row = slim.slim({'matches': [{'match_key': 'k'}]})['matches'][0]
    assert row['scorers'] is None and row['channel_ar'] is None and row['minute'] is None, (
        'a field the centre does not carry is copied as None, never filled in')
