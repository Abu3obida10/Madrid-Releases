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
        # Pipeline parent 2026-12-11: the post writes the channel with its number («الوان4»), and the row carries
        # all three - the name with its number, the platform beside it, and the number itself. This test used to
        # pin the bare «الوان»: it was proving old behaviour, and the old behaviour was wrong because the number
        # was the channel and it was being dropped, leaving a platform name in the channel field.
        hits = T.lines_to_hits(['الهلال × حوريا 10:00pm الوان4'], ROWS, [])
        self.assertEqual([('k1', 'الوان 4', 'الوان', 4)], hits)

    def test_a_line_naming_no_channel_is_not_a_row(self):
        self.assertEqual([], T.lines_to_hits(['الهلال × حوريا 10:00pm'], ROWS, ['الوان']))

    def test_a_line_naming_two_fixtures_is_not_a_row(self):
        line = 'الهلال × حوريا الأهلي × بريميرو الوان'
        self.assertEqual([], T.lines_to_hits([line], ROWS, ['الوان']))

    def test_the_sources_own_spellings_are_labels(self):
        labels = T.label_list({'aliases': [{'app_name': 'beIN'}]})
        # the canonical name is what a row stores; «stc tv» in a post matches the label «STC»
        for word in ('شاهد', 'STC', 'Shasha'):
            self.assertIn(word, labels)
        # This test used to expect «الوان» here too: it was proving old behaviour, and the old behaviour was
        # wrong because a platform word in the label list matches every line of that platform's own schedule and
        # answers with the platform's name instead of one of its numbered channels.
        self.assertNotIn('الوان', labels)

    def test_alwan_is_a_platform_read_with_its_number(self):
        # This test used to assert TEXT_LABELS['الوان'] == 'الوان', i.e. that the platform word is stored as the
        # channel. It was proving old behaviour, and the old behaviour was wrong because the platform is not a
        # channel: the channel is «الوان 3», and the platform belongs in the platform field.
        self.assertIn('الوان', T.PLATFORM_NUMBERED)
        self.assertNotIn('الوان', T.TEXT_LABELS)
        self.assertEqual([('الوان 3', 'الوان', 3)], T.numbered_platform_hits('الوان 3⃣'))


class TheTwoWaysOfReadingAreCountedApart(unittest.TestCase):
    def test_the_health_line_carries_both_counters(self):
        import inspect
        src = inspect.getsource(T.main)
        for key in ("'text_read'", "'image_read'", "'contributed_text'", "'contributed_image'"):
            self.assertIn(key, src)


if __name__ == '__main__':
    unittest.main()
