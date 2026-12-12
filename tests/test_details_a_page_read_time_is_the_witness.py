"""The ys match page is its own witness, and the file's header is not a read time.

`ys_match_page.json` carries an `ingested_at` that still says 2026-12-05 while every page inside it carries the
`read_at_utc` the lane wrote when it opened that page on 2026-12-10. The build stamped the header on every referee
it drew out of the file, so 21 published blocks said 2026-12-05 and 102 said 2026-12-07 for pages read on a
different day. A value's read time is the time the page it came from was read, and a page that states none
gives none: a block with no time is named in `data_as_of_absent`, never given a date this build invented.

Owner 2026-12-11 (parent): `ingested_at` comes out as a witness entirely, not as a fallback.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_details_feed as B  # noqa: E402


class ThePageIsTheWitness(unittest.TestCase):
    def _ref(self, yp, ys_read):
        return B.build_referee({}, {}, {}, {}, yp, '5970218', ys_read)

    def test_the_referee_carries_the_pages_own_read_time(self):
        yp = {'referee': 'عبدالله الشهري', 'read_at_utc': '2026-12-10T22:11:04Z',
              'read_url': 'https://www.ysscores.com/ar/match/5970218/x'}
        ref = self._ref(yp, yp['read_at_utc'])
        assert ref['name_ar'] == 'عبدالله الشهري'
        assert ref['provenance']['name_ar']['read_at_utc'] == '2026-12-10T22:11:04Z'
        assert ref['sources'][0]['read_at_utc'] == '2026-12-10T22:11:04Z'

    def test_a_page_with_no_read_time_gives_no_time(self):
        # the value is published and the read time is absent, not borrowed: a wrong date is worse than none.
        yp = {'referee': 'عبدالله الشهري'}
        ref = self._ref(yp, None)
        assert ref['name_ar'] == 'عبدالله الشهري'
        assert ref['provenance']['name_ar']['read_at_utc'] is None

    def test_a_published_header_stamp_comes_off_and_says_where_the_block_came_from(self):
        # a block carried from the published document keeps the value it has, and stops claiming a day nobody read
        doc = {'referee': {'name_ar': 'عبدالحكيم ناصر',
                           'provenance': {'name_ar': {'source': 'ysscores match page',
                                                      'source_url': 'https://x/1/x',
                                                      'read_at_utc': '2026-12-05T12:33:12Z'}},
                           'sources': [{'source': 'ysscores match page',
                                        'read_at_utc': '2026-12-05T12:33:12Z'}]}}
        changed = B.a_header_date_is_not_a_read_time(doc, '2026-12-05T12:33:12Z', '2026-12-10T22:59:56Z')
        assert changed == ['referee'], changed
        blk = doc['referee']
        assert blk['name_ar'] == 'عبدالحكيم ناصر'
        assert 'read_at_utc' not in blk['provenance']['name_ar']
        assert 'read_at_utc' not in blk['sources'][0]
        assert blk['inherited_from']['file'] == 'match_details/index.json'
        assert blk['inherited_from']['published_at'] == '2026-12-10T22:59:56Z'

    def test_a_real_read_time_is_left_alone(self):
        doc = {'venue': {'name_ar': 'استاد القاهرة الدولي',
                         'provenance': {'name_ar': {'source': 'ysscores match page',
                                                    'read_at_utc': '2026-12-10T12:59:59Z'}}}}
        assert B.a_header_date_is_not_a_read_time(doc, '2026-12-05T12:33:12Z', 'x') == []
        assert doc['venue']['provenance']['name_ar']['read_at_utc'] == '2026-12-10T12:59:59Z'
        assert 'inherited_from' not in doc['venue']

    def test_a_latin_only_referee_says_why_it_has_no_arabic(self):
        # a carried block never passes build_referee, so the sentence is written where every document passes.
        # It names the page that stated the Latin name and when it was read - not a category.
        doc = {'referee': {'name_ar': None, 'name_latin': 'Willy Delajod',
                           'provenance': {'name_latin': {'source': 'FotMob match page',
                                                         'read_at_utc': '2026-12-09T09:05:40Z'}}}}
        assert B.a_referee_with_no_arabic_name_says_why(doc) == 1
        assert doc['referee']['name_ar_absent'] == ('FotMob match page states this referee in Latin script only, '
                                                    'read 2026-12-09T09:05:40Z; no Arabic name is invented')

    def test_a_reason_already_given_is_not_overwritten(self):
        doc = {'referee': {'name_ar': None, 'name_latin': 'Willy Delajod',
                           'name_ar_absent': 'the page gives the referee in Latin script only'},
               'absent': {'referee.name_ar': 'the page gives the referee in Latin script only'}}
        assert B.a_referee_with_no_arabic_name_says_why(doc) == 0
        assert doc['referee']['name_ar_absent'] == 'the page gives the referee in Latin script only'

    def test_a_referee_absence_with_no_read_behind_it_is_not_a_checked_absence(self):
        # Owner rule 2026-12-12 (parent): `checked_absent` means a source was read and did not carry the name. An
        # absence nobody read for is `not_read_this_cycle` - a reason that claims a read nobody made is the defect
        # this vocabulary exists to prevent.
        doc = {}
        assert B.a_referee_with_no_arabic_name_says_why(doc, None) == 1
        assert doc['absent']['referee'] == 'not_read_this_cycle'
        empty = {'referee': {'name_ar': None, 'name_latin': None, 'provenance': {}}}
        assert B.a_referee_with_no_arabic_name_says_why(empty, None) == 1
        assert empty['absent']['referee'] == 'not_read_this_cycle'

    def test_a_referee_absence_the_centre_read_for_names_that_read(self):
        doc = {}
        centre = {'referee_ar_provenance': {'source': 'ysscores_page', 'source_url': 'https://x',
                                           'read_at_utc': '2026-12-12T17:13:25Z'}}
        assert B.a_referee_with_no_arabic_name_says_why(doc, centre) == 1
        assert doc['absent']['referee'].startswith('no_source_states_a_name_for_this_referee: ysscores_page was read')
        assert '2026-12-12T17:13:25Z' in doc['absent']['referee']

    def test_the_header_is_not_a_witness_anywhere_in_the_build(self):
        src = open(os.path.join(ROOT, 'scripts', 'build_match_details_feed.py'), encoding='utf-8').read()
        assert "ys_read = ys_doc.get('ingested_at')" not in src
        assert "or ys_read\n" not in src


if __name__ == '__main__':
    unittest.main()
