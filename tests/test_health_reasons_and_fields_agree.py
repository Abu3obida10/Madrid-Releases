"""`reasons` and `reason_fields` are one list, in one order.

Owner 2026-12-08 (parent): health.json carried the same reasons twice, once as text and once as data, and built
them in two different orders - reason_fields sorted blocking-first, reasons in insertion order. So
reason_fields[i] was not the data behind reasons[i], and a reader matching by index read another check's rows
(seen on the live file: `placeholder` printed beside `field_dropped`).

The fix is one list: each entry carries the line it prints, and `reasons` is derived from the sorted list. These
tests hold that: same length, same order, and the text is the entry's own.
"""
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_feed_gate_blocking_split import centre, gate  # noqa: E402


class TheTwoListsAreOneList(unittest.TestCase):
    def test_every_reason_is_its_own_fields_entry_in_the_same_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            centre(tmp, [])
            rc, health = gate(tmp, only='match_center.json')
            self.assertTrue(health['reasons'], 'this fixture has to produce at least one reason')
            self.assertEqual(len(health['reasons']), len(health['reason_fields']))
            for i, line in enumerate(health['reasons']):
                entry = health['reason_fields'][i]
                self.assertEqual(entry['text'], line)
                self.assertTrue(line.startswith('%s: %s' % (entry['file'], entry['check'])),
                                '%r does not start with the entry it is supposed to be' % line)

    def test_a_blocking_reason_is_never_after_a_reporting_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            centre(tmp, [])
            rc, health = gate(tmp, only='match_center.json')
            flags = [e['blocking'] for e in health['reason_fields']]
            self.assertEqual(flags, sorted(flags, reverse=True), 'blocking reasons come first')

    def test_the_source_builds_one_list_not_two(self):
        with open(os.path.join(os.path.dirname(HERE), 'scripts', 'feed_gate', 'validate_feeds.py'),
                  encoding='utf-8') as f:
            src = f.read()
        self.assertIn('reasons = [r["text"] for r in reason_fields]', src)
        self.assertNotIn('reasons.append(', src, 'a second list is how the two orders drifted apart')


if __name__ == '__main__':
    unittest.main()
