import shutil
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
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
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
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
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


class CandidateUrls(unittest.TestCase):
    """Owner 2026-12-09 (parent): a fixture nobody read must not look like one that was read and said nothing.

    `source_url` means the row was read from that page, so a page prep resolved and nobody opened is kept as a
    candidate and read from there; a fixture with no page at all is counted in skipped_no_url instead of leaving
    the queue through a silent `continue`.
    """

    def _root(self, live_rows, centre_rows, cands):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        os.makedirs(os.path.join(d, 'pipeline'))
        json.dump({'rows': live_rows}, open(d + '/match_live.json', 'w'))
        json.dump({'matches': centre_rows}, open(d + '/match_center.json', 'w'))
        json.dump({'matches': cands}, open(d + '/pipeline/commentator_urls.json', 'w'))
        return d

    def test_a_live_row_is_read_from_its_candidate_and_source_url_stays_empty(self):
        d = self._root([{'match_key': 'k', 'kickoff_utc': '2026-12-10T17:00:00Z', 'status': 'not_started',
                         'channel_ar': None, 'commentator_ar': None}],
                       [{'match_key': 'k', 'kickoff_utc': '2026-12-10T17:00:00Z', 'commentator_ar': None}],
                       {'k': {'best': 'http://ys/match/1', 'resolved_at_utc': '2026-12-09T00:00:00Z'}})
        old, seen = c.ROOT, []
        c.ROOT = d
        try:
            c.main(['--now', '2026-12-09T16:00:00Z'], fetch=lambda u: seen.append(u) or PAGE, sleep=lambda s: None)
            r = json.load(open(d + '/match_live.json'))['rows'][0]
            self.assertEqual(seen, ['http://ys/match/1'])
            self.assertNotIn('source_url', r, 'a candidate read must not claim the row was read from that page')
            self.assertEqual(r['commentator_ar'], 'محمد بركات')
            ev = json.load(open(d + '/pipeline/channel_evidence.json'))
            self.assertEqual(ev['channels'][0]['source_url'], 'http://ys/match/1')
        finally:
            c.ROOT = old
            shutil.rmtree(d)

    def test_a_followed_fixture_the_live_file_does_not_carry_is_read(self):
        d = self._root([], [{'match_key': 'c1', 'followed': True, 'status': 'not_started',
                             'kickoff_utc': '2026-12-10T17:00:00Z', 'commentator_ar': None}],
                       {'c1': {'best': 'http://ys/match/2', 'resolved_at_utc': '2026-12-09T00:00:00Z'}})
        old, seen = c.ROOT, []
        c.ROOT = d
        try:
            c.main(['--now', '2026-12-09T16:00:00Z'], fetch=lambda u: seen.append(u) or PAGE, sleep=lambda s: None)
            self.assertEqual(seen, ['http://ys/match/2'])
            self.assertEqual(json.load(open(d + '/match_center.json'))['matches'][0]['commentator_ar'],
                             'محمد بركات')
        finally:
            c.ROOT = old
            shutil.rmtree(d)

    def test_a_fixture_with_no_page_at_all_is_counted_not_dropped(self):
        d = self._root([{'match_key': 'z', 'kickoff_utc': '2026-12-10T17:00:00Z', 'status': 'not_started',
                         'commentator_ar': None}],
                       [{'match_key': 'z2', 'followed': True, 'status': 'not_started',
                         'kickoff_utc': '2026-12-10T18:00:00Z', 'commentator_ar': None}],
                       {})
        old, seen = c.ROOT, []
        c.ROOT = d
        try:
            c.main(['--now', '2026-12-09T16:00:00Z'], fetch=lambda u: seen.append(u) or PAGE, sleep=lambda s: None)
            self.assertEqual(seen, [], 'nothing was fetched, and the run still says why')
            ev = json.load(open(d + '/pipeline/channel_evidence.json'))
            self.assertEqual(ev['skipped_no_url']['total'], 2)
            self.assertEqual(ev['skipped_no_url']['days'], {'2026-12-10': 2})
        finally:
            c.ROOT = old
            shutil.rmtree(d)


class NoKickoffStillGetsRead(unittest.TestCase):
    """Owner 2026-12-09 (parent): «ميعاد مجهول مش بيأجّل القراية، بيمنعها».

    A followed fixture whose kickoff nobody announced carried no window, so the lane never opened its page and a
    published commentator stayed missing while the row looked like it was waiting its turn. It is now read on its
    own date and the day before, from the date the row carries, and the read is recorded like any other.
    """

    def _root(self, kickoff, day):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        os.makedirs(os.path.join(d, 'pipeline'))
        json.dump({'rows': []}, open(d + '/match_live.json', 'w'))
        json.dump({'matches': [{'match_key': '%s|NA|ys:101752|ys:101745' % day, 'date': day,
                                'kickoff_utc': kickoff, 'status': 'not_started', 'followed': True,
                                'channel_ar': None, 'commentator_ar': None,
                                'source_url': 'http://x', 'competition_ar': 'الدوري المصري'}]},
                  open(d + '/match_center.json', 'w'))
        return d

    def _run(self, kickoff, day, now):
        d = self._root(kickoff, day)
        old = c.ROOT
        c.ROOT = d
        seen = []
        try:
            c.main(['--now', now], fetch=lambda u: (seen.append(u), PAGE)[1], sleep=lambda s: None)
            return json.load(open(d + '/match_center.json'))['matches'][0], seen
        finally:
            c.ROOT = old
            shutil.rmtree(d)

    def test_a_fixture_with_no_kickoff_is_read_on_its_own_date(self):
        row, seen = self._run(None, '2026-12-10', '2026-12-10T09:00:00Z')
        self.assertEqual(seen, ['http://x'])
        self.assertEqual(row.get('commentator_ar'), 'محمد بركات')
        self.assertTrue(row.get('commentator_read_at_utc'), 'the attempt is recorded, not assumed')

    def test_it_is_read_the_day_before_as_well(self):
        row, seen = self._run(None, '2026-12-10', '2026-12-09T09:00:00Z')
        self.assertEqual(seen, ['http://x'])

    def test_a_fixture_with_no_kickoff_far_away_is_not_read(self):
        row, seen = self._run(None, '2026-12-20', '2026-12-09T09:00:00Z')
        self.assertEqual(seen, [])
