"""The listing read keeps the match page id it printed.

Pipeline parent 2026-12-11: the day listing prints the match page id beside each fixture and the re-read worker's
record dropped it. The page reader maps a fixture to its own page by that id, so a fixture whose kickoff came from a
listing could never be pointed at its page - eight rows inside 48 hours had no id anywhere on disk. The read that
produced the time is the read that knows which page the time came from.
"""
import datetime as dt
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import kickoff_reread_worker as w  # noqa: E402

DAY_URL = w.ydf.DATE_URL + '?' + w.ydf.locale_date(dt.date(2026, 12, 10))


def day_html(fixtures, zone='America/Los_Angeles'):
    blocks = []
    for f in fixtures:
        blocks.append(
            '<div class="mb-row-shell"><a href="/ar/match/%s/x">m</a>'
            '<span home_name="%s" away_name="%s"></span>'
            '<span class="match-date">%s:%s<i class="mb-meridiem">%s</i></span>'
            '<a href="/ar/team/%s/"></a><a href="/ar/team/%s/"></a></div>'
            % (f['mid'], f.get('home', 'أ'), f.get('away', 'ب'), f['hh'], f['mm'], f.get('mer', 'م'),
               f['ids'][0], f['ids'][1]))
    settings = ('<h6>منطقتك الزمنية</h6><div class="action"><span>%s</span></div>' % zone) if zone else ''
    return ('<div class="matches-wrapper x" id="7" champ_title="دوري">' + ''.join(blocks)
            + '</div>' + settings)


class TheListingKeepsThePageId(unittest.TestCase):
    def listings(self):
        html = day_html([dict(mid='5795563', hh='17', mm='45', mer='م', ids=['3', '4'])])
        return {'2026-12-10': {'rows': w.ydf.parse_day(html), 'url': DAY_URL,
                               'read_at_utc': '2026-12-09T00:00:00Z',
                               'zone': w.ydf.listing_zone(html)}}

    def test_the_record_carries_the_match_page_id(self):
        entry = w.read_entry('u', '2026-12-09T00:00:00Z', '2026-12-11T01:45:00Z', match_id='5795563')
        self.assertEqual(entry['match_id'], '5795563')

    def test_a_read_with_no_id_writes_no_field(self):
        self.assertNotIn('match_id', w.read_entry('u', '2026-12-09T00:00:00Z', '2026-12-11T01:45:00Z'))

    def test_a_recorded_read_names_the_page_it_came_from(self):
        row = {'match_key': '2026-12-11|01:45|ys:3|ys:4', 'date': '2026-12-11',
               'kickoff_utc': '2026-12-11T01:45:00Z', 'due_in_days': -1}
        out = w.plan([row], self.listings())
        self.assertEqual(len(out['recorded']), 1)
        self.assertEqual(out['recorded'][0]['entry']['match_id'], '5795563',
                         'the read that produced the time is the read that knows which page the time came from')


if __name__ == '__main__':
    unittest.main()
