"""A Latin-sourced player's Arabic name comes from an Arabic source, joined by id, and is never built by rule.

Owner 2026-12-10 (parent): 44 players in the published expected_lineups.json carried `name_ar_source: sofascore`
and the Arabic beside them was the sheet's own transliteration - «Ahmed El Aash» published as «أحمد العاش» where
365 prints «أحمد العش». The link to 365 is the athlete's id (scripts/player_id_365.py), the position is the only
tie allowed when 365 prints more than one athlete by the same Latin name, and a player with no link keeps his
Latin name. Two candidates at one position stay unresolved: a name is not an identity.
"""
import importlib.util
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import player_id_365 as P  # noqa: E402
import sofascore_overlay as S  # noqa: E402


class TheLinkIsAnId(unittest.TestCase):
    def setUp(self):
        self._search = P.search
        self._pos = P.athlete_positions

    def tearDown(self):
        P.search = self._search
        P.athlete_positions = self._pos

    def test_one_athlete_by_the_name_is_the_link(self):
        P.search = lambda latin, cache=None: [{'id': 140779, 'name': 'أحمد عتمان'}]
        entry, why = P.resolve('Ahmed Etman', 'MF')
        self.assertIsNone(why)
        self.assertEqual(entry['player_365_id'], 140779)
        self.assertEqual(entry['name_ar'], 'أحمد عتمان')

    def test_two_athletes_at_one_position_are_not_resolved(self):
        P.search = lambda latin, cache=None: [{'id': 1, 'name': 'محمد كوكو'}, {'id': 2, 'name': 'محمد كوكو'}]
        P.athlete_positions = lambda ids, cache=None: {1: 1, 2: 1}
        entry, why = P.resolve('Mohamed Koko', 'GK')
        self.assertIsNone(entry)
        self.assertIn('a name is not an identity', why)

    def test_the_position_breaks_a_tie_between_two_athletes(self):
        P.search = lambda latin, cache=None: [{'id': 1, 'name': 'أحمد العش'}, {'id': 2, 'name': 'أحمد محمد - العش'}]
        P.athlete_positions = lambda ids, cache=None: {1: 2, 2: 3}
        entry, why = P.resolve('Ahmed El Aash', 'DF')
        self.assertIsNone(why)
        self.assertEqual(entry['player_365_id'], 1)

    def test_an_athlete_365_answers_in_latin_is_not_a_name_to_copy(self):
        P.search = lambda latin, cache=None: [{'id': 9, 'name': 'John Smith'}]
        entry, why = P.resolve('John Smith', 'FW')
        self.assertIsNone(entry)
        self.assertIn('no Arabic name', why)

    def test_a_name_365_does_not_know_stays_unresolved(self):
        P.search = lambda latin, cache=None: []
        entry, why = P.resolve('Nobody Atall', 'FW')
        self.assertIsNone(entry)
        self.assertIn('knows no athlete', why)


class TheSheetDoesNotWriteItsOwnArabic(unittest.TestCase):
    def test_a_player_with_a_link_gets_the_365_name(self):
        rows = [{'id': 140779, 'name': 'Ahmed Etman', 'ar': 'أحمد إتمان', 'pos': 'M', 'num': 8}]
        crosswalk = {'ss:140779': {'player_365_id': 140779, 'name_ar': 'أحمد عتمان'}}
        p = S.players(rows, crosswalk)[0]
        self.assertEqual(p['name_ar'], 'أحمد عتمان')
        self.assertEqual(p['name_ar_source'], '365scores')
        self.assertEqual(p['name_ar_365_id'], 140779)
        self.assertNotIn('name_ar_generated', p)

    def test_a_player_with_no_link_keeps_his_latin_name(self):
        rows = [{'id': 918586, 'name': 'Mohamed Koko', 'ar': 'محمد كوكو', 'pos': 'G', 'num': 1}]
        p = S.players(rows, {})[0]
        self.assertEqual(p['name_ar'], 'Mohamed Koko')
        self.assertEqual(p['name_ar_source'], 'latin')
        self.assertEqual(p['name_latin'], 'Mohamed Koko')
        self.assertNotIn('name_ar_generated', p)

    def test_the_crosswalk_is_what_answers_not_the_row(self):
        rows = [{'id': 5, 'name': 'X Y', 'ar': 'إكس واي', 'pos': 'F'}]
        self.assertEqual(S.players(rows, {'ss:5': {'name_ar': 'إكس واي الصحيح'}})[0]['name_ar'],
                         'إكس واي الصحيح')


class ThePublishedFileCarriesNoTransliteration(unittest.TestCase):
    def test_no_published_player_row_says_sofascore(self):
        import json
        doc = json.load(open(os.path.join(ROOT, 'expected_lineups.json'), encoding='utf-8'))
        bad = []
        for f in doc.get('fixtures') or []:
            for side in ('home', 'away'):
                for group in ('starters', 'bench'):
                    for p in (f.get(side) or {}).get(group) or []:
                        if p.get('name_ar_source') == 'sofascore':
                            bad.append((f.get('match_key'), p.get('name_latin')))
        self.assertEqual(bad, [])

    def test_a_name_is_arabic_or_latin_and_says_which(self):
        import json
        doc = json.load(open(os.path.join(ROOT, 'expected_lineups.json'), encoding='utf-8'))
        allowed = {'365scores', 'curated', 'latin'}

        def cps(v):
            """The string and the codepoint of every character in it.

            Parent 2026-12-13: a name that is neither Arabic nor Latin is a name written in a third alphabet, and the
            failure printed a 30,000-character list of rows without saying which character was wrong. The codepoints
            name it: U+04xx is Cyrillic, U+1Exx Latin Extended Additional, U+FFxx fullwidth, U+200B a zero-width space.
            """
            if v is None:
                return 'None'
            return '%r [%s]' % (v, ' '.join('U+%04X' % ord(c) for c in v))

        bad = []
        for f in doc.get('fixtures') or []:
            for side in ('home', 'away'):
                for group in ('starters', 'bench'):
                    for p in (f.get(side) or {}).get(group) or []:
                        if p.get('name_ar_source') not in allowed:
                            bad.append('%s %s/%s latin=%s printed=%s source=%r'
                                       % (f.get('match_key'), side, group,
                                          cps(p.get('name_latin')), cps(p.get('name_ar') or p.get('name_latin')),
                                          p.get('name_ar_source')))
                        # 2026-12-12: the property is "a Latin row prints its Latin name", and the assertion
                        # compared name_ar to name_latin - which the owner rule one screen up forbids: a field
                        # named `_ar` never carries a Latin spelling, so a Latin row has name_ar None and the
                        # name it prints is name_latin. The printed name is what this reads now.
                        printed = p.get('name_ar') or p.get('name_latin')
                        if p.get('name_ar_source') == 'latin' and printed != p.get('name_latin'):
                            bad.append('%s %s/%s a latin row whose printed name is not its Latin name: latin=%s '
                                       'printed=%s' % (f.get('match_key'), side, group,
                                                       cps(p.get('name_latin')), cps(printed)))
        self.assertEqual(bad, [], '%d row(s) name neither an Arabic nor a Latin name, with the codepoints of every '
                                   'character:\n%s' % (len(bad), '\n'.join(bad[:20])))


if __name__ == '__main__':
    unittest.main()
