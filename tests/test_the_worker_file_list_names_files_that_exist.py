"""Every file the worker promises to serve exists in the repo.

Owner 2026-12-13 (parent 03:49Z): `waaz.json` was deleted from the repo and the worker's served-file set still named
it. A list that promises a 404 is the same defect as a counter that lies: the reader cannot tell "no such file" from
"not published yet". The set is read out of the payload itself, so this test follows the deployed list and not a copy
of it.
"""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAYLOAD = os.path.join(ROOT, 'worker', 'madrid-live.deployed')
SEARCH = ('', 'data', 'pipeline', 'match_details', 'lineups')


def served_names():
    with open(PAYLOAD, encoding='utf-8', errors='replace') as fh:
        text = fh.read()
    out = set()
    for m in re.finditer(r'const __LV_(?:REPO_)?FILES = new Set\(\[([^\]]*)\]\)', text):
        for name in re.findall(r'"([^"]+)"', m.group(1)):
            out.add(name)
    return out


class WorkerFileList(unittest.TestCase):
    def test_the_payload_names_a_set_at_all(self):
        self.assertTrue(served_names(), 'the served-file set was not found in the payload: this test is blind')

    def test_every_served_name_exists_in_the_repo(self):
        missing = []
        for name in sorted(served_names()):
            if not any(os.path.exists(os.path.join(ROOT, d, name)) for d in SEARCH):
                missing.append(name)
        self.assertEqual(missing, [],
                         'the worker promises these files and the repo does not have them: %s' % ', '.join(missing))


if __name__ == '__main__':
    unittest.main()
