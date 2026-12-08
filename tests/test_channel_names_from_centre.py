"""The team name has one writer: the centre.

Owner 2026-12-08 (parent): "اسم الفريق له كاتب واحد: المركز. apply_shared هو الوحيد اللي بيضيف اللقب. أي
layer تانية - بما فيها طبقة ysscores للقنوات - بتنسخ الاسم من المركز حرفيًا، ومبتأهّلش من عندها." At
13:25:20Z the direction had flipped: 13 fixtures over 8 team ids printed a qualified name in
match_channels.json while the centre printed the bare one, and one row read "النصر العماني العُماني".

The rule is literal on purpose, so these tests pin the literal reading: a diacritic is a difference. If
that is ever the wrong answer the repair is to copy the centre's name, not to loosen the check.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts', 'feed_gate'))
import validate_feeds as V  # noqa: E402

DATE = '2026-12-11'
KO = '2026-12-11T12:45:00Z'


def chan(home, away, key='2026-12-11|12:45|ys:1|ys:2'):
    return {'match_key': key, 'date': DATE, 'kickoff_utc': KO,
            'home_name_ar': home, 'away_name_ar': away}


def cent(home, away, key='2026-12-11|12:45|ys:1|ys:2'):
    return {'match_key': key, 'date': DATE, 'kickoff_utc': KO, 'home_ar': home, 'away_ar': away}


def run(channels, centre, write_centre=True):
    with tempfile.TemporaryDirectory() as d:
        json.dump({'matches': channels}, open(os.path.join(d, 'match_channels.json'), 'w'), ensure_ascii=False)
        if write_centre:
            json.dump({'matches': centre}, open(os.path.join(d, 'match_center.json'), 'w'), ensure_ascii=False)
        res = V.check_channel_names_copy_centre(d)
    errs = {e['check']: e['count'] for e in (res['errors'] if res else [])}
    warns = {w['check']: w['count'] for w in (res['warnings'] if res else [])}
    return res, errs, warns


class NamesFromCentre(unittest.TestCase):
    def test_a_copied_name_is_clean(self):
        res, errs, warns = run([chan('صحم', 'النصر العماني')], [cent('صحم', 'النصر العماني')])
        self.assertEqual(errs, {})
        self.assertEqual(warns, {})
        self.assertEqual(res['records'], 1)
        self.assertEqual(res['complete'], 1)
        self.assertEqual(res['status'], 'ok')

    def test_a_qualifier_the_centre_does_not_print_is_a_failure(self):
        # The real 13: channels qualified the name the centre had already settled.
        res, errs, _ = run([chan('الإسماعيلي', 'كهرباء الإسماعيلية المصري')],
                           [cent('الإسماعيلي', 'كهرباء الإسماعيلية')])
        self.assertEqual(errs, {'channel_name_not_centre_name': 1})
        self.assertEqual(res['status'], 'fail')
        self.assertEqual(res['complete'], 0)
        # the team name travels in the message, so a reader does not have to open the file
        self.assertIn('كهرباء الإسماعيلية المصري', res['errors'][0]['sample'][0])
        self.assertEqual(len(res['sets']['channel_names_not_from_centre']), 1)

    def test_a_doubled_qualifier_is_a_failure(self):
        _, errs, _ = run([chan('صحم', 'النصر العماني العُماني')], [cent('صحم', 'النصر العماني')])
        self.assertEqual(errs, {'channel_name_not_centre_name': 1})

    def test_the_rule_is_literal_so_a_haraka_is_a_difference(self):
        _, errs, _ = run([chan('صحم', 'النصر العُماني')], [cent('صحم', 'النصر العماني')])
        self.assertEqual(errs, {'channel_name_not_centre_name': 1})

    def test_a_fixture_the_centre_does_not_have_is_named_not_silently_skipped(self):
        res, errs, warns = run([chan('صحم', 'النصر العماني')], [])
        self.assertEqual(errs, {})
        self.assertEqual(warns, {'channel_name_absent_from_centre': 1})
        self.assertEqual(res['records'], 0)
        self.assertEqual(res['fields']['not_compared'], 1)

    def test_an_unreadable_centre_says_it_never_compared(self):
        res, errs, warns = run([chan('صحم', 'النصر العماني')], [], write_centre=False)
        self.assertEqual(errs, {})
        self.assertEqual(warns, {'channel_names_not_compared': 1})
        self.assertEqual(res['records'], 0)

    def test_no_channels_file_is_no_result(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(V.check_channel_names_copy_centre(d))

    def test_the_join_is_the_app_identity_and_a_name_difference_does_not_break_it(self):
        # The ys ids are what the app joins on. Joining on the name-based key would have made the very
        # difference this check exists to catch look like a fixture the centre does not have.
        res, errs, warns = run([chan('صحم', 'النصر العماني العُماني')], [cent('صحم', 'النصر العماني')])
        self.assertEqual(errs, {'channel_name_not_centre_name': 1})
        self.assertEqual(warns, {})
        self.assertEqual(res['records'], 1)

    def test_a_row_with_no_key_falls_back_to_the_name_key(self):
        c = chan('صحم', 'النصر العماني'); c.pop('match_key')
        k = cent('صحم', 'النصر العماني'); k.pop('match_key')
        res, errs, _ = run([c], [k])
        self.assertEqual(errs, {})
        self.assertEqual(res['records'], 1)


if __name__ == '__main__':
    unittest.main()
