"""competition_standings.json is judged by age, not only by shape (parent 2026-12-08)."""
import json, os, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import check_layer_freshness as C  # noqa: E402
import datetime as dt  # noqa: E402

LIMITS = os.path.join(ROOT, 'scripts', 'feed_gate', 'limits.json')


def doc(tmp, stamps):
    p = os.path.join(tmp, 'competition_standings.json')
    json.dump({'updated_at': '2020-01-01T00:00:00Z',
               'competitions': {str(i): {'fetched_at': s} for i, s in enumerate(stamps)}}, open(p, 'w'))
    return p


def at(s):
    return dt.datetime.strptime(s, '%Y-%m-%dT%H:%M:%S').replace(tzinfo=dt.timezone.utc)


class Age(unittest.TestCase):
    def check(self, stamps, now):
        with tempfile.TemporaryDirectory() as tmp:
            # the key is relative to ROOT, so judge through the real limits with the file placed under ROOT's name
            p = doc(tmp, stamps)
            old = C.ROOT
            C.ROOT = tmp
            try:
                lim = os.path.join(tmp, 'limits.json')
                json.dump({'source_read_stale_after_hours': {'competition_standings.json': 3}}, open(lim, 'w'))
                return C.check(p, lim, at(now))
            finally:
                C.ROOT = old

    def test_a_limit_is_configured_in_the_repo(self):
        self.assertEqual(json.load(open(LIMITS))['source_read_stale_after_hours']['competition_standings.json'], 3)

    def test_the_newest_fetch_decides_not_updated_at(self):
        ok, _ = self.check(['2026-12-08T01:00:00Z', '2026-12-08T05:30:00Z'], '2026-12-08T06:00:00')
        self.assertTrue(ok)

    def test_a_file_whose_newest_fetch_is_old_is_stale(self):
        ok, msg = self.check(['2026-12-08T01:00:00Z', '2026-12-08T04:00:21Z'], '2026-12-08T08:30:00')
        self.assertFalse(ok)
        self.assertIn('not reading its source', msg)

    def test_no_fetch_stamp_at_all_is_not_fresh(self):
        ok, _ = self.check([], '2026-12-08T08:30:00')
        self.assertFalse(ok)


if __name__ == '__main__':
    unittest.main()
