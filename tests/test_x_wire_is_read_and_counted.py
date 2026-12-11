"""The fifteen X profiles come back through the worker, and the counters say which round read what.

2026-12-11 (parent): the probe answered 200 from the worker's egress and 403 from the build runner, so the read moves
to the worker and the build reads its file. What that must not become is a wire that answers an empty file and a strip
that calls it "no news": the pages file is written only when a round read something, and the counters file is written
every round, so a refused round is `x_accounts_read 0, x_accounts_refused 15` with a time on it - a number, not a
zero, and never the fifteen counted as accounts that posted nothing.

The page itself is not re-read here. It goes to `parse_x_profile`, which is the function the direct read fed, so these
tests check the wire and the counters and let that one parser answer for both roads.
"""
import datetime as dt
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import build_news_ticker as B  # noqa: E402

NOW = dt.datetime(2026, 12, 11, 16, 0, tzinfo=dt.timezone.utc)
HANDLE = 'Fotball_Today'
WIRE = 'https://wire.test/x_wire.json'
STATUS = 'https://wire.test/x_wire_status.json'
# the shape parse_x_profile splits on, taken from a real page fetched 2026-12-11 15:52Z: the timestamp in
# milliseconds followed by the post's own text, inside the profile's JSON
PAGE = ('<html><body>{"created_at_ms\\":1780000000000,"full_text\\":\\"خبر تجريبي عن مباراة اليوم\\",'
        '"id_str\\":\\"123456789012345678\\"}</body></html>')


class FakeOpen:
    """A wire, served without a network: one body per url, or an exception to raise."""

    def __init__(self, bodies):
        self.bodies = bodies
        self.calls = []

    def __call__(self, req, timeout=None):
        url = getattr(req, 'full_url', str(req))
        self.calls.append(url)
        # longest key first: the status url carries the pages url's name inside it
        for key, body in sorted(self.bodies.items(), key=lambda kv: -len(kv[0])):
            if key in url:
                if isinstance(body, Exception):
                    raise body
                return _Resp(json.dumps(body, ensure_ascii=False))
        raise AssertionError('no wire for %s' % url)


class _Resp:
    def __init__(self, text):
        self.text = text

    def read(self):
        return self.text.encode('utf-8')


def stamp(minutes_ago):
    return (NOW - dt.timedelta(minutes=minutes_ago)).strftime('%Y-%m-%dT%H:%M:%SZ')


class TheXWireIsReadAndCounted(unittest.TestCase):

    def test_a_wire_page_is_read_by_the_same_parser(self):
        wire = {'written_at': stamp(3), 'accounts_read': 1, 'accounts_refused': 0,
                'accounts': {HANDLE: {'status': 200, 'bytes': len(PAGE), 'posts': 1, 'html': PAGE}}}
        status = {'written_at': stamp(3), 'accounts_read': 1, 'accounts_refused': 0, 'refused': {}}
        pages, st = B.read_x_wire(NOW, url=WIRE, status_url=STATUS, opener=FakeOpen({WIRE: wire, STATUS: status}))
        self.assertEqual(list(pages), [HANDLE])
        self.assertEqual(st['accounts_read'], 1)
        self.assertEqual(st['accounts_refused'], 0)
        # the same parser the direct read used: a wire page that parses to nothing would be a read the strip cannot
        # use, whatever the counters say
        rows = B.parse_x_profile(pages[HANDLE])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][1], 'خبر تجريبي عن مباراة اليوم')
        self.assertEqual(rows[0][0], '2026-05-28T20:26:40Z')

    def test_a_stale_wire_is_not_a_read(self):
        # the pages file is only rewritten on a good round, so it can be hours old while the counters are fresh.
        # Returning it as pages would publish the accounts as read on a build that read nothing.
        wire = {'written_at': stamp(90), 'accounts_read': 15, 'accounts_refused': 0,
                'accounts': {HANDLE: {'status': 200, 'posts': 1, 'html': PAGE}}}
        pages, st = B.read_x_wire(NOW, url=WIRE, status_url=STATUS,
                                  opener=FakeOpen({WIRE: wire, STATUS: {'written_at': stamp(2),
                                                                        'accounts_read': 0,
                                                                        'accounts_refused': 15,
                                                                        'refused': {HANDLE: {'status': 403}}}}))
        self.assertEqual(pages, {})
        self.assertGreater(st['age_min'], B.X_WIRE_MAX_AGE_MINUTES)
        # and the counters are the refused round, not the fifteen the old file still lists
        self.assertEqual(st['accounts_read'], 0)
        self.assertEqual(st['accounts_refused'], 15)
        self.assertEqual(st['counters_at'], stamp(2))

    def test_a_refused_round_is_a_number_with_a_time(self):
        pages, st = B.read_x_wire(NOW, url=WIRE, status_url=STATUS,
                                  opener=FakeOpen({WIRE: Exception(OSError('404 not_written_yet')),
                                                   STATUS: {'written_at': stamp(1), 'accounts_read': 0,
                                                            'accounts_refused': 15,
                                                            'refused': {HANDLE: {'status': 403,
                                                                                 'error': 'HTTP 403'}}}}))
        self.assertEqual(pages, {})
        self.assertEqual(st['accounts_read'], 0)
        self.assertEqual(st['accounts_refused'], 15)
        self.assertEqual(st['refused'][HANDLE]['status'], 403)
        self.assertEqual(st['counters_at'], stamp(1))

    def test_a_wire_that_cannot_be_read_is_reported_not_raised(self):
        pages, st = B.read_x_wire(NOW, url=WIRE, status_url=STATUS,
                                  opener=FakeOpen({WIRE: OSError('connection refused'),
                                                   STATUS: OSError('connection refused')}))
        self.assertEqual(pages, {})
        self.assertIn('OSError', st['error'])

    def test_a_wire_that_was_never_written_counts_the_build_s_own_refusals(self):
        # the state before the deploy, and after any round where the worker could not run: fifteen accounts the
        # runner refused, not fifteen accounts that posted nothing and not a zero
        st = B.x_wire_counters({'error': 'HTTPError: HTTP Error 404: Not Found'}, 0, ['x:%s' % h for h in B.X_HANDLES],
                               NOW)
        self.assertEqual(st['accounts_read'], 0)
        self.assertEqual(st['accounts_refused'], 15)
        self.assertEqual(st['counters_at'], stamp(0))
        self.assertEqual(st['counted_by'], 'build')

    def test_a_worker_round_wins_over_the_build_s_own_count(self):
        st = B.x_wire_counters({'counters_at': stamp(2), 'accounts_read': 12, 'accounts_refused': 3}, 0, [], NOW)
        self.assertEqual(st['accounts_read'], 12)
        self.assertEqual(st['accounts_refused'], 3)
        self.assertEqual(st['counted_by'], 'worker')

    def test_the_counters_reach_the_served_block(self):
        block = B.source_health_block(NOW, {}, {}, [], {}, {}, {}, prev_health={}, x_cache={},
                                      x_wire={'accounts_read': 0, 'accounts_refused': 15,
                                              'counters_at': stamp(1), 'age_min': 1})
        self.assertEqual(block['x_wire']['accounts_read'], 0)
        self.assertEqual(block['x_wire']['accounts_refused'], 15)
        self.assertEqual(block['x_wire']['counters_at'], stamp(1))


if __name__ == '__main__':
    unittest.main()
