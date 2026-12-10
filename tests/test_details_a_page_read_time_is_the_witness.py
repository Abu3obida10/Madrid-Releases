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

    def test_the_header_is_not_a_witness_anywhere_in_the_build(self):
        src = open(os.path.join(ROOT, 'scripts', 'build_match_details_feed.py'), encoding='utf-8').read()
        assert "ys_read = ys_doc.get('ingested_at')" not in src
        assert "or ys_read\n" not in src


if __name__ == '__main__':
    unittest.main()
