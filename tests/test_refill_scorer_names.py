"""The refill pass names a goal only from the map, and never changes how many goals a row has.

Owner 2026-12-09 (main): 64 of the 92 unnamed goals in match_scorers.json were already in player_names_ar.json - the
row was written before the map knew the name, and a finished match is never read again. The pass that closes that
window must not become a second, quieter way to invent a name: it reads the athlete id already on the row's photo and
the exact Latin name already on the row, and nothing else. A goal the map cannot name stays unnamed and counted.
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))
import build_match_scorers as B  # noqa: E402
import refill_scorer_names as R  # noqa: E402

MAP = {'names': {
    'Álex Baena': {'ar': 'أليكس باينا', 'athlete_id': '78052',
                   'source_url': 'https://webws.365scores.com/web/athletes/?athletes=78052'},
    'Only By Name': {'ar': 'بالاسم فقط', 'athlete_id': '999999', 'source': '365scores'},
    'Alex Grimaldo': {'ar': 'اليخاندرو جريمالدو', 'athlete_id': '39937', 'source': '365scores'},
}}


def write_map(doc=MAP):
    f = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8')
    json.dump(doc, f, ensure_ascii=False)
    f.close()
    return f.name


def photo(aid):
    return 'https://imagecache.365scores.com/image/upload/v1/Athletes/%s' % aid


def stale(latin, aid=None, missing=True):
    g = {'player_name_ar': None, 'side': 'home', 'minute': 64, 'type': 'normal',
         'photo': photo(aid) if aid else None, 'name_latin': latin, 'name_lang': 'latin'}
    if missing:
        g['name_ar_missing'] = 'no Arabic spelling for this name in the name map'
    return g


def doc(rows):
    return {'schema': 4, 'rows': [{'match_key': 'k%d' % i, 'scorers': sc} for i, sc in enumerate(rows)]}


class Refill(unittest.TestCase):

    def setUp(self):
        self.map = write_map()
        self.by_name, self.by_id = B.load_name_map(self.map)

    def tearDown(self):
        os.unlink(self.map)

    def test_a_goal_the_map_resolves_by_athlete_id_is_named(self):
        sc = [stale('Álex Baena', aid='78052')]
        self.assertEqual(B.refill_names(sc, self.by_name, self.by_id), ['Álex Baena'])
        self.assertEqual(sc[0]['player_name_ar'], 'أليكس باينا')
        self.assertEqual(sc[0]['name_ar_matched_by'], 'athlete_id')
        self.assertEqual(sc[0]['name_lang'], 'ar')
        self.assertIn('365scores', sc[0]['name_ar_source'])
        self.assertNotIn('name_ar_missing', sc[0])

    def test_the_latin_spelling_the_feed_printed_is_kept(self):
        sc = [stale('Álex Baena', aid='78052')]
        B.refill_names(sc, self.by_name, self.by_id)
        self.assertEqual(sc[0]['name_latin'], 'Álex Baena')

    def test_a_goal_with_no_photo_is_named_by_its_exact_latin_name(self):
        sc = [stale('Only By Name')]
        B.refill_names(sc, self.by_name, self.by_id)
        self.assertEqual(sc[0]['player_name_ar'], 'بالاسم فقط')
        self.assertEqual(sc[0]['name_ar_matched_by'], 'exact_name')

    def test_a_name_the_map_does_not_carry_is_left_alone_with_its_reason(self):
        sc = [stale('Paul Ngongo', aid='228353')]
        self.assertEqual(B.refill_names(sc, self.by_name, self.by_id), [])
        self.assertIsNone(sc[0]['player_name_ar'])
        self.assertEqual(sc[0]['name_ar_missing'], 'no Arabic spelling for this name in the name map')

    def test_an_arabic_name_is_never_touched(self):
        sc = [{'player_name_ar': 'إيسكو', 'side': 'away', 'minute': 39}]
        self.assertEqual(B.refill_names(sc, self.by_name, self.by_id), [])
        self.assertEqual(sc[0]['player_name_ar'], 'إيسكو')

    def test_a_goal_with_no_name_at_all_is_not_given_one(self):
        sc = [{'player_name_ar': None, 'side': 'home', 'minute': 26, 'photo': None}]
        self.assertEqual(B.refill_names(sc, self.by_name, self.by_id), [])
        self.assertIsNone(sc[0]['player_name_ar'])

    def test_a_map_entry_with_no_arabic_spelling_is_not_a_name(self):
        path = write_map({'names': {'Nobody': {'ar': '', 'athlete_id': '1'}}})
        try:
            by_name, by_id = B.load_name_map(path)
            sc = [stale('Nobody', aid='1')]
            self.assertEqual(B.refill_names(sc, by_name, by_id), [])
        finally:
            os.unlink(path)

    def test_the_pass_is_idempotent(self):
        sc = [stale('Álex Baena', aid='78052')]
        B.refill_names(sc, self.by_name, self.by_id)
        self.assertEqual(B.refill_names(sc, self.by_name, self.by_id), [])


class Counts(unittest.TestCase):

    def setUp(self):
        self.map = write_map()
        self.by_name, self.by_id = B.load_name_map(self.map)

    def tearDown(self):
        os.unlink(self.map)

    def test_the_goal_count_cannot_move(self):
        d = doc([[stale('Álex Baena', aid='78052'), stale('Paul Ngongo', aid='228353')]])
        before = R.tally(d, self.by_name, self.by_id)
        for row in d['rows']:
            B.refill_names(row['scorers'], self.by_name, self.by_id)
        after = R.tally(d, self.by_name, self.by_id)
        self.assertEqual(before['goals'], after['goals'])

    def test_the_two_numbers_are_rescuable_and_missing(self):
        d = doc([[stale('Álex Baena', aid='78052'), stale('Paul Ngongo', aid='228353'), stale('Only By Name')]])
        t = R.tally(d, self.by_name, self.by_id)
        self.assertEqual(t, {'goals': 3, 'unnamed': 3, 'rescuable': 2, 'missing': 1})

    def test_after_the_pass_every_remaining_unnamed_goal_is_one_the_map_lacks(self):
        d = doc([[stale('Álex Baena', aid='78052'), stale('Paul Ngongo', aid='228353')]])
        for row in d['rows']:
            B.refill_names(row['scorers'], self.by_name, self.by_id)
        t = R.tally(d, self.by_name, self.by_id)
        self.assertEqual(t['unnamed'], t['missing'])
        self.assertEqual(t['rescuable'], 0)

    def test_the_cli_refuses_to_write_when_a_count_moved(self):
        d = doc([[stale('Álex Baena', aid='78052')]])
        path = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8')
        json.dump(d, path, ensure_ascii=False)
        path.close()
        real = B.refill_names
        B.refill_names = lambda scorers, by_name, by_id: scorers.append({'player_name_ar': 'x'}) or []
        try:
            with self.assertRaises(SystemExit):
                R.main(['--path', path.name, '--map', self.map, '--write'])
        finally:
            B.refill_names = real
            os.unlink(path.name)


if __name__ == '__main__':
    unittest.main()


class TheGoalsListIsRebuiltWhenANameLands(unittest.TestCase):
    """`goals` is a copy of the counted entries, so a name this pass writes has to reach both lists.

    Owner 2026-12-15 02:00 Cairo: the build writes `goals` from `scorers`, then this pass names goals afterwards. A
    copy that is not rebuilt keeps the null, and the two lists disagree about the same goal.
    """

    def test_a_refilled_name_reaches_the_goals_list_too(self):
        doc = {'rows': [{'match_key': 'k', 'scorers': [stale('Alex Grimaldo', aid='39937')]}]}
        f = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8')
        json.dump(doc, f, ensure_ascii=False)
        f.close()
        R.main(['--write', '--path', f.name, '--map', write_map()])
        out = json.load(open(f.name, encoding='utf-8'))
        row = out['rows'][0]
        self.assertEqual(row['scorers'][0]['player_name_ar'], 'اليخاندرو جريمالدو')
        self.assertEqual(len(row['goals']), 1)
        self.assertEqual(row['goals'][0]['player_name_ar'], 'اليخاندرو جريمالدو')

    def test_a_disallowed_entry_never_reaches_the_goals_list(self):
        doc = {'rows': [{'match_key': 'k', 'scorers': [
            stale('Alex Grimaldo', aid='39937'),
            {'player_name_ar': None, 'side': 'away', 'minute': 70, 'type': 'disallowed', 'name_latin': 'X'}]}]}
        f = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8')
        json.dump(doc, f, ensure_ascii=False)
        f.close()
        R.main(['--write', '--path', f.name, '--map', write_map()])
        row = json.load(open(f.name, encoding='utf-8'))['rows'][0]
        self.assertEqual(len(row['scorers']), 2)
        self.assertEqual([g['type'] for g in row['goals']], ['normal'])
