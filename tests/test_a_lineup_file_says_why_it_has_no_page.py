"""A lineup file with no `source_url` states the reason; it is never given a page nobody recorded.

Owner 2026-12-15 (parent 18:36 Cairo): 61 of the 473 indexed files carry `source_url: null`. Deriving
`https://www.fotmob.com/match/<fotmob_match_id>` would assert a page the read did not open, so the file carries
`source_url_absent` with the reason instead. The id proves the fixture, not the page the XI came from.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import mark_lineup_source_url_absent as m  # noqa: E402


def _write(d, doc):
    path = os.path.join(d, 'lineup.json')
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(doc, fh, ensure_ascii=False)
    return path


class ALinkBuiltFromAnIdIsNotAPage(unittest.TestCase):
    """Owner 2026-12-16 (parent 14:12 Cairo): a link built out of `fotmob_match_id` reads exactly like a recorded one.

    Measured on the tree: 20 files carried `https://www.fotmob.com/match/<id>` with the id identical to their own
    `fotmob_match_id`, while the sheet itself said it came from `optaSdapi` or `enetpulse` - a link naming a host that
    did not produce the file. A recorded page can carry a slug, a query string or another host; the bare template with
    the file's own id is the one shape that cannot be a record.
    """

    def setUp(self):
        import shutil
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)

    def test_the_bare_template_with_the_files_own_id_is_stripped_and_explained(self):
        path = _write(self.d, {'fotmob_match_id': '5996782', 'lineup_source': 'optaSdapi',
                               'source_url': 'https://www.fotmob.com/match/5996782'})
        self.assertEqual(m.mark(path, write=True), 'built')
        doc = json.load(open(path))
        self.assertNotIn('source_url', doc)
        self.assertIn('built from the fotmob match id', doc['source_url_absent'])
        self.assertIn('optaSdapi', doc['source_url_absent'])

    def test_a_recorded_page_is_left_alone(self):
        for url in ('https://www.fotmob.com/match/5996782?tab=lineups',
                    'https://webws.365scores.com/web/game/?gameId=4906035',
                    'https://www.fotmob.com/match/9999999'):
            path = _write(self.d, {'fotmob_match_id': '5996782', 'source_url': url})
            self.assertEqual(m.mark(path, write=True), 'absent', url)
            self.assertEqual(json.load(open(path))['source_url'], url)


class AFileWithoutAPageSaysSo(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def test_a_file_with_a_page_is_never_touched(self):
        path = _write(self.d, {'source_url': 'https://example.invalid/match/1', 'fotmob_match_id': 9})
        self.assertEqual(m.mark(path, write=True), 'absent')
        doc = json.load(open(path, encoding='utf-8'))
        self.assertEqual(doc['source_url'], 'https://example.invalid/match/1')
        self.assertNotIn(m.FIELD, doc)

    def test_a_file_without_a_page_carries_the_reason_and_no_invented_url(self):
        path = _write(self.d, {'source_url': None, 'fotmob_match_id': 9, 'lineup_source': 'source_unknown'})
        self.assertEqual(m.mark(path, write=True), 'marked')
        doc = json.load(open(path, encoding='utf-8'))
        self.assertEqual(doc[m.FIELD], m.REASON)
        self.assertIsNone(doc['source_url'])
        self.assertNotIn('http', json.dumps(doc))

    def test_marking_twice_writes_nothing_new(self):
        path = _write(self.d, {'source_url': None})
        self.assertEqual(m.mark(path, write=True), 'marked')
        self.assertEqual(m.mark(path, write=True), 'already')


if __name__ == '__main__':
    unittest.main()
