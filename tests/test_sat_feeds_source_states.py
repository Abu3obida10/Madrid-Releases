"""A quiet day and a broken page are different states, and only one of them is a defect.

2026-12-10: "صفر ماتشات بعد قراية ناجحة → exit 0 ... الماركرز نفسها مش موجودة → exit 1 و«الصفحة
اتغيرت» تبقى كلام حقيقي."

Measured on the real source at 2026-12-10 02:34Z: HTTP 200, 65,368 bytes, `<section class="sch-empty-state">` and
the text "No matches scheduled yet". `sat_feeds.py` exited 1 with "no matches parsed: page layout changed" - a false
message about a page that had arrived whole - and `refresh-satellite.yml` stopped at that step, so
`build_match_satellite.py` and the commit behind it never ran either. Five published files froze because the source
had nothing to say that day.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import sat_feeds  # noqa: E402

EMPTY = '''<html><body>
<section class="sch-date-block" data-server-date-value="2026-12-10" data-server-now="2026-12-10 05:34:27"></section>
<section class="sch-empty-state">No matches scheduled yet.</section>
</body></html>'''

BROKEN = '<html><body><div class="something-else">maintenance</div></body></html>'


class TheStatesAreSeparate(unittest.TestCase):
    def test_the_sources_own_empty_state_is_recognised(self):
        self.assertTrue(sat_feeds.empty_state(EMPTY))
        self.assertFalse(sat_feeds.empty_state(BROKEN))

    def test_the_page_names_the_date_it_is_serving(self):
        self.assertEqual(sat_feeds.source_date(EMPTY), '2026-12-10')
        self.assertIsNone(sat_feeds.source_date(BROKEN))

    def test_an_empty_day_does_not_parse_to_matches(self):
        # the empty page carries no article, so the old code took the same branch as a changed layout
        self.assertEqual(sat_feeds.parse_page(EMPTY), [])

    def test_an_empty_day_exits_zero_and_says_so(self):
        import tempfile
        with tempfile.NamedTemporaryFile('w', suffix='.html', delete=False, encoding='utf8') as fh:
            fh.write(EMPTY)
            path = fh.name
        try:
            argv = sys.argv
            sys.argv = ['sat_feeds.py', '--html', path, '--now', '2026-12-10T02:40:00Z']
            try:
                sat_feeds.main()
            finally:
                sys.argv = argv
        finally:
            os.unlink(path)

    def test_a_page_that_was_not_understood_still_fails(self):
        import tempfile
        with tempfile.NamedTemporaryFile('w', suffix='.html', delete=False, encoding='utf8') as fh:
            fh.write(BROKEN)
            path = fh.name
        try:
            argv = sys.argv
            sys.argv = ['sat_feeds.py', '--html', path, '--now', '2026-12-10T02:40:00Z']
            try:
                with self.assertRaises(SystemExit) as caught:
                    sat_feeds.main()
            finally:
                sys.argv = argv
        finally:
            os.unlink(path)
        self.assertIn('layout changed', str(caught.exception))
        self.assertIn('no empty-state marker', str(caught.exception))

    def test_the_workflow_lets_the_rest_of_the_lane_run(self):
        with open(os.path.join(ROOT, '.github', 'workflows', 'refresh-satellite.yml'), encoding='utf8') as fh:
            yml = fh.read()
        self.assertIn('if: always()', yml)
        # Two steps carry `if: always()` since owner 2026-12-11 retired the listing lane: the two that used to
        # fetch and rebuild sat_feeds.json are gone, and the capture-built layer plus the commit behind it stay.
        self.assertEqual(yml.count('if: always()'), 2)
        self.assertIn('python3 scripts/build_sat_data.py', yml)

    def test_the_workflow_no_longer_fetches_the_retired_page(self):
        with open(os.path.join(ROOT, '.github', 'workflows', 'refresh-satellite.yml'), encoding='utf8') as fh:
            yml = fh.read()
        self.assertNotIn('python3 scripts/sat_feeds.py', yml)
        self.assertNotIn('python3 scripts/build_match_satellite.py', yml)

    def test_the_fetch_itself_refuses(self):
        self.assertTrue(getattr(sat_feeds, 'RETIRED', False))
        with self.assertRaises(SystemExit) as caught:
            sat_feeds.fetch()
        self.assertIn('retired', str(caught.exception))


if __name__ == '__main__':
    unittest.main()
