"""The layer is in front of the registry by content, and an excluded label is counted, never skipped.

Owner 2026-12-07: two failures, one cause each. (1) The guard compared the number the layer publishes - the integer a
viewer types, recorded as frequency_tune - with the two-decimal centre the transponder listing prints, so 22 correct rows
read as drift. (2) The guard compared wall-clock strings, so a layer written a second before the registry looked stale for
ever and a layer built from an older registry looked current. These tests pin the fix for both: the tune is the number
compared, and the layer records the content stamp of the registry it was derived from.
"""
import shutil
import atexit
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import check_match_satellite as guard  # noqa: E402
import derive_match_satellite as derive  # noqa: E402
import atexit
import os
import shutil
import tempfile
import write_attempt as wt  # noqa: E402

# the attempt record for a run belongs in a throwaway directory here, not in the repo's health/write_attempts/
wt.ATTEMPT_DIR = tempfile.mkdtemp(prefix='gate_attempts_')
atexit.register(shutil.rmtree, wt.ATTEMPT_DIR, True)
CHILD_ENV = dict(os.environ, MADRID_ATTEMPT_DIR=wt.ATTEMPT_DIR)


def channel(cid, **kw):
    doc = {"channel_id": cid, "channel_ar": kw.get("channel_ar", cid), "kind": kw.get("kind", "tv"),
           "satellites": kw.get("satellites", [])}
    if kw.get("app_only"):
        doc["app_only"] = True
    return doc


def line(freq, tune=None, sat="Badr 8", pos="26.0E"):
    d = {"satellite": sat, "position": pos, "frequency": freq, "polarity": "V", "symbol_rate": 27500,
         "fec": "3/4", "system": "DVB-S2", "sources": ["a", "b"]}
    if tune is not None:
        d["frequency_tune"] = tune
        d["frequency_tune_source"] = "second source"
    return d


def registry(channels):
    return {"schema": 1, "updated_at": "2026-12-07T08:41:00Z", "channels": channels}


def layer(reg, broadcasts, stamp=None, generated_at="2026-12-07T09:00:00+02:00"):
    doc = {"schema": "match-satellite-verified/2", "generated_at": generated_at,
           "frequencies_sha256": derive.content_stamp(reg) if stamp is None else stamp,
           "matches": [{"match_key": "2026-12-07|13:40|ys:1|ys:2", "broadcasts": broadcasts}]}
    return doc


def sat_row(cid, freq, channel_name=None, **kw):
    return {"channel": channel_name or cid, "channel_id": cid, "access": "satellite", "satellite": "Badr 8",
            "position": "26.0E", "frequency_mhz": freq, "polarity": "V", "symbol_rate": 27500, "fec": "3/4",
            "system": "DVB-S2", **kw}


class Provenance(unittest.TestCase):
    def check(self, reg, lay):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        rp, lp = os.path.join(tmp, "channels_frequencies.json"), os.path.join(tmp, "layer.json")
        json.dump(reg, open(rp, "w", encoding="utf-8"), ensure_ascii=False)
        json.dump(lay, open(lp, "w", encoding="utf-8"), ensure_ascii=False)
        r = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "check_match_satellite.py"), lp, rp],
                           capture_output=True, text=True, env=CHILD_ENV)
        return r.returncode, (r.stdout or "") + (r.stderr or "")

    def test_the_two_content_stamp_functions_agree(self):
        reg = registry([channel("beinsports1", satellites=[line(12523.9, 12523)])])
        self.assertEqual(derive.content_stamp(reg), guard.content_stamp(reg))

    def test_a_published_tune_against_a_fractional_centre_is_clean(self):
        reg = registry([channel("beinsports1", satellites=[line(12523.9, 12523)])])
        rc, out = self.check(reg, layer(reg, [sat_row("beinsports1", 12523)]))
        self.assertEqual(rc, 0, out)
        self.assertIn("RESULT: CLEAN", out)

    def test_a_neighbouring_transponder_one_mhz_away_is_still_drift(self):
        reg = registry([channel("beinsports1", satellites=[line(12523.9, 12523)])])
        rc, out = self.check(reg, layer(reg, [sat_row("beinsports1", 12525)]))
        self.assertEqual(rc, 1, out)
        self.assertIn("frequencies not in the frequency file: 1", out)

    def test_a_layer_built_from_other_registry_content_is_drift(self):
        reg = registry([channel("beinsports1", satellites=[line(12523.9, 12523)])])
        rc, out = self.check(reg, layer(reg, [sat_row("beinsports1", 12523)], stamp="0" * 64))
        self.assertEqual(rc, 1, out)
        self.assertIn("built from different channels_frequencies.json content", out)

    def test_the_same_instant_in_two_formats_is_not_stale(self):
        """The old string comparison made "…+02:00" < "…Z" true at the same moment: the ordering bug, in one line."""
        reg = registry([channel("beinsports1", satellites=[line(12523.9, 12523)])])
        lay = layer(reg, [sat_row("beinsports1", 12523)], generated_at="2026-12-07T08:41:00+02:00")
        rc, out = self.check(reg, lay)
        self.assertEqual(rc, 0, out)
        self.assertIn("layer built from this registry's content: yes", out)

    def test_a_layer_with_no_stamp_falls_back_to_parsed_instants(self):
        reg = registry([channel("beinsports1", satellites=[line(12523.9, 12523)])])
        lay = layer(reg, [sat_row("beinsports1", 12523)], stamp="")
        lay["generated_at"] = "2026-12-07T07:00:00Z"   # genuinely behind the registry's 08:41Z
        rc, out = self.check(reg, lay)
        self.assertEqual(rc, 1, out)
        self.assertIn("no content stamp in the layer", out)


class ExcludedLabels(unittest.TestCase):
    def check(self, broadcasts):
        reg = registry([channel("beinsports1", satellites=[line(12523.9, 12523)])])
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        rp, lp = os.path.join(tmp, "cf.json"), os.path.join(tmp, "l.json")
        json.dump(reg, open(rp, "w", encoding="utf-8"), ensure_ascii=False)
        json.dump(layer(reg, broadcasts), open(lp, "w", encoding="utf-8"), ensure_ascii=False)
        r = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "check_match_satellite.py"), lp, rp],
                           capture_output=True, text=True, env=CHILD_ENV)
        return r.returncode, (r.stdout or "") + (r.stderr or "")

    def test_an_excluded_label_is_counted_and_named_on_every_run(self):
        rc, out = self.check([{"channel": "MBC", "channel_id": None, "access": "unknown",
                               "satellite": None, "frequency_mhz": None}])
        self.assertEqual(rc, 0, out)
        self.assertIn("rows carrying an excluded label (cannot resolve by decision): 1 of 1", out)
        self.assertIn("- MBC: 1 row(s).", out)

    def test_an_excluded_label_that_starts_carrying_a_frequency_is_drift(self):
        rc, out = self.check([{"channel": "MBC", "channel_id": None, "access": "unknown",
                               "satellite": "Badr 8", "frequency_mhz": 11919}])
        self.assertEqual(rc, 1, out)
        self.assertIn("excluded rows carrying a tuning number: 1", out)


if __name__ == "__main__":
    unittest.main()

class UnknownChannelWording(unittest.TestCase):
    """Owner 2026-12-07: a row whose channel is not known says so, in one wording, on the card."""

    NOTE = "مش معروف البث على أي قناة"

    def test_every_unknown_row_carries_the_one_wording(self):
        doc = json.load(open(os.path.join(ROOT, 'match_satellite_verified.json'), encoding='utf-8'))
        rows = [b for r in (doc.get('matches') or doc.get('rows') or []) for b in (r.get('broadcasts') or [])]
        # a terrestrial channel is a known channel that is simply not on a satellite: it keeps no note, because this
        # line would say something untrue about it
        unknown = [b for b in rows if b.get('access') == 'unknown'
                   and 'terrestrial channel' not in (b.get('access_evidence') or '')]
        self.assertTrue(unknown, 'no unknown row left in the layer: the check has lost its subject')
        bad = [(b.get('channel'), b.get('note_ar')) for b in unknown if b.get('note_ar') != self.NOTE]
        self.assertEqual(bad, [])

    def test_a_terrestrial_row_does_not_borrow_it(self):
        doc = json.load(open(os.path.join(ROOT, 'match_satellite_verified.json'), encoding='utf-8'))
        rows = [b for r in (doc.get('matches') or doc.get('rows') or []) for b in (r.get('broadcasts') or [])]
        borrowed = [(b.get('channel'), b.get('note_ar')) for b in rows
                    if 'terrestrial channel' in (b.get('access_evidence') or '') and b.get('note_ar') == self.NOTE]
        self.assertEqual(borrowed, [])

    def test_no_other_row_borrows_it(self):
        doc = json.load(open(os.path.join(ROOT, 'match_satellite_verified.json'), encoding='utf-8'))
        rows = [b for r in (doc.get('matches') or doc.get('rows') or []) for b in (r.get('broadcasts') or [])]
        stolen = [(b.get('channel'), b.get('access')) for b in rows
                  if b.get('note_ar') == self.NOTE and b.get('access') != 'unknown']
        self.assertEqual(stolen, [])


class Unprintable(unittest.TestCase):
    """A line the registry records but declares unfit to print never reaches a card, and is named rather than lost.

    Owner 2026-12-07: beIN Sports 1 Turkey had two candidate carriers on 42.0E and neither was settled. A card that
    prints a number on the wrong carrier sends the viewer to a dead transponder, so the row publishes the channel
    with no tuning numbers. The line stays in the registry with its sources and its reason, and this script names
    it under not_printed_lines. These tests run the script itself, because the rule lives in its build path and a
    unit test of the helpers would not have seen a name the build never resolved.
    """

    def build(self, status):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        reg = registry([channel("beinsports1turkey",
                                satellites=[dict(line(11385.0), status=status)])])
        matches = {"matches": [{"match_key": "2026-12-07|17:00|ys:1|ys:2",
                                "broadcasts": [{"channel": "beinsports1turkey",
                                                "channel_id": "beinsports1turkey"}]}]}
        rp = os.path.join(tmp, "channels_frequencies.json")
        mp = os.path.join(tmp, "matches.json")
        op = os.path.join(tmp, "layer.json")
        json.dump(reg, open(rp, "w", encoding="utf-8"), ensure_ascii=False)
        json.dump(matches, open(mp, "w", encoding="utf-8"), ensure_ascii=False)
        r = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "derive_match_satellite.py"),
                            "--matches", mp, "--frequencies", rp, "--out", op],
                           capture_output=True, text=True, env=CHILD_ENV)
        self.assertEqual(r.returncode, 0, (r.stdout or "") + (r.stderr or ""))
        return json.load(open(op, encoding="utf-8"))

    def rows(self, doc):
        return [b for m in (doc.get("matches") or []) for b in (m.get("broadcasts") or [])]

    def test_a_contradicted_line_is_not_printed_and_is_named(self):
        doc = self.build("contradicted_by_listing")
        rows = self.rows(doc)
        self.assertTrue(rows, "the channel vanished instead of publishing without tuning numbers")
        self.assertEqual([r.get("frequency_mhz") for r in rows], [None])
        self.assertEqual([(n["channel_id"], n["status"]) for n in doc["not_printed_lines"]],
                         [("beinsports1turkey", "contradicted_by_listing")])

    def test_an_unsettled_alternative_is_not_printed_either(self):
        doc = self.build("unconfirmed_alt_candidate")
        self.assertEqual([r.get("frequency_mhz") for r in self.rows(doc)], [None])
        self.assertEqual([n["status"] for n in doc["not_printed_lines"]], ["unconfirmed_alt_candidate"])

    def test_a_recorded_line_is_still_printed(self):
        doc = self.build("recorded")
        self.assertEqual([r.get("frequency_mhz") for r in self.rows(doc)], [11385])
        self.assertEqual(doc["not_printed_lines"], [])
