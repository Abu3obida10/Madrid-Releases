"""A sheet the repo may show never loses to one it may not.

`attributable()` in `scripts/backfill_played_lineups_365.py` refuses a sheet whose `lineup_source` is
`source_unknown`. A mark that says the attributable sheet was replaced by the unattributable one is the
same refusal read backwards: the index then shows a sheet the repo will not vouch for, and the sheet it
would vouch for sits on disk marked as the loser. Owner 2026-12-13 (parent 12:25): the 31 marks written
by a one-off pass were exactly that, so the direction is pinned here.
"""
import json
import os
import unittest

import scripts.backfill_played_lineups_365 as B

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class AnAttributableSheetNeverLosesToAnUnattributableOne(unittest.TestCase):
    def test_no_attributable_shard_is_marked_replaced_by_an_unattributable_one(self):
        lineups = os.path.join(ROOT, 'lineups')
        bad = []
        for fn in sorted(os.listdir(lineups)):
            if not fn.endswith('.json'):
                continue
            with open(os.path.join(lineups, fn), encoding='utf-8') as f:
                doc = json.load(f)
            if not doc.get('superseded_by'):
                continue
            target = doc.get('superseded_by_file')
            if not target:
                continue
            with open(os.path.join(lineups, os.path.basename(target)), encoding='utf-8') as f:
                keeper = json.load(f)
            if B.attributable(doc) and not B.attributable(keeper):
                bad.append((fn, keeper.get('lineup_source'), target))
        self.assertEqual(bad, [])


if __name__ == '__main__':
    unittest.main()
