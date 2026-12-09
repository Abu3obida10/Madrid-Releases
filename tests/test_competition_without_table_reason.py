#!/usr/bin/env python3
"""A competition with no table is a finding only when it does not say why it has none.

Owner 2026-12-09 (parent): the served standings file names a reason on every competition that carries no table - an
alias spelling whose table lives under the canonical name, a knockout the source answered with no standings block, a
friendly with no table in any source, a name the feed does not carry. The gate counted all of them and printed 24
where the number with no reason was 0, and the line said "and no reason it should have" over a file where every one
of the 24 had one. One number standing for states that are not the same state, which is the shape the news `none`
placeholder already taught.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
from feed_gate import validate_feeds as V  # noqa: E402


def res():
    return {'errors': [], 'warnings': [], 'fields': {}, 'metrics': {}, 'reports': [], 'status': 'ok'}


def comp(**extra):
    row = {'status': 'no_table_in_source', 'tables': [], 'reason': '365 answered id 28 with no standings block'}
    row.update(extra)
    return row


class AReasonIsAState(unittest.TestCase):
    def counted(self, *comps):
        r = res()
        V.check_standings(r, [(c.get('name') or 'x', c) for c in comps], {})
        return r['metrics']['competition_without_table']['count']

    def test_a_written_reason_is_not_counted(self):
        self.assertEqual(self.counted(comp()), 0)

    def test_each_bucket_is_recognised(self):
        cases = {'alias': comp(status='alias', duplicate_of='الدوري التركي', duplicate_note='same competition'),
                 'knockout_no_standings': comp(),
                 'friendly': comp(reason='friendlies: a friendly has no league table in any source this build reads'),
                 'no_competition_by_this_name': comp(status='no_source',
                                                     reason='no competition by this name in the feed')}
        for bucket, row in cases.items():
            self.assertEqual(V.no_table_reason_bucket(row), bucket, bucket)

    def test_a_row_with_no_reason_is_the_finding(self):
        self.assertEqual(self.counted({'status': 'no_table_in_source', 'tables': []}), 1)

    def test_a_status_word_alone_is_not_a_reason(self):
        # `no_table_in_source` says which lane reached the conclusion; without the reason beside it, it is the finding
        self.assertEqual(self.counted({'status': 'no_table_in_source', 'tables': [], 'reason_ar': ''}), 1)

    def test_a_table_that_is_there_is_never_counted(self):
        self.assertEqual(self.counted({'status': 'league', 'tables': [{'rows': []}]}), 0)

    def test_the_counted_line_no_longer_claims_there_is_no_reason(self):
        src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts', 'feed_gate',
                                'validate_feeds.py'), encoding='utf-8').read()
        self.assertNotIn('and no reason it should have', src)
        self.assertIn('no written reason why it has none', src)

    def test_the_explained_rows_are_reported_with_their_buckets(self):
        r = res()
        V.check_standings(r, [('a', comp())], {})
        rep = [x for x in r['reports'] if x['check'] == 'competition_without_table_explained']
        self.assertEqual(len(rep), 1)
        self.assertIn('knockout_no_standings 1', rep[0]['detail'])


if __name__ == '__main__':
    unittest.main()
