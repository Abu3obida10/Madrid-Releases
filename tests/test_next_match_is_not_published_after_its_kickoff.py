"""`next_match` is a claim about the clock, and a match that has kicked off is not next.

On the 951 documents served at 2026-12-10T07:02:33Z, 1175 team blocks carried `next_match` and 452 of them
named a date already in the past: 95 pointed at the fixture the document itself is about after it had been
played, and 440 were dated before the document's own kickoff because the team page had been read days
earlier (276 read 2026-12-06, 164 read 2026-12-09). The value was true when it was read and false when it was
drawn, and nothing on the block said how old the reading was.

So the block is published only while its date is still ahead, and when it is not the team says why. The read
stamp rides on the block itself, next to the date the screen draws.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_match_details_feed as B

READ = '2026-12-06T21:20:14Z'
NOW = B._epoch('2026-12-10T09:35:00Z')


def block(date, read=READ):
    return {'source_url': 'https://www.fotmob.com/teams/150414/overview', 'read_at_utc': read,
            'next_match': {'date': date, 'competition': 'الدوري', 'home': 'A', 'away': 'B'}}


def info(date, read=READ):
    return B.team_info_block('home', '150414', {}, block(date, read), {}, now=NOW)


class APastDateIsNotNext(unittest.TestCase):
    def test_a_date_already_passed_is_not_published(self):
        out = info('2026-12-07T13:40:00.000Z')
        self.assertNotIn('next_match', out)
        self.assertEqual(out['next_match_absent'], 'kickoff_passed')

    def test_a_date_equal_to_now_counts_as_passed(self):
        out = info('2026-12-10T09:35:00.000Z')
        self.assertNotIn('next_match', out)
        self.assertEqual(out['next_match_absent'], 'kickoff_passed')

    def test_the_state_survives_with_no_other_field_on_the_team(self):
        out = info('2026-12-07T13:40:00.000Z')
        self.assertEqual(out.get('next_match_absent'), 'kickoff_passed')
        self.assertNotIn('next_match', out)


class AFutureDateIsPublishedWithItsReadStamp(unittest.TestCase):
    def test_a_date_still_ahead_is_published(self):
        out = info('2026-12-14T18:00:00.000Z')
        self.assertNotIn('next_match_absent', out)
        self.assertEqual(out['next_match']['date'], '2026-12-14T18:00:00.000Z')

    def test_the_block_carries_the_read_stamp_it_was_read_at(self):
        out = info('2026-12-14T18:00:00.000Z')
        self.assertEqual(out['next_match']['read_at_utc'], READ)

    def test_provenance_still_names_the_page_and_the_read(self):
        out = info('2026-12-14T18:00:00.000Z')
        prov = out['provenance']['next_match']
        self.assertEqual(prov['source'], B.S_TEAM_PAGE)
        self.assertEqual(prov['read_at_utc'], READ)
        self.assertEqual(prov['source_url'], 'https://www.fotmob.com/teams/150414/overview')


if __name__ == '__main__':
    unittest.main()
