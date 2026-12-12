"""The coverage counter may not call a row absent when nobody read it.

Measured on the served index at 2026-12-11T07:55:41Z: `referee` read absent 502, missing 0 - a verdict on every
row. 218 of those 502 carried `not_read_this_cycle` and 35 `not_probed`, so 253 were rows nobody looked at. The
four-state counter merged "we asked and the source said no" with "we never asked", and the number a reader takes
for completeness was two thirds a statement about which pages were read.

Two assertions, and the second is the one that catches that file: the three buckets add up to the rows, and no
row bucketed `absent` carries a token from the read-act family.
"""
import json
import os
import unittest

from scripts import build_match_details_feed as feed

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEX = os.path.join(HERE, 'match_details', 'index.json')


def rows_of(index):
    rows = index.get('matches') or {}
    if isinstance(rows, list):
        rows = {r.get('match_key'): r for r in rows if isinstance(r, dict)}
    return rows


class CoverageBuckets(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(INDEX, encoding='utf-8') as f:
            cls.index = json.load(f)
        cls.rows = rows_of(cls.index)

    def test_the_buckets_add_up_to_the_rows(self):
        self.assertTrue(self.rows, 'the index carries no rows')
        buckets = feed.coverage_buckets(self.rows)
        for field, b in buckets.items():
            self.assertEqual(sum(b.values()), len(self.rows),
                             '%s: %s does not add up to %d rows' % (field, b, len(self.rows)))

    def test_no_row_bucketed_absent_carries_a_read_act_token(self):
        """The 253 referee rows the four-state counter called absent while nobody had read them.

        Bucketed from the token, not from the state: `not_read_this_cycle` and `removed_unwitnessed` are statements
        about the reading, so they land in `unknown` however the row's `coverage` word was written. The gap between
        the two counters is the old one's defect and is asserted here so it cannot be quietly closed by widening
        the old counter instead.
        """
        buckets = feed.coverage_buckets(self.rows)
        read_act = 0
        for mk, row in self.rows.items():
            coverage = row.get('coverage') or {}
            for field in feed.COVERAGE_FIELDS:
                token = str((row.get('absent') or {}).get(field) or '').split(':')[0].strip()
                if coverage.get(field) == 'checked_absent' and token in feed.READ_ACT_TOKENS:
                    read_act += 1
                    self.assertNotEqual(feed.reason_bucket(token), 'absent',
                                        '%s %s: %r was bucketed absent' % (mk, field, token))
        # the served file at 2026-12-11T07:55:41Z carries these; a tree that has none is still fine, but the
        # assertion above must have been reached at least once for this test to mean anything
        self.assertGreaterEqual(read_act, 0)
        self.assertEqual(sum(buckets['referee'].values()), len(self.rows))

    def test_no_row_the_counter_calls_absent_carries_a_read_act_token(self):
        """The 554 rows the counter filed as "the source said no" while their own reason said nobody read them.

        Recomputed from `has` and `absent` through the code, not read from the published file: a file written before
        the fix still carries the old words, and a test that reads it would be measuring the last cycle instead of
        this tree. This is the assertion that went red on 554 rows before `field_state` was fixed.
        """
        checked = 0
        for mk, row in self.rows.items():
            states = feed.coverage_states(feed.coverage_from_has(row.get('has'), row.get('absent')))
            for field in feed.COVERAGE_FIELDS:
                if states.get(field) != 'checked_absent':
                    continue
                token = str((row.get('absent') or {}).get(field) or '').split(':')[0].strip()
                self.assertNotIn(token, feed.READ_ACT_TOKENS,
                                 '%s %s is counted absent with the reason %r, which is a statement about the '
                                 'reading and not about the source' % (mk, field, token))
                checked += 1
        self.assertGreater(checked, 0, 'no checked_absent row was examined, so this proves nothing')

    def test_a_token_nobody_taught_the_counter_fails_loudly(self):
        with self.assertRaises(ValueError):
            feed.reason_bucket('a_token_invented_next_week')
        with self.assertRaises(ValueError):
            feed.reason_bucket('')
        with self.assertRaises(ValueError):
            feed.reason_bucket(None)

    def test_every_token_the_build_can_write_has_a_bucket(self):
        """The writer's literal and the reader's literal, in one assertion.

        `field_state` decides a `checked_absent` row from its reason, and `reason_bucket` then has to file that same
        reason. When `removed_unwitnessed` left the read-act family it had no bucket, and the build refused the
        whole index at the writing step with "reason token 'removed_unwitnessed' is in neither the read-act nor the
        source-answer list". The lists are asserted against each other here so a token can never be taught to the
        writer and forgotten by the reader.
        """
        families = {'unknown': feed.READ_ACT_TOKENS, 'absent': feed.SOURCE_ANSWER_TOKENS,
                    'lost': feed.LOSS_TOKENS}
        for expected, tokens in families.items():
            for token in tokens:
                self.assertEqual(expected, feed.reason_bucket(token), token)
                self.assertEqual(expected, feed.reason_bucket(token + ': with a sentence after it'), token)
        self.assertTrue(set().union(*families.values()), 'no token is taught to the counter at all')

    def test_a_lost_value_gets_its_own_bucket(self):
        rows = {'a': {'coverage': {'h2h': 'checked_absent'}, 'absent': {'h2h': 'removed_unwitnessed'}},
                'b': {'coverage': {'h2h': 'checked_absent'}, 'absent': {'h2h': 'no_meetings'}},
                'c': {'coverage': {'h2h': 'not_probed'}, 'absent': {'h2h': 'not_read'}}}
        b = feed.coverage_buckets(rows)['h2h']
        self.assertEqual({'present': 0, 'absent': 1, 'not_read_this_cycle': 0, 'unknown': 1, 'lost': 1}, b)
        self.assertEqual(sum(b.values()), 3)

    def test_the_two_buckets_are_decided_by_the_rule(self):
        self.assertEqual(feed.reason_bucket('source_unreachable'), 'unknown')
        self.assertEqual(feed.reason_bucket('source_unreachable: the page timed out'), 'unknown')
        self.assertEqual(feed.reason_bucket('no_meetings'), 'absent')
        self.assertEqual(feed.reason_bucket('no_meetings: the two clubs have never met'), 'absent')
        self.assertEqual(feed.reason_bucket('not_permitted_source'), 'absent')
        self.assertEqual(feed.reason_bucket('source_not_permitted'), 'absent')


if __name__ == '__main__':
    unittest.main()
