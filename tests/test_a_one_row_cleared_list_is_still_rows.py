#!/usr/bin/env python3
"""A row list with one row left in it is a row list, not a file that carries none.

Measured 2026-12-18 on run 50338551235: data/quarantine.json's cleared held one row and the content guard reported
local_rows 0 and both base rows missing - one of them still in the file. cleared was not one of the known row names,
and the fallback only accepts a list of two or more objects.
"""

import unittest
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import guard_content_not_lost as g


class AOneRowClearedListIsStillRows(unittest.TestCase):
    def test_it(self):
        BASE = {'schema': 1, 'cleared': [
            {'match_key': '2026-12-18|13:00|ys:550433|ys:1787233', 'state': 'released'},
            {'match_key': '2026-12-20|19:00|ys:101628|ys:102106', 'state': 'released'}]}

        one = {'schema': 1, 'cleared': [BASE['cleared'][1]]}
        name, rows = g.rows_of(one, 'data/quarantine.json')
        self.assertEqual(name, 'cleared')
        self.assertEqual(len(rows), 1)
        res = g.compare('data/quarantine.json', json.dumps(BASE), json.dumps(one))
        counts = res.get('counts') or {}
        self.assertEqual(counts.get('local_rows'), 1, counts)
        self.assertEqual(counts.get('missing_rows'), 1, counts)
        self.assertEqual([g._raw_key(k) for k in res.get('missing') or []],
                         ['2026-12-18|13:00|ys:550433|ys:1787233'])
        empty = {'schema': 1, 'cleared': []}
        res2 = g.compare('data/quarantine.json', json.dumps(BASE), json.dumps(empty))
        self.assertEqual((res2.get('counts') or {}).get('missing_rows'), 2)
