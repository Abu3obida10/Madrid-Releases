import shutil
import sys, os, json, tempfile, shutil, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
import build_match_center as b


class CandidateUrl(unittest.TestCase):
    """Owner 2026-12-09 (parent): the centre says whether a followed row has a page nobody has read yet.

    `source_url` keeps one meaning - this row was read from that page - so the resolved-but-unread page goes to
    `candidate_url` with where it came from and when. A fixture the site does not list carries no_candidate and
    is left alone rather than given a page that was never resolved.
    """

    def test_candidate_is_its_own_field_and_never_a_source(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        try:
            path = os.path.join(d, 'commentator_urls.json')
            json.dump({'matches': {'k1': {'best': 'http://ys/m/1', 'resolved_at_utc': '2026-12-09T00:00:00Z'},
                                   'k2': {'candidates': [], 'no_candidate': True}}}, open(path, 'w'))
            rows = [{'match_key': 'k1', 'followed': True},
                    {'match_key': 'k2', 'followed': True},
                    {'match_key': 'k1', 'followed': True, 'source_url': 'http://read/already'},
                    {'match_key': 'k1', 'followed': False}]
            out = b.attach_candidate_urls(rows, path=path)
            self.assertEqual(out['attached'], 1)
            self.assertEqual(rows[0]['candidate_url'], 'http://ys/m/1')
            self.assertEqual(rows[0]['candidate_from'], 'pipeline/commentator_urls.json')
            self.assertEqual(rows[0]['candidate_at_utc'], '2026-12-09T00:00:00Z')
            self.assertNotIn('source_url', rows[0])
            self.assertNotIn('candidate_url', rows[1])
            self.assertEqual(rows[2]['source_url'], 'http://read/already')
            self.assertNotIn('candidate_url', rows[2])
            self.assertNotIn('candidate_url', rows[3])
        finally:
            shutil.rmtree(d)

    def test_no_candidate_file_is_not_an_error(self):
        rows = [{'match_key': 'k1', 'followed': True}]
        out = b.attach_candidate_urls(rows, path='/nonexistent/commentator_urls.json')
        self.assertEqual(out['attached'], 0)
        self.assertNotIn('candidate_url', rows[0])
