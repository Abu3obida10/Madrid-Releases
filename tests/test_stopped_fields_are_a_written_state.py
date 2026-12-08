#!/usr/bin/env python3
"""A field the row lists in `stopped.fields` is a field the row has accounted for.

Owner 2026-12-08 (parent 16:59): "الخلاف كله كان في مكان الشرح، مش في وجوده. باني بيكتب السبب في مكان والبوابة بتدور
عليه في مكان تاني - ده عيب في القارئ مش في البيانات." The details index names the field in `stopped.fields` and writes
the sentence in `stopped.reasons[field]`; the reader only looked for a state in `absent` and counted 140 rows that had
written a full sentence as "no state recorded" (303 field instances). The reader now takes the stopped field as a
written state and reads its sentence from the same block.

What still fails is a field that left with nothing written anywhere - which is the whole point of the check.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, 'scripts', 'feed_gate'))

import validate_feeds as g  # noqa: E402


def res():
    return {"errors": [], "warnings": [], "metrics": {}, "sets": {}}


def run(rows):
    r = res()
    g.check_dropped_fields(r, rows, {})
    return r


class StoppedFieldIsAWrittenState(unittest.TestCase):
    def test_a_stopped_field_with_its_sentence_is_not_a_loss(self):
        row = {"dropped": {"fields": ["goals_witness.rule"]},
               "stopped": {"fields": ["goals_witness.rule"],
                           "reason": "a field the previous build published has no value in this build",
                           "reasons": {"goals_witness.rule": "this build rebuilt goals_witness and had no value "
                                                             "at this path; the sources read this cycle do not state it"}}}
        r = run([("k1", row)])
        self.assertEqual(r["errors"], [])
        self.assertEqual(r["sets"]["dropped"], [])
        self.assertEqual(len(r["sets"]["dropped_explained"]), 1)

    def test_a_field_that_leaves_with_nothing_anywhere_still_fails_by_name(self):
        r = run([("k1", {"dropped": {"fields": ["coaches"]}})])
        self.assertEqual([e["check"] for e in r["errors"]], ["field_dropped"])
        self.assertEqual(r["errors"][0]["count"], 1)
        self.assertEqual(r["sets"]["dropped"], ["k1"])

    def test_stopped_with_no_sentence_is_still_a_loss(self):
        # the field is named as stopped but the row never says why: the token alone is not an explanation
        r = run([("k1", {"dropped": {"fields": ["first_read.why"]},
                         "stopped": {"fields": ["first_read.why"]}})])
        self.assertEqual([e["check"] for e in r["errors"]], ["field_dropped"])
        self.assertEqual(r["sets"]["dropped"], ["k1"])

    def test_the_block_reason_counts_as_the_sentence(self):
        r = run([("k1", {"dropped": {"fields": ["venue.capacity"]},
                         "stopped": {"fields": ["venue.capacity"],
                                     "reason": "a field the previous build published has no value in this build; "
                                               "the row is stopped and the last published version stands"}})])
        self.assertEqual(r["errors"], [])
        self.assertEqual(len(r["sets"]["dropped_explained"]), 1)

    def test_an_unknown_absent_state_is_still_a_loss(self):
        r = run([("k1", {"dropped": {"fields": ["h2h"]}, "absent": {"h2h": "not_probed"}})])
        self.assertEqual([e["check"] for e in r["errors"]], ["field_dropped"])


if __name__ == '__main__':
    unittest.main()
