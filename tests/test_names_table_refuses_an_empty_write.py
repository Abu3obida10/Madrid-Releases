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
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)
        self.path = os.path.join(self.d, 'player_names_ar.json')

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def _put(self, doc):
        with io.open(self.path, 'w', encoding='utf-8') as f:
            json.dump(doc, f, ensure_ascii=False, indent=1)

    def _read(self):
        with io.open(self.path, encoding='utf-8') as f:
            return json.load(f)

    def _read_kept(self):
        """The published document as the refusal left it, minus the guard's own record of the attempt.

        2026-12-11 (parent): a refusal now records itself on the file it protected, so the file can no longer come
        back byte-identical - that equality is what made a frozen table look untouched. What the guard promises is
        unchanged and is asserted in the same test: every published value comes back the same, and the one thing the
        refusal may add is the record saying the build was held back.
        """
        doc = self._read()
        record = doc.pop('write_attempt', None)
        self.assertIsNotNone(record, 'the refusal left no record on the published file')
        self.assertTrue(record.get('refused'), 'the record does not say the build was refused')
        self.assertGreater(record.get('refusals') or 0, 0)
        return doc

    def test_a_skeleton_with_no_names_key_is_refused_and_left_alone(self):
        """The exact document that disarmed the guard on 2026-12-10."""
        self._put({'rows': [], 'built': 'player_names_ar.json'})
        code = B.write_guarded(_doc({'Arda Güler': {'ar': 'أردا جولر'}}), {'Arda Güler': {'ar': 'أردا جولر'}},
                               self.path)
        self.assertEqual(code, 1)
        self.assertEqual(self._read_kept(), {'rows': [], 'built': 'player_names_ar.json'},
                         'the refusal has to leave every published value exactly as it was')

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
        published = {str(i): {'ar': 'أ'} for i in range(150)}
        self._put(_doc(published))
        published['150'] = {'ar': 'ب'}
        doc = _doc(published)
        self.assertEqual(B.write_guarded(doc, doc['names'], self.path), 0)
        self.assertEqual(len(self._read()['names']), 151)

    def test_a_reference_with_no_names_is_not_a_reference(self):
        """A guard that compares against an empty document reports no drop while it is blind."""
        self._put(_doc({}))
        before = self._read()
        doc = _doc({'A': {'ar': 'أ'}})
        self.assertEqual(B.write_guarded(doc, doc['names'], self.path), 1)
        self.assertEqual(self._read_kept(), before)

    def test_a_reference_under_the_floor_is_not_a_reference(self):
        """The 4-name skeleton that passed the total guard at 13:36Z would have stopped here."""
        self._put(_doc({str(i): {'ar': 'أ'} for i in range(4)}))
        before = self._read()
        doc = _doc({str(i): {'ar': 'أ'} for i in range(5)})
        self.assertEqual(B.write_guarded(doc, doc['names'], self.path), 1)
        self.assertEqual(self._read_kept(), before)

    def test_the_first_write_to_a_missing_file_is_not_a_refusal(self):
        doc = _doc({'A': {'ar': 'أ'}})
        self.assertEqual(B.write_guarded(doc, doc['names'], self.path), 0)
        self.assertEqual(sorted(self._read()['names']), ['A'])

    def test_a_fresh_drop_is_written_to_health_with_both_numbers(self):
        """The warning stays a warning, but it has to be readable from the repo, not only from a log."""
        published = _doc({str(i): {'ar': 'أ'} for i in range(3921)})
        doc = B.write_health('WARNING: derived 3, previous 3921', {'A': {'ar': 'أ'}}, 3, 0, 2,
                             published, '2026-12-10T13:00:00Z', path=self.path)
        self.assertEqual(doc['state'], 'warn')
        self.assertEqual(doc['would_write']['fresh'], 3)
        self.assertEqual(doc['published']['names'], 3921)
        self.assertEqual(doc['published']['shape'], 'player_names_ar')
        self.assertEqual(self._read()['state'], 'warn')

    def test_a_refusal_says_the_published_file_is_not_this_builders_document(self):
        doc = B.write_health(None, {}, 0, 0, 0, {'rows': [], 'built': 'player_names_ar.json'}, None,
                             why='the published file is not this builder\'s document', path=self.path)
        self.assertEqual(doc['state'], 'refused')
        self.assertEqual(doc['published']['shape'], "not this builder's document")
        self.assertIn('not this builder', doc['refused'])

    def test_a_quiet_run_writes_ok_so_the_file_has_an_age(self):
        doc = B.write_health(None, {'A': {'ar': 'أ'}}, 1, 0, 0, _doc({'A': {'ar': 'أ'}}), None, path=self.path)
        self.assertEqual(doc['state'], 'ok')
        self.assertIsNone(doc['warning'])


    def test_main_writes_through_the_guard(self):
        """The guard is not a helper nobody calls: main's publish step is this function."""
        src = io.open(os.path.join(ROOT, 'scripts', 'build_player_names_ar.py'), encoding='utf-8').read()
        self.assertIn('return write_guarded(doc, names, OUT', src,
                      'main must publish through the guard, not around it')


if __name__ == '__main__':
    unittest.main()
