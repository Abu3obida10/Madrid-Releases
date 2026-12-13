#!/usr/bin/env python3
"""A value a screen branches on is one token; the sentence that explains it sits beside it.

2026-12-13 (parent): `referee_ar_absent_reason` carried snake_case tokens on some rows and a whole sentence on
others ("the page was read on ... and carried nothing for this field"), so a screen could not compare it without a
fragile substring match. The state is already snake_case in `referee_ar_absent`; this keeps the reason beside it
the same shape, and moves the sentence to `_note` where a person can still read it.
"""
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

TOKEN = re.compile(r'^[a-z0-9_]+$')


class TheReasonIsOneToken(unittest.TestCase):
    def test_no_writer_puts_a_sentence_in_the_reason(self):
        src = open(os.path.join(ROOT, 'scripts', 'build_match_center.py'), encoding='utf-8').read()
        # a sentence is a value with a space in it; a token has none
        bad = [v for v in re.findall(r"_reason'\] = \(?'([^']+)", src) if ' ' in v]
        self.assertEqual(bad, [], 'a reason must be a token, not a sentence: %r' % (bad,))

    def test_the_three_reasons_are_tokens(self):
        src = open(os.path.join(ROOT, 'scripts', 'build_match_center.py'), encoding='utf-8').read()
        for token in ('read_carried_nothing', 'read_returned_no_page', 'no_read_issued'):
            self.assertIn("'%s'" % token, src)
            self.assertTrue(TOKEN.match(token))

    def test_the_sentence_moved_to_the_note(self):
        src = open(os.path.join(ROOT, 'scripts', 'build_match_center.py'), encoding='utf-8').read()
        self.assertIn("_note'] = ('the page was read on %s (%s) and carried nothing for this field'", src)
        self.assertIn("_note'] = 'no read was ever issued for this field on this row'", src)


if __name__ == '__main__':
    unittest.main()
