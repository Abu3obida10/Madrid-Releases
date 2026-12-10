"""The ticker's other lane: what build_live_news.py must do when a source fails or a post arrives twice.

The lane has no tests, so the only thing between a broken merge and the published file was the run itself. These
pin the behaviours the file's own comments claim, and each one is written so it fails when the behaviour breaks:
a dead source cannot empty the ticker, a post that arrives from two places is one row, and the fresh copy of a row
carries the classification that was just decided rather than the one it was published with.
"""
import datetime as dt
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import build_live_news as B


def when(hours_ago):
    t = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours_ago)
    return t.strftime('%Y-%m-%dT%H:%M:%S')


def item(link, hours_ago=1, text=None, channel='ch1', **kw):
    row = {'link': link, 'post_time_utc': when(hours_ago), 'channel': channel,
           'text': text if text is not None else 'a line of news long enough to publish ' + link}
    row.update(kw)
    return row


class Lane(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.tmp, 'data'), exist_ok=True)
        self.cfg({'live_route': 'https://route.invalid/live', 'telegram': [], 'rss': [], 'include_world': True})
        self.saved = (B.live_route, B.telegram, B.rss, list(sys.argv))

    def tearDown(self):
        B.live_route, B.telegram, B.rss = self.saved[0], self.saved[1], self.saved[2]
        sys.argv = self.saved[3]

    def cfg(self, doc):
        with open(os.path.join(self.tmp, 'data', 'news_sources.json'), 'w', encoding='utf-8') as f:
            json.dump(doc, f)

    def put_published(self, items, **extra):
        doc = {'schema': 1, 'generated_utc': '2026-12-10T00:00:00Z', 'items': items}
        doc.update(extra)
        with open(os.path.join(self.tmp, 'live_news.json'), 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False)
        return doc

    def published(self):
        with open(os.path.join(self.tmp, 'live_news.json'), encoding='utf-8') as f:
            return json.load(f)

    def published_bytes(self):
        with open(os.path.join(self.tmp, 'live_news.json'), 'rb') as f:
            return f.read()

    def run_lane(self):
        sys.argv = ['build_live_news.py', '--root', self.tmp]
        return B.main()

    def sources(self, route=None, telegram=None, rss=None):
        def raise_it(*a, **k):
            raise OSError('the source did not answer')
        B.live_route = route if route is not None else raise_it
        B.telegram = telegram if telegram is not None else raise_it
        B.rss = rss if rss is not None else raise_it


class NothingToLose(Lane):
    def test_every_source_failing_leaves_the_published_file_exactly_as_it_was(self):
        """A total outage is not a reason to empty the ticker, and not a reason to touch the file."""
        self.put_published([item('https://t.me/a/1'), item('https://t.me/a/2')])
        before = self.published_bytes()
        self.sources()
        self.assertEqual(self.run_lane(), 0)
        self.assertEqual(self.published_bytes(), before)

    def test_one_dead_source_does_not_drop_what_the_others_published(self):
        self.put_published([item('https://t.me/a/1')])
        self.sources(route=lambda url: [item('https://t.me/b/9')])
        self.assertEqual(self.run_lane(), 0)
        links = sorted(i['link'] for i in self.published()['items'])
        self.assertEqual(links, ['https://t.me/a/1', 'https://t.me/b/9'])

    def test_nothing_anywhere_writes_nothing(self):
        self.sources()
        self.assertEqual(self.run_lane(), 0)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, 'live_news.json')))


class OnePostIsOneRow(Lane):
    def test_the_same_post_from_the_route_and_from_telegram_is_one_row(self):
        """The route and this lane's own fetch name the same post differently; the link is its identity."""
        self.put_published([])
        self.sources(route=lambda url: [item('https://t.me/ch/7', id='ch/7', kind='announcement')],
                     telegram=lambda src: [item('https://t.me/ch/7', id='tg:ch:ch/7')])
        self.cfg({'live_route': 'https://route.invalid/live',
                  'telegram': [{'user': 'ch', 'kind': 'sport'}], 'rss': [], 'include_world': True})
        self.assertEqual(self.run_lane(), 0)
        rows = self.published()['items']
        self.assertEqual(len(rows), 1, rows)
        self.assertEqual(rows[0]['kind'], 'announcement')

    def test_the_fresh_copy_carries_the_classification_just_decided(self):
        """An already published row keeps its fields, but the fresh copy of the same post replaces it."""
        self.put_published([item('https://t.me/ch/8', id='ch/8', kind='other', section='sport')])
        self.sources(route=lambda url: [item('https://t.me/ch/8', id='ch/8', kind='transfer')])
        self.assertEqual(self.run_lane(), 0)
        rows = self.published()['items']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['kind'], 'transfer')

    def test_a_post_older_than_the_keep_window_is_dropped(self):
        self.put_published([item('https://t.me/ch/1', hours_ago=B.KEEP_HOURS + 2),
                            item('https://t.me/ch/2', hours_ago=1)])
        self.sources(route=lambda url: [item('https://t.me/ch/3', hours_ago=0.5)])
        self.assertEqual(self.run_lane(), 0)
        self.assertEqual(sorted(i['link'] for i in self.published()['items']),
                         ['https://t.me/ch/2', 'https://t.me/ch/3'])


class OneChannelDoesNotFillIt(Lane):
    def test_a_chatty_channel_is_capped(self):
        self.put_published([])
        self.sources(route=lambda url: [item('https://t.me/loud/%d' % n, hours_ago=n / 60.0, channel='loud')
                                        for n in range(12)])
        self.assertEqual(self.run_lane(), 0)
        self.assertEqual(len(self.published()['items']), B.PER_CHANNEL['sport'])

    def test_a_line_too_short_to_be_news_is_dropped(self):
        self.put_published([])
        self.sources(route=lambda url: [item('https://t.me/ch/short', text='ok'),
                                        item('https://t.me/ch/long')])
        self.assertEqual(self.run_lane(), 0)
        self.assertEqual([i['link'] for i in self.published()['items']], ['https://t.me/ch/long'])


if __name__ == '__main__':
    unittest.main()
