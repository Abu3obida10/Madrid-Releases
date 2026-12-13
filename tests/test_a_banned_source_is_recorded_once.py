"""The page a value came from is recorded once, and the marker is never recorded as the page.

Owner 2026-12-11: `match_center.json` at `1065a0c5e` lost the page on 582 rows in one commit - `value_source_banned_was`
went from `https://www.fotmob.com/...` to `not_permitted_source` - so the field that exists to answer "which page?"
answers with the marker on 579 rows and with a URL on three. One recorder, used by the write path, the details feed and
the stats build, keeps the first page and refuses the marker.
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import publish_guard  # noqa: E402

URL = 'https://www.fotmob.com/match/1000022864'


def _ref_path(url):
    """The path with the host cut off: what the record keeps instead of the url."""
    return '/' + url.split('://', 1)[1].split('/', 1)[1]


class BannedSourceRecordedOnce(unittest.TestCase):
    # Owner 2026-12-13 (parent): the shipped policy has no banned host. The mechanism is tested here with a host
    # armed for the length of the test, so the scrub and the assert stay exercised and the day a host has to be
    # refused again is not the day this code is first run.
    def setUp(self):
        import publish_guard as _pg
        self._shipped_hosts = _pg.BANNED_HOSTS
        _pg.BANNED_HOSTS = ('fotmob.com',)

    def tearDown(self):
        import publish_guard as _pg
        _pg.BANNED_HOSTS = self._shipped_hosts

    def test_the_page_is_recorded_with_its_host(self):
        node = {'source_url': URL}
        self.assertEqual(publish_guard.record_banned_source(node, URL), URL)
        # Owner 2026-12-13 (parent): the record may not carry the reference. It says what was refused, and the
        # host is cut off so nothing in a published file can load the page.
        rec = node['value_source_banned_was']
        self.assertIs(True, rec['host_removed'])
        self.assertEqual('banned_domain', rec['reason'])
        self.assertEqual(rec['was'], _ref_path(URL))
        self.assertNotIn('fotmob.com', json.dumps(rec))
        self.assertEqual(node['value_source_banned_host'], 'www.fotmob.com')

    def test_a_second_pass_does_not_replace_the_page_with_the_marker(self):
        node = {'value_source_banned_was': URL, 'value_source_banned_host': 'www.fotmob.com',
                'source_url': publish_guard.NOT_PERMITTED_SOURCE}
        self.assertIsNone(publish_guard.record_banned_source(node, publish_guard.NOT_PERMITTED_SOURCE))
        self.assertEqual(node['value_source_banned_was'], URL)

    def test_a_second_pass_does_not_replace_one_page_with_another(self):
        node = {'value_source_banned_was': URL}
        publish_guard.record_banned_source(node, 'https://www.fotmob.com/match/6050016')
        self.assertEqual(node['value_source_banned_was'], URL)

    def test_the_marker_alone_is_not_evidence(self):
        node = {'source_url': publish_guard.NOT_PERMITTED_SOURCE}
        self.assertIsNone(publish_guard.record_banned_source(node, publish_guard.NOT_PERMITTED_SOURCE))
        self.assertNotIn('value_source_banned_was', node)

    def test_the_scrub_still_replaces_the_reference(self):
        doc = {'a': {'source_url': URL}}
        hits = publish_guard.scrub_provenance_banned_sources(doc)
        self.assertEqual(len(hits), 1)
        self.assertEqual(doc['a']['source_url'], publish_guard.NOT_PERMITTED_SOURCE)
        self.assertEqual(doc['a']['value_source_banned_was']['was'], _ref_path(URL))

    def test_a_document_scrubbed_twice_keeps_the_page(self):
        doc = {'a': {'source_url': URL}}
        publish_guard.scrub_provenance_banned_sources(doc)
        publish_guard.scrub_provenance_banned_sources(doc)
        self.assertEqual(doc['a']['value_source_banned_was']['was'], _ref_path(URL))


if __name__ == '__main__':
    unittest.main()
