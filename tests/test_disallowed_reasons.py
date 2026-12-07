"""reason_ar on a disallowed goal: the source's own subtype, and no field at all when it states none.

Owner 2026-12-07 (parent): reason_state 'source_subtype' with reason_code = subTypeId, the label passed through
exactly as the source wrote it, the field absent when there is no subtype, and per-field provenance kept (type and
reason from 365, player from ysscores).

The payload below is not invented: these events are copied from gameId 4741965 (Man Utd-Coventry), fetched
2026-12-07, where the 43' cancelled goal is eventType {"id": 11, "subTypeId": 25, "subTypeName": "Var"} and carries
no playerId, while a normal goal carries subType 1 "هدف ميداني".
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_scorers as M

PAGE = '''
<div class="match-event-item goal for-team-a">
<a role="button" event_name="هدف" event_id="1" player_a="محمد أسامة" min="30">
</div>
<div class="match-event-item goal for-team-b">
<a role="button" event_name="هدف ملغي" event_id="2" player_a="بريان مبويمو" min="43">
</div>
'''

PAYLOAD = json.dumps({'game': {
    'id': 4741965,
    'homeCompetitor': {'id': 105, 'name': 'مانشستر يونايتد'},
    'awayCompetitor': {'id': 24, 'name': 'كوفنتري سيتي'},
    'events': [
        {'competitorId': 105, 'gameTime': 30.0, 'eventType': {'id': 1, 'name': 'هدف', 'subTypeId': 1,
                                                              'subTypeName': 'هدف ميداني'}},
        {'competitorId': 24, 'gameTime': 43.0, 'eventType': {'id': 11, 'name': 'الهدف الغي', 'subTypeId': 25,
                                                             'subTypeName': 'Var'}},
    ]}}, ensure_ascii=False)

# the same game with the subtype the source sometimes omits: Woodwork and Substitution arrive with subTypeId -1
PAYLOAD_NO_SUBTYPE = json.dumps({'game': {
    'homeCompetitor': {'id': 105}, 'awayCompetitor': {'id': 24},
    'events': [{'competitorId': 24, 'gameTime': 43.0, 'eventType': {'id': 11, 'name': 'الهدف الغي',
                                                                    'subTypeId': -1}}]}}, ensure_ascii=False)


def _row(scorers=None, key='2026-12-05|15:00|ys:1|ys:2'):
    return {'match_key': key, 'ys_match_id': '1', 'final_score': [1, 0], 'scorers': scorers or []}


class Reasons(unittest.TestCase):
    def test_the_label_is_the_source_subtype_as_written(self):
        got = M.disallowed_reasons(PAYLOAD)
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0], {'side': 'away', 'minute': 43, 'sub_type_id': 25, 'label_ar': 'Var'})

    def test_a_normal_goal_states_no_reason(self):
        self.assertEqual([r for r in M.disallowed_reasons(PAYLOAD) if r['side'] == 'home'], [])

    def test_no_subtype_means_no_reason(self):
        self.assertEqual(M.disallowed_reasons(PAYLOAD_NO_SUBTYPE), [])

    def test_an_unreadable_payload_states_no_reason(self):
        self.assertEqual(M.disallowed_reasons('not json'), [])
        self.assertEqual(M.disallowed_reasons(json.dumps({'game': {}})), [])

    def test_attach_writes_the_fields_and_its_provenance(self):
        row = _row([{'side': 'away', 'minute': 43, 'type': 'disallowed', 'player_name_ar': 'بريان مبويمو'}])
        out, got = M.attach_reasons(row, M.disallowed_reasons(PAYLOAD))
        e = out['scorers'][0]
        self.assertEqual(got, 1)
        self.assertEqual(e['reason_ar'], 'Var')
        self.assertEqual(e['reason_state'], 'source_subtype')
        self.assertEqual(e['reason_code'], 25)
        self.assertEqual(e['provenance'], {'type': '365', 'reason': '365', 'player': 'ysscores'})
        self.assertNotIn('reason_ar', row['scorers'][0])   # the input row is not mutated

    def test_attach_removes_a_reason_the_source_no_longer_states(self):
        row = _row([{'side': 'away', 'minute': 43, 'type': 'disallowed', 'reason_ar': 'Var',
                     'reason_state': 'source_subtype', 'reason_code': 25, 'provenance': {'reason': '365'}}])
        out, got = M.attach_reasons(row, [])
        e = out['scorers'][0]
        self.assertEqual(got, 0)
        for k in ('reason_ar', 'reason_state', 'reason_code', 'provenance'):
            self.assertNotIn(k, e)

    def test_a_disallowed_goal_of_the_other_side_does_not_take_the_reason(self):
        row = _row([{'side': 'home', 'minute': 43, 'type': 'disallowed'}])
        out, got = M.attach_reasons(row, M.disallowed_reasons(PAYLOAD))
        self.assertEqual(got, 0)
        self.assertNotIn('reason_ar', out['scorers'][0])

    def _build(self, reason_ids):
        def fetch(url):
            return PAYLOAD if 'gameId=' in url else PAGE
        doc = {'rows': [_row()]}
        return M.build(doc, fetch=fetch, reason_ids=reason_ids)

    def test_build_reaches_the_reason_on_a_row_that_resolves_to_a_365_game(self):
        doc, st = self._build({'2026-12-05|15:00|ys:1|ys:2': '4741965'})
        dis = [e for e in doc['rows'][0]['scorers'] if e.get('type') == 'disallowed']
        self.assertEqual(len(dis), 1)
        self.assertEqual(dis[0]['reason_ar'], 'Var')
        self.assertEqual(dis[0]['reason_code'], 25)
        self.assertEqual(st['reasons'], 1)

    def test_build_leaves_the_reason_absent_when_the_match_has_no_365_game_id(self):
        doc, st = self._build({})
        dis = [e for e in doc['rows'][0]['scorers'] if e.get('type') == 'disallowed']
        self.assertEqual(len(dis), 1)
        for k in ('reason_ar', 'reason_state', 'reason_code'):
            self.assertNotIn(k, dis[0])
        self.assertEqual(st['reasons'], 0)


if __name__ == '__main__':
    unittest.main()
