import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts import scorers_display_ar as S


def docs():
    standings = {'competitions': {
        'دوري ORA': {'canonical_id': 'c365:552', 'display_ar': 'الدوري المصري'},
        'الدوري الإسباني': {'canonical_id': 'c365:11', 'display_ar': 'الدوري الإسباني'},
    }}
    scorers = {'competitions': {
        'دوري ORA': {'canonical_id': 'c365:552', 'scorers': [{'rank': 1}]},
        'الدوري الإسباني': {'canonical_id': 'c365:11'},
        'كأس آسيا': {'canonical_id': None},
        'مباراة ودية': {'canonical_id': 'name:مباراة ودية'},
    }}
    return scorers, standings


class TestNames(unittest.TestCase):
    def test_the_scorers_entry_takes_the_name_the_standings_decided(self):
        scorers, standings = docs()
        S.apply(scorers, standings)
        self.assertEqual(scorers['competitions']['دوري ORA']['display_ar'], 'الدوري المصري')

    def test_every_entry_gets_a_name(self):
        scorers, standings = docs()
        S.apply(scorers, standings)
        for key, entry in scorers['competitions'].items():
            self.assertTrue(entry.get('display_ar'), '%s has no display_ar' % key)

    def test_an_entry_without_an_id_says_why(self):
        scorers, standings = docs()
        S.apply(scorers, standings)
        entry = scorers['competitions']['كأس آسيا']
        self.assertEqual(entry['display_ar'], 'كأس آسيا')
        self.assertIn('no canonical_id', entry['no_source_reason'])

    def test_a_synthetic_id_is_flagged(self):
        scorers, standings = docs()
        S.apply(scorers, standings)
        self.assertTrue(scorers['competitions']['مباراة ودية']['synthetic_id'])

    def test_two_files_must_agree_on_one_name(self):
        scorers, standings = docs()
        S.apply(scorers, standings)
        self.assertEqual(S.disagreements(scorers, standings), [])

    def test_a_disagreement_is_reported_not_rewritten(self):
        scorers, standings = docs()
        S.apply(scorers, standings)
        scorers['competitions']['الدوري الإسباني']['display_ar'] = 'اسم تاني'
        bad = S.disagreements(scorers, standings)
        self.assertEqual(len(bad), 1)
        self.assertEqual(bad[0][0], 'c365:11')

    def test_an_id_with_no_standings_entry_is_a_problem(self):
        scorers, standings = docs()
        scorers['competitions']['غريب'] = {'canonical_id': 'c365:9999'}
        changed, problems = S.apply(scorers, standings)
        self.assertTrue(any('c365:9999' in p for p in problems))
        self.assertIsNone(scorers['competitions']['غريب'].get('display_ar'))


if __name__ == '__main__':
    unittest.main()


class TestTheBuilderKeepsIt(unittest.TestCase):
    """The name must survive a rebuild, so the build path itself writes it - not a hand edit after the run."""

    def test_the_build_write_path_applies_the_names(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, 'scripts', 'build_competition_tables.py'), encoding='utf-8') as fh:
            src = fh.read()
        i = src.find('ok = write(OUT_SCORERS, sc) and ok')
        self.assertTrue(i > 0, 'the scorers write is gone from the builder')
        before = src[:i]
        self.assertIn('scorers_display_ar', before, 'the builder writes the scorers file without applying the names')
        self.assertIn('disagreements', before, 'the builder does not fail on a name disagreement')


class TestAShortReadIsRetried(unittest.TestCase):
    """A single short read must not freeze the file: retry once, then believe what the second read says."""

    def setUp(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        import importlib.util
        spec = importlib.util.spec_from_file_location('bct_retry', os.path.join(root, 'scripts', 'build_competition_tables.py'))
        self.src = open(os.path.join(root, 'scripts', 'build_competition_tables.py'), encoding='utf-8').read()

    def test_short_read_is_recognised(self):
        self.assertIn('def short_read(rows, prev_rows)', self.src)
        self.assertIn('return prev_rows is not None and rows < prev_rows', self.src)

    def test_a_retry_only_wins_when_it_brings_the_rows_back(self):
        self.assertIn('def retry_wins(retry_rows, prev_rows)', self.src)
        self.assertIn('return prev_rows is not None and retry_rows >= prev_rows', self.src)

    def test_the_read_loop_actually_retries(self):
        self.assertIn('SHORT %d < %d rows, re-reading once', self.src)
        self.assertIn('retry_wins(_rows2, _prev_rows)', self.src)

    def test_the_behaviour(self):
        import sys as _s
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        _s.path.insert(0, os.path.join(root, 'scripts'))
        ns = {}
        import re
        for fn in ('_prev_row_count', 'short_read', 'retry_wins'):
            m = re.search(r'^def %s\(.*?(?=^def |\Z)' % fn, self.src, re.S | re.M)
            exec(m.group(0), ns)
        self.assertFalse(ns['short_read'](36, 36))
        self.assertTrue(ns['short_read'](35, 36))
        self.assertFalse(ns['short_read'](35, None))
        self.assertTrue(ns['retry_wins'](36, 36))
        self.assertFalse(ns['retry_wins'](35, 36))
        self.assertEqual(ns['_prev_row_count']({'x': {'row_count': 36}}, 'x'), 36)
        self.assertIsNone(ns['_prev_row_count']({}, 'x'))
