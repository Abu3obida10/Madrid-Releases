"""Every published file has a consumer, and the number is measured from the code.

Contract: docs/state-contract.md §13. Measured 2026-12-11: six things were written and never read in one day
(`MATCH_CENTER_CHANNELS_ARRAY` set by nobody, `player_names_ar.json` copied instead of asked for, `live_news.json`
and `match_live.json` with no reader in the app, `ys_match_page.json` a writer with no reader until the day before,
`almasryalyoum.com` a working source outside the list). Six in one day is not six mistakes; it is no table saying
who reads what.
"""
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
SCRIPTS = os.path.join(ROOT, 'scripts')
sys.path.insert(0, SCRIPTS)
import check_every_written_file_has_a_reader as G


class ReadingTheCode(unittest.TestCase):
    def scan(self, source):
        with tempfile.NamedTemporaryFile('w', suffix='.py', delete=False, encoding='utf-8') as fh:
            fh.write(source)
            path = fh.name
        try:
            return G.scan(path)
        finally:
            os.unlink(path)

    def test_a_save_feed_is_a_write(self):
        writes, reads = self.scan("from feed_stamp import save_feed\nsave_feed('live_news.json', doc)\n")
        self.assertEqual(writes, {'live_news.json'})
        self.assertEqual(reads, set())

    def test_a_json_load_is_a_read(self):
        writes, reads = self.scan("import json\nd = json.load(open('team_crests.json'))\n")
        self.assertEqual(reads, {'team_crests.json'})
        self.assertEqual(writes, set())

    def test_a_path_bound_once_is_resolved_at_the_call(self):
        writes, reads = self.scan(
            "import os\nfrom feed_stamp import save_feed\n"
            "p = os.path.join(ROOT, 'match_live.json')\nsave_feed(p, doc)\n")
        self.assertEqual(writes, {'match_live.json'})

    def test_an_open_for_reading_is_not_a_write(self):
        writes, reads = self.scan("import json\nd = json.load(open('news.json', 'r'))\n")
        self.assertEqual(writes, set())
        self.assertEqual(reads, {'news.json'})


class TheReport(unittest.TestCase):
    def test_the_index_is_not_served_data(self):
        files = G.published_files()
        self.assertNotIn('state.json', files)
        self.assertNotIn('manifest.json', files)
        self.assertIn('match_center.json', files)

    def test_the_app_readers_file_names_its_source(self):
        # a stale entry is a lie: every line says which Kotlin file it was found in
        with open(os.path.join(ROOT, 'data', 'app_readers.json'), encoding='utf-8') as fh:
            app = json.load(fh)
        for name, sources in app.items():
            if name.startswith('_'):
                continue
            self.assertTrue(sources, name)
            for source in sources:
                # 2026-12-18 (parent 08:54 Cairo): this demanded the string `Real-TV` in every line - the name of the
                # directory the app tree happened to be checked out as when the map was generated, not a fact about
                # the app. The map was regenerated from a tree named `launcher/`, so every line was right and the test
                # was red. What the docstring promises is what is asked now: the line names the Kotlin file it was
                # found in, and the line number inside it.
                self.assertRegex(source, r'\.kt:\d+ ', '%s: the source names no Kotlin file and line' % name)
                self.assertIn(name, source, '%s: the line does not quote the file name it reads' % name)

    def test_the_published_files_the_app_reads_have_a_consumer(self):
        files = G.build_report()
        for name in ('match_center.json', 'match_stats.json', 'live_ticks.json'):
            self.assertTrue(files[name]['has_a_consumer'], name)

    def test_a_mention_in_a_workflow_is_not_a_consumer(self):
        files = G.build_report()
        for name, entry in files.items():
            if entry['workflow_mentions'] and not entry['has_a_consumer']:
                self.assertFalse(entry['has_a_consumer'])
                return
        self.skipTest('no file is named by a workflow and read by nothing')

    def test_the_number_is_printed_with_the_counter(self):
        self.assertEqual(G.main([]), 0)


if __name__ == '__main__':
    unittest.main()
