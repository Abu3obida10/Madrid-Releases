"""git quotes a non-ASCII path; the put-back has to decode it or restore fails on a name nobody has."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import restore_what_this_lane_does_not_build as guard  # noqa: E402


class QuotedNames(unittest.TestCase):
    def test_an_ascii_name_is_left_alone(self):
        self.assertEqual('state.json', guard.unquote('state.json'))
        self.assertEqual('match_details/a_b.json', guard.unquote('match_details/a_b.json'))

    def test_gits_octal_quoting_is_decoded_to_the_name_on_disk(self):
        quoted = '"match_details/2026_11_29_13_30_ys_10235_n_\\330\\247\\331\\212\\330\\247\\331\\203\\330\\263.json"'
        self.assertEqual('match_details/2026_11_29_13_30_ys_10235_n_اياكس.json', guard.unquote(quoted))

    def test_a_quote_or_a_backslash_in_a_name_survives(self):
        self.assertEqual('a"b.json', guard.unquote('"a\\"b.json"'))
        self.assertEqual('a\\b.json', guard.unquote('"a\\\\b.json"'))

    def test_a_quoted_staged_name_reaches_the_restore_unquoted(self):
        class FakeGit:
            def __init__(self):
                self.calls = []
                self.staged = '"match_details/x_n_\\330\\247.json"\n'

            def __call__(self, args):
                self.calls.append(list(args))
                if args[:2] == ['diff', '--cached']:
                    return 0, self.staged
                if args[:2] == ['status', '--porcelain']:
                    return 0, ''
                if args and args[0] == 'restore':
                    self.staged = ''
                return 0, ''

        fake = FakeGit()
        rc = guard.main(['--lane', 'test-lane', '--own', 'match_center.json'], runner=fake)
        restore = [c for c in fake.calls if c and c[0] == 'restore']
        self.assertEqual(0, rc)
        self.assertEqual(1, len(restore))
        self.assertIn('match_details/x_n_ا.json', restore[0])


if __name__ == '__main__':
    unittest.main()
