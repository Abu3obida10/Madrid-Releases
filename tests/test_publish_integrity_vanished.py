#!/usr/bin/env python3
"""A row count that fell is not a loss; a finished match with no row is.

Owner 2026-12-09 (parent): "العدد مش مقياس ... vanished بس هو اللي يبقى أحمر: الماتش لسه في match_center ومفيش له صف.
ده الوحيد اللي معناه داتا ضاعت." And: "لو المرجع عمره أكبر من ٢٦ ساعة، الحارس يبقى أحمر ويقول المرجع قديم."

Why it is written this way. On 2026-12-08 match_scorers.json went 623 -> 429 rows and publish_integrity called it a
drop. Measured afterwards: 259 keys went and 65 came, 188 of the 259 are the same matches under their ys: keys, the
other 71 aged out of the centre, and every one of the 429 rows is in the centre. Nothing was lost. The count moved
because the keys were migrated, so the count could not tell a migration from a loss - and a lane that cannot tell
those apart either cries wolf every day or learns to be ignored.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import publish_integrity as P  # noqa: E402


def centre(*matches):
    return {'matches': list(matches)}


def match(key, status='finished', home=2, away=1):
    return {'match_key': key, 'status': status,
            'score': {'home': home, 'away': away, 'source': 'filgoal'}}


class AFinishedMatchWithNoRowIsTheOnlyLoss(unittest.TestCase):
    def test_a_finished_match_with_no_row_is_a_loss(self):
        c = centre(match('2026-12-01|10:00|ys:1|ys:2'), match('2026-12-02|10:00|ys:3|ys:4'))
        lost = P.unserved_finished(c, {'2026-12-01|10:00|ys:1|ys:2'})
        self.assertEqual(lost, ['2026-12-02|10:00|ys:3|ys:4'])

    def test_a_match_that_is_not_finished_is_not_a_loss(self):
        c = centre(match('2026-12-05|10:00|ys:1|ys:2', status='notstarted'))
        self.assertEqual(P.unserved_finished(c, set()), [])

    def test_a_finished_match_with_no_score_is_not_a_loss(self):
        c = centre({'match_key': 'k', 'status': 'finished', 'score': None})
        self.assertEqual(P.unserved_finished(c, set()), [])
        c = centre({'match_key': 'k', 'status': 'finished', 'score': {'home': None, 'away': None}})
        self.assertEqual(P.unserved_finished(c, set()), [])

    def test_a_rekeyed_row_is_not_a_loss(self):
        """The match is there under its ys: key; only the key changed, and that is not a lost row."""
        c = centre(match('2026-12-01|10:00|ys:8699|ys:614354'))
        self.assertEqual(P.unserved_finished(c, {'2026-12-01|10:00|ys:8699|ys:614354'}), [])

    def test_rows_are_read_whatever_the_file_calls_them(self):
        self.assertEqual(len(P.row_list({'rows': [1, 2, 3]})), 3)
        self.assertEqual(len(P.row_list({'matches': [1]})), 1)
        self.assertEqual(P.row_list({'nothing': 1}), [])


class AnOldReferenceIsNotAPass(unittest.TestCase):
    def test_the_limit_is_a_day(self):
        self.assertEqual(P.REFERENCE_MAX_AGE_H, 26)

    def test_a_stamp_thirty_five_hours_old_reads_as_old(self):
        import datetime
        when = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=35)
        stamp = when.strftime('%Y-%m-%dT%H:%M:%SZ')
        age = P.age_hours(stamp)
        self.assertTrue(34.9 < age < 35.1, age)
        self.assertGreater(age, P.REFERENCE_MAX_AGE_H)

    def test_a_stamp_from_an_hour_ago_is_inside_the_limit(self):
        import datetime
        when = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=1)
        age = P.age_hours(when.strftime('%Y-%m-%dT%H:%M:%SZ'))
        self.assertLess(age, P.REFERENCE_MAX_AGE_H)

    def test_an_unreadable_stamp_has_no_age_rather_than_zero(self):
        self.assertIsNone(P.age_hours('not a stamp'))
        self.assertIsNone(P.age_hours(None))


if __name__ == '__main__':
    unittest.main()
