"""The cup panels: what the builder must never turn into a blank, and never turn into a claim.

Owner 2026-12-08 (main): the panel is the product for the competitions where the source says hasStandings false, so
each rule below is a rule about what a reader is allowed to conclude from the file.

The second half of the file is the rule that made this build land on main at all: every number is read at build time
and carries the time it was read. A stored number published under a fresh read time is the same defect as a stored
file that lies about its age, so the seed's own recorded measurements must never reach the output.
"""
import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_cup_panels as B  # noqa: E402

NO_SOURCE = 'المصدر ماعندهوش بطولة للمسابقة دي'
NO_BRACKET = 'المصدر مابينشرش مسار البطولة للمسابقة دي'

_REAL_STATS = B.stats_365
_REAL_FETCH = B.fetch
_REAL_RECORD = B.record_of


def stats_payload(goals=3, assists=2):
    """What /web/stats/ answers: two tables, chosen by name, values by stat type id."""
    def table(names, n, type_id):
        return {'name': names[0], 'rows': [{'entity': {'id': 100 + i, 'name': 'Player %d' % i,
                                                       'shortName': 'P%d' % i, 'competitorId': 7},
                                            'stats': [{'typeId': type_id, 'value': n - i}]}
                                           for i in range(n)]}
    return [table(B.GOALS_TABLE, goals, 1), table(B.ASSISTS_TABLE, assists, 2)]


COMPS = {7: 'Team Seven'}


def setUpModule():
    B.stats_365 = lambda cid: (stats_payload(), COMPS, 'stub://stats/%s' % cid)
    # No test may reach the source: the bracket fetch is stubbed to an empty payload unless a test passes its own.
    B.fetch = lambda url: {'brackets': []}
    # The competition record is stubbed to mirror the config, so a test that wants a source that disagrees with the
    # config says so itself.
    B.record_of = lambda c, cache: {'name': c['name_ar'], 'has_stats': c.get('has_stats', True),
                                    'has_standings': c.get('has_standings'),
                                    'has_brackets': c.get('has_brackets'),
                                    'read_at': '2026-12-08T09:30:00Z',
                                    'source_url': 'stub://record/%s' % c.get('competition_id')}


def tearDownModule():
    B.stats_365, B.fetch, B.record_of = _REAL_STATS, _REAL_FETCH, _REAL_RECORD


def comp(**kw):
    c = {'name_ar': 'كأس تجريبي', 'competition_id': '553', 'has_standings': False, 'has_stats': True,
         'has_brackets': True,
         'scorers_reason_ar': None, 'assists_reason_ar': None, 'bracket_reason_ar': NO_BRACKET}
    c.update(kw)
    return c


def payload(stages, cid='553'):
    return {'brackets': [{'competitionId': int(cid), 'stages': stages}]}


def stage(name, groups):
    return {'name': name, 'num': 1, 'groups': groups}


def group(num, name, participants, games):
    return {'num': num, 'name': name, 'participants': participants, 'games': games}


class Bracket(unittest.TestCase):
    def test_a_true_flag_with_an_empty_payload_is_a_read_failure_not_an_absence(self):
        cache = {'bracket:553': payload([])}
        p = B.panel(comp(), cache)
        self.assertTrue(p['bracket_failure'])
        self.assertNotIn('rounds', p['bracket'])
        self.assertIn('عطل في القراءة', p['bracket']['sentence_ar'])
        self.assertNotIn(NO_BRACKET, p['bracket']['sentence_ar'])

    def test_a_true_flag_with_no_entry_for_the_competition_is_the_same_failure(self):
        cache = {'bracket:553': payload([], cid='28')}
        p = B.panel(comp(), cache)
        self.assertTrue(p['bracket_failure'])
        self.assertNotIn('rounds', p['bracket'])

    def test_a_false_flag_draws_nothing_even_when_a_payload_would_draw(self):
        def boom(url):
            raise AssertionError('a false flag must not fetch a bracket')
        real, B.fetch = B.fetch, boom
        try:
            p = B.panel(comp(has_brackets=False), {})
        finally:
            B.fetch = real
        self.assertNotIn('rounds', p['bracket'])
        self.assertNotIn('bracket_failure', p)
        self.assertEqual(p['bracket']['sentence_ar'], NO_BRACKET)

    def test_an_empty_stage_is_dropped_and_the_drop_is_logged(self):
        stages = [stage('تصفيات', []),
                  stage('دور الـ 32', [group(1, 'G1', [{'competitorId': 7, 'name': 'بيراميدز'}],
                                             [{'startTime': '2026-08-21T19:00:00'}, {'startTime': '2026-08-22T19:00:00'}])])]
        buf = io.StringIO()
        with redirect_stdout(buf):
            p = B.panel(comp(), {'bracket:553': payload(stages)})
        self.assertEqual([r['round'] for r in p['bracket']['rounds']], ['دور الـ 32'])
        self.assertEqual(p['bracket']['games'], 2)
        self.assertIn('dropped 1 empty stage', buf.getvalue())
        self.assertIn('تصفيات', buf.getvalue())

    def test_a_tie_names_its_sides_by_id(self):
        stages = [stage('نصف النهائي', [group(1, 'G', [{'competitorId': 9930, 'name': 'فالتهوف مانهايم'},
                                                      {'competitorId': 364, 'name': 'كايزرسلاوترن'}],
                                             [{'startTime': '2026-08-21T19:00:00'}])])]
        p = B.panel(comp(), {'bracket:553': payload(stages)})
        ids = [x['competitor_id'] for x in p['bracket']['rounds'][0]['ties'][0]['participants']]
        self.assertEqual(ids, [9930, 364])
        self.assertEqual(p['bracket']['rounds'][0]['ties'][0]['games'][0]['start_time'], '2026-08-21T19:00:00')


class Sentences(unittest.TestCase):
    def test_a_competition_the_source_has_nothing_for_says_so_on_all_three_panels(self):
        c = comp(competition_id=None, has_brackets=None, scorers_reason_ar=NO_SOURCE,
                 assists_reason_ar=NO_SOURCE, bracket_reason_ar=NO_SOURCE)
        p = B.panel(c, {})
        for k in ('scorers', 'assists', 'bracket'):
            self.assertEqual(p[k]['sentence_ar'], NO_SOURCE)
            self.assertNotIn('rows', p[k])
        self.assertNotIn('rounds', p.get('bracket', {}))
        self.assertNotIn([], list(p.values()))

    def test_assists_carry_their_own_label_wherever_they_appear(self):
        p = B.panel(comp(), {'bracket:553': payload([])})
        self.assertEqual(p['assists']['subtitle_ar'], 'ترتيب المسابقة، مش تمرير لكل هدف')

    def test_a_conflict_is_drawn_on_the_panel(self):
        p = B.panel(comp(conflict=True, conflict_note_ar='مصدرين مختلفين على الأرقام'), {'bracket:553': payload([])})
        self.assertEqual(p['banner_ar'], 'مصدرين مختلفين على الأرقام')


class ReadNow(unittest.TestCase):
    def test_the_numbers_come_from_the_read_and_never_from_the_seed(self):
        # The seed measured 20 rows when the flags were set. The read answers 3. 20 must not appear anywhere.
        seed = {'flags_checked_at': '2026-12-08T06:19:00Z',
                'seed_observation': {'read_at': '2026-12-08T06:19:00Z', 'competitions': {
                    '553': {'scorers_rows': 20, 'assists_rows': 20}}},
                'competitions': [comp()]}
        doc = B.build(seed)
        panel = doc['panels'][0]
        self.assertEqual(panel['scorers']['rows'], 3)
        self.assertEqual(panel['assists']['rows'], 2)
        self.assertNotIn('seed_observation', json.dumps(doc))

    def test_a_list_that_does_not_answer_is_a_read_failure_not_the_recorded_absence(self):
        def dead(cid):
            raise OSError('no route to host')
        real, B.stats_365 = B.stats_365, dead
        try:
            p = B.panel(comp(), {'bracket:553': payload([])})
        finally:
            B.stats_365 = real
        for k in ('scorers', 'assists'):
            self.assertEqual(p[k]['sentence_ar'], B.STATS_FAILED)
            self.assertNotIn('rows', p[k])
            self.assertNotEqual(p[k]['sentence_ar'], NO_SOURCE)
            self.assertTrue(p[k]['read_failure'])
            # a failure has a read time too: the panel says when it tried
            self.assertRegex(p[k]['read_at'], r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$')

    def test_every_published_number_carries_the_time_it_was_read(self):
        p = B.panel(comp(), {'bracket:553': payload([stage('النهائي', [group(1, 'G', [], [{'startTime': 'x'}])])])})
        for k in ('scorers', 'assists', 'bracket'):
            self.assertRegex(p[k]['read_at'], r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$')
            self.assertTrue(p[k]['source_url'].startswith('http') or p[k]['source_url'].startswith('stub://'))
        self.assertTrue(p['scorers']['source_url'].endswith('553'))

    def test_a_placeholder_photo_becomes_null(self):
        def stub(cid):
            tables = stats_payload()
            for t in tables:
                for r in t['rows']:
                    r['entity']['id'] = 48
            return tables, COMPS, 'stub://stats/%s' % cid
        real, B.stats_365 = B.stats_365, stub
        real_photo = B.ATHLETE_365
        B.ATHLETE_365 = 'https://example.invalid/player/%s/no_player.png'
        try:
            p = B.panel(comp(), {'bracket:553': payload([])})
        finally:
            B.stats_365, B.ATHLETE_365 = real, real_photo
        self.assertIsNone(p['scorers']['sample']['photo'])

    def test_the_flags_age_travels_with_the_file(self):
        seed = {'flags_checked_at': '2026-12-08T06:19:00Z', 'competitions': [comp()]}
        doc = B.build(seed)
        self.assertEqual(doc['flags_checked_at'], '2026-12-08T06:19:00Z')
        self.assertRegex(doc['generated_at'], r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$')

    def test_a_competition_with_no_id_never_calls_the_stats_endpoint(self):
        def boom(cid):
            raise AssertionError('a competition with no id has no page to read')
        real, B.stats_365 = B.stats_365, boom
        try:
            p = B.panel(comp(competition_id=None, scorers_reason_ar=NO_SOURCE, assists_reason_ar=NO_SOURCE), {})
        finally:
            B.stats_365 = real
        self.assertEqual(p['scorers']['sentence_ar'], NO_SOURCE)


class Flags(unittest.TestCase):
    """The source's own record of itself decides the panel, and the panel says which record spoke."""

    def test_a_competition_the_source_says_has_no_stats_is_never_read(self):
        def boom(cid):
            raise AssertionError('hasStats false means there is no list to fetch')
        real_r, real_s = B.record_of, B.stats_365
        B.record_of = lambda c, cache: {'name': 'كأس المانيا', 'has_stats': False, 'has_standings': False,
                                        'has_brackets': True, 'read_at': '2026-12-08T09:30:00Z',
                                        'source_url': 'stub://record/28'}
        B.stats_365 = boom
        try:
            p = B.panel(comp(competition_id='28'), {'bracket:28': payload([], cid='28')})
        finally:
            B.record_of, B.stats_365 = real_r, real_s
        for k in ('scorers', 'assists'):
            self.assertEqual(p[k]['sentence_ar'], B.NO_LIST)
            self.assertNotIn('rows', p[k])
            self.assertNotIn('read_failure', p[k])
        self.assertEqual(p['source']['flags_from'], 'source')
        self.assertFalse(p['source']['has_stats'])

    def test_the_source_flags_beat_the_config(self):
        # the config says there is no bracket, the source says it has one: the source wins
        real_r = B.record_of
        B.record_of = lambda c, cache: {'name': 'x', 'has_stats': True, 'has_standings': False, 'has_brackets': True,
                                        'read_at': '2026-12-08T09:30:00Z', 'source_url': 'stub://record/553'}
        try:
            p = B.panel(comp(has_brackets=False),
                        {'bracket:553': payload([stage('النهائي', [group(1, 'G', [], [{'startTime': 'x'}])])])})
        finally:
            B.record_of = real_r
        self.assertEqual([r['round'] for r in p['bracket']['rounds']], ['النهائي'])

    def test_the_config_flags_stand_in_when_the_source_does_not_answer(self):
        real_r = B.record_of
        B.record_of = lambda c, cache: None
        try:
            p = B.panel(comp(has_brackets=False), {'bracket:553': payload([])})
        finally:
            B.record_of = real_r
        self.assertEqual(p['source']['flags_from'], 'config')
        self.assertTrue(p['source']['has_stats'])
        # and the config's absence sentence is used, not the read-failure one
        self.assertEqual(p['bracket']['sentence_ar'], NO_BRACKET)

    def test_the_panel_records_the_name_the_source_uses(self):
        real_r = B.record_of
        B.record_of = lambda c, cache: {'name': 'كأس الكاراباو', 'has_stats': True, 'has_standings': False,
                                        'has_brackets': False, 'read_at': '2026-12-08T09:30:00Z',
                                        'source_url': 'stub://record/9'}
        try:
            p = B.panel(comp(name_ar='كأس الرابطة الإنجليزية', competition_id='9'), {})
        finally:
            B.record_of = real_r
        self.assertEqual(p['source']['source_name'], 'كأس الكاراباو')
        self.assertEqual(p['source']['name'], 'كأس الرابطة الإنجليزية')
        self.assertFalse(p['source']['has_brackets'])


if __name__ == '__main__':
    unittest.main()
