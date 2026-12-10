"""Registry ids name the channel, and a renamed id leaves nothing behind.

Owner 2026-12-07: the registry carried thmanyah-app for the channel whose number is 2 and the Arabic key ثمانية-3 for
number 3, so the id field held a transport and a display name instead of an identity. The rename is thmanyah1 /
thmanyah2 / thmanyah3 for the three satellite channels and thmanyahapp for the app, with a migration entry for each old
id. These tests keep the three properties that make the rename safe: no id is a display name, a rename points at an id
the registry actually carries, and nothing in match_channels still writes an id that was renamed away.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# the builder this test imports lives in scripts/, and an import by bare name only resolves when the runner has put
# that directory on sys.path. `python3 -m unittest tests.test_registry_ids` from the repo root could not find it.
sys.path.insert(0, os.path.join(ROOT, 'scripts'))


def load(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return json.load(f)


class RegistryIds(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reg = load("channels_frequencies.json")
        cls.ids = {c["channel_id"] for c in cls.reg.get("channels") or []}
        cls.map = load("data", "channel_id_map.json")
        cls.renames = cls.map.get("renames") or {}

    def test_no_id_is_a_display_name(self):
        bad = [i for i in self.ids if any(ord(ch) > 127 for ch in i)]
        self.assertEqual(bad, [], "a display name is sitting in an id field: %s" % bad)

    def test_a_rename_points_at_an_id_the_registry_carries(self):
        for old, rec in self.renames.items():
            self.assertIn(rec["to"], self.ids, "%s points at %s, which the registry does not carry" % (old, rec["to"]))
            self.assertNotIn(old, self.ids, "%s is still a registry id after being renamed away" % old)
            self.assertTrue(rec.get("why"), old)

    def test_the_three_channels_and_the_app_keep_their_own_ids(self):
        for cid in ("thmanyah1", "thmanyah2", "thmanyah3", "thmanyahapp"):
            self.assertIn(cid, self.ids, cid)

    def test_nothing_still_writes_a_renamed_id(self):
        stale = []
        for row in load("match_channels.json").get("matches") or []:
            for e in (row.get("pairs") or []) + (row.get("broadcasts") or []):
                if e.get("channel_id") in self.renames:
                    stale.append((row.get("match_key"), e.get("channel_id")))
        self.assertEqual(stale, [], "a row still carries an id that was renamed away: %s" % stale[:5])

    def test_no_map_target_points_at_a_renamed_id(self):
        stale = [k for k, v in (self.map.get("map") or {}).items()
                 if isinstance(v, dict) and v.get("channel_id") in self.renames]
        self.assertEqual(stale, [], stale[:5])

    def test_the_live_registry_is_not_thinned(self):
        """The live file carries 70 channels. build_channels_frequencies.py emits 23 from its own MAP, so anyone who runs
        it as a rebuild would drop 47 channels and their frequencies. This pins the count so that cannot land quietly."""
        self.assertGreaterEqual(len(self.ids), 70, 'the registry lost channels: %d now' % len(self.ids))

    def test_the_23_row_builder_emits_fewer_rows_than_the_live_registry(self):
        # the second half of this test used to assert a comment string ('NOT THE WRITER') in the file's first 2000
        # characters: a comment cannot be broken by a behaviour change, so it could only ever fail on a reword
        import build_channels_frequencies as B
        self.assertLess(len(B.MAP), len(self.reg.get('channels') or []),
                        'build_channels_frequencies.py emits %d rows against a live file of %d: it must not be run as a '
                        'rebuild of channels_frequencies.json' % (len(B.MAP), len(self.reg.get('channels') or [])))


if __name__ == "__main__":
    unittest.main()
