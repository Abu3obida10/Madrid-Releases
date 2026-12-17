#!/usr/bin/env python3
"""A merge stands only on a transponder both rows record and agree on.

Owner 2026-12-17 (parent): a merge says "these two reach the same stream", and the name only says the intention.
The transponder says the fact. Measured on the published registry, all three pointers carried a row whose tuning was
unknown (`sporttv1tv1` and `abudhabisports1` record no line at all) or plainly different (`alkassone2` records
26.0E 12246.3 V while `alkassone` records 26.0E 10770 V), and the merged row then published nothing under its own
name: the channel disappeared from the guide while the file still counted it.

So the rule is: a pointer survives only when both rows record a transponder and the two are the same one. An absent
line is not a match, and a different frequency is not the same stream.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_kingofsat_channels as builder  # noqa: E402
import channel_name_key as nk  # noqa: E402

REGISTRY = os.path.join(ROOT, "channels_frequencies.json")


def published():
    with open(REGISTRY, encoding="utf-8") as f:
        return json.load(f)


def row(channel_id, lines, name=None):
    return {"channel_id": channel_id, "channel_ar": name or channel_id, "aliases_ar": [], "satellites": lines}


def line(position, frequency, polarity, symbol_rate, source="directory"):
    return {"satellite": "some spacecraft", "position": position, "frequency": frequency, "polarity": polarity,
            "symbol_rate": symbol_rate, "fec": "3/4", "system": "DVB-S2", "sources": [source]}


class ThePublishedRegistry(unittest.TestCase):
    def test_every_merge_stands_on_one_transponder_both_rows_record(self):
        doc = published()
        rows = {c.get("channel_id"): c for c in doc["channels"]}
        merged = {cid: str(c.get("merged_into") or "").strip() for cid, c in rows.items()
                  if str(c.get("merged_into") or "").strip()}
        for cid, want in merged.items():
            self.assertIn(want, rows, "%s points at a channel the registry does not carry" % cid)
            mine = builder.tuning_of(rows[cid])
            theirs = builder.tuning_of(rows[want])
            self.assertTrue(mine, "%s is merged into %s but records no transponder" % (cid, want))
            self.assertEqual(mine, theirs, "%s and %s record different transponders" % (cid, want))

    def test_a_row_that_was_not_merged_keeps_its_own_name(self):
        doc = published()
        by_key, _ = nk.index(doc["channels"])
        for c in doc["channels"]:
            if str(c.get("merged_into") or "").strip():
                continue
            if not str(c.get("channel_ar") or "").strip():
                continue  # measured 2026-12-17: three rows publish no name; the test below holds them
            self.assertEqual(by_key.get(nk.key(c.get("channel_ar"))), c.get("channel_id"),
                             "%s does not resolve to itself" % c.get("channel_id"))

    def test_no_row_is_published_without_a_name(self):
        """parent instructed, 2026-12-17: "a name that exists in any field is not published as null".

        Measured on the published registry: `saudisport1`, `saudisport2` and `saudisport3` carried
        `channel_ar: null` while the ledger beside them carried Saudi Sport 1/2/3 and a whole sourced transponder on
        Badr 8. A null on the screen reads as a channel with no name, and the guide was carrying three real ones.
        """
        nameless = [c.get("channel_id") for c in published()["channels"]
                    if not str(c.get("channel_ar") or "").strip()]
        self.assertEqual([], nameless)

    def test_a_name_taken_from_the_ledger_says_so(self):
        """An English name standing in for an Arabic one is a fallback, and the row says which it is."""
        import give_a_row_the_name_its_ledger_states as namer
        doc = {"channels": [{"channel_id": "x", "channel_ar": None, "ledger_name": "Some Channel", "satellites": []},
                            {"channel_id": "y", "channel_ar": "اسم", "ledger_name": "Other", "satellites": []},
                            {"channel_id": "z", "channel_ar": None, "satellites": []}]}
        touched = namer.apply(doc)
        by = {c["channel_id"]: c for c in doc["channels"]}
        self.assertEqual(by["x"]["channel_ar"], "Some Channel")
        self.assertEqual(by["x"]["channel_ar_source"], "ledger_fallback")
        self.assertNotIn("channel_ar_source", by["y"])  # a name the row already carries is not a fallback
        self.assertEqual(by["z"]["channel_ar_source"], "no_name_anywhere")
        self.assertIsNone(by["z"]["channel_ar"])
        self.assertEqual([t["channel_id"] for t in touched], ["x"])

    def test_a_refused_merge_says_which_transponders_it_compared(self):
        doc = published()
        refused = [c for c in doc["channels"] if (c.get("merged_into_dropped") or {}).get("to")]
        self.assertTrue(refused, "the registry records no refused merge, so this guard is not being exercised")
        for c in refused:
            dropped = c["merged_into_dropped"]
            self.assertTrue(str(dropped.get("why") or "").strip(), c.get("channel_id"))
            self.assertNotIn("merged_into", c, c.get("channel_id"))


class TheCarry(unittest.TestCase):
    def ours(self, cid, want):
        return {"channels": [dict(row(cid, []), merged_into=want)]}

    def test_a_pointer_is_carried_when_both_rows_record_the_same_transponder(self):
        shared = [line("30.0W", 12360.3, "H", 27500)]
        new = {"channels": [row("a", shared), row("b", shared)]}
        carried, dangling = builder.carry_merged_into(self.ours("a", "b"), new)
        self.assertEqual(new["channels"][0].get("merged_into"), "b")
        self.assertEqual(carried, 1)

    def test_a_pointer_is_dropped_when_the_transponders_differ(self):
        new = {"channels": [row("a", [line("26.0E", 12246.3, "V", 27500)]),
                            row("b", [line("26.0E", 10770, "V", 27500)])]}
        carried, dangling = builder.carry_merged_into(self.ours("a", "b"), new)
        self.assertNotIn("merged_into", new["channels"][0])
        self.assertIn("different transponders", new["channels"][0]["merged_into_dropped"]["why"])

    def test_a_pointer_is_dropped_when_one_row_records_no_transponder(self):
        new = {"channels": [row("a", []), row("b", [line("30.0W", 12360.3, "H", 27500)])]}
        builder.carry_merged_into(self.ours("a", "b"), new)
        self.assertNotIn("merged_into", new["channels"][0])
        self.assertIn("records no transponder", new["channels"][0]["merged_into_dropped"]["why"])

    def test_the_dropped_pointer_keeps_the_row_standing_under_its_own_name(self):
        new = {"channels": [row("a", [], "Sport TV 1 (Å TV 1)"), row("b", [line("30.0W", 12360.3, "H", 27500)])]}
        builder.carry_merged_into(self.ours("a", "b"), new)
        by_key, _ = nk.index(new["channels"])
        self.assertEqual(by_key.get(nk.key("Sport TV 1 (Å TV 1)")), "a")


class TheTuning(unittest.TestCase):
    def test_a_line_with_no_frequency_is_not_tuning(self):
        self.assertEqual(builder.tuning_of({"satellites": [{"position": "30.0W", "frequency": None}]}), set())

    def test_two_positions_of_one_channel_are_two_lines_and_not_a_merge_against_one(self):
        mine = builder.tuning_of({"satellites": [line("30.0W", 12360.3, "H", 27500)]})
        theirs = builder.tuning_of({"satellites": [line("30.0W", 12360.3, "H", 27500),
                                                 line("16.0E", 11231.3, "V", 42000)]})
        self.assertNotEqual(mine, theirs)


if __name__ == "__main__":
    unittest.main()


class TheAbsenceNote(unittest.TestCase):
    """A row that publishes a line does not carry the sentence that said it had none."""

    def test_no_row_publishes_a_line_and_an_absence_note_at_once(self):
        both = [c.get("channel_id") for c in published()["channels"]
                if (c.get("satellites") or []) and (c.get("line_absent") or c.get("line_not_recorded"))]
        self.assertEqual([], both)

    def test_a_row_that_gains_a_line_loses_the_note(self):
        import merge_directory_lines as filler
        freq = {"channels": [{"channel_id": "x", "channel_ar": "Some Channel", "kind": "discovered",
                              "satellites": [],
                              "line_absent": {"why": "no source states a transponder for this name"}}]}
        side = {"directory": [{"position": "30.0W", "satellite": "Hispasat 30W-5", "frequency_mhz": 12360.3,
                               "polarity": "H", "symbol_rate_ksps": 27500, "fec": "3/4", "standard": "DVB-S2",
                               "channel": "Some Channel"}],
                "reads": [{"position": "30.0W", "answered_at_utc": "2026-12-17T00:00:00Z",
                           "url": "https://en.kingofsat.net/pos-30.0W"}]}
        filler.apply(freq, side)
        row = freq["channels"][0]
        self.assertTrue(row.get("satellites"), "the row gained no line, so this test proves nothing")
        self.assertNotIn("line_absent", row)
