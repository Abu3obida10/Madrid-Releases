"""`stats_fields_withheld` says how many fields the file withholds, not how many this run held back.

Measured on the served file at 2026-12-11T10:07:33Z, 353 rows: `counts.stats_fields_withheld` read 0 while the file
carried 27 withheld fields - 10 under `stats_conflicts` on 9 rows and 17 under `stats_unverified` on one row. The
counter was the number `serve_agreed_stats` returned for the rows it promoted, so it answered a question about the
cycle with a name that reads like a question about the file.

The tests below build documents with a known number of withheld fields and assert the counter reports that number,
so the next person cannot quietly make it a delta again.
"""
import contextlib
import io
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_match_stats as B  # noqa: E402

SERVED = os.path.join(ROOT, 'match_stats.json')


def field(key, **extra):
    f = {'key': key}
    f.update(extra)
    return f


class ThePopulationCountsTheFile(unittest.TestCase):
    def test_both_blocks_are_counted(self):
        rows = [{'match_key': 'a', 'stats_conflicts': [field('shots'), field('corners')]},
                {'match_key': 'b', 'stats_unverified': [field('possession'), field('pass_accuracy'),
                                                       field('fouls')]}]
        self.assertEqual((2, 5), B.withheld_population(rows))

    def test_a_row_that_serves_everything_adds_nothing(self):
        rows = [{'match_key': 'a', 'stats': [field('possession')]}, {'match_key': 'b'}]
        self.assertEqual((0, 0), B.withheld_population(rows))

    def test_the_unproved_id_record_is_not_a_third_list(self):
        # `stats_withheld_unproved_id.fields` is the length of that row's `stats_unverified`, so counting it beside
        # them would report 4 withheld fields on a row that holds 2
        row = {'match_key': 'a', 'stats_unverified': [field('possession'), field('xg')],
               'stats_withheld_unproved_id': {'fields': 2, 'sources': ['not_permitted_source'], 'rule': 'x'}}
        self.assertEqual((1, 2), B.withheld_population([row]))

    def test_a_key_named_in_both_blocks_counts_once(self):
        row = {'match_key': 'a', 'stats_conflicts': [field('shots')], 'stats_unverified': [field('shots')]}
        self.assertEqual((1, 1), B.withheld_population([row]))

    def test_the_served_file_agrees_with_a_recount(self):
        with open(SERVED, encoding='utf-8') as f:
            doc = json.load(f)
        rows = doc.get('matches') or []
        rows_with, fields = 0, 0
        for m in rows:
            keys = set()
            for block in ('stats_conflicts', 'stats_unverified'):
                keys |= {x.get('key') for x in (m.get(block) or []) if isinstance(x, dict) and x.get('key')}
            if keys:
                rows_with += 1
                fields += len(keys)
        self.assertEqual((rows_with, fields), B.withheld_population(rows))


class TheLogLineNamesBothNumbers(unittest.TestCase):
    """2026-12-12 (parent): the log printed only the run's own count, labelled "still withheld", and a reader who
    grepped it for the file's population found the delta and read 0 over a file withholding 27. The line names both,
    and the population on it is recomputed from the rows that ship.
    """

    def _rows(self):
        return [{'match_key': 'a', 'stats_conflicts': [field('shots'), field('corners')]},
                {'match_key': 'b', 'stats_unverified': [field('possession'), field('pass_accuracy'),
                                                       field('fouls')]}]

    def test_the_file_population_and_the_runs_own_count_are_both_named(self):
        line = B.withheld_log_line(self._rows(), 0)
        self.assertIn('file withholds 5 fields over 2 rows (stats_fields_withheld)', line)
        self.assertIn('this run withheld 0 (stats_fields_withheld_this_run)', line)

    def test_a_run_that_held_fields_back_says_so_beside_the_population(self):
        line = B.withheld_log_line(self._rows(), 3)
        self.assertIn('file withholds 5 fields over 2 rows', line)
        self.assertIn('this run withheld 3', line)

    def test_the_line_cannot_disagree_with_the_counter_it_names(self):
        rows = self._rows()
        rows_with, fields = B.withheld_population(rows)
        self.assertIn('file withholds %d fields over %d rows' % (fields, rows_with),
                      B.withheld_log_line(rows, 0))

    def test_the_two_source_line_says_the_count_is_this_runs(self):
        # `serve_agreed_stats` prints what it kept out of `stats` on the rows it promoted. It used to say
        # "still withheld", which reads as the file's total.
        row = {'match_key': 'a', 'state': 'finished', 'stats_state': 'unverified_id',
               'stats_unverified': [{'key': 'shots', 'status': 'verified', 'home': 5, 'away': 7,
                                     'sources': [{'source': 'FotMob', 'url': 'u1', 'read_at_utc': 'R', 'home': 5, 'away': 7},
                                                 {'source': 'YSscores', 'url': 'u2', 'read_at_utc': 'R', 'home': 5, 'away': 7}]},
                                    {'key': 'corners', 'status': 'single-source', 'home': 3, 'away': 4,
                                     'sources': [{'source': 'FotMob', 'url': 'u1', 'read_at_utc': 'R', 'home': 3, 'away': 4}]}]}
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            B.serve_agreed_stats([row], quiet=False)
        self.assertIn('still withheld this run 1', buf.getvalue())


if __name__ == '__main__':
    unittest.main()
