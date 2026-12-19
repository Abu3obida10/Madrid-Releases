"""The snapshot that stands has to say what came back, not only that something went wrong.

Owner 2026-12-19 (parent): the facts (status, content type, size, decoded chars) were printed to stderr and nowhere
else, so the one record that survives a run - `pipeline/elgoal_weekly.json` on main - could not tell "the source
refused" from "the source answered and we parsed nothing". Both wrote the same `error` string, and telling them apart
is the whole question: one is a source having a bad day, the other is our parser.
"""
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
MODULE = os.path.join(HERE, '..', 'scripts', 'fetch_elgoal_weekly.py')


def load():
    spec = importlib.util.spec_from_file_location('fetch_elgoal_under_test', MODULE)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class TheFailureRecordSaysWhatCameBack(unittest.TestCase):
    def setUp(self):
        self.m = load()
        self.m.LAST_RESPONSE.clear()

    def test_the_record_carries_the_response_facts(self):
        self.m.LAST_RESPONSE.update({'status': 503, 'content_type': 'text/html; charset=utf-8', 'bytes': 4096})
        doc = self.m.fail({}, RuntimeError('HTTP Error 503'), html='x' * 4000)
        back = doc['fetch_failed']['what_came_back']
        self.assertEqual(back['http_status'], 503)
        self.assertEqual(back['content_type'], 'text/html; charset=utf-8')
        self.assertEqual(back['bytes'], 4096)
        self.assertEqual(back['decoded_chars'], 4000)
        self.assertIn('RuntimeError', doc['fetch_failed']['error'])

    def test_a_page_that_parsed_to_nothing_is_recorded_as_an_answer_not_a_refusal(self):
        self.m.LAST_RESPONSE.update({'status': 200, 'content_type': 'text/html', 'bytes': 90000})
        doc = self.m.fail({}, ValueError('the page parsed to zero rows'), html='y' * 88000)
        back = doc['fetch_failed']['what_came_back']
        self.assertEqual(back['http_status'], 200, 'the source answered - the difference is what we did with it')
        self.assertEqual(back['decoded_chars'], 88000)

    def test_a_run_that_never_reached_the_network_says_so_instead_of_zero(self):
        doc = self.m.fail({}, ValueError('no response'))
        back = doc['fetch_failed']['what_came_back']
        self.assertEqual(back['http_status'], 'not fetched')
        self.assertEqual(back['bytes'], 'not fetched', 'absent is said, never written as 0')


if __name__ == '__main__':
    unittest.main()
