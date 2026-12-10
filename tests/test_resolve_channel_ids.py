"""The channel id resolver: exact names only, and an honest list of what is left.

Owner 2026-12-07: 332 of the 632 channel entries named a channel with no id the registry holds. The resolver matches an
entry's own name against the names the registry publishes for a channel - channel_ar, aliases_ar, ledger_name - after
normalisation, and nothing else. These tests pin the properties that keep it from inventing: no substring or nearest
match, an ambiguous name resolves to nothing, a satellite row never satisfies an app entry, and the live file's
unresolved count only goes down.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import resolve_channel_ids as R  # noqa: E402


def load(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as f:
        return json.load(f)


class Normalisation(unittest.TestCase):
    def test_the_arabic_letters_written_several_ways_are_one_name(self):
        self.assertEqual(R.norm("أهلي"), R.norm("اهلي"))
        self.assertEqual(R.norm("بيراميدز ٢"), R.norm("بيراميدز ٢"))
        self.assertEqual(R.norm("beIN  SPORTS 1"), R.norm("bein sports 1"))
        self.assertEqual(R.norm("stc tv / StarzPlay"), R.norm("stc tv starzplay"))

    def test_punctuation_and_diacritics_do_not_change_a_name(self):
        self.assertEqual(R.norm("الوطنية (بث أرضي)"), R.norm("الوطنية بث ارضي"))


class Resolution(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.by_name = R.index_registry()
        cls.by_id = {c["channel_id"]: c for c in load("channels_frequencies.json")["channels"]}

    def test_an_exact_registry_name_resolves(self):
        got, basis = R.resolve({"channel": "beIN SPORTS 1", "channel_kind": "tv"}, self.by_name, self.by_id)
        self.assertEqual(got, "beinsports1")
        self.assertIn("exact", basis)

    def test_a_name_the_registry_does_not_publish_stays_unresolved(self):
        got, basis = R.resolve({"channel": "قناة لا توجد", "channel_kind": "tv"}, self.by_name, self.by_id)
        self.assertIsNone(got)
        self.assertIn("no registry row", basis)

    def test_a_near_name_does_not_resolve(self):
        # "beIN SPORTS 1 HD" is not a name the registry publishes, and a substring match would hand it channel 1
        got, _ = R.resolve({"channel": "beIN SPORTS 1 HD", "channel_kind": "tv"}, self.by_name, self.by_id)
        self.assertIsNone(got)

    def test_an_app_entry_is_not_satisfied_by_a_satellite_row(self):
        got, basis = R.resolve({"channel": "ثمانية 1", "channel_kind": "app"}, self.by_name, self.by_id)
        self.assertIsNone(got)
        self.assertIn("only a", basis)

    def test_a_brand_row_with_no_line_and_no_reason_is_still_only_a_name(self):
        # بي إن سبورت is a family, not a channel: a source naming it is not naming what a viewer can watch.
        got, basis = R.resolve({"channel": "بي إن سبورت", "channel_kind": "tv"}, self.by_name, self.by_id)
        self.assertIsNone(got)
        self.assertIn("only a name", basis)

    def test_a_numbered_channel_that_states_why_it_has_no_line_resolves(self):
        # beIN Xtra 5 is a channel a source names as a fixture's carrier; the book simply
        # holds no transponder line for it and says so in line_not_recorded. That row is not hollow.
        got, basis = R.resolve({"channel": "beIN Xtra 5", "channel_kind": "tv"}, self.by_name, self.by_id)
        self.assertEqual(got, "beinsportsxtra5")
        self.assertIn("exact", basis)


class TheLiveFile(unittest.TestCase):
    def test_the_unresolved_population_only_goes_down(self):
        reg = {c["channel_id"] for c in load("channels_frequencies.json")["channels"]}
        no_id = 0
        for row in load("match_channels.json").get("matches") or []:
            for e in (row.get("pairs") or []) + (row.get("broadcasts") or []):
                if e.get("channel") and (not e.get("channel_id") or e["channel_id"] not in reg):
                    no_id += 1
        self.assertLess(no_id, 40, "%d entries still name a channel with no registry id (baseline was 332)" % no_id)


if __name__ == "__main__":
    unittest.main()
