import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_table_maps as B


def files():
    rows = lambda ids: [{'ys_team_id': i, 'name_ar': 'T' + i} for i in ids]
    mc = [{'match_key': 'k%d' % n, 'date': 'D', 'competition_ar': c, 'home_ar': 'T' + h, 'away_ar': 'T' + a, 'home_team_id': int(h), 'away_team_id': int(a)}
          for n, (c, h, a) in enumerate([('دوري', '1', '2'), ('دوري', '3', '4'), ('كأس', '1', '3'), ('كأس', '2', '4'), ('وحيد', '5', '6')])]
    return {'team_crests': {'teams': [{'ys_team_id': i, 'name_ar': 'T%d' % i} for i in range(1, 7)]}, 'team_canon': {'teams': []},
            'match_center': {'matches': mc},
            'match_table': {'tables': [{'league_id': '10', 'state': 'ok', 'league_name_latin': 'Liga', 'rows': rows(['1', '2', '3', '4'])},
                                       {'league_id': '11', 'state': 'ok', 'league_name_latin': 'Liga B', 'rows': rows(['5', '6'])}]},
            'kickoff_map': {'matches': []}, 'match_live': {'rows': []}, 'match_channels': {'matches': []}}


class T(unittest.TestCase):
    def test_league_resolved_cup_rejected_single_evidence_unresolved(self):
        t, l, s = B.build(files(), 'D', 'x')
        c = l['competitions']
        self.assertEqual(c['دوري']['league_id'], '10')
        self.assertEqual(c['كأس']['status'], 'rejected')      # a cup is never given the league table
        self.assertEqual(c['وحيد']['status'], 'unresolved')   # one match is not enough
        self.assertEqual(s['after'], 2)

    def test_a_name_two_catalogues_claim_is_settled_by_the_centre(self):
        f = files()
        f['team_crests']['teams'].append({'ys_team_id': 9, 'name_ar': 'T1'})
        t, l, s = B.build(f, 'D', 'x')
        self.assertEqual(t['resolved']['T1']['team_id'], '1')
        self.assertIn('9', t['resolved']['T1']['refused'])
        self.assertEqual(B.norm('الأهلي'), B.norm('الاهلى'))



class ALaneRowHasToNameTheTeamsItJoined(unittest.TestCase):
    """A row another lane joins to the centre by match_key contributes its names to the centre row's team ids.
    A row whose names describe another fixture then puts a wrong name beside a real id, and the map reads that as
    two catalogues claiming the name - which turns a settled name into an ambiguous one. Owner (parent): the check
    has to be on a field that tells the two candidates apart, and a contradiction is refused with a written reason,
    not silently.

    The field that discriminates is the id this index already ties the name to: the centre row's own id for that
    side. A name the index has never seen is not a contradiction, it is the lane's spelling, and it is taken.
    """

    def _files(self):
        f = files()
        # the centre keys T1 x T2 on k0; this lane row joined to k0 names T3 and T4 - another fixture entirely
        f['kickoff_map']['matches'] = [{'match_key': 'k0', 'home': 'T3', 'away': 'T4'}]
        return f

    def test_a_row_naming_another_fixture_is_refused_and_named(self):
        t, _, s = B.build(self._files(), 'D', 'x')
        self.assertEqual(s['joins_refused'], 1)
        self.assertEqual(t['joins_refused'][0]['match_key'], 'k0')
        self.assertEqual(t['joins_refused'][0]['centre_ids'], [1, 2])
        self.assertIn('T3', t['joins_refused'][0]['row_home'])
        self.assertTrue(t['joins_refused'][0]['reason'])

    def test_the_refused_row_does_not_make_a_settled_name_ambiguous(self):
        t, _, _ = B.build(self._files(), 'D', 'x')
        # T3 belongs to id 3 and to nothing else: the refused row must not have tied it to id 1 as well
        self.assertEqual(t['resolved']['T3']['team_id'], '3')
        self.assertNotIn('T3', t['ambiguous_names_in_index'])

    def test_a_row_naming_the_two_teams_the_other_way_round_is_refused(self):
        f = files()
        f['kickoff_map']['matches'] = [{'match_key': 'k0', 'home': 'T2', 'away': 'T1'}]
        t, _, s = B.build(f, 'D', 'x')
        self.assertEqual(s['joins_refused'], 1)
        self.assertIn('the other way round', t['joins_refused'][0]['reason'])

    def test_a_row_that_names_the_same_teams_is_taken(self):
        f = files()
        f['kickoff_map']['matches'] = [{'match_key': 'k0', 'home': 'T1', 'away': 'T2'}]
        t, _, s = B.build(f, 'D', 'x')
        self.assertEqual(s['joins_refused'], 0)
        self.assertEqual(t['resolved']['T1']['team_id'], '1')

    def test_a_spelling_the_index_does_not_know_is_taken_under_the_centre_id(self):
        """a lane's own spelling for a team is the reason this join exists; it is not a contradiction.

        It is taken into the index the table rows read (it is not in `resolved`, which lists the names
        match_center itself publishes), and taking it must not create a second id for a name that is settled.
        """
        f = files()
        f['kickoff_map']['matches'] = [{'match_key': 'k0', 'home': 'اسم جديد تماما', 'away': 'T2'}]
        t, _, s = B.build(f, 'D', 'x')
        self.assertEqual(s['joins_refused'], 0)
        self.assertNotIn('اسم جديد تماما', t['ambiguous_names_in_index'])
        self.assertEqual(t['resolved']['T2']['team_id'], '2')

    def test_a_centre_row_with_no_ids_has_nothing_to_contradict(self):
        f = files()
        f['match_center']['matches'].append({'match_key': 'k9', 'date': 'D', 'competition_ar': 'دوري',
                                             'home_ar': 'بلا', 'away_ar': 'معرف'})
        f['kickoff_map']['matches'] = [{'match_key': 'k9', 'home': 'T5', 'away': 'T6'}]
        t, _, s = B.build(f, 'D', 'x')
        self.assertEqual(s['joins_refused'], 0)


class TheNameLayerIsNotTheScope(unittest.TestCase):
    """A name the centre publishes resolves even when its match is outside the scope dates.

    Owner (parent): the map is the id layer the table rows read, so a name the centre already publishes has to be in
    it - otherwise the row falls back to the source's own spelling for a team this repo knows by id. The one-id rule
    stays: when two catalogues claim a name for two ids, the id the centre itself writes beside that name settles it,
    and the other id is written down as refused rather than dropped.
    """

    def _files(self):
        f = files()
        f['match_center']['matches'].append({'match_key': 'k7', 'date': 'E', 'competition_ar': 'دوري',
                                             'home_ar': 'T7', 'away_ar': 'T8', 'home_team_id': 7,
                                             'away_team_id': 8})
        f['team_crests']['teams'] += [{'ys_team_id': 7, 'name_ar': 'T7'}, {'ys_team_id': 8, 'name_ar': 'T8'}]
        return f

    def test_a_name_outside_the_scope_date_still_resolves(self):
        t, _, s = B.build(self._files(), 'D', 'x')
        self.assertEqual(t['resolved']['T7']['team_id'], '7')
        self.assertGreaterEqual(s['names_considered'], 8)

    def test_the_centre_settles_a_name_two_catalogues_claim(self):
        f = self._files()
        f['team_crests']['teams'].append({'ys_team_id': 9, 'name_ar': 'T7'})
        t, _, _ = B.build(f, 'D', 'x')
        self.assertEqual(t['resolved']['T7']['team_id'], '7')
        self.assertIn('9', t['resolved']['T7']['refused'])
        self.assertIn(['9'], [e['candidates'] for e in t['unresolved'] if e['name'] == 'T7'])

    def test_a_name_the_centre_never_uses_stays_unresolved(self):
        f = self._files()
        f['match_center']['matches'].append({'match_key': 'k8', 'date': 'E', 'competition_ar': 'دوري',
                                             'home_ar': 'T9', 'away_ar': 'T9b'})
        f['team_crests']['teams'] += [{'ys_team_id': 10, 'name_ar': 'T9'}, {'ys_team_id': 11, 'name_ar': 'T9'}]
        t, _, _ = B.build(f, 'D', 'x')
        self.assertNotIn('T9', t['resolved'])
        self.assertIn(['10', '11'], [e['candidates'] for e in t['unresolved'] if e['name'] == 'T9'])


class TheRefusedVote(unittest.TestCase):
    """Owner 2026-12-09 (parent): الرابطة المحترفة الجزائرية الأولى voted for table 955497 on one match, and 955497 is
    a 66-row African clubs aggregate, not the Algerian league. The link stays unresolved and the refusal is written on
    the entry, so the next reader does not spend the same match on it again."""

    ALIAS = 'الرابطة المحترفة الجزائرية الأولى'

    def _files(self):
        f = files()
        f['match_center']['matches'].append(
            {'match_key': 'k9', 'date': 'D', 'competition_ar': self.ALIAS, 'home_ar': 'T5', 'away_ar': 'T6',
             'home_team_id': 5, 'away_team_id': 6})
        f['match_table']['tables'].append(
            {'league_id': '955497', 'state': 'ok', 'league_name_latin': 'African Clubs',
             'rows': [{'ys_team_id': str(i), 'name_ar': 'T%d' % i} for i in (5, 6)]})
        return f

    def test_the_vote_is_written_down_and_refused(self):
        _, l, _ = B.build(self._files(), 'D', 'x')
        e = l['competitions'][self.ALIAS]
        self.assertEqual(e['votes'].get('955497'), 1)
        self.assertIn('955497', e['refused'])
        self.assertIn('refused 955497', e['basis'])

    def test_a_vote_that_was_never_made_is_not_named(self):
        e = B.refuse_evidence({'votes': {}, 'basis': 'no_evidence'}, self.ALIAS)
        self.assertNotIn('refused', e)

    def test_another_competition_is_untouched(self):
        e = B.refuse_evidence({'votes': {'955497': 1}, 'basis': 'x'}, 'الدوري المصري')
        self.assertNotIn('refused', e)


if __name__ == '__main__':
    unittest.main()
