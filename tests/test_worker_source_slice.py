"""The extractor the payload-reading tests share: it takes a function out by name, or it raises.

Owner 2026-12-16 18:35 (parent), on fixing the tests that read worker/madrid-live.deployed: one shared extractor,
it raises rather than returning an empty block, helpers come with the function, and braces are counted on masked
source. This file holds those four conditions, because a rule written without a guard is executed wrongly.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import worker_source_slice as S  # noqa: E402


SOURCE = r'''
// a comment with a brace } and a quote ' that must not move the end
const before = 1;
function plain(a) { return a + 1; }
function withLiterals(a) {
  const s = 'a } string';
  const t = "another } one";
  const u = `template ${a ? '}' : '}'} end`;
  const re = /[}]/g;
  /* block } comment */
  return s + t + u + re.source;
}
function outer(a) {
  return helper(a) + 1;
}
function helper(b) {
  return inner(b) * 2;
}
function inner(c) { return c - 1; }
function callsMissing(a) { return __notDefinedHere(a); }
'''

EXPECTED_WITH_LITERALS = r"""function withLiterals(a) {
  const s = 'a } string';
  const t = "another } one";
  const u = `template ${a ? '}' : '}'} end`;
  const re = /[}]/g;
  /* block } comment */
  return s + t + u + re.source;
}"""


class OneExtractorForEveryTest(unittest.TestCase):
    def test_it_returns_the_whole_function_and_nothing_past_its_closing_brace(self):
        got = S.extract_function(SOURCE, 'withLiterals')
        self.assertEqual(EXPECTED_WITH_LITERALS, got,
                         'braces inside strings, template literals, a regex and a comment moved the end of the slice')

    def test_a_missing_function_raises_and_never_returns_an_empty_block(self):
        with self.assertRaises(S.FunctionNotFound):
            S.extract_function(SOURCE, 'notInThisFile')
        try:
            S.extract_function(SOURCE, 'notInThisFile')
        except S.FunctionNotFound as e:
            self.assertIn('notInThisFile', str(e), 'the error has to name the function it could not find')
        else:
            self.fail('a missing function must raise, not return a string')

    def test_the_helpers_come_with_the_function_and_come_first(self):
        got = S.extract_with_helpers(SOURCE, 'outer')
        self.assertIn('function outer(', got)
        self.assertIn('function helper(', got)
        self.assertIn('function inner(', got)
        self.assertLess(got.index('function inner('), got.index('function helper('),
                        'inner has to be defined before helper calls it')
        self.assertLess(got.index('function helper('), got.index('function outer('))
        self.assertNotIn('function plain(', got, 'a function it does not call must not be pulled in')

    def test_a_helper_the_source_does_not_define_raises(self):
        with self.assertRaises(S.FunctionNotFound):
            S.extract_with_helpers(SOURCE, 'callsMissing')

    def test_a_marker_that_is_not_there_raises(self):
        with self.assertRaises(S.BlockNotFound):
            S.extract_between(SOURCE, 'const before = 1;', 'no such end marker')
        with self.assertRaises(S.BlockNotFound):
            S.extract_between(SOURCE, 'no such start marker', 'function plain')

    def test_the_slice_of_a_real_payload_function_is_not_empty(self):
        """A slice that comes back empty would let a test pass while measuring nothing."""
        payload = os.path.join(ROOT, 'worker', 'madrid-live.deployed')
        if not os.path.exists(payload):
            self.skipTest('no committed payload in this tree')
        src = open(payload, encoding='utf8').read()
        got = S.extract_with_helpers(src, '__liveRowCensus')
        self.assertGreater(len(got), 200, 'the census slice is too small to be the function')
        self.assertIn('function __liveRowCensus(', got)


if __name__ == '__main__':
    unittest.main(verbosity=2)
