import importlib.util, datetime as dt, os, sys, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
_spec = importlib.util.spec_from_file_location('b', os.path.join(ROOT, 'scripts', 'build_match_center.py'))
B = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(B)
NOW = dt.datetime(2026, 12, 13, 18, 0, tzinfo=dt.timezone.utc)

def row(state, read_at):
    return {'match_key': 'k', 'commentator_state': state, 'commentator_provenance': {'read_at_utc': read_at}}

class AStaleReadIsNotASilentSource(unittest.TestCase):
    def test_the_default_path_uses_the_real_clock(self):
        rec = row('not_announced_yet', '2026-12-11T15:36:25Z')
        B.settle_commentator_read_state([rec])
        self.assertEqual(rec['commentator_read_state'], 'stale_read')
        self.assertGreater(rec['commentator_read_age_hours'], 48)

    def test_an_explicit_datetime_is_used_as_given(self):
        rec = row('not_announced_yet', '2026-12-13T17:00:00Z')
        B.settle_commentator_read_state([rec], now=NOW)
        self.assertEqual(rec['commentator_read_state'], 'fresh')

    def test_a_clock_string_is_read_as_a_moment(self):
        rec = row('not_announced_yet', '2026-12-13T17:00:00Z')
        B.settle_commentator_read_state([rec], now='2026-12-13T18:00:00Z')
        self.assertEqual(rec['commentator_read_state'], 'fresh')

    def test_no_read_at_all_is_never_read(self):
        rec = row('not_listed', None)
        B.settle_commentator_read_state([rec], now=NOW)
        self.assertEqual(rec['commentator_read_state'], 'never_read')

    def test_a_row_with_a_name_carries_no_read_state(self):
        rec = row('announced', '2026-12-13T17:00:00Z')
        rec['commentator_read_state'] = 'fresh'
        B.settle_commentator_read_state([rec], now=NOW)
        self.assertNotIn('commentator_read_state', rec)

    def test_the_state_the_screens_read_is_not_touched(self):
        rec = row('not_announced_yet', '2026-12-11T15:36:25Z')
        B.settle_commentator_read_state([rec], now=NOW)
        self.assertEqual(rec['commentator_state'], 'not_announced_yet')


if __name__ == '__main__':
    unittest.main()
