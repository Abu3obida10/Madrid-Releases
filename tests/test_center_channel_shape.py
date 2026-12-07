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
import re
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


class CenterChannelShape(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(CENTER, encoding='utf-8') as fh:
            cls.center = json.load(fh)
        with open(CHANNELS, encoding='utf-8') as fh:
            cls.channels = json.load(fh)
        cls.rows = cls.center.get('matches') or []
        cls.src = {}
        for m in cls.channels.get('matches') or []:
            for k in [m.get('match_key') or ''] + list(m.get('legacy_keys') or []):
                if k:
                    cls.src.setdefault(k, m)

    def test_no_row_carries_the_array_the_app_does_not_read(self):
        bad = [r.get('match_key') for r in self.rows if 'broadcasts' in r]
        self.assertEqual(bad, [], 'rows carry broadcasts[] instead of the flat fields the app reads: %r' % (bad[:20],))

    @staticmethod
    def family_only_keys():
        path = os.path.join(ROOT, 'data', 'family_only_rows.json')
        try:
            with open(path, encoding='utf-8') as fh:
                return {r['match_key'] for r in (json.load(fh).get('rows') or []) if r.get('match_key')}
        except (OSError, ValueError):
            return set()

    def test_a_row_with_a_known_channel_never_serves_an_empty_channel_ar(self):
        family = self.family_only_keys()
        bad = []
        for r in self.rows:
            if (r.get('channel_ar') or '').strip():
                continue
            if r.get('match_key') in family:
                # the source named a family, not a channel: no channel is correct, but the lead has to be there
                self.assertEqual(r.get('channel_state'), 'family_only',
                                 '%s is on the family list but does not say so' % r.get('match_key'))
                self.assertTrue(r.get('channel_lead'),
                                '%s renders no channel and keeps no lead, so the family is lost' % r.get('match_key'))
                continue
            src = self.src.get(r.get('match_key'))
            if src and has_channel(src):
                bad.append((r.get('match_key'), r.get('date')))
        self.assertEqual(bad, [], 'channel known in match_channels but channel_ar empty in match_center: %r' % (bad[:20],))

    def test_the_channel_line_has_no_platform_label_in_it(self):
        """Bare «ثمانية» is the platform and the family name, never a channel on the card."""
        bad = [(r.get('match_key'), r.get('channel_ar'), r.get('channel_alt'))
               for r in self.rows
               if (r.get('channel_ar') or '').strip() == 'ثمانية' or (r.get('channel_alt') or '').strip() == 'ثمانية']
        self.assertEqual(bad, [], 'a bare «ثمانية» sits in a channel field: %r' % (bad[:20],))

    def test_no_latin_letter_in_a_served_channel_name(self):
        """Owner 2026-12-07 (parent): the bar is Arabic, so a channel name carrying a Latin letter is a display
        defect however the source spelled it. The registry holds the Arabic name for every channel the data
        resolves; the row takes it and keeps the label it replaced in channel_as_listed."""
        bad = [(r.get('match_key'), r.get('channel_ar')) for r in self.rows
               if re.search(r'[A-Za-z]', r.get('channel_ar') or '')]
        self.assertEqual(bad, [], '%d served rows carry a Latin channel name: %r' % (len(bad), bad[:10]))


if __name__ == '__main__':
    unittest.main()
