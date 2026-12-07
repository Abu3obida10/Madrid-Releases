import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import build_news_queue_en as Q  # noqa: E402

NOW = Q.dt.datetime(2026, 12, 7, 12, 0, tzinfo=Q.dt.timezone.utc)


def feed(*rows):
    items = ''.join(
        '<item><title>%s</title><link>%s</link><pubDate>%s</pubDate></item>' % (title, link, when)
        for title, link, when in rows)
    return ('<?xml version="1.0"?><rss version="2.0"><channel><title>t</title>%s</channel></rss>' % items).encode('utf-8')


def fetch_from(feeds):
    return lambda url: feeds[url]


class QueueTests(unittest.TestCase):
    def test_his_football_is_kept_and_other_sports_are_not(self):
        feeds = {'a': feed(
            ('Arsenal set the pace after north London derby win', 'https://x/1', 'Sun, 07 Dec 2026 10:00:00 GMT'),
            ('Vikings link-up ignites as NFL quarterback returns', 'https://x/2', 'Sun, 07 Dec 2026 10:00:00 GMT'),
            ('Fury and Joshua agree terms for heavyweight fight', 'https://x/3', 'Sun, 07 Dec 2026 10:00:00 GMT'),
            ('St. Louis continues dream run, beats Dallas to reach conference final', 'https://x/4',
             'Sun, 07 Dec 2026 10:00:00 GMT'),
        )}
        items, meta = Q.collect((('a', 'Feed A', 'a'),), NOW, fetch_from(feeds))
        self.assertEqual([i['title_en'] for i in items],
                         ['Arsenal set the pace after north London derby win'])
        self.assertEqual(meta['counts']['his_football'], 1)

    def test_one_story_from_two_outlets_is_one_row(self):
        feeds = {
            'a': feed(('Real Madrid agree terms with Vinicius over new contract', 'https://x/1',
                       'Sun, 07 Dec 2026 10:00:00 GMT')),
            'b': feed(('Real Madrid agree terms with Vinicius over new contract', 'https://y/1',
                       'Sun, 07 Dec 2026 10:05:00 GMT')),
        }
        items, meta = Q.collect((('a', 'Feed A', 'a'), ('b', 'Feed B', 'b')), NOW, fetch_from(feeds))
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['also_in'], ['Feed B'])
        self.assertEqual(meta['counts']['duplicates'], 1)

    def test_an_old_item_is_dropped(self):
        feeds = {'a': feed(
            ('Real Madrid win the Champions League final', 'https://x/1', 'Thu, 04 Dec 2026 10:00:00 GMT'),
            ('Real Madrid sign a defender from La Liga rivals', 'https://x/2', 'Sun, 07 Dec 2026 11:00:00 GMT'),
        )}
        items, _ = Q.collect((('a', 'Feed A', 'a'),), NOW, fetch_from(feeds))
        self.assertEqual(len(items), 1)
        self.assertIn('defender', items[0]['title_en'])

    def test_every_item_is_marked_for_translation_and_carries_its_origin(self):
        feeds = {'a': feed(('Bellingham injury update ahead of the final', 'https://x/9',
                            'Sun, 07 Dec 2026 09:00:00 GMT'))}
        items, _ = Q.collect((('a', 'Feed A', 'a'),), NOW, fetch_from(feeds))
        it = items[0]
        self.assertEqual(it['needs'], 'translation')
        self.assertEqual(it['url'], 'https://x/9')
        self.assertEqual(it['source'], 'a')
        self.assertEqual(it['source_name'], 'Feed A')
        self.assertTrue(it['published_at'].endswith('Z'))

    def test_a_dead_feed_does_not_stop_the_queue(self):
        def fetch(url):
            if url == 'dead':
                raise OSError('boom')
            return feed(('Arsenal confirm a new signing from La Liga', 'https://x/1',
                         'Sun, 07 Dec 2026 11:00:00 GMT'))
        items, meta = Q.collect((('dead', 'Dead', 'dead'), ('a', 'Feed A', 'a')), NOW, fetch)
        self.assertEqual(len(items), 1)
        self.assertFalse(meta['per_feed']['dead']['ok'])
        self.assertTrue(meta['per_feed']['a']['ok'])

    def test_an_html_entity_in_a_title_is_decoded(self):
        feeds = {'a': feed(('Arsenal&#8217;s midfield rebuild continues in La Liga', 'https://x/1',
                            'Sun, 07 Dec 2026 11:00:00 GMT'))}
        items, _ = Q.collect((('a', 'Feed A', 'a'),), NOW, fetch_from(feeds))
        self.assertNotIn('&#8217;', items[0]['title_en'])

    def test_the_queue_is_never_the_served_file(self):
        self.assertTrue(Q.OUT.endswith(os.path.join('pipeline', 'news_queue_en.json')))
        self.assertNotIn('news.json', Q.OUT)

    def test_the_note_states_the_cross_language_limit(self):
        # the honest qualifier is part of the file, not a line in a report nobody keeps
        src = open(Q.__file__, encoding='utf-8').read()
        self.assertIn('English against English', src)
        self.assertIn('never lower', src)


if __name__ == '__main__':
    unittest.main()
