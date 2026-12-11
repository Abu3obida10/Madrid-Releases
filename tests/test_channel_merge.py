"""The merge layer: presence confirms, two values dispute, no source name reaches the served row."""
import importlib.util
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location('cm', os.path.join(ROOT, 'scripts', 'channel_merge.py'))
cm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cm)

IDS = {cm.norm('beIN SPORTS 1'): 'beinsports1', cm.norm('بي إن سبورت 1'): 'beinsports1'}


def merge(*recs):
    src = {name: recs[i] if i < len(recs) else [] for i, name in enumerate(cm.SOURCES)}
    return cm.merge_match(src, IDS)


class Rules(unittest.TestCase):
    def test_presence_in_one_and_absence_in_other_is_confirmed(self):
        out = merge([{'platform': 'beIN', 'channel': 'بي إن سبورت 1', 'commentator': 'خليل البلوشي'}],
                    [{'platform': 'beIN', 'channel': 'بي إن سبورت 1', 'commentator': None}])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]['state'], 'confirmed')
        self.assertEqual(out[0]['commentator_ar'], 'خليل البلوشي')

    def test_two_commentators_are_disputed_and_both_kept(self):
        out = merge([{'platform': 'beIN', 'channel': 'بي إن سبورت 1', 'commentator': 'أ'}],
                    [{'platform': 'beIN', 'channel': 'بي إن سبورت 1', 'commentator': 'ب'}])
        self.assertEqual(out[0]['state'], 'disputed')
        self.assertEqual(sorted(out[0]['commentator_variants']), ['أ', 'ب'])

    def test_two_spellings_of_one_channel_are_not_a_dispute(self):
        out = merge([{'platform': 'beIN', 'channel': 'beIN SPORTS 1', 'commentator': None}],
                    [{'platform': 'beIN', 'channel': 'بي إن سبورت 1', 'commentator': None}])
        self.assertEqual(len(out), 1)
        self.assertNotEqual(out[0]['state'], 'disputed')
        self.assertEqual(out[0]['channel'], 'بي إن سبورت 1')

    def test_no_source_name_in_the_served_row(self):
        out = merge([{'platform': 'beIN', 'channel': 'بي إن سبورت 1', 'commentator': 'أ'}])
        out[0].pop('_attr', None)
        self.assertNotIn('ysscores', str(out[0]))
        self.assertNotIn('sources', out[0])

    def test_nobody_has_a_commentator_means_null(self):
        out = merge([{'platform': 'beIN', 'channel': 'بي إن سبورت 1', 'commentator': None}])
        self.assertIsNone(out[0]['commentator_ar'])
        self.assertEqual(out[0]['state'], 'single')


if __name__ == '__main__':
    unittest.main()


class Telegram(unittest.TestCase):
    ROWS = [
        {'match_key': 'k1', 'home_name_ar': 'إشبيلية', 'away_name_ar': 'مالاجا'},
        {'match_key': 'k2', 'home_name_ar': 'ريال مدريد', 'away_name_ar': 'برشلونة'},
    ]
    LABELS = ['بي إن سبورت 1', 'beIN SPORTS 1', 'منصة شاشا']

    def test_one_fixture_and_a_known_channel_is_one_record(self):
        out, n, _ = cm.telegram_records({'c': ['إشبيلية × مالاجا على بي إن سبورت 1']}, self.ROWS, self.LABELS)
        self.assertEqual(n, 1)
        self.assertEqual(list(out), ['k1'])

    def test_a_channel_not_in_the_table_contributes_nothing(self):
        out, n, _ = cm.telegram_records({'c': ['إشبيلية × مالاجا على قناة مجهولة']}, self.ROWS, self.LABELS)
        self.assertEqual(n, 0)
        self.assertEqual(out, {})

    def test_a_post_naming_two_fixtures_claims_neither(self):
        out, n, _ = cm.telegram_records(
            {'c': ['إشبيلية × مالاجا و ريال مدريد × برشلونة على بي إن سبورت 1']}, self.ROWS, self.LABELS)
        self.assertEqual(n, 0)

    def test_a_post_with_no_fixture_claims_nothing(self):
        out, n, _ = cm.telegram_records({'c': ['بي إن سبورت 1 بث مباشر']}, self.ROWS, self.LABELS)
        self.assertEqual(n, 0)


class PrimaryValueFromBroadcasts(unittest.TestCase):
    """A channel in broadcasts is the row's primary value too - and a filled field is never rewritten.

    Pipeline parent 2026-12-11: 61 rows in his list carried a channel inside `broadcasts` with `channel` null
    and `channel_state` `not_yet`, because `build_broadcasts.py` fills the single fields from what it found and
    runs before this lane, and the channel these lanes add never reached them.
    """

    def test_a_row_with_a_broadcast_and_no_primary_gets_one(self):
        rows = [{'match_key': 'k1', 'channel': None, 'commentator_ar': None, 'channel_state': 'not_yet',
                 'broadcasts': [{'channel': 'بي إن سبورت 1', 'commentator_ar': 'خليل البلوشي'}]}]
        self.assertEqual(cm.fill_singles_from_broadcasts(rows), 1)
        self.assertEqual(rows[0]['channel'], 'بي إن سبورت 1')
        self.assertEqual(rows[0]['commentator_ar'], 'خليل البلوشي')

    def test_a_row_that_already_names_a_channel_is_not_touched(self):
        rows = [{'match_key': 'k1', 'channel': 'بي إن سبورت 2', 'commentator_ar': 'أحمد',
                 'broadcasts': [{'channel': 'بي إن سبورت 1', 'commentator_ar': 'خليل'}]}]
        self.assertEqual(cm.fill_singles_from_broadcasts(rows), 0)
        self.assertEqual(rows[0]['channel'], 'بي إن سبورت 2')
        self.assertEqual(rows[0]['commentator_ar'], 'أحمد')

    def test_a_filled_commentator_is_kept_and_only_the_channel_is_filled(self):
        rows = [{'match_key': 'k1', 'channel': '', 'commentator_ar': 'أحمد',
                 'broadcasts': [{'channel': 'بي إن سبورت 1', 'commentator_ar': 'خليل'}]}]
        self.assertEqual(cm.fill_singles_from_broadcasts(rows), 1)
        self.assertEqual(rows[0]['channel'], 'بي إن سبورت 1')
        self.assertEqual(rows[0]['commentator_ar'], 'أحمد')

    def test_a_row_with_no_broadcast_is_left_alone(self):
        rows = [{'match_key': 'k1', 'channel': None, 'commentator_ar': None, 'broadcasts': []}]
        self.assertEqual(cm.fill_singles_from_broadcasts(rows), 0)
        self.assertIsNone(rows[0]['channel'])
        self.assertIsNone(rows[0]['commentator_ar'])

    def test_a_row_that_says_it_carries_no_channel_learns_the_kind_it_does(self):
        rows = [{'match_key': 'k1', 'channel': None, 'commentator_ar': None, 'channel_kind': 'none',
                 'broadcasts': [{'channel': 'بي إن سبورت 1', 'channel_kind': 'tv'}]}]
        self.assertEqual(cm.fill_singles_from_broadcasts(rows), 1)
        self.assertEqual(rows[0]['channel'], 'بي إن سبورت 1')
        self.assertEqual(rows[0]['channel_kind'], 'tv')
        self.assertEqual(rows[0]['channel_kind_previous'], 'none')

    def test_a_filled_kind_is_never_rewritten(self):
        rows = [{'match_key': 'k1', 'channel': 'منصة شاشا', 'channel_kind': 'app',
                 'broadcasts': [{'channel': 'منصة شاشا', 'channel_kind': 'tv'}]}]
        self.assertEqual(cm.fill_singles_from_broadcasts(rows), 0)
        self.assertEqual(rows[0]['channel_kind'], 'app')
        self.assertNotIn('channel_kind_previous', rows[0])

    def test_a_broadcast_with_no_channel_name_fills_nothing(self):
        rows = [{'match_key': 'k1', 'channel': None, 'commentator_ar': None,
                 'broadcasts': [{'channel': '  ', 'commentator_ar': 'خليل'}]}]
        self.assertEqual(cm.fill_singles_from_broadcasts(rows), 0)
        self.assertIsNone(rows[0]['channel'])
        self.assertIsNone(rows[0]['commentator_ar'])
