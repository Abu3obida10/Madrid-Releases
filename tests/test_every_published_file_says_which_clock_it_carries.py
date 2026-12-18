"""Every published file that carries a stamp is found by the one definition, and a file with none says not_measured.

Owner 2026-12-18 (parent 09:10 Cairo): «كل ملف منشور فيه حقل ختم لازم الحارس يلاقيه. لو ملف مالوش ختم خالص، ده مش
«صفر»، ده not_measured.»

The two questions are kept apart, because the whole point of the definition is that they are different: a write stamp
says when the file was written, a read clock says when it was read. A file that carries neither is not "stamped at
zero" - it is a file whose age cannot be measured, and a guard that reads its age must say so rather than compare a
missing value against a limit.
"""
import glob
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import stamp_fields  # noqa: E402


def published(root=ROOT):
    """{file name: document} for the JSON files in the repository root - the ones a lane publishes."""
    out = {}
    for path in sorted(glob.glob(os.path.join(root, '*.json'))):
        try:
            with open(path, encoding='utf-8') as handle:
                out[os.path.basename(path)] = json.load(handle)
        except (OSError, ValueError):
            continue
    return out


class EveryPublishedFileSaysWhichClockItCarries(unittest.TestCase):
    def test_a_file_that_carries_a_stamp_is_measured_by_it(self):
        docs = published()
        self.assertGreater(len(docs), 40, 'the published files are read from the tree, not written here')
        write = read = not_measured = 0
        wrong = []
        for name, doc in docs.items():
            state, field, _value = stamp_fields.stamp_state(doc)
            if state == 'write_stamp':
                write += 1
            elif state == 'read_clock':
                read += 1
            else:
                not_measured += 1
                # the claim "it carries none" is checked, not assumed: a file that does carry one and was reported
                # not_measured is a definition that cannot see its own field
                if isinstance(doc, dict):
                    seen = [k for k in list(stamp_fields.STAMP_FIELDS) + list(stamp_fields.READ_CLOCK_FIELDS)
                            if doc.get(k)]
                    if seen:
                        wrong.append('%s: reported not_measured but carries %s' % (name, ', '.join(seen)))
        print('published files: %d | write_stamp %d | read_clock %d | not_measured %d'
              % (len(docs), write, read, not_measured))
        self.assertEqual([], wrong, '\n'.join(wrong))
        self.assertGreater(write, 10, 'the write stamps the tree actually carries were not found')

    def test_not_measured_is_a_state_and_not_a_zero(self):
        self.assertEqual(('not_measured', 'not a document', None),
                         (stamp_fields.stamp_state([])[0], stamp_fields.stamp_state([])[1],
                          stamp_fields.stamp_state([])[2]))
        state, reason, value = stamp_fields.stamp_state({'rows': []})
        self.assertEqual('not_measured', state)
        self.assertIsNone(value, 'a missing stamp became a value')
        self.assertIn('carries none', reason)

    def test_a_read_clock_is_not_reported_as_a_write_stamp(self):
        state, field, _ = stamp_fields.stamp_state({'last_read_at': '2026-12-18T00:00:00Z'})
        self.assertEqual(('read_clock', 'last_read_at'), (state, field),
                         'a read clock was reported as a write stamp - the two questions were merged')
        state, field, _ = stamp_fields.stamp_state({'generated_at_utc': '2026-12-18T00:00:00Z'})
        self.assertEqual(('write_stamp', 'generated_at_utc'), (state, field),
                         'a field a published file carries is not in the definition')


if __name__ == '__main__':
    unittest.main()
