"""The verified-pair file is read in production, nothing writes it, so its date is what the guard reads.

Owner 2026-12-10 (parent): `scripts/lineup_alias_evidence.json` is read by unmapped_coverage and by the lineups
builder, and no script in this repo produces it - the pairs were copied in by hand. A file like that can sit for a
month while every lane reports green. Every pair already carries `verified_at`; this pins the guard that reads it.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import lineup_alias_evidence_guard as G  # noqa: E402

PAIR = {'home_ar': 'أ', 'away_ar': 'ب', 'source_home_ar': 'أ', 'source_away_ar': 'ب', 'verified_at': '2026-12-09'}


def write(doc):
    fh = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8')
    json.dump(doc, fh, ensure_ascii=False)
    fh.close()
    return fh.name


class TheGuardReadsTheDate(unittest.TestCase):
    def test_a_fresh_file_passes(self):
        p = write({'verified_at': '2026-12-09', 'pairs': [dict(PAIR)]})
        problems, facts = G.check(p, '/nonexistent', today=__import__('datetime').date(2026, 12, 10))
        self.assertEqual(problems, [])
        self.assertEqual(facts['age_days'], 1)

    def test_a_stale_file_fails(self):
        p = write({'verified_at': '2026-11-01', 'pairs': [dict(PAIR, verified_at='2026-11-01')]})
        problems, _ = G.check(p, '/nonexistent', today=__import__('datetime').date(2026, 12, 10))
        self.assertTrue(any('days old' in x for x in problems), problems)

    def test_a_pair_with_no_date_fails(self):
        pair = dict(PAIR)
        pair.pop('verified_at')
        p = write({'verified_at': '2026-12-09', 'pairs': [pair]})
        problems, _ = G.check(p, '/nonexistent', today=__import__('datetime').date(2026, 12, 10))
        self.assertTrue(any('carries no verified_at' in x for x in problems), problems)

    def test_a_date_in_the_future_fails(self):
        p = write({'verified_at': '2027-01-01', 'pairs': [dict(PAIR, verified_at='2027-01-01')]})
        problems, _ = G.check(p, '/nonexistent', today=__import__('datetime').date(2026, 12, 10))
        self.assertTrue(any('future' in x for x in problems), problems)

    def test_the_document_date_must_be_the_newest_pair(self):
        p = write({'verified_at': '2026-12-01', 'pairs': [dict(PAIR)]})
        problems, _ = G.check(p, '/nonexistent', today=__import__('datetime').date(2026, 12, 10))
        self.assertTrue(any('newest pair' in x for x in problems), problems)

    def test_the_repo_file_passes_today(self):
        problems, facts = G.check()
        self.assertEqual(problems, [])
        self.assertGreater(facts['pairs'], 0)


if __name__ == '__main__':
    unittest.main()
