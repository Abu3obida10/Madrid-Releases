import datetime as dt, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import refresh_channels as R

PAGE = ('<h2>\u0627\u0644\u062f\u0648\u0631\u064a \u0627\u0644\u0625\u064a\u0637\u0627\u0644\u064a</h2><table><tr><td><p>A\u0628 - \u062c\u0640</p></td><td>17:00 \u0627\u0644\u0633\u0639\u0648\u062f\u064a\u0629\u060c 18:00 \u0627\u0644\u0625\u0645\u0627\u0631\u0627\u062a</td><td><a href="x">stc tv</a></td><td>c</td></tr>'
        '<tr><td>\u0633 - \u0635</td><td>20:00 \u0627\u0644\u0633\u0639\u0648\u062f\u064a\u0629</td><td>-</td><td></td></tr></table>')


def row(key, h, a, k, pairs=()):
    return {'match_key': key, 'home': h, 'away': a, 'kickoff_utc': k, 'pairs': list(pairs)}


class T(unittest.TestCase):
    def test_parse(self):
        t = R.parse_table(PAGE)
        self.assertEqual(len(t), 2)
        self.assertEqual((t[0]['channel'], t[0]['time_sa']), ('stc tv', (17, 0)))
        self.assertIsNone(t[1]['channel'])

    def test_apply_adds_only_listed_and_marks_blank(self):
        feed = {'matches': [row('k1', 'A\u0628', '\u062c', '2026-12-05T14:00:00Z'),
                            row('k2', 'zz', 'yy', '2026-12-05T11:00:00Z'),
                            row('k3', 'old', 'old2', '2026-12-04T11:00:00Z')], 'updated': 'x', 'updated_at': 'x'}
        r = R.apply(feed, R.parse_table(PAGE), dt.date(2026, 12, 5), 'goal', dt.datetime(2026, 12, 5, 12))
        self.assertEqual(r['added'], 1)
        # owner 2026-12-07: the pair carries the registry's name and id, not the spelling the page used. A pair
        # naming a registry channel without its id is what failed the channel id gate at 10:56Z.
        self.assertEqual(feed['matches'][0]['pairs'][0]['channel'], '\u0625\u0633 \u062a\u064a \u0633\u064a \u062a\u064a \u0641\u064a')
        self.assertEqual(feed['matches'][0]['pairs'][0]['channel_id'], 'stc-tv')
        self.assertEqual(feed['matches'][0]['pairs'][0]['channel_as_listed'], 'stc tv')
        self.assertIsNone(feed['matches'][0]['pairs'][0]['commentator'])
        self.assertIn('no broadcaster', feed['matches'][1]['channel_note'])
        self.assertNotIn('channel_state', feed['matches'][1])
        self.assertNotIn('channel_state', feed['matches'][2])

    def test_no_wrong_match_and_idempotent(self):
        feed = {'matches': [row('k1', 'qqq', 'www', '2026-12-05T14:00:00Z')], 'updated': 'x', 'updated_at': 'x'}
        R.apply(feed, R.parse_table(PAGE), dt.date(2026, 12, 5), 'goal', dt.datetime(2026, 12, 5, 12))
        self.assertEqual(feed['matches'][0]['pairs'], [])
        feed = {'matches': [row('k1', 'A\u0628', '\u062c', '2026-12-05T14:00:00Z')], 'updated': 'x', 'updated_at': 'x'}
        for _ in range(2):
            R.apply(feed, R.parse_table(PAGE), dt.date(2026, 12, 5), 'goal', dt.datetime(2026, 12, 5, 12))
        self.assertEqual(len(feed['matches'][0]['pairs']), 1)


    def test_a_channel_the_registry_cannot_name_writes_no_pair(self):
        """Owner 2026-12-07: fail closed and name it, rather than publish a channel nobody can resolve."""
        page = ('<h2>\u0627\u0644\u062f\u0648\u0631\u064a</h2><table><tr><td><p>A\u0628 - \u062c\u0640</p></td>'
                '<td>17:00 \u0627\u0644\u0633\u0639\u0648\u062f\u064a\u0629\u060c 18:00 \u0627\u0644\u0625\u0645\u0627\u0631\u0627\u062a</td>'
                '<td><a href="x">Zzz Channel 9</a></td><td>c</td></tr></table>')
        feed = {'matches': [row('k1', 'A\u0628', '\u062c', '2026-12-05T14:00:00Z')], 'updated': 'x', 'updated_at': 'x'}
        r = R.apply(feed, R.parse_table(page), dt.date(2026, 12, 5), 'goal', dt.datetime(2026, 12, 5, 12))
        self.assertEqual(feed['matches'][0]['pairs'], [])
        self.assertEqual(r['channel_not_in_registry'], 1)

    def test_same_channel_other_spelling_not_duplicated(self):
        self.assertEqual(R.chan_keys('beIN SPORTS 1'), R.chan_keys('\u0628\u064a \u0625\u0646 \u0633\u0628\u0648\u0631\u062a 1'))
        self.assertNotEqual(R.chan_keys('beIN SPORTS 1'), R.chan_keys('beIN SPORTS 2'))
        self.assertTrue(R.chan_keys('stc tv') <= R.chan_keys('stc tv / StarzPlay'))


class DayLayerFreshness(unittest.TestCase):
    """A layer for other days must never merge, and must never be deleted either (owner 2026-12-07)."""

    def test_a_window_containing_today_is_current(self):
        self.assertTrue(R.day_layer_window_is_current(['2026-12-07', '2026-12-09'], '2026-12-08'))
        self.assertTrue(R.day_layer_window_is_current(['2026-12-07', '2026-12-09'], '2026-12-07'))

    def test_a_window_that_has_passed_is_stale(self):
        self.assertFalse(R.day_layer_window_is_current(['2026-12-05', '2026-12-07'], '2026-12-08'))
        self.assertFalse(R.day_layer_window_is_current(['2026-12-09', '2026-12-11'], '2026-12-08'))

    def test_a_layer_with_no_window_is_left_to_the_merge_to_report(self):
        self.assertTrue(R.day_layer_window_is_current(None, '2026-12-08'))
        self.assertTrue(R.day_layer_window_is_current([], '2026-12-08'))


if __name__ == '__main__':
    unittest.main()
