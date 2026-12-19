"""A build from an old centre refuses and says so, instead of stamping today on yesterday's facts.

Owner 2026-12-19 (parent 21:24 EET): «البناء يرفض يبني من مركز أقدم من سقف معلن ... ختم جديد على محتوى قديم هو اللي
بيمنع أي حد من إنه يلاحظ». Measured on the served `pipeline/channels_freq_feed.json`: built 18:57:56Z from a centre
whose content stamp was 18:03:32Z, so the file read «written 18:57» while the fact inside it was 54 minutes old.

This is the test that owns that refusal: it runs the real `main()` against a centre older than the ceiling and
checks the exit, the message and the record written beside the state.
"""
import datetime
import importlib.util
import json
import os
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
MODULE = os.path.join(HERE, '..', 'pipeline', 'channels_lane', 'code', 'build_upcoming.py')
REFUSAL = '/tmp/feed/build_refusal.json'


def load():
    spec = importlib.util.spec_from_file_location('build_upcoming_under_test', MODULE)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class TheBuildRefusesAnOldCentre(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.m = load()
        self.m.REG = os.path.join(self.dir, 'reg.json')
        self.m.OUT = os.path.join(self.dir, 'out.json')
        json.dump({}, open(self.m.REG, 'w'))
        if os.path.exists(REFUSAL):
            os.remove(REFUSAL)

    def centre(self, minutes_old):
        stamp = (datetime.datetime.now(datetime.timezone.utc)
                 - datetime.timedelta(minutes=minutes_old)).strftime('%Y-%m-%dT%H:%M:%SZ')
        self.m.MC = os.path.join(self.dir, 'mc.json')
        json.dump({'generated_utc': stamp}, open(self.m.MC, 'w'))
        return stamp

    def test_a_centre_past_the_ceiling_stops_the_build(self):
        self.assertEqual(self.m.CENTRE_MAX_AGE_MINUTES, 35, 'the ceiling is the published one')
        stamp = self.centre(90)
        with self.assertRaises(SystemExit) as caught:
            self.m.main()
        said = str(caught.exception)
        self.assertIn('refused', said)
        self.assertIn(stamp, said, 'the message names the stamp the centre carries')
        self.assertIn('35', said, 'and the ceiling it broke')

    def test_the_refusal_is_written_beside_the_state_not_only_printed(self):
        self.centre(90)
        with self.assertRaises(SystemExit):
            self.m.main()
        self.assertTrue(os.path.exists(REFUSAL), 'a silent refusal is the same family as "0 registered" with no reason')
        rec = json.load(open(REFUSAL))
        self.assertEqual(rec['reason'], 'centre_too_old')
        self.assertEqual(rec['ceiling_minutes'], 35)
        self.assertGreater(rec['centre_age_minutes'], 35)
        self.assertIn('centre_generated_utc', rec)
        self.assertTrue(rec['rule'], 'the record says why, not just that')


if __name__ == '__main__':
    unittest.main()
