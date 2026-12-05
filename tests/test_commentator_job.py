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


if __name__ == '__main__':
    unittest.main()
