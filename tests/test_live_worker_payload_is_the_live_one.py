"""The payload committed here is the payload the live worker is running, and a pending patch may only add.

Owner 2026-12-10 (parent), after a measurement: `worker/madrid-live.deployed` had stopped being the live worker and
had become a fork of it. The file was 192,508 bytes with sha256 4025d42e; the worker pulled from the Cloudflare API
the same day was 215,891 bytes with sha256 1505a8c1. Four modules were identical, `livescore.js` and `worker.js`
differed, the live worker carried 11 top-level names the file did not have (`liveRoutes` among them, the live route
itself) and the file carried 6 the live worker does not have (`staleFlag` among them). Nothing deploys this file
automatically, so the danger was a person or a lane deploying it by hand from a rule that says "start from this file".

The test that used to sit here asserted that the committed text contained `staleFlag` and `score_read_age_s` - a
change that had never been deployed. A test that pins an unpublished change does not protect the worker; it makes
the file drift away from the worker while staying green. This one pins the opposite: the committed bytes ARE the
live payload, the record of which payload that is cannot go backwards, and anything waiting to be deployed is a
patch that adds names and removes none.
"""
import hashlib
import json
import os
import re
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKER = os.path.join(ROOT, 'worker', 'madrid-live.deployed')
META = os.path.join(ROOT, 'worker', 'madrid-live.meta.json')
PENDING = os.path.join(ROOT, 'worker', 'pending')


def names(src):
    """Top-level function and const names, the same shape the drift measurement used."""
    return (set(re.findall(r'(?:^|\n)(?:async )?function ([A-Za-z_$][\w$]*)\(', src))
            | set(re.findall(r'(?:^|\n)const ([A-Za-z_$][\w$]*)\s*=', src)))


def parts(payload):
    """[(module name, sha256 of its bytes)] for a multipart worker payload, the way the meta was computed."""
    out = []
    for chunk in re.split(rb'(?m)^--[0-9a-zA-Z]{20,}\r?\n', payload):
        if b'name="' not in chunk:
            continue
        head, _, body = chunk.partition(b'\r\n\r\n') if b'\r\n\r\n' in chunk else chunk.partition(b'\n\n')
        nm = re.search(rb'name="([^"]+)"', head)
        if not nm:
            continue
        out.append((nm.group(1).decode(), hashlib.sha256(body.rstrip(b'\r\n')).hexdigest()))
    return out


def patches():
    if not os.path.isdir(PENDING):
        return []
    return [os.path.join(PENDING, f) for f in sorted(os.listdir(PENDING)) if f.endswith('.patch')]


def apply_patch(payload, patch):
    """Apply one patch to the payload bytes in a scratch tree; returns the patched bytes or raises."""
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, 'worker'))
        target = os.path.join(td, 'worker', 'madrid-live.deployed')
        with open(target, 'wb') as fh:
            fh.write(payload)
        r = subprocess.run(['git', 'apply', '-p1', patch], cwd=td, capture_output=True)
        if r.returncode != 0:
            raise AssertionError('patch does not apply: %s\n%s' % (patch, r.stderr.decode()[:600]))
        with open(target, 'rb') as fh:
            return fh.read()


class TheCommittedPayloadIsTheLiveOne(unittest.TestCase):
    def setUp(self):
        with open(WORKER, 'rb') as fh:
            self.payload = fh.read()
        with open(META, encoding='utf-8') as fh:
            self.meta = json.load(fh)

    def test_the_bytes_are_the_payload_the_meta_records(self):
        self.assertEqual(hashlib.sha256(self.payload).hexdigest(), self.meta['sha256'])
        self.assertEqual(len(self.payload), self.meta['bytes'])

    def test_every_module_the_meta_names_is_in_the_payload_with_its_hash(self):
        got = dict(parts(self.payload))
        for m in self.meta['modules']:
            self.assertIn(m['name'], got, '%s is not in the payload' % m['name'])
            self.assertEqual(got[m['name']], m['sha256'], m['name'])

    def test_the_payload_is_not_one_we_already_superseded(self):
        # A payload pulled from the worker is always newer than the one it replaces. If the committed bytes hash to a
        # payload this file already recorded as superseded, someone put an older worker back in the repo - the one
        # failure this file exists to catch, because a deploy from it would roll the live worker back.
        live = hashlib.sha256(self.payload).hexdigest()
        superseded = {s['sha256'] for s in self.meta.get('superseded', [])}
        self.assertNotIn(live, superseded)
        for s in self.meta.get('superseded', []):
            self.assertLessEqual(s['recorded_at_utc'], self.meta['taken_at_utc'],
                                 'a superseded payload is recorded as newer than the current one')


class APendingPatchMayOnlyAdd(unittest.TestCase):
    def setUp(self):
        with open(WORKER, 'rb') as fh:
            self.payload = fh.read()
        self.live = names(self.payload.decode('utf-8', 'replace'))

    def test_every_pending_patch_applies_to_the_committed_payload(self):
        for p in patches():
            apply_patch(self.payload, p)

    def test_no_pending_patch_removes_a_name_the_live_worker_has(self):
        for p in patches():
            after = names(apply_patch(self.payload, p).decode('utf-8', 'replace'))
            gone = sorted(self.live - after)
            self.assertEqual(gone, [], '%s removes names the live worker has: %s' % (os.path.basename(p), gone))

    def test_the_read_age_patch_takes_the_age_from_a_read_stamp_not_from_the_minute(self):
        p = os.path.join(PENDING, 'row-read-age.patch')
        self.assertTrue(os.path.exists(p), 'the per-row read age patch is missing')
        text = apply_patch(self.payload, p).decode('utf-8', 'replace')
        self.assertIn('read_at_utc:m.read_at_utc??m.lastSeenAt??null', text)
        self.assertIn('mm.read_at_utc=new Date(t).toISOString()', text)
        self.assertIn('score_read_age_s=(__r.read_at_utc?', text)
        self.assertNotIn('score_read_age_s=(__r.minute_at?', text)

    def test_the_pending_directory_holds_patches_only(self):
        if not os.path.isdir(PENDING):
            return
        for f in sorted(os.listdir(PENDING)):
            self.assertTrue(f.endswith('.patch'), '%s is not a patch; pending/ holds patches against the payload' % f)


if __name__ == '__main__':
    unittest.main()
