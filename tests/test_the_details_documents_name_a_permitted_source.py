"""The gate reads the per-match documents for a claim that cites a page the owner forbids.

Owner 2026-12-11 (parent): the centre's write path records the shape and this gate reads it back there, so
`match_center.json: source_banned - 535` was on health.json while the same shape in `match_details/*.json` had no
number against it at all. Measured on the served tree at 2026-12-11T01:31Z: 51,954 references to `www.fotmob.com`
across 1,174 of 1,447 per-match documents. A check that reads one file family and not the other is worse than no
check, because the green number it prints is about a file nobody asked about.

Two counts, and they are different facts:
  * a claim that still names the host is an error - the row was written before the rule, and the fix is the write;
  * an image the app draws is a warning, the same class as a crest hotlinked from a banned host: a screen with no
    photograph is worse than the hotlink.
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
from feed_gate import validate_feeds as V  # noqa: E402

FOTMOB = 'https://www.fotmob.com/match/6580844'
PHOTO = 'https://images.fotmob.com/image_resources/playerimages/664962.png'


def result():
    return {'file': 'match_details/index.json', 'status': 'ok', 'errors': [], 'warnings': [], 'metrics': {}}


def write_doc(tmp, key, doc):
    folder = os.path.join(tmp, 'match_details')
    os.makedirs(folder, exist_ok=True)
    doc = dict(doc, match_key=key, written_at='2026-12-11T01:00:00Z')
    name = key.replace('|', '_').replace(':', '_') + '.json'
    with open(os.path.join(folder, name), 'w', encoding='utf-8') as fh:
        json.dump(doc, fh, ensure_ascii=False)


def codes(res):
    return sorted(e['check'] for e in res['errors']) + sorted(w['check'] for w in res['warnings'])


class TheDetailsDocumentsNameAPermittedSource(unittest.TestCase):
    def test_a_claim_that_still_names_the_host_is_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_doc(tmp, '2026-11-29|01:30|ys:867280|ys:1427963',
                      {'venue': {'provenance': {'name_latin': {'source_url': FOTMOB}}}})
            res = result()
            V.check_per_match_files(res, tmp)
            self.assertIn('source_banned', codes(res))
            entry = [e for e in res['errors'] if e['check'] == 'source_banned'][0]
            self.assertEqual(entry['count'], 1)
            self.assertIn('www.fotmob.com', json.dumps(entry['sample'], ensure_ascii=False))

    def test_a_recorded_claim_is_not_counted(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_doc(tmp, '2026-11-29|01:30|ys:867280|ys:1427963',
                      {'venue': {'provenance': {'name_latin': {
                          'source_url': 'not_permitted_source',
                          'value_source_banned_was': FOTMOB,
                          'value_source_banned_host': 'www.fotmob.com'}}}})
            res = result()
            V.check_per_match_files(res, tmp)
            self.assertNotIn('source_banned', codes(res))
            self.assertNotIn('asset_hotlinked_from_a_banned_host', codes(res))

    def test_an_image_is_a_warning_and_not_a_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_doc(tmp, '2026-11-29|01:30|ys:867280|ys:1427963',
                      {'players': {'home': {'stars': [{'photo': PHOTO}]}}})
            res = result()
            V.check_per_match_files(res, tmp)
            self.assertNotIn('source_banned', codes(res))
            self.assertIn('asset_hotlinked_from_a_banned_host', codes(res))
            warn = [w for w in res['warnings'] if w['check'] == 'asset_hotlinked_from_a_banned_host'][0]
            self.assertEqual(warn['count'], 1)

    def test_the_count_says_how_many_documents_carry_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_doc(tmp, '2026-11-29|01:30|ys:867280|ys:1427963',
                      {'venue': {'provenance': {'name_latin': {'source_url': FOTMOB}}},
                       'referee': {'provenance': {'name_latin': {'source_url': FOTMOB}}}})
            write_doc(tmp, '2026-11-29|03:45|ys:307690|ys:6399',
                      {'venue': {'provenance': {'name_latin': {'source_url': FOTMOB}}}})
            res = result()
            V.check_per_match_files(res, tmp)
            entry = [e for e in res['errors'] if e['check'] == 'source_banned'][0]
            # three claims in two documents, and the sentence carries both numbers because they answer two
            # different questions: how much work, and how many rows a reader would see it on
            self.assertEqual(entry['count'], 3)
            self.assertIn('2 document(s)', entry['detail'])


if __name__ == '__main__':
    unittest.main()
