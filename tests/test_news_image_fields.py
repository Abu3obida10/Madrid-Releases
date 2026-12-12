"""news.json says where a picture is, and `has_image` is read off that address rather than computed beside it.

The app does not fetch the page when it opens a story - 1 GB of RAM, and a whole page for one picture is RAM, time
and a failure that could have been avoided - so the address has to be in the file, and the picture then works with
no network at all.

Measured on the served news.json at 2026-12-12 (updated_at 13:42:05Z, 125 rows): 35 rows carried `has_image: true`,
90 carried null or false, and 74 of those 90 had a page that declared an `og:image`. The flag was not wrong about
the rows it covered; it was absent on most of them, because it was written on one branch of one loop. A later read
of the same file on origin/main (140 rows) found `image_url` on 0 rows and `body_have: image` on 0 rows.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_news_ticker as news


class OgImage(unittest.TestCase):
    def test_the_tag_is_read_in_either_attribute_order(self):
        self.assertEqual(news.og_image_url('<meta property="og:image" content="https://a.b/c.jpg">'),
                         'https://a.b/c.jpg')
        self.assertEqual(news.og_image_url('<meta content="https://a.b/c.jpg" property="og:image" />'),
                         'https://a.b/c.jpg')

    def test_a_protocol_relative_address_is_made_absolute(self):
        self.assertEqual(news.og_image_url('<meta property="og:image" content="//cdn.a.b/c.jpg">'),
                         'https://cdn.a.b/c.jpg')

    def test_a_relative_address_is_not_an_address_the_app_can_load(self):
        # the app ignores it on purpose: it would be fetched as a relative path and fail on every story
        self.assertIsNone(news.og_image_url('<meta property="og:image" content="/rel/c.jpg">'))
        self.assertIsNone(news.og_image_url('<html>no tag</html>'))
        self.assertIsNone(news.og_image_url(None))


class TheFlagComesFromTheAddress(unittest.TestCase):
    def test_every_row_gets_a_flag_and_a_body_kind(self):
        items = [{'id': 'a', 'image_url': 'https://a.b/c.jpg'},
                 {'id': 'b'},
                 {'id': 'c', 'body_ar': 'text', 'image_url': 'https://a.b/d.jpg'}]
        walked = news.label_images(items)
        self.assertEqual(walked, 3)
        self.assertEqual([(it['has_image'], it['body_have']) for it in items],
                         [(True, 'image'), (False, 'none'), (True, 'text')])

    def test_a_row_that_never_had_a_picture_carries_no_address(self):
        items = [{'id': 'b', 'image_url': '', 'image_url_source': 'og:image'}]
        news.label_images(items)
        self.assertNotIn('image_url', items[0])
        self.assertNotIn('image_url_source', items[0])
        self.assertFalse(items[0]['has_image'])


class TheGuardBites(unittest.TestCase):
    def test_a_good_list_passes_and_says_how_many_rows_it_walked(self):
        items = [{'id': 'a', 'image_url': 'https://a.b/c.jpg', 'has_image': True},
                 {'id': 'b', 'has_image': False}]
        self.assertEqual(news.check_images(items), 2)

    def test_a_relative_address_refuses_the_write(self):
        with self.assertRaises(SystemExit) as caught:
            news.check_images([{'id': 'x', 'image_url': 'c.jpg', 'has_image': True}])
        self.assertIn('1 image field(s) unreadable, of 1 rows walked', str(caught.exception))

    def test_a_flag_that_disagrees_with_the_address_refuses_the_write(self):
        with self.assertRaises(SystemExit):
            news.check_images([{'id': 'y', 'image_url': 'https://a.b/c.jpg', 'has_image': False}])
        with self.assertRaises(SystemExit):
            news.check_images([{'id': 'z', 'has_image': True}])

    def test_the_guard_is_not_green_on_zero_rows_alone(self):
        # a guard that walks nothing has proved nothing, so the count is part of its answer
        self.assertEqual(news.check_images([]), 0)


if __name__ == '__main__':
    unittest.main()
