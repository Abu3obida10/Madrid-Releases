"""A fractional transponder centre gets the integer a viewer types, recorded per line.

Owner 2026-12-07: 21 satellite lines carry a two-decimal centre because that is what KingOfSat prints (12169.6 V), and a
second source publishes the integer (12169). The two are not related by a constant offset, and plain rounding picks the
neighbouring integer on 7 of the 21, so the tuneable number is recorded on the line as frequency_tune and never computed.
These tests keep it that way: no fractional line without a tune, every tune an integer near its centre, and the derive
preferring the tune over the centre.
"""
import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def registry():
    with open(os.path.join(ROOT, "channels_frequencies.json"), encoding="utf-8") as f:
        return json.load(f)


class FrequencyTune(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lines = [(c["channel_id"], s) for c in registry()["channels"] for s in (c.get("satellites") or [])]

    def test_every_fractional_centre_carries_a_tune(self):
        missing = [(cid, s.get("frequency")) for cid, s in self.lines
                   if isinstance(s.get("frequency"), (int, float)) and float(s["frequency"]) != int(s["frequency"])
                   and s.get("frequency_tune") is None]
        self.assertEqual(missing, [], "a fractional centre with no frequency_tune: %s" % missing[:5])

    def test_a_tune_is_an_integer_near_its_centre(self):
        for cid, s in self.lines:
            tune = s.get("frequency_tune")
            if tune is None:
                continue
            self.assertEqual(int(tune), tune, "%s: frequency_tune is not an integer" % cid)
            self.assertLessEqual(abs(float(tune) - float(s["frequency"])), 1.5,
                                 "%s: %s is not within 1.5 MHz of %s" % (cid, tune, s["frequency"]))
            self.assertTrue(s.get("frequency_tune_source"), "%s: a tune with no source" % cid)

    def test_the_tune_is_not_plain_rounding(self):
        """If it were rounding, recording it would be pointless. At least one line must disagree with round()."""
        disagree = [(cid, s["frequency"], s["frequency_tune"]) for cid, s in self.lines
                    if s.get("frequency_tune") is not None and s["frequency_tune"] != round(s["frequency"])]
        self.assertTrue(disagree, "every tune equals plain rounding, so the field is not carrying a real value")

    def test_the_derive_prefers_the_tune(self):
        src = open(os.path.join(ROOT, "scripts", "derive_match_satellite.py"), encoding="utf-8").read()
        self.assertIn('s.get("frequency_tune") or s.get("frequency")', src)
        self.assertIn('"frequency_centre": s.get("frequency")', src)


if __name__ == "__main__":
    unittest.main()
