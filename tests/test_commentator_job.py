import sys, os, json, tempfile, shutil, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
import commentator_job as c

PAGE = '''<div class="match-info-item"><div class="title">القناة</div>
<div class="content"><a role="button" class="channel_info">بي إن سبورت 5</a></div></div>
<div class="match-info-item"><div class="title">المعلق</div>
<div class="content"><a href="x">محمد بركات</a></div></div>'''


class T(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(c.parse(PAGE), ('بي إن سبورت 5', 'محمد بركات'))

    def test_missing_channel_does_not_borrow_next_item(self):
        h = '<div class="title">القناة</div><div class="title">المعلق</div><div class="content"><a>اسم</a></div>'
        self.assertEqual(c.parse(h), (None, 'اسم'))

    def test_parse_absent(self):
        self.assertEqual(c.parse('<html></html>'), (None, None))

    def test_only_two_fields_and_never_null(self):
        d = tempfile.mkdtemp()
        old = c.ROOT
        c.ROOT = d
        try:
            row = {'match_key': 'k', 'source_url': 'http://x', 'kickoff_utc': '2026-12-05T17:00:00Z', 'status': 'not_started',
                   'score_home': None, 'channel_ar': None, 'commentator_ar': 'قديم'}
            json.dump({'rows': [row]}, open(d + '/match_live.json', 'w'))
            json.dump({'matches': [{'match_key': 'k', 'channel_ar': None, 'commentator_ar': None}]}, open(d + '/match_center.json', 'w'))
            c.main(['--now', '2026-12-05T16:00:00Z'], fetch=lambda u: PAGE, sleep=lambda s: None)
            r = json.load(open(d + '/match_live.json'))['rows'][0]
            self.assertEqual((r['channel_ar'], r['commentator_ar'], r['status']), (None, 'محمد بركات', 'not_started'))
            c.main(['--now', '2026-12-05T16:00:00Z'], fetch=lambda u: '<html></html>', sleep=lambda s: None)
            r = json.load(open(d + '/match_live.json'))['rows'][0]
            self.assertEqual(r['commentator_ar'], 'محمد بركات')
        finally:
            c.ROOT = old
            shutil.rmtree(d)


class ChannelEvidence(unittest.TestCase):
    """Owner 2026-12-09 (parent): the page prints the channel beside the commentator, and this lane dropped it.

    A row with no channel lost what the page said in silence, so the channel coverage number was measured
    against a file the reader had already answered for. These cases pin the three rules: the channel is written
    with its page and read time, a fixture is pre-read once at kickoff -24h when it still has no channel, and no
    fixture is read more than twice.
    """

    def _root(self):
        d = tempfile.mkdtemp()
        os.makedirs(os.path.join(d, 'pipeline'))
        json.dump({'rows': [{'match_key': 'k', 'source_url': 'http://x',
                             'kickoff_utc': '2026-12-10T17:00:00Z', 'status': 'not_started',
                             'channel_ar': None, 'commentator_ar': None}]}, open(d + '/match_live.json', 'w'))
        json.dump({'matches': [{'match_key': 'k', 'channel_ar': None, 'commentator_ar': None,
                                'competition_ar': 'الدوري المصري'}]}, open(d + '/match_center.json', 'w'))
        return d

    def test_the_channel_the_page_printed_is_written_with_its_page_and_time(self):
        d = self._root()
        old = c.ROOT
        c.ROOT = d
        try:
            c.main(['--now', '2026-12-10T16:00:00Z'], fetch=lambda u: PAGE, sleep=lambda s: None)
            ev = json.load(open(d + '/pipeline/channel_evidence.json'))
            row = ev['channels'][0]
            self.assertEqual(row['channel_ar'], 'بي إن سبورت 5')
            self.assertEqual(row['source_url'], 'http://x')
            self.assertTrue(row['read_at_utc'].endswith('Z'))
            self.assertEqual(ev['reads'], {'k': 1})
            # the lane still does not write channel_ar itself
            self.assertIsNone(json.load(open(d + '/match_live.json'))['rows'][0]['channel_ar'])
        finally:
            c.ROOT = old
            shutil.rmtree(d)

    def test_a_fixture_with_no_channel_is_pre_read_once_at_kickoff_minus_24h(self):
        d = self._root()
        old = c.ROOT
        c.ROOT = d
        try:
            # kickoff is 25h away: outside the reading window, inside the pre-read band
            c.main(['--now', '2026-12-09T16:00:00Z'], fetch=lambda u: PAGE, sleep=lambda s: None)
            ev = json.load(open(d + '/pipeline/channel_evidence.json'))
            self.assertEqual(ev['reads'], {'k': 1})
            self.assertEqual(len(ev['channels']), 1)
        finally:
            c.ROOT = old
            shutil.rmtree(d)

    def test_a_fixture_is_never_read_a_third_time(self):
        d = self._root()
        old = c.ROOT
        c.ROOT = d
        try:
            json.dump({'schema': 'channel-evidence/1', 'channels': [], 'reads': {'k': 2}},
                      open(d + '/pipeline/channel_evidence.json', 'w'))
            calls = []
            c.main(['--now', '2026-12-10T16:00:00Z'], fetch=lambda u: calls.append(u) or PAGE, sleep=lambda s: None)
            self.assertEqual(calls, [])
        finally:
            c.ROOT = old
            shutil.rmtree(d)


if __name__ == '__main__':
    unittest.main()
