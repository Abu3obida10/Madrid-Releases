"""`match_h2h.json` cannot publish the marker of a rule that no longer exists, and says what each source_url is.

Owner 2026-12-18 (parent 07:52 Cairo): `match_h2h.json` was the only published document whose builder never called
`strip_banned_residue.strip` - the centre, the detail shards and the stats file all do - so a marker arriving on a
page file would have ridden along on the row and been published. And 67 of the 462 served rows carried
`source_url: ""` with nothing on the file saying whether that means "no page was named" or "a page was removed by a
rule".

The rule pinned here, on the bytes this builder writes and not on the shape of its source:
  * a row that arrives with `value_source_banned_host` / `value_source_banned_was` / `banned_domain` leaves without
    them, because `publish_guard.BANNED_HOSTS` is empty and the marker describes a cancelled decision;
  * `not_permitted_source` is never published as a value - it is the old ban's word for a URL that was lost at the
    source, and the row says `absent_no_page_named` instead;
  * every row says which of the two its `source_url` is, and the counts block says how many of each.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_match_h2h as h2h  # noqa: E402
import publish_guard  # noqa: E402

GUARD = os.path.join(ROOT, 'scripts', 'guard_no_marker_for_a_rule_that_is_gone.py')
MARKERS = ('value_source_banned_host', 'value_source_banned_was', 'banned_domain')


def a_doc():
    return {'schema': 1, 'counts': {'fixtures': 3}, 'fixtures': [
        {'match_key': 'k1', 'state': 'ok', 'source_url': publish_guard.NOT_PERMITTED_SOURCE,
         'value_source_banned_host': 'www.fotmob.com',
         'value_source_banned_was': publish_guard.NOT_PERMITTED_SOURCE},
        {'match_key': 'k2', 'state': 'ok', 'source_url': 'https://www.fotmob.com/match/2',
         'value_source_banned_host': 'www.fotmob.com'},
        {'match_key': 'k3', 'state': 'ok', 'source_url': ''},
    ]}


def write_it(doc):
    """Write through the builder's own writer, into a directory that is not the tree."""
    with tempfile.TemporaryDirectory() as tmp:
        old = h2h.ROOT
        h2h.ROOT = tmp
        try:
            h2h.save(doc)
            with open(os.path.join(tmp, h2h.OUT), encoding='utf-8') as handle:
                return json.load(handle)
        finally:
            h2h.ROOT = old


def markers_in(doc):
    out = []

    def walk(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if key in MARKERS:
                    out.append(key)
                if isinstance(value, str) and value == publish_guard.NOT_PERMITTED_SOURCE:
                    out.append(publish_guard.NOT_PERMITTED_SOURCE + ' as a value')
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(doc)
    return out


class H2HPublishesNoMarkerForAGoneRule(unittest.TestCase):
    def test_the_written_file_carries_no_marker(self):
        self.assertEqual((), publish_guard.BANNED_HOSTS)
        written = write_it(a_doc())
        self.assertEqual([], markers_in(written))

    def test_a_placeholder_is_never_published_as_a_word(self):
        written = write_it(a_doc())
        first = written['fixtures'][0]
        self.assertEqual('', first['source_url'])
        self.assertEqual(h2h.SOURCE_URL_ABSENT, first['source_url_state'])

    def test_every_row_says_which_source_url_it_has(self):
        written = write_it(a_doc())
        states = [v['source_url_state'] for v in written['fixtures']]
        self.assertEqual([h2h.SOURCE_URL_ABSENT, h2h.SOURCE_URL_NAMED, h2h.SOURCE_URL_ABSENT], states)
        self.assertEqual({'named': 1, 'absent_no_page_named': 2, 'placeholder_cleared': 1},
                         written['counts']['source_url'])

    def test_the_names_only_pass_does_not_stamp_a_read(self):
        doc = a_doc()
        with tempfile.TemporaryDirectory() as tmp:
            old = h2h.ROOT
            h2h.ROOT = tmp
            try:
                h2h.save(doc, stamp=False)
                with open(os.path.join(tmp, h2h.OUT), encoding='utf-8') as handle:
                    written = json.load(handle)
            finally:
                h2h.ROOT = old
        self.assertNotIn('generated_utc', written)


class TheWriterIsDeterministic(unittest.TestCase):
    """Two writes from the same document differ only in the clocks.

    Owner 2026-12-18 (parent 08:54 Cairo): «بنيت الملف مرتين من نفس المدخلات وقارنت البايتات؟» Measured on the real
    builder, twice, same inputs and the same page cache: the bytes differ, and the only differences are the three
    write stamps (`generated_utc`, `updated_at`, `names_applied_at`) and `read_at_utc` on the 19 fixtures whose page
    file was re-read in between. With those four clocks dropped the body is byte-identical. This pins that: a
    comparison of two builds has to drop them, and this is the list it drops.
    """

    CLOCKS = ('generated_utc', 'updated_at', 'names_applied_at', 'read_at_utc')

    def body(self, doc):
        def norm(node):
            if isinstance(node, dict):
                return {k: norm(v) for k, v in node.items() if k not in self.CLOCKS}
            if isinstance(node, list):
                return [norm(v) for v in node]
            return node
        return json.dumps(norm(doc), ensure_ascii=False, sort_keys=True)

    def test_two_writes_of_the_same_document_have_the_same_body(self):
        first = write_it(a_doc())
        second = write_it(a_doc())
        self.assertEqual(self.body(first), self.body(second),
                         'the writer is not deterministic: two builds of the same document differ beyond the clocks')


class TheGuardIsRedOnAMarker(unittest.TestCase):
    def run_guard(self, doc):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'match_h2h.json')
            with open(path, 'w', encoding='utf-8') as handle:
                json.dump(doc, handle)
            return subprocess.run([sys.executable, GUARD, path], capture_output=True, text=True)

    def test_a_marker_makes_it_red_and_names_the_row(self):
        doc = {'fixtures': [{'match_key': '2026-12-20|14:00|ys:1|ys:2',
                             'source_url': 'https://www.fotmob.com/match/2',
                             'value_source_banned_host': 'www.fotmob.com'}]}
        done = self.run_guard(doc)
        self.assertEqual(1, done.returncode, done.stdout + done.stderr)
        self.assertIn('2026-12-20|14:00|ys:1|ys:2', done.stdout)
        self.assertIn('value_source_banned_host', done.stdout)

    def test_a_placeholder_value_makes_it_red(self):
        doc = {'fixtures': [{'match_key': 'k1', 'source_url': publish_guard.NOT_PERMITTED_SOURCE}]}
        done = self.run_guard(doc)
        self.assertEqual(1, done.returncode, done.stdout + done.stderr)

    def test_the_file_this_builder_writes_is_green(self):
        done = self.run_guard(write_it(a_doc()))
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)

    def test_a_file_that_cannot_be_read_is_not_a_pass(self):
        done = subprocess.run([sys.executable, GUARD, os.path.join(ROOT, 'no-such-file.json')],
                              capture_output=True, text=True)
        self.assertEqual(1, done.returncode)
        self.assertIn('not a pass', done.stdout.lower())


if __name__ == '__main__':
    unittest.main()
