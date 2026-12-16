"""Merging a duplicate channel leaves one row, and its spellings become aliases on that row.

Owner 2026-12-16 12:05 Cairo. The first version of apply_merges left the duplicate row in `channels` and copied its
names onto the survivor's alias list, so one key was claimed by two rows: refresh-channels-frequencies n125 step 4
exited 2 with `keys two rows claim: 1` from tests/test_channel_names_one_key, and the registry did not publish.

The rule these tests pin: after a merge there is one row for the channel, the duplicate's spellings are on the
survivor's alias list, no key is claimed twice, the fold is the registry's own rule (name_index rebuilt from the rows
that remain), and the row that left is named in `merged_rows`.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import build_kingofsat_channels as bk  # noqa: E402
import channel_name_key as nk  # noqa: E402


def doc():
    return {"schema": 1, "channels": [
        {"channel_id": "onsport", "channel_ar": "أون سبورت", "ledger_name": "On Sport",
         "aliases_ar": [], "satellites": [{"satellite": "Nilesat 201", "position": "7.0W",
                                           "frequency": 27500, "polarity": "V"}]},
        {"channel_id": "onsport1", "channel_ar": "أون سبورت 1", "ledger_name": "On Sport 1",
         "aliases_ar": [], "satellites": [{"satellite": "Nilesat 201", "position": "7.0W",
                                           "frequency": 27500, "polarity": "V"}]},
    ], "counts": {"channels": 2, "lines": 2}}


# The table is passed in: `build_kingofsat_channels.MERGES` holds no entry today (the onsport1 merge was withdrawn
# on 2026-12-16 because its two rows carry different frequencies), and this module tests the mechanism, not the one
# production entry it used to read.
SPEC = {"onsport1": {"into": "onsport", "aliases": ["On Sport 1"],
                     "why": "test fixture: one channel written two ways"}}


def merged():
    """apply_merges mutates the document it is given and returns the ids it folded."""
    d = doc()
    bk.apply_merges(d, SPEC)
    return d


class AMergeLeavesOneRow(unittest.TestCase):
    def test_the_duplicate_row_is_gone(self):
        out = merged()
        ids = [c.get("channel_id") for c in out["channels"]]
        self.assertNotIn("onsport1", ids, "the merged row is still in the channel list")
        self.assertIn("onsport", ids)

    def test_no_key_is_claimed_by_two_rows(self):
        out = merged()
        seen = {}
        for c in out["channels"]:
            for name in [c.get("channel_ar"), c.get("ledger_name")] + list(c.get("aliases_ar") or []):
                if not str(name or "").strip():
                    continue
                k = nk.key(str(name).strip())
                self.assertNotIn(k, seen,
                                 "key %r is claimed by both %r and %r" % (k, seen.get(k), c.get("channel_id")))
                seen[k] = c.get("channel_id")

    def test_the_spellings_survive_on_the_survivor(self):
        out = merged()
        survivor = [c for c in out["channels"] if c.get("channel_id") == "onsport"][0]
        names = [survivor.get("channel_ar"), survivor.get("ledger_name")] + list(survivor.get("aliases_ar") or [])
        keys = {nk.key(str(n)) for n in names if str(n or "").strip()}
        self.assertIn(nk.key("أون سبورت 1"), keys, "the duplicate's Arabic spelling was lost in the merge")
        self.assertIn(nk.key("On Sport 1"), keys, "the duplicate's Latin spelling was lost in the merge")

    def test_the_row_that_left_is_named(self):
        out = merged()
        rows = out.get("merged_rows") or []
        self.assertEqual([r.get("row") for r in rows], ["onsport1"],
                         "the merged row is not named in merged_rows")
        self.assertEqual(rows[0].get("into"), "onsport")
        self.assertTrue(rows[0].get("why"), "the merge carries no reason")

    def test_the_name_index_is_rebuilt_from_the_rows_that_remain(self):
        out = merged()
        index = out.get("name_index") or {}
        self.assertNotIn("onsport1", set(index.values()),
                         "a spelling still maps to the row that was removed")

    def test_a_merge_whose_row_is_absent_changes_nothing(self):
        d = doc()
        d["channels"] = [c for c in d["channels"] if c["channel_id"] != "onsport1"]
        bk.apply_merges(d, SPEC)
        out = d
        self.assertEqual([c.get("channel_id") for c in out["channels"]], ["onsport"])


if __name__ == "__main__":
    unittest.main()
