"""A folded spelling is not an empty competition, and `ok` is not a claim a record can make while holding nothing.

Owner 2026-12-08 (parent): nine spellings of four competitions were published with status ok, an empty scorers list
and an empty assists list. Their rows had been folded into the published spelling - the fold recorded where - and the
gate read the nine keys as nine competitions that lost their table: complete_ratio 93.8% -> 75.0% and two
field_lost_records failures for 9 rows that never left the file. The total could not see the fold, and the records
themselves still said ok while publishing nothing.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'feed_gate'))
import validate_feeds as V  # noqa: E402


def run_ok_but_empty(rows):
    res = {'errors': [], 'warnings': [], 'metrics': {}}
    V.check_ok_but_empty(res, [(str(i), r) for i, r in enumerate(rows)], {})
    return {e['check']: e['count'] for e in res['errors']}


def row(status, scorers=None, assists=None, folded_to=None):
    r = {'status': status, 'scorers': scorers if scorers is not None else [],
         'assists': assists if assists is not None else []}
    if folded_to:
        r['folded'] = {'scorers': 20, 'assists': 20, 'identical_to': folded_to}
    return r


class OkIsAClaim(unittest.TestCase):
    def test_ok_with_no_rows_is_refused(self):
        self.assertEqual(run_ok_but_empty([row('ok')]).get('ok_but_empty'), 1)

    def test_ok_with_scorer_rows_passes(self):
        self.assertEqual(run_ok_but_empty([row('ok', scorers=[{'rank': 1}])]), {})

    def test_a_source_that_did_not_answer_is_not_the_defect(self):
        self.assertEqual(run_ok_but_empty([row('no_source')]), {})

    def test_a_folded_spelling_says_alias_not_ok(self):
        self.assertEqual(run_ok_but_empty([row('alias', folded_to='كأس الكونفدرالية الإفريقية')]), {})

    def test_a_folded_spelling_that_still_says_ok_is_refused(self):
        # the published file on 2026-12-08: folded, empty, and still claiming ok
        self.assertEqual(run_ok_but_empty([row('ok', folded_to='كأس الكونفدرالية الإفريقية')]).get('ok_but_empty'), 1)


class CoverageReadsTheKeysThatPublish(unittest.TestCase):
    def measure(self, comps):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        path = os.path.join(d, 'competition_scorers.json')
        with open(path, 'w', encoding='utf-8') as f:
            json.dump({'competitions': comps, 'updated_at': '2026-12-08T11:33:43Z'}, f, ensure_ascii=False)
        res = V.validate_file('competition_scorers.json', path, V.SPECS['competition_scorers.json'],
                              {'now': V.now_utc(), 'sample': 0, 'offline': True, 'dir': d, 'dirty': None,
                               'channels': {}})
        return res

    def test_a_folded_spelling_is_not_an_incomplete_competition(self):
        full = [{'rank': 1, 'player_ar': 'أ', 'value': 3, 'photo': 'https://x/y.png'}]
        res = self.measure({'الأصل': {'status': 'ok', 'scorers': full, 'assists': full},
                            'الاسم البديل': {'status': 'alias', 'scorers': [], 'assists': [],
                                            'folded': {'scorers': 1, 'assists': 1, 'identical_to': 'الأصل'}}})
        self.assertEqual(res['records'], 2)
        self.assertEqual(res['coverage_records'], 1)
        self.assertEqual(res['complete_ratio'], 1.0)

    def test_the_empty_row_list_is_read_over_the_keys_that_publish(self):
        res = self.measure({'الأصل': {'status': 'ok', 'scorers': [], 'assists': []},
                            'الاسم البديل': {'status': 'alias', 'scorers': [], 'assists': [],
                                            'folded': {'scorers': 1, 'assists': 1, 'identical_to': 'الأصل'}}})
        self.assertEqual(res['sets']['empty_rows'], ['الأصل'])


if __name__ == '__main__':
    unittest.main()
