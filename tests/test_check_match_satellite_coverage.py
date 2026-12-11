"""Incompleteness publishes and is counted; a wrong row refuses; a jump in coverage refuses.

The guard used to refuse on the value of the coverage numbers, which meant nothing published until coverage was
complete. The decision (parent, 2026-12-11) is the opposite: a row with no system, or a channel the registry does not
list, is a gap and publishes with its count recorded; a row that says something wrong, or a count that jumps by more
than a tenth between two runs, refuses.
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SCRIPT = os.path.join(ROOT, "scripts", "check_match_satellite.py")


def _checker():
    spec = importlib.util.spec_from_file_location("check_match_satellite", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _registry():
    return {
        "channels": [{
            "channel_id": "c1",
            "satellites": [{"satellite": "Eutelsat", "position": "7.0W", "frequency": 11013,
                            "sources": ["https://example.invalid/a"]}],
        }],
        "updated_at": "2026-12-11T10:00:00Z",
    }


def _layer(rows):
    return {"generated_at": "2026-12-11T11:00:00Z", "matches": [{"match_key": "m1", "broadcasts": rows}]}


def _row(**over):
    row = {"channel_id": "c1", "channel": "beinsports1", "access": "satellite",
           "satellite": "Eutelsat", "position": "7.0W", "frequency_mhz": 11013,
           "symbol_rate": 27500, "fec": "3/4", "system": "DVB-S2"}
    row.update(over)
    return row


class CoverageTest(unittest.TestCase):
    def _run(self, layer, prev=None):
        tmp = tempfile.mkdtemp()
        os.makedirs(os.path.join(tmp, "data"))
        cf = _registry()
        layer = dict(layer)
        layer["frequencies_sha256"] = _checker().content_stamp(cf)
        msv_p = os.path.join(tmp, "match_satellite_verified.json")
        cf_p = os.path.join(tmp, "channels_frequencies.json")
        json.dump(layer, open(msv_p, "w", encoding="utf-8"), ensure_ascii=False)
        json.dump(cf, open(cf_p, "w", encoding="utf-8"), ensure_ascii=False)
        if prev is not None:
            json.dump(prev, open(os.path.join(tmp, "data", "satellite_coverage.json"), "w", encoding="utf-8"))
        r = subprocess.run([sys.executable, SCRIPT, msv_p, cf_p], capture_output=True, text=True)
        recorded = None
        p = os.path.join(tmp, "data", "satellite_coverage.json")
        if os.path.exists(p):
            recorded = json.load(open(p, encoding="utf-8"))
        return r, recorded

    def test_a_row_with_no_system_publishes_and_is_counted(self):
        r, recorded = self._run(_layer([_row(system=None)]))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("rows_without_system: 1", r.stdout)
        self.assertEqual(recorded["rows_without_system"], 1)

    def test_a_channel_the_registry_does_not_list_publishes_and_is_counted(self):
        r, recorded = self._run(_layer([_row(channel_id="gone")]))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("channels_absent_from_registry: 1", r.stdout)
        self.assertEqual(recorded["channels_absent_from_registry"], 1)

    def test_a_frequency_that_contradicts_the_registry_still_refuses(self):
        r, _ = self._run(_layer([_row(frequency_mhz=12000)]))
        self.assertEqual(r.returncode, 1)
        self.assertIn("RESULT: DRIFT", r.stdout)
        self.assertIn("frequencies not in the frequency file: 1", r.stdout)

    def test_coverage_that_jumps_by_more_than_a_tenth_refuses(self):
        prev = {"rows_without_system": 1, "channels_absent_from_registry": 0, "at": "2026-12-11T10:00:00Z"}
        r, _ = self._run(_layer([_row(system=None), _row(channel="b2", system=None)]), prev=prev)
        self.assertEqual(r.returncode, 1)
        self.assertIn("is 2 against a best of 1", r.stdout)

    def test_a_count_that_was_zero_and_is_not_any_more_refuses(self):
        prev = {"rows_without_system": 0, "channels_absent_from_registry": 0, "at": "2026-12-11T10:00:00Z"}
        r, recorded = self._run(_layer([_row(system=None)]), prev=prev)
        self.assertEqual(r.returncode, 1)
        self.assertIn("is 1 against a best of 0", r.stdout)
        # the number is still recorded, so the count moves in front of people while the build is red
        self.assertEqual(recorded["rows_without_system"], 1)
        self.assertEqual(recorded["rows_without_system_best"], 0)

    def test_coverage_that_holds_flat_publishes(self):
        prev = {"rows_without_system": 1, "channels_absent_from_registry": 0, "at": "2026-12-11T10:00:00Z"}
        r, _ = self._run(_layer([_row(system=None)]), prev=prev)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
