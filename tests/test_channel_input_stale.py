"""A row built from a stale input says so in the file the app reads.

Owner 2026-12-15 (parent): `pipeline/channels_freq_feed.json` was 34 h old in the repo while this lane produced a
fresh one every cycle, and the freshness guard refused every build on it. The decision was to publish and put the
age on the row, not in a log nobody opens. These cases pin the three states: fresh writes nothing, stale names the
input with its age and limit, and an input a row never reached is not written on it.
"""

import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'scripts'))

import channel_merge as cm  # noqa: E402

NOW = dt.datetime(2026, 12, 15, 12, 0, 0, tzinfo=dt.timezone.utc)


class ChannelInputStale(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def feed(self, hours_ago, name='feed.json'):
        path = os.path.join(self.tmp, name)
        stamp = (NOW - dt.timedelta(hours=hours_ago)).strftime('%Y-%m-%dT%H:%M:%SZ')
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump({'last_read_at': stamp, 'generated_at_utc': stamp}, fh)
        return path

    def test_a_fresh_input_writes_nothing(self):
        rows = [{'match_key': 'k'}]
        out = cm.mark_input_stale(rows, specs=[(self.feed(1), ('last_read_at',), 6, 'x')], now=NOW)
        self.assertEqual(0, out['rows_marked'])
        self.assertNotIn('input_stale', rows[0])
        self.assertEqual([], out['stale_inputs'])

    def test_a_stale_input_is_named_with_its_age_and_limit(self):
        rows = [{'match_key': 'k'}]
        out = cm.mark_input_stale(rows, specs=[(self.feed(34.5), ('last_read_at',), 6, 'x')], now=NOW)
        self.assertEqual(1, out['rows_marked'])
        item = rows[0]['input_stale'][0]
        self.assertEqual(34.5, item['age_hours'])
        self.assertEqual(6, item['limit_hours'])
        self.assertTrue(item['input'].endswith('feed.json'))
        self.assertEqual('published with the stale inputs named on the rows', out['decision'])

    def test_an_input_a_row_never_reached_is_not_written_on_it(self):
        rows = [{'match_key': 'k', 'broadcasts': []}, {'match_key': 'j', 'broadcasts': [{'channel': 'x'}]}]
        out = cm.mark_input_stale(rows, specs=[(self.feed(10, 'channels_frequencies.json'), ('last_read_at',), 3, 'x')],
                                  now=NOW)
        self.assertEqual(1, out['rows_marked'])
        self.assertNotIn('input_stale', rows[0])
        self.assertIn('input_stale', rows[1])

    def test_the_counts_are_written_where_debug_can_read_them(self):
        record = os.path.join(self.tmp, 'record.json')
        cm.mark_input_stale([{'match_key': 'k'}], specs=[(self.feed(34.5), ('last_read_at',), 6, 'x')],
                            now=NOW, record=record)
        doc = json.load(open(record, encoding='utf-8'))
        self.assertEqual(1, doc['rows_marked'])
        self.assertEqual(['feed.json'], [os.path.basename(x) for x in doc['stale_inputs']])


if __name__ == '__main__':
    unittest.main()
