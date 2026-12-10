#!/usr/bin/env python3
"""A reason a build did not write this cycle is not a reason that build can publish.

A row the centre holds keeps the document it already had, and with it the `absent` map - sentences included. When
the verdict behind those sentences changes, the old wording survives on every row the next build does not read
again: 31 published rows still carried "the game this fixture resolved to states no per-player numbers (a fixture
that has not been played has none)" after the four-way verdict replaced that one sentence, and 11 of them were
matches their own row calls finished. A reader cannot tell a sentence this build stands behind from one it
inherited, so the carried sentence is restated from the row's own facts, or removed with the removal recorded.

The list of current wordings is checked against the verdict itself, so a new branch that forgets to declare its
sentence fails here rather than shipping a sentence nothing recognises.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_match_details_feed as feed  # noqa: E402

HOME_AR, AWAY_AR = 'غزل المحلة', 'الأهلي'
RETIRED = ('no_player_stats_in_the_365_game: the game this fixture resolved to states no per-player numbers '
           '(a fixture that has not been played has none)')


def reply(home=HOME_AR, away=AWAY_AR, status_group='4', status_text='انتهت', stats=True):
    members = []
    for i in range(1, 3):
        member = {'id': i}
        if stats:
            member['stats'] = [{'type': 30, 'value': 90}, {'type': 27, 'value': 1}]
        members.append(member)
    return {'game': {
        'id': 1, 'statusGroup': status_group, 'statusText': status_text,
        'startTime': '2026-12-10T20:00:00+02:00',
        'members': [{'id': 1, 'name': 'لاعب أول', 'jerseyNumber': 9},
                    {'id': 2, 'name': 'لاعب تاني', 'jerseyNumber': 10}],
        'homeCompetitor': {'name': home, 'lineups': {'members': members}},
        'awayCompetitor': {'name': away, 'lineups': {'members': members}},
    }}


def verdict(reply_obj, **kw):
    return feed.player_stats_verdict(reply_obj, 1, HOME_AR, AWAY_AR, **kw)


class TestTheListMatchesTheVerdict(unittest.TestCase):
    def test_every_sentence_the_verdict_can_return_is_declared_current(self):
        cases = {
            'read failed': (verdict({'error': 'HTTP 429'})[1]),
            'no game object': (verdict({})[1]),
            'another fixture': (verdict(reply(home='ريال مدريد', away='برشلونة'))[1]),
            'not finished': (verdict(reply(status_group='2', status_text='لم تبدأ', stats=False))[1]),
            'finished with no numbers': (verdict(reply(stats=False))[1]),
        }
        for label, sentence in cases.items():
            self.assertTrue(sentence, label)
            self.assertTrue(feed.reason_is_current_wording('player_stats', sentence),
                            '%s returns a sentence the wording list does not declare: %r' % (label, sentence))

    def test_the_retired_sentence_is_not_current(self):
        self.assertFalse(feed.reason_is_current_wording('player_stats', RETIRED))

    def test_a_reply_with_rows_needs_no_reason(self):
        block, why = verdict(reply())
        self.assertTrue(block)
        self.assertIsNone(why)


class TestACarriedReason(unittest.TestCase):
    def test_a_finished_match_gets_the_verdict_s_own_sentence(self):
        doc = {'status': 'finished', 'absent': {'player_stats': RETIRED}}
        self.assertEqual(1, feed.rederive_carried_reasons(doc))
        expected = verdict(reply(stats=False))[1]
        self.assertEqual(expected, doc['absent']['player_stats'])

    def test_a_match_that_has_not_started_is_restated_as_not_played(self):
        doc = {'status': 'not_started', 'absent': {'player_stats': RETIRED}}
        self.assertEqual(1, feed.rederive_carried_reasons(doc))
        self.assertTrue(doc['absent']['player_stats'].startswith('not_played_yet:'))

    def test_a_reason_no_read_this_cycle_supports_is_dropped_and_the_drop_is_recorded(self):
        # A row that says its match is being played right now: neither "finished" nor "not started" is a fact the
        # row carries, so the carried sentence cannot be restated and is not repeated.
        doc = {'status': 'live', 'absent': {'player_stats': RETIRED}}
        self.assertEqual(1, feed.rederive_carried_reasons(doc))
        self.assertNotIn('player_stats', doc['absent'])
        self.assertIn('player_stats', doc['absent_dropped'])
        self.assertIn('older wording', doc['absent_dropped']['player_stats'])

    def test_a_sentence_the_current_code_writes_is_left_alone(self):
        sentence = ('not_played_yet: the 365 game has not finished (لم تبدأ), so it states no per-player numbers')
        doc = {'status': 'not_started', 'absent': {'player_stats': sentence}}
        self.assertEqual(0, feed.rederive_carried_reasons(doc))
        self.assertEqual(sentence, doc['absent']['player_stats'])
        self.assertNotIn('absent_dropped', doc)

    def test_a_reason_beside_a_value_is_dropped(self):
        doc = {'status': 'finished', 'player_stats': {'home': {'rows': [{'name_ar': 'x'}]}},
               'absent': {'player_stats': RETIRED}}
        self.assertEqual(1, feed.rederive_carried_reasons(doc))
        self.assertNotIn('player_stats', doc['absent'])

    def test_other_fields_are_not_touched(self):
        doc = {'status': 'finished', 'absent': {'venue': 'probed_empty', 'player_stats': RETIRED}}
        feed.rederive_carried_reasons(doc)
        self.assertEqual('probed_empty', doc['absent']['venue'])

    def test_a_document_with_no_absent_map_is_untouched(self):
        doc = {'status': 'finished'}
        self.assertEqual(0, feed.rederive_carried_reasons(doc))
        self.assertNotIn('absent_dropped', doc)


if __name__ == '__main__':
    unittest.main()
