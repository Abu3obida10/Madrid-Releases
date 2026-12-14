import json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import tempfile
import shutil
import atexit
import build_competition_tables as b
import write_attempt as wt

# a refused document is evidence the test asks about; it belongs in a throwaway directory, not
# in the repo's health/refused/ where the next run finds it
wt.REFUSED_DIR = tempfile.mkdtemp(prefix='gate_refused_')
atexit.register(shutil.rmtree, wt.REFUSED_DIR, True)

# the attempt record lives beside the published file now; a test keeps it in a throwaway directory so the repo's
# health/write_attempts/ is not what the run writes into
wt.ATTEMPT_DIR = tempfile.mkdtemp(prefix='gate_attempts_')
atexit.register(shutil.rmtree, wt.ATTEMPT_DIR, True)


class GuardCannotLockItself(unittest.TestCase):
    def test_two_refused_builds_in_a_row_see_the_same_count(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        path = os.path.join(d, 'competition_standings.json')
        stored = {'schema': 1, 'a': {'x': 1, 'y': 2, 'z': 3}}
        json.dump(stored, open(path, 'w'))
        thinner = lambda: {'schema': 1, 'a': {'x': 1, 'y': 2, 'z': None}}  # noqa: E731
        self.assertFalse(b.write(path, thinner()))
        after_first = json.load(open(wt.attempt_path(path)))['non_null']
        self.assertFalse(b.write(path, thinner()))
        after_second = json.load(open(wt.attempt_path(path)))['non_null']
        self.assertEqual(after_first, after_second)
        self.assertEqual(json.load(open(path))['a'], {'x': 1, 'y': 2, 'z': 3})

    def test_an_equal_build_after_a_refusal_is_written(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        path = os.path.join(d, 'f.json')
        json.dump({'schema': 1, 'a': {'x': 1, 'z': 3}}, open(path, 'w'))
        self.assertFalse(b.write(path, {'schema': 1, 'a': {'x': 1, 'z': None}}))
        self.assertTrue(b.write(path, {'schema': 1, 'a': {'x': 1, 'z': 3}}))

    def test_a_real_thinning_is_still_refused(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        path = os.path.join(d, 'f.json')
        json.dump({'a': {'x': 1, 'y': 2}}, open(path, 'w'))
        self.assertFalse(b.write(path, {'a': {'x': 1}}))


class PipeLabelFindsItsPublishedTable(unittest.TestCase):
    def test_pipe_label_resolves_through_the_display_name(self):
        pipe = 'الدوري الإنجليزي | الدرجة الأولى'
        shown = 'دوري الدرجة الأولى الإنجليزي'
        cand = {'league_id': '48', 'rows': [{'name_ar': 'أ', 'points': 3}]}
        tables = [{'rows': [{'name_ar': 'أ', 'points': 5}]}]
        r = b.compare_published(pipe, tables, {}, {'48': cand}, {shown: {'league_id': '48'}})
        self.assertTrue(r['published'])
        self.assertEqual(r['league_id'], '48')
        self.assertEqual(r['diff_n'], 1)


if __name__ == '__main__':
    unittest.main()
