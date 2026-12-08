import os
import unittest

WF = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '.github', 'workflows',
                  'refresh-competition-tables.yml')


class GuardReadsContentAge(unittest.TestCase):
    def test_guard_uses_the_source_read_time_inside_the_file(self):
        s = open(WF, encoding='utf-8').read()
        guard = s[s.index('id: fresh'):s.index("Start from origin's head")]
        self.assertIn('fetched_at', guard)
        self.assertIn('source read time unreadable, build will run', guard)

    def test_unreadable_age_never_skips(self):
        s = open(WF, encoding='utf-8').read()
        guard = s[s.index('id: fresh'):s.index("Start from origin's head")]
        self.assertIn('OLDEST=2400', guard)


if __name__ == '__main__':
    unittest.main()
