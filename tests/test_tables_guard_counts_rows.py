"""The tables guard refuses lost rows and lost Arabic names, and publishes a list that only changed members.

On 2026-12-09 the guard refused eighteen runs in a row over four leaves that were not
a loss: AFC Champions League 2 kept its twenty rows and swapped three rank-18 scorers for three rank-9 ones, and the
three that left carried a Latin name plus the two markers saying the source has no Arabic for them. The file stopped
publishing at 21:54:15Z and the scorers screen showed 21:54Z for two hours.

These tests build the two documents and call the writer itself, so they read the guard's behaviour rather than its
source: a list that keeps its length publishes and names the churn, a list that loses a row is refused, and a row that
loses its Arabic name is refused.
"""
import atexit
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_competition_tables as bct  # noqa: E402
import write_attempt as wt  # noqa: E402

# a refused document is evidence the test asks about; it belongs in a throwaway directory, not
# in the repo's health/refused/ where the next run finds it
wt.REFUSED_DIR = tempfile.mkdtemp(prefix='gate_refused_')
atexit.register(shutil.rmtree, wt.REFUSED_DIR, True)

# the attempt record lives beside the published file now; a test keeps it in a throwaway directory so the repo's
# health/write_attempts/ is not what the run writes into
wt.ATTEMPT_DIR = tempfile.mkdtemp(prefix='gate_attempts_')
atexit.register(shutil.rmtree, wt.ATTEMPT_DIR, True)

STAMP = '2026-12-09T20:00:00Z'


def row(rank, ar=None, en=None, team=None, value=1, missing=False):
    r = {'rank': rank, 'player_ar': ar, 'player_en': en, 'team_ar': team, 'value': value,
         'photo': None, 'read_at': STAMP, 'source': '365scores', 'status': 'single_source'}
    if missing:
        r['name_ar_missing'] = True
        r['no_source_ar'] = '365 prints this player in Latin and its own athlete record carries no Arabic name'
    return r


def doc(rows):
    return {'competitions': {'دوري أبطال آسيا 2': {'status': 'ok', 'fetched_at': STAMP,
                                                    'scorers': rows, 'assists': []}}}


ON_DISK = doc([
    row(9, ar='مالكوم دي أوليفيرا', team='التعاون', value=4),
    row(18, en='Jay Barnett', team='أدليد يونايتد', missing=True),
    row(18, en='Koldo Obieta', missing=True),
])

# same three rows in number, different members: the two Latin-only rows left, two Arabic-named rows came in
CHURNED = doc([
    row(9, ar='مالكوم دي أوليفيرا', team='التعاون', value=4),
    row(9, ar='بارفيه غياغون', team='التعاون', value=2),
    row(9, ar='كريستيان بنتيكي', team='الوحدة', value=2),
])

SHORTER = doc([
    row(9, ar='مالكوم دي أوليفيرا', team='التعاون', value=4),
    row(18, en='Jay Barnett', team='أدليد يونايتد', missing=True),
])

ARABIC_LOST = doc([
    row(9, en='مالكوم دي أوليفيرا', team='التعاون', value=4),
    row(18, en='Jay Barnett', team='أدليد يونايتد', missing=True),
    row(18, en='Koldo Obieta', missing=True),
])


class TheGuardCountsRows(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.path = os.path.join(self.dir, 'competition_scorers.json')
        with open(self.path, 'w', encoding='utf-8') as f:
            json.dump(ON_DISK, f, ensure_ascii=False)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def write(self, document):
        return bct.write(self.path, json.loads(json.dumps(document)))

    def on_disk(self):
        with open(self.path, encoding='utf-8') as f:
            return json.load(f)

    def attempt(self):
        with open(wt.attempt_path(self.path), encoding='utf-8') as f:
            return json.load(f)

    def test_a_list_that_keeps_its_length_publishes_and_names_the_churn(self):
        self.assertTrue(self.write(CHURNED), 'a list that swapped members for Arabic-named ones must publish')
        rec = self.on_disk()['competitions']['دوري أبطال آسيا 2']
        churn = rec.get('list_churn') or {}
        self.assertFalse(self.attempt()['refused'], 'the attempt is recorded as a refusal')
        self.assertIn('scorers', churn, 'the churn is not on the record')
        self.assertEqual(churn['scorers']['rows'], 3)
        self.assertEqual([p['name'] for p in churn['scorers']['out']], ['Jay Barnett', 'Koldo Obieta'])
        self.assertEqual([p['name'] for p in churn['scorers']['in']], ['بارفيه غياغون', 'كريستيان بنتيكي'])
        self.assertEqual([p['rank'] for p in churn['scorers']['in']], [9, 9])
        self.assertEqual(churn['scorers']['out'][0]['rank'], 18)

    def test_a_list_that_loses_a_row_is_refused(self):
        before = self.on_disk()
        self.assertFalse(self.write(SHORTER), 'a shorter list must be refused')
        after = self.on_disk()
        self.assertEqual(len(after['competitions']['دوري أبطال آسيا 2']['scorers']),
                         len(before['competitions']['دوري أبطال آسيا 2']['scorers']),
                         'the published rows were thinned even though the guard refused')
        self.assertTrue(self.attempt()['refused'])

    def test_a_row_that_loses_its_arabic_name_is_refused(self):
        self.assertFalse(self.write(ARABIC_LOST), 'an Arabic name that went away must be refused')
        after = self.on_disk()
        self.assertEqual(after['competitions']['دوري أبطال آسيا 2']['scorers'][0]['player_ar'],
                         'مالكوم دي أوليفيرا', 'the published Arabic name was replaced even though the guard refused')

    def test_a_row_that_gains_an_arabic_name_publishes(self):
        gained = doc([
            row(9, ar='مالكوم دي أوليفيرا', team='التعاون', value=4),
            row(18, ar='جاي بارنيت', team='أدليد يونايتد'),
            row(18, en='Koldo Obieta', missing=True),
        ])
        self.assertTrue(self.write(gained), 'a row that gained its Arabic name must publish')
        self.assertFalse(self.attempt()['refused'])

    def test_a_stamp_that_moved_is_not_churn(self):
        moved = json.loads(json.dumps(ON_DISK))
        for r in moved['competitions']['دوري أبطال آسيا 2']['scorers']:
            r['read_at'] = '2026-12-09T23:00:00Z'
        self.assertTrue(self.write(moved))
        rec = self.on_disk()['competitions']['دوري أبطال آسيا 2']
        self.assertNotIn('list_churn', rec, 'a read stamp moving is not a member leaving the list')


if __name__ == '__main__':
    unittest.main()
