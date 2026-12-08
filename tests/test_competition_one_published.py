"""One published entry per competition, one name on it, and no pipe in any name.

Owner 2026-12-08 (main): competition_standings.json served c365:1 three times - the pipe spelling and
دوري الدرجة الأولى الإنجليزي both carried the same 24 rows with published true, and تشامبيونز شيب kept the old name -
so a screen that draws every entry drew the Championship table twice and under two names. The rule is one published
spelling per canonical id, the shown name is the one match_center already publishes, and every other spelling stays
only as an alias with no name of its own.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_competition_tables as B  # noqa: E402

PIPE = 'الدوري الإنجليزي | الدرجة الأولى'
PLAIN = 'دوري الدرجة الأولى الإنجليزي'
OLD = 'تشامبيونز شيب'


def rec(published=None, rows=2):
    r = {'status': 'league', 'tables': [{'kind': 'league', 'row_count': rows,
                                         'rows': [{'rank': 1, 'name_ar': 'أ'}]}], 'row_count': rows}
    if published is None:
        r['published_table'] = {'league_id': None, 'published': False,
                                'note': 'no table for this competition in match_table.json'}
    else:
        r['published_table'] = {'league_id': '48', 'published': True, 'published_rows': rows,
                                'agrees': True, 'diff_n': 0, 'diff': []}
    return r


def doc(comps, block='competition_standings'):
    return {'block': block, 'competitions': comps}


def three_spellings(published_on=(PIPE, PLAIN)):
    return {PIPE: rec(published=True if PIPE in published_on else None),
            PLAIN: rec(published=True if PLAIN in published_on else None),
            OLD: rec(published=True if OLD in published_on else None)}


class T(unittest.TestCase):
    def test_only_one_spelling_of_a_competition_is_published(self):
        d = doc(three_spellings())
        B.annotate([d])
        comps = d['competitions']
        pub = [k for k, v in comps.items() if (v.get('published_table') or {}).get('published')]
        self.assertEqual(len(pub), 1, pub)
        self.assertEqual(pub[0], PLAIN)

    def test_the_pipe_spelling_never_carries_the_published_table_or_a_name(self):
        d = doc(three_spellings())
        B.annotate([d])
        comps = d['competitions']
        self.assertFalse(comps[PIPE]['published_table']['published'])
        self.assertIsNone(comps[PIPE]['display_ar'])
        self.assertEqual(comps[PIPE]['duplicate_of'], PLAIN)

    def test_the_old_name_keeps_no_name_of_its_own(self):
        d = doc(three_spellings())
        B.annotate([d])
        self.assertIsNone(d['competitions'][OLD]['display_ar'])
        self.assertEqual(d['competitions'][OLD]['duplicate_of'], PLAIN)

    def test_the_published_spelling_carries_the_name_the_centre_uses(self):
        d = doc(three_spellings())
        B.annotate([d])
        self.assertEqual(d['competitions'][PLAIN]['display_ar'], PLAIN)

    def test_every_spelling_stays_findable_on_the_published_entry(self):
        d = doc(three_spellings())
        B.annotate([d])
        survivor = d['competitions'][PLAIN]
        self.assertIn(PIPE, survivor['aliases'])
        self.assertIn(OLD, survivor['aliases'])
        self.assertEqual(sorted(survivor['duplicate_keys']), sorted([PIPE, OLD]))

    def test_the_spelling_that_holds_the_table_is_the_one_published(self):
        # the canonical spelling of c365:1 is the old name; when only another spelling holds the table, that one is
        # published, because publishing a spelling with nothing behind it would empty the competition
        d = doc({PLAIN: rec(published=True), OLD: rec(), PIPE: rec()})
        B.annotate([d])
        pub = [k for k, v in d['competitions'].items() if (v.get('published_table') or {}).get('published')]
        self.assertEqual(pub, [PLAIN])

    def test_no_display_name_anywhere_carries_a_pipe(self):
        d = doc(three_spellings())
        d['competitions']['الدوري المصري | الممتاز'] = rec()
        B.annotate([d])
        names = [v.get('display_ar') for v in d['competitions'].values() if v.get('display_ar')]
        self.assertTrue(names)
        for n in names:
            self.assertNotIn('|', n)
        # a pipe spelling with no mapped name shows nothing rather than the joined string
        self.assertIsNone(d['competitions']['الدوري المصري | الممتاز']['display_ar'])
        self.assertTrue(d['competitions']['الدوري المصري | الممتاز']['display_ar_missing'])

    def test_the_scorers_file_is_left_alone(self):
        comps = {k: rec(published=True) for k in (PIPE, PLAIN, OLD)}
        d = doc(comps, block='competition_scorers')
        B.annotate([d])
        for v in d['competitions'].values():
            self.assertNotIn('display_ar', v)
            self.assertNotIn('duplicate_keys', v)
            self.assertTrue(v['published_table']['published'])


if __name__ == '__main__':
    unittest.main()
