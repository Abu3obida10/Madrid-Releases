"""The form republish: rows rebuilt from the team block, and nothing else touched."""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import republish_form_rows as R  # noqa: E402


def published(*triples):
    """Published rows: (date, opponent, venue), one distinct source_url each."""
    return {'last5': [{'source_url': 'https://www.fotmob.com/matches/m%d#2' % i, 'date': d, 'opponent': o,
                       'venue': v, 'result': 'W', 'score': '1-0', 'competition': 'Serie A'}
                      for i, (d, o, v) in enumerate(triples)]}


class ChangedRowsTest(unittest.TestCase):
    def test_wrong_side_counts_only_a_row_that_changed(self):
        old = published(('2026-10-31', 'Udinese', 'away'), ('2026-11-06', 'Venezia', 'away'))
        new = published(('2026-10-31', 'Roma', 'home'), ('2026-11-06', 'Venezia', 'away'))
        self.assertEqual(R.changed_rows(old, new), (1, 1, 0))

    def test_a_match_the_block_no_longer_lists_is_counted_apart(self):
        old = published(('2026-10-31', 'Udinese', 'away'))
        new = published(('2026-11-06', 'Venezia', 'away'))
        new['last5'][0]['source_url'] = 'https://www.fotmob.com/matches/m9#2'
        self.assertEqual(R.changed_rows(old, new), (1, 0, 1))

    def test_identical_rows_are_not_a_change(self):
        old = published(('2026-10-31', 'Roma', 'home'))
        self.assertEqual(R.changed_rows(old, published(('2026-10-31', 'Roma', 'home'))), (0, 0, 0))

    def test_a_differing_field_other_than_the_side_still_counts(self):
        old = published(('2026-10-31', 'Roma', 'home'))
        new = published(('2026-10-31', 'Roma', 'home'))
        new['last5'][0]['score'] = '2-0'
        self.assertEqual(R.changed_rows(old, new), (1, 0, 0))


class TeamBlockIdTest(unittest.TestCase):
    def test_reads_the_id_out_of_the_cited_url(self):
        self.assertEqual(R.team_block_id('https://www.fotmob.com/teams/8600/overview/udinese'), '8600')

    def test_a_url_with_no_team_id_is_not_guessed(self):
        self.assertIsNone(R.team_block_id('https://www.fotmob.com/matches/x#1'))
        self.assertIsNone(R.team_block_id(None))


class RepublishTest(unittest.TestCase):
    def test_only_the_form_block_is_rewritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, 'team_blocks'))
            os.makedirs(os.path.join(tmp, 'match_details'))
            tb = {'name_latin': 'Udinese', 'source_url': 'https://www.fotmob.com/teams/8600/overview',
                  'read_at_utc': '2026-12-09T10:20:01Z',
                  'form': [{'date': '2026-10-31T17:00:00.000Z', 'home': 'Udinese', 'away': 'Roma',
                            'result': 'W', 'score': '1-0', 'tournament': 'Serie A',
                            'match_url': 'https://www.fotmob.com/matches/y#2'}]}
            with open(os.path.join(tmp, 'team_blocks', '8600.json'), 'w', encoding='utf-8') as f:
                json.dump(tb, f)
            doc = {'home_ar': 'أودينيزي', 'score': '1-0', 'written_at': '2026-12-09T23:27:06Z',
                   'form': {'home': {'source_url': 'https://www.fotmob.com/teams/8600/overview',
                                     'last5': [{'date': '2026-10-31T17:00:00.000Z',
                                                'opponent': 'Udinese', 'venue': 'away',
                                                'result': 'W', 'score': '1-0',
                                                'competition': 'Serie A',
                                                'source_url': 'https://www.fotmob.com/matches/y#2'}]}}}
            path = os.path.join(tmp, 'match_details', 'a.json')
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(doc, f)

            old_root, old_details = R.ROOT, R.DETAILS
            R.ROOT, R.DETAILS = tmp, os.path.join(tmp, 'match_details')
            try:
                self.assertEqual(R.main(['--write']), 0)
            finally:
                R.ROOT, R.DETAILS = old_root, old_details

            with open(path, encoding='utf-8') as f:
                after = json.load(f)
            self.assertEqual(after['form']['home']['last5'][0]['opponent'], 'Roma')
            self.assertEqual(after['form']['home']['last5'][0]['venue'], 'home')
            self.assertEqual(after['score'], '1-0')
            self.assertEqual(after['home_ar'], 'أودينيزي')
            self.assertEqual(after['written_at'], '2026-12-09T23:27:06Z')

    def test_a_second_run_changes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, 'team_blocks'))
            os.makedirs(os.path.join(tmp, 'match_details'))
            tb = {'name_latin': 'Udinese', 'source_url': 'https://www.fotmob.com/teams/8600/overview',
                  'read_at_utc': '2026-12-09T10:20:01Z',
                  'form': [{'date': '2026-10-31T17:00:00.000Z', 'home': 'Udinese', 'away': 'Roma',
                            'result': 'W', 'score': '1-0', 'tournament': 'Serie A',
                            'match_url': 'https://www.fotmob.com/matches/y#2'}]}
            with open(os.path.join(tmp, 'team_blocks', '8600.json'), 'w', encoding='utf-8') as f:
                json.dump(tb, f)
            doc = {'home_ar': 'أودينيزي',
                   'form': {'home': {'source_url': 'https://www.fotmob.com/teams/8600/overview',
                                     'last5': [{'date': '2026-10-31T17:00:00.000Z', 'opponent': 'Udinese',
                                                'venue': 'away', 'result': 'W', 'score': '1-0',
                                                'competition': 'Serie A',
                                                'source_url': 'https://www.fotmob.com/matches/y#2'}]}}}
            path = os.path.join(tmp, 'match_details', 'a.json')
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(doc, f)

            old_root, old_details = R.ROOT, R.DETAILS
            R.ROOT, R.DETAILS = tmp, os.path.join(tmp, 'match_details')
            try:
                with open(os.devnull, 'w') as sink:
                    stdout, sys.stdout = sys.stdout, sink
                    try:
                        R.main(['--write'])
                        R.main(['--write'])
                    finally:
                        sys.stdout = stdout
            finally:
                R.ROOT, R.DETAILS = old_root, old_details

            with open(path, encoding='utf-8') as f:
                after = json.load(f)
            self.assertEqual(after['form']['home']['last5'][0]['venue'], 'home')


if __name__ == '__main__':
    unittest.main()
