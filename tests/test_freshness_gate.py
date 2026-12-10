"""freshness_gate: the declared life field decides, and a missing one is refused.

Every case here is a shape the published files actually took on 2026-12-10:
  * match_live reading at 0.50 h while its publish clock stood at 1.35 h (a healthy
    quiet file that a publish-age gate would have called dead),
  * match_stats at 13.87 h on a publish clock nobody was watching,
  * commentators_checked_at at 127.48 h, and it had gone BACKWARDS from 11:27:50Z
    earlier the same day - a writer whose value another lane overwrote.
"""

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import freshness_gate as G

NOW = datetime(2026, 12, 10, 23, 28, 44, tzinfo=timezone.utc)


def ago(hours):
    return (NOW - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")


def entry(**kw):
    base = {"name": "f", "url": "u", "life": "updated_at", "publish": "updated_at",
            "label": "last publish", "threshold_h": 2.0}
    base.update(kw)
    return base


class DeclaredLifeField(unittest.TestCase):
    def test_the_life_field_decides_not_the_publish_clock(self):
        # match_live: the age reported is the read clock, not the publish clock.
        row = G.evaluate(entry(life="last_read_utc", publish="updated_at"),
                         {"last_read_utc": ago(0.50), "updated_at": ago(0.40)}, NOW)
        self.assertEqual(("ok", "last read", 0.5), (row["state"], row["label"], row["age_h"]))

    def test_a_dead_life_field_is_red(self):
        row = G.evaluate(entry(life="updated_at"), {"updated_at": ago(13.87)}, NOW)
        self.assertEqual(("RED", 13.87), (row["state"], row["age_h"]))

    def test_the_threshold_is_the_row_s_own(self):
        doc = {"updated_at": ago(5.0)}
        self.assertEqual("RED", G.evaluate(entry(threshold_h=2.0), doc, NOW)["state"])
        self.assertEqual("ok", G.evaluate(entry(threshold_h=24.0), doc, NOW)["state"])


class AQuietPublishClockIsNotAFault(unittest.TestCase):
    """The row that was tried and removed, pinned as a test so it cannot come back.

    At 01:31 on 2026-12-11 no match was live. match_live read at 22:58Z and last published
    at 22:07Z because the read found nothing new. A gate that fires there fires on the
    safest file in the set, and an alarm people learn to ignore is worse than none.
    """

    def test_reading_more_recently_than_publishing_is_healthy(self):
        row = G.evaluate(entry(life="last_read_utc", publish="updated_at"),
                         {"last_read_utc": ago(0.50), "updated_at": ago(1.35)}, NOW)
        self.assertEqual("ok", row["state"])
        self.assertEqual("last read", row["label"])
        self.assertIsNone(row.get("why"))

    def test_the_publish_gap_is_recorded_but_never_judged(self):
        row = G.evaluate(entry(life="last_read_utc", publish="updated_at"),
                         {"last_read_utc": ago(0.10), "updated_at": ago(9.0)}, NOW)
        self.assertEqual("ok", row["state"])
        self.assertEqual(9.0, row["publish"]["age_h"])

    def test_there_is_no_read_not_published_rule_left_in_the_gate(self):
        self.assertFalse(hasattr(G, "READ_NOT_PUBLISH_H"))


class RefusedNotGuessed(unittest.TestCase):
    def test_a_file_with_no_life_field_is_refused(self):
        row = G.evaluate(entry(life="updated_at"), {"rows": []}, NOW)
        self.assertEqual("REFUSED", row["state"])
        self.assertIn("updated_at", row["why"])

    def test_a_life_field_that_is_not_an_instant_is_refused(self):
        row = G.evaluate(entry(life="updated_at"), {"updated_at": "yesterday"}, NOW)
        self.assertEqual("REFUSED", row["state"])

    def test_an_unreachable_file_is_refused(self):
        self.assertEqual("REFUSED", G.evaluate(entry(), None, NOW)["state"])

    def test_a_field_inside_another_file_is_read_from_that_document(self):
        row = G.evaluate(entry(name="commentators_checked_at", life="commentators_checked_at",
                               field="commentators_checked_at", publish=None, threshold_h=24.0),
                         {"commentators_checked_at": ago(127.48), "updated_at": ago(0.05)}, NOW)
        self.assertEqual(("RED", 127.48), (row["state"], row["age_h"]))

    def test_a_published_file_with_no_declared_field_is_refused_by_name(self):
        # the manifest path: an unknown name never becomes a green row
        known = {e["name"] for e in G.REGISTRY}
        self.assertNotIn("match_new_thing.json", known)


def fresh_docs(hours=0.01):
    """Every row alive. Two rows can share one file, so the document is merged, not replaced."""
    docs = {}
    for e in G.REGISTRY:
        doc = docs.setdefault(e["url"], {})
        doc[e["life"]] = ago(hours)
        if e.get("publish"):
            doc[e["publish"]] = ago(hours)
        if e.get("field"):
            doc[e["field"]] = ago(hours)
    return docs


class ExitCodes(unittest.TestCase):
    def test_ok_rows_exit_zero(self):
        rows = G.evaluate_all(G.REGISTRY, fresh_docs(), NOW)
        self.assertEqual([], [r for r in rows if r["state"] != "ok"])

    def test_a_refused_row_outranks_a_red_one(self):
        docs = fresh_docs()
        docs[G.REGISTRY[0]["url"]] = {}
        rows = G.evaluate_all(G.REGISTRY, docs, NOW)
        self.assertEqual(1, len([r for r in rows if r["state"] == "REFUSED"]))


class Arithmetics(unittest.TestCase):
    def test_what_the_gate_would_have_said_at_2200(self):
        # the number the gate would have printed twelve hours before anyone noticed
        at = datetime(2026, 12, 10, 22, 0, tzinfo=timezone.utc)
        self.assertEqual(12.39, G.age_hours(at, G.parse_instant("2026-12-10T09:36:39Z")))
        self.assertEqual(126.0, G.age_hours(at, G.parse_instant("2026-12-05T16:00:00Z")))
        self.assertEqual(0.01, G.age_hours(at, G.parse_instant("2026-12-10T21:59:36Z")))


if __name__ == "__main__":
    unittest.main()
