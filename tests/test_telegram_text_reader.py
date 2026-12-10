"""A channel that publishes the table as text is not an empty channel.

Owner 2026-12-10 (parent): this lane only looked at `tgme_widget_message_photo_wrap`, so a post whose table was text
reported "no picture in the preview" and the channel read as dead. The post text is read here now, under the same
rule - both team names of exactly one fixture, and a channel word that is already written down - and the two ways of
reading are counted apart so the report can say where a row came from.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import telegram_ocr as T  # noqa: E402

ROWS = [{'match_key': 'k1', 'home_name_ar': 'الهلال', 'away_name_ar': 'حوريا'},
        {'match_key': 'k2', 'home_name_ar': 'الأهلي', 'away_name_ar': 'بريميرو'}]


class ThePostTextIsRead(unittest.TestCase):
    def test_the_text_of_a_post_is_pulled_out_of_the_preview(self):
        html = ('<div class="tgme_widget_message_text js-message_text">'
                'الهلال × حوريا 10:00pm<br/>الوان4</div>')
        self.assertEqual(['الهلال × حوريا 10:00pm\nالوان4'], T.post_texts(html))

    def test_a_line_naming_one_fixture_and_a_written_down_channel_is_a_row(self):
        hits = T.lines_to_hits(['الهلال × حوريا 10:00pm الوان4'], ROWS, ['الوان'])
        self.assertEqual([('k1', 'الوان')], hits)

    def test_a_line_naming_no_channel_is_not_a_row(self):
        self.assertEqual([], T.lines_to_hits(['الهلال × حوريا 10:00pm'], ROWS, ['الوان']))

    def test_a_line_naming_two_fixtures_is_not_a_row(self):
        line = 'الهلال × حوريا الأهلي × بريميرو الوان'
        self.assertEqual([], T.lines_to_hits([line], ROWS, ['الوان']))

    def test_the_sources_own_spellings_are_labels(self):
        labels = T.label_list({'aliases': [{'app_name': 'beIN'}]})
        # the canonical name is what a row stores; «stc tv» in a post matches the label «STC»
        for word in ('الوان', 'شاهد', 'STC', 'Shasha'):
            self.assertIn(word, labels)

    def test_alwan_is_stored_as_the_channel_it_is_and_not_invented_as_a_platform(self):
        self.assertEqual('الوان', T.TEXT_LABELS['الوان'])


class TheTwoWaysOfReadingAreCountedApart(unittest.TestCase):
    def test_the_health_line_carries_both_counters(self):
        import inspect
        src = inspect.getsource(T.main)
        for key in ("'text_read'", "'image_read'", "'contributed_text'", "'contributed_image'"):
            self.assertIn(key, src)


if __name__ == '__main__':
    unittest.main()
