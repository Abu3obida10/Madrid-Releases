"""A feed that stopped rebuilding must say so, and the message must be the finding.

Parent 2026-12-11 06:47: "حد ٩٠ دقيقة على generated_at بتاع الملف المخدوم. والرسالة تقول العمر بالدقايق والملف
والوقت. ويبقى warning فى دورة البناء وfailure فى دورة النشر."

The details index stood at 03:29:10Z for three hours while the lane reported green, so what is pinned here is the
verdict per mode and the sentence a reader gets: the file, the age in minutes, and the time it was generated.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import feed_freshness_guard as G  # noqa: E402


def index_at(when):
    fd, path = tempfile.mkstemp(suffix='.json')
    with os.fdopen(fd, 'w', encoding='utf-8') as fh:
        json.dump({'generated_at': when, 'matches': {}}, fh)
    return path


def centre_at(when):
    fd, path = tempfile.mkstemp(suffix='.json')
    with os.fdopen(fd, 'w', encoding='utf-8') as fh:
        json.dump({'updated_at': when, 'matches': []}, fh)
    return path


class TheCentreIsMeasuredTheSameWay(unittest.TestCase):
    def test_a_stale_centre_fails_a_publish_even_when_the_details_feed_is_fresh(self):
        # measured 2026-12-11: the served centre was 2h43m behind while every run reported success
        p = centre_at('2026-12-11T02:03:41Z')
        self.assertEqual(G.main(['--target', 'match_center', '--index', p, '--mode', 'publish',
                                 '--now', '2026-12-11T04:48:00Z']), 1)

    def test_the_centre_states_updated_at_and_the_line_names_that_field(self):
        p = centre_at('2026-12-11T02:03:41Z')
        import io
        import contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            G.main(['--target', 'match_center', '--index', p, '--mode', 'publish',
                    '--now', '2026-12-11T04:48:00Z'])
        out = buf.getvalue()
        self.assertIn('match_center.json', out)
        self.assertIn('updated_at', out)
        self.assertIn('164 minutes', out)

    def test_a_fresh_centre_passes(self):
        p = centre_at('2026-12-11T04:30:00Z')
        self.assertEqual(G.main(['--target', 'match_center', '--index', p, '--mode', 'publish',
                                 '--now', '2026-12-11T04:48:00Z']), 0)


class TheAgeIsMeasuredOnTheFileThatIsServed(unittest.TestCase):
    def test_a_fresh_feed_passes_in_both_modes(self):
        p = index_at('2026-12-11T06:30:00Z')
        for mode in ('build', 'publish'):
            self.assertEqual(G.main(['--index', p, '--mode', mode, '--now', '2026-12-11T07:00:00Z']), 0)

    def test_a_stale_feed_warns_in_a_build_and_fails_a_publish(self):
        p = index_at('2026-12-11T03:29:10Z')
        self.assertEqual(G.main(['--index', p, '--mode', 'build', '--now', '2026-12-11T07:00:00Z']), 0)
        self.assertEqual(G.main(['--index', p, '--mode', 'publish', '--now', '2026-12-11T07:00:00Z']), 1)

    def test_the_message_names_the_file_the_age_and_the_time(self):
        p = index_at('2026-12-11T03:29:10Z')
        import io
        import contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            G.main(['--index', p, '--mode', 'publish', '--now', '2026-12-11T07:00:00Z'])
        out = buf.getvalue()
        self.assertIn('match_details/index.json', out)
        self.assertIn('210 minutes', out)
        self.assertIn('2026-12-11T03:29:10Z', out)

    def test_an_unreadable_index_is_a_failure_not_a_pass(self):
        self.assertEqual(G.main(['--index', '/nonexistent/index.json', '--mode', 'build']), 1)

    def test_an_index_with_no_generated_at_is_a_failure(self):
        p = index_at(None)
        self.assertEqual(G.main(['--index', p, '--mode', 'build']), 1)
