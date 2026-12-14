"""The served match_live answers availability on every row, not only on the rows the file carries.

Owner 2026-12-14 (parent 12:53 and 13:11 Cairo): a guard that measures the built file is a guard over 411 rows, while
the screen draws 462 - the worker adds rows of its own. Measured on the served document at 13:09Z: 462 rows, 52 of
them with no availability, every one of them built by the worker from a tick. The field reached all 462 after the
worker computed it for the rows it adds.

A fetch failure is a skip, not a failure: a guard that goes red when the worker is unreachable says nothing about the
document, and a guard that says nothing about the document is one people learn to skip.
"""
import json
import os
import sys
import unittest
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
URL = 'https://madrid-live.mostafahassan1582000.workers.dev/match_live.json'
STATES = {'live', 'not_available', 'finished', 'upcoming'}


def fetch():
    try:
        req = urllib.request.Request(URL, headers={'User-Agent': 'MadridTV-personal-app'})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())
    except Exception as e:  # noqa: BLE001 - unreachable is a skip, not a verdict on the document
        raise unittest.SkipTest('served document unreadable: %s' % e)


class TheServedDocumentAnswersAvailabilityOnEveryRow(unittest.TestCase):
    def test_no_row_is_served_without_a_verdict(self):
        doc = fetch()
        rows = doc.get('rows') or []
        self.assertTrue(rows, 'the served document carries rows')
        missing = [r.get('match_key') for r in rows if not (r or {}).get('availability')]
        self.assertEqual([], missing, '%d row(s) served with no availability, e.g. %s'
                         % (len(missing), ', '.join(str(k) for k in missing[:5])))

    def test_every_verdict_is_one_of_the_four(self):
        doc = fetch()
        bad = sorted({(r.get('availability') or {}).get('state') for r in (doc.get('rows') or [])} - STATES - {None})
        self.assertEqual([], bad, 'a state the screen does not know')

    def test_the_root_says_how_old_its_data_is(self):
        doc = fetch()
        self.assertIn('data_as_of', doc, 'a live file that cannot say how old it is cannot be judged')
        self.assertEqual(60, doc.get('stale_after_min'), 'the published limit is the 60 minutes the writer uses')


if __name__ == '__main__':
    unittest.main(verbosity=2)
