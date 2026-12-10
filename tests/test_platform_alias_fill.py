"""The platform a broadcast carries when the file's own table can name it.

Pipeline parent 2026-12-10: 66 of 310 broadcast records on the served match_channels.json (11:41:55Z) carried no
platform, on 17 channel names. Two of them - MBC and TIME Sport - are in the table and were matched, then emptied by
the channel-name rejection four lines later; thirteen are «ثمانية 1/2», which the table lists under
platform_aliases_exact so the bare token cannot claim a sibling; thirty are «الكأس 1..9» and eighteen are the On
Sport family, which the table could not spell. The three left over are named here and counted, never guessed.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (os.path.join(ROOT, 'scripts'),):
    if p not in sys.path:
        sys.path.insert(0, p)

import channel_merge as cm                                                # noqa: E402
import build_broadcasts as bb                                            # noqa: E402

ALIASES = {"MBC": ["mbc"], "TIME Sport": ["time sport"],
           "On Sport": ["on sport", "أون سبورت"], "الكأس": ["الكأس"]}
EXACT = {"Thmanyah": ["ثمانية", "تطبيق ثمانية", "قنوات ثمانية"]}


def doc():
    return {"platform_aliases": dict(ALIASES), "platform_aliases_exact": dict(EXACT),
            "matches": []}


def rows(*pairs):
    out = []
    for name, kind in pairs:
        out.append({"match_key": "2026-12-11|19:30|ys:1|ys:2",
                    "broadcasts": [{"channel": name, "channel_kind": kind}]})
    return out


def fill(rs):
    d = doc()
    filled = cm.platform_alias_fill(d, rs)
    return d, filled, rs


class TheTableNamesIt(unittest.TestCase):
    def test_a_name_the_table_spells_is_filled_and_marked(self):
        _d, filled, rs = fill(rows(("MBC", "tv"), ("TIME Sport", "terrestrial")))
        self.assertEqual(2, filled)
        self.assertEqual(["MBC", "TIME Sport"], [b["platform"] for b in [r["broadcasts"][0] for r in rs]])
        self.assertEqual(["exact", "exact"], [r["broadcasts"][0]["platform_from_alias"] for r in rs])

    def test_a_table_answer_survives_the_channel_name_rejection(self):
        # MBC is a channel named after its platform; the rejection exists for a source repeating the channel name,
        # not for the table answering, and it used to empty this value four lines after it was written.
        _d, _f, rs = fill(rows(("MBC", "tv")))
        self.assertEqual([], cm.reject_channel_name_platforms(rs))
        self.assertEqual("MBC", rs[0]["broadcasts"][0]["platform"])
        self.assertEqual("the alias table names this platform for this channel",
                         rs[0]["broadcasts"][0]["platform_kept_because"])

    def test_a_same_name_platform_the_table_did_not_give_is_still_rejected(self):
        rs = rows(("قناة مجهولة", "tv"))
        rs[0]["broadcasts"][0]["platform"] = "قناة مجهولة"
        self.assertEqual(1, len(cm.reject_channel_name_platforms(rs)))
        self.assertIsNone(rs[0]["broadcasts"][0]["platform"])

    def test_a_numbered_sibling_is_named_by_dropping_the_number(self):
        _d, filled, rs = fill(rows(("ثمانية 1", "tv"), ("ثمانية 2", "tv")))
        self.assertEqual(2, filled)
        self.assertEqual(["Thmanyah", "Thmanyah"], [r["broadcasts"][0]["platform"] for r in rs])
        self.assertEqual(["suffix", "suffix"], [r["broadcasts"][0]["platform_from_alias"] for r in rs])

    def test_the_number_is_not_dropped_to_reach_a_platform_that_does_not_match(self):
        d = doc()
        idx = bb.build_platform_index(d["platform_aliases"], d["platform_aliases_exact"])
        self.assertEqual((None, None), cm.platform_from_table("قناة 3", idx, d["platform_aliases_exact"]))

    def test_the_two_families_the_table_could_not_spell(self):
        _d, filled, rs = fill(rows(("الكأس 1", "tv"), ("On Sport Max", "tv"), ("ON Sport", "tv"),
                                   ("أون سبورت", "tv")))
        self.assertEqual(4, filled)
        self.assertEqual(["الكأس", "On Sport", "On Sport", "On Sport"],
                         [r["broadcasts"][0]["platform"] for r in rs])

    def test_what_nothing_can_name_is_counted_and_not_guessed(self):
        rs = rows(("الوطنية (بث أرضي)", "terrestrial"), ("الجزائرية السادسة", "tv"), ("MBC", "tv"))
        fill(rs)
        self.assertEqual({"الجزائرية السادسة": 1, "الوطنية (بث أرضي)": 1}, cm.platform_unmapped(rs))

    def test_the_arithmetic_closes(self):
        # every record is either named or counted: the empty count falls by exactly what was filled
        rs = rows(("MBC", "tv"), ("ثمانية 2", "tv"), ("الكأس 7", "tv"), ("الجزائرية السادسة", "tv"))
        _d, filled, rs = fill(rs)
        entries, value, null = cm.platform_counts(rs)
        self.assertEqual(4, entries)
        self.assertEqual(filled, value)
        self.assertEqual(entries - filled, null)


if __name__ == '__main__':
    unittest.main()
