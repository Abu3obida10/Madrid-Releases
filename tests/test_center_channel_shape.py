"""The app reads match_center.json, and it reads flat channel fields. This fails the build when that is not true.

Owner 2026-12-07: the app reads channel_ar, channel_alt, channel_others and commentator_ar per row, plus an
optional channels[] array. It does not read broadcasts[]. A row whose channels live under broadcasts[] and whose
channel_ar is empty makes the card say «لم تعلن القناة بعد» on a match whose channel is known, which is worse
than a missing row: it states something false.

So: a served row may not carry broadcasts, and a row whose match has a channel in match_channels must carry it in
channel_ar. Both failures name the rows.

Owner 2026-12-07 (parent): one exception, and it is proved rather than allowed. When the source named a broadcaster
family and no channel, the row is on the matcher's decision list (data/family_only_rows.json) and the card renders
no channel: that row must carry the family as a lead with the source that named it, and a row that is empty without
being on that list still fails.
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CENTER = os.path.join(ROOT, 'match_center.json')
CHANNELS = os.path.join(ROOT, 'match_channels.json')


def has_channel(m):
    if any((p.get('channel') or '').strip() for p in m.get('pairs') or []):
        return True
    if any((b.get('channel') or '').strip() for b in m.get('broadcasts') or []):
        return True
    return bool((m.get('channel') or '').strip())


sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import centre_row_checks as C  # noqa: E402


class CenterChannelShape(unittest.TestCase):
    """Whole-file proof over the served rows. The rules are scripts/centre_row_checks.py, the same predicates the
    quarantine holds a row back with (owner 2026-12-09, parent 10:22), so this test and the gate cannot drift: what
    one refuses the other names. A row-shaped failure never gets here, because the quarantine runs first."""

    @classmethod
    def setUpClass(cls):
        with open(CENTER, encoding='utf-8') as fh:
            cls.center = json.load(fh)
        with open(CHANNELS, encoding='utf-8') as fh:
            cls.channels = json.load(fh)
        cls.failures = C.row_failures(cls.center, cls.channels, C.load_family_keys())

    def _bad(self, test):
        return [(f['match_key'], f['wanted']) for f in self.failures if f['test'] == test]

    def test_no_row_carries_the_array_the_app_does_not_read(self):
        bad = self._bad(C.BROADCASTS_ARRAY)
        self.assertEqual(bad, [], 'rows carry broadcasts[] instead of the flat fields the app reads: %r' % (bad[:20],))

    def test_a_row_with_a_known_channel_never_serves_an_empty_channel_ar(self):
        bad = self._bad(C.EMPTY_CHANNEL)
        self.assertEqual(bad, [], 'channel known in match_channels but channel_ar empty in match_center: %r' % (bad[:20],))

    def test_a_family_only_row_says_so_and_keeps_its_lead(self):
        bad = self._bad(C.FAMILY_ROW)
        self.assertEqual(bad, [], 'a family-only row renders no channel and loses the family: %r' % (bad[:20],))

    def test_the_channel_line_has_no_platform_label_in_it(self):
        bad = self._bad(C.PLATFORM_LABEL)
        self.assertEqual(bad, [], 'a bare «ثمانية» sits in a channel field: %r' % (bad[:20],))

    def test_no_latin_letter_in_a_served_channel_name(self):
        bad = self._bad(C.LATIN_CHANNEL)
        self.assertEqual(bad, [], '%d served rows carry a Latin channel name: %r' % (len(bad), bad[:10]))


if __name__ == '__main__':
    unittest.main()
