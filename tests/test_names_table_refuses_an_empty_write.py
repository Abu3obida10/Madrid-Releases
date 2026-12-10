"""The names table cannot be replaced by an empty or a smaller document.

Owner 2026-12-10 (parent). At 13:25:49Z the published table was replaced by another writer's skeleton,
`{"rows": [], "built": "player_names_ar.json"}` - a document with no `names` key. This builder's guard read
"0 names published" off that file, its comparison passed, and its 13:26:30 run wrote a table with 0 names over
one that had held 3921. The guard was not at zero; it was reading its floor off a file whose shape it never
checked.

Three refusals, each one printing what would have been written and what was kept:
  * the published file is not this builder's document;
  * this build resolves nothing while the published file carries names;
  * the total drops by more than NAME_DROP_TOLERANCE, which is stated in the module and is 0.
"""
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import build_player_names_ar as B  # noqa: E402


def _doc(names):
    return {'schema': 1, 'block': 'player_names_ar', 'names': names}


class TheWriteRefusesWhatItCannotStand(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.path = os.path.join(self.d, 'player_names_ar.json')

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def _put(self, doc):
        with io.open(self.path, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)

    def _read(self):
        with io.open(self.path, encoding='utf-8') as f:
            return json.load(f)

    def test_a_skeleton_with_no_names_key_is_refused_and_left_alone(self):
        """The exact document that disarmed the guard on 2026-12-10."""
        self._put({'rows': [], 'built': 'player_names_ar.json'})
        code = B.write_guarded(_doc({'Arda Güler': {'ar': 'أردا جولر'}}), {'Arda Güler': {'ar': 'أردا جولر'}},
                               self.path)
        self.assertEqual(code, 1)
        self.assertEqual(self._read(), {'rows': [], 'built': 'player_names_ar.json'},
                         'the refusal has to leave the published file exactly as it was')

    def test_zero_names_over_a_named_table_is_refused(self):
        self._put(_doc({'A': {'ar': 'أ'}}))
        self.assertEqual(B.write_guarded(_doc({}), {}, self.path), 1)
        self.assertEqual(len(self._read()['names']), 1)

    def test_a_drop_of_one_is_refused_because_the_tolerance_is_zero(self):
        self.assertEqual(B.NAME_DROP_TOLERANCE, 0,
                         'a tolerance above zero lets a run that resolves a handful write over thousands')
        self._put(_doc({'A': {'ar': 'أ'}, 'B': {'ar': 'ب'}}))
        self.assertEqual(B.write_guarded(_doc({'A': {'ar': 'أ'}}), {'A': {'ar': 'أ'}}, self.path), 1)
        self.assertEqual(sorted(self._read()['names']), ['A', 'B'])

    def test_the_refusal_prints_the_two_numbers(self):
        """A silent refusal is not a refusal: the run has to say what it would have written and what it kept."""
        import contextlib
        self._put(_doc({'A': {'ar': 'أ'}, 'B': {'ar': 'ب'}}))
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            B.write_guarded(_doc({'A': {'ar': 'أ'}}), {'A': {'ar': 'أ'}}, self.path, fresh=1, carried=0)
        out = buf.getvalue()
        self.assertIn('REFUSING', out)
        self.assertIn('would have written: 1 names', out)
        self.assertIn('kept: the published file as it is, 2 name(s)', out)

    def test_a_build_that_grows_writes_and_says_so(self):
        self._put(_doc({'A': {'ar': 'أ'}}))
        doc = _doc({'A': {'ar': 'أ'}, 'B': {'ar': 'ب'}})
        self.assertEqual(B.write_guarded(doc, doc['names'], self.path), 0)
        self.assertEqual(sorted(self._read()['names']), ['A', 'B'])

    def test_the_first_write_to_a_missing_file_is_not_a_refusal(self):
        doc = _doc({'A': {'ar': 'أ'}})
        self.assertEqual(B.write_guarded(doc, doc['names'], self.path), 0)
        self.assertEqual(sorted(self._read()['names']), ['A'])

    def test_main_writes_through_the_guard(self):
        """The guard is not a helper nobody calls: main's publish step is this function."""
        src = io.open(os.path.join(ROOT, 'scripts', 'build_player_names_ar.py'), encoding='utf-8').read()
        self.assertIn('return write_guarded(doc, names, OUT', src,
                      'main must publish through the guard, not around it')


if __name__ == '__main__':
    unittest.main()
