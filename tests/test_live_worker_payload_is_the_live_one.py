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

from tests import pending_worker

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKER = os.path.join(ROOT, 'worker', 'madrid-live.deployed')
META = os.path.join(ROOT, 'worker', 'madrid-live.meta.json')
PENDING = os.path.join(ROOT, 'worker', 'pending')


def names(src):
    """Top-level function and const names, the same shape the drift measurement used."""
    return (set(re.findall(r'(?:^|\n)(?:async )?function ([A-Za-z_$][\w$]*)\(', src))
            | set(re.findall(r'(?:^|\n)const ([A-Za-z_$][\w$]*)\s*=', src)))


def writes_of(src, field='score_read_age_s'):
    """How many times `src` assigns `field`.

    2026-12-13 (parent): this counted `src.count('score_read_age_s=')`, which also matches a comparison -
    `__r.score_read_age_s===null?false:...` begins with `=`. The live payload assigns the field once and reads it
    once, and the test reported two writers: it was counting a read as a write. `(?!=)` keeps the guarantee the test
    names (one place writes the field) and stops matching `==` and `===`. Proven sensitive in
    `TheWriterCounterCountsWritesNotReads` below, on a payload with no writer at all.
    """
    return len(re.findall(field + r'=(?!=)', src))


CLOSING = rb'\r?\n--[0-9a-zA-Z]{20,}--\s*$'


def parts(payload):
    """[(module name, sha256 of its bytes)] for a multipart worker payload, the way the meta is computed.

    The closing delimiter rides on the last part, and its boundary string is random in every response. Left in, the
    last module's hash moves on every pull of the same code - which is how `worker.js`, the one module a deploy
    replaces, ended up recorded under a hash no fresh pull could ever match.
    """
    out = []
    for chunk in re.split(rb'(?m)^--[0-9a-zA-Z]{20,}\r?\n', payload):
        if b'name="' not in chunk:
            continue
        head, _, body = chunk.partition(b'\r\n\r\n') if b'\r\n\r\n' in chunk else chunk.partition(b'\n\n')
        nm = re.search(rb'name="([^"]+)"', head)
        if not nm:
            continue
        body = re.sub(CLOSING, b'', body).rstrip(b'\r\n')
        out.append((nm.group(1).decode(), hashlib.sha256(body).hexdigest()))
    return out


def live_payload():
    """The payload the worker is running right now, or None when this box holds no Cloudflare token."""
    import urllib.request
    token = os.environ.get('CLOUDFLARE_API_TOKEN')
    if not token:
        vault = os.path.expanduser('~/.vault/cloudflare-api-token-677521/password')
        if os.path.exists(vault):
            with open(vault, encoding='utf-8') as fh:
                token = fh.read().strip()
    if not token:
        return None
    with open(META, encoding='utf-8') as fh:
        meta = json.load(fh)
    req = urllib.request.Request(meta['taken_from'], headers={'Authorization': 'Bearer ' + token})
    with urllib.request.urlopen(req, timeout=90) as r:
        return r.read()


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


class TheCommittedPayloadIsStillWhatTheWorkerRuns(unittest.TestCase):
    """Fails when the payload here is older than the worker: a patch against a stale copy lands nowhere.

    Measured 2026-12-10: the record was taken at 13:55Z and the live script was modified at 14:06Z with identical
    code, so a modified time alone proves nothing - the modules themselves are compared. Without a Cloudflare token
    on this box the comparison cannot run and the test skips with that reason rather than passing as if it had.
    """

    def test_every_module_matches_the_live_worker(self):
        running = live_payload()
        if running is None:
            self.skipTest('no Cloudflare API token on this box: the live worker was not compared')
        # 2026-12-15 (parent 16:47 Cairo): `metadata` is the upload's form field, not a module - the API hands back the
        # modules alone, so comparing the two sets could only ever pass where the token is missing and the test skips.
        # The modules are what this test claims to compare, and they are what it compares now.
        with open(WORKER, 'rb') as fh:
            committed = {n: h for n, h in parts(fh.read()) if n != 'metadata'}
        live = {n: h for n, h in parts(running) if n != 'metadata'}
        self.assertEqual(sorted(committed), sorted(live), 'the live worker carries a different set of modules')
        for name in sorted(committed):
            self.assertEqual(committed[name], live[name],
                             '%s is not what the live worker runs: the payload committed here is older than the worker'
                             % name)


class TheBuildTheWorkerServesIsTheBuildCommittedHere(unittest.TestCase):
    """Fails when the worker is serving a build this repo has not got - or the repo has one the worker has not got.

    2026-12-15 (parent 19:09 Cairo): the test above compares the committed payload with the worker through the
    Cloudflare API, and without a token it SKIPS. On a box with no token it therefore cannot see the state this repo
    was actually in for 92 minutes today: the worker served
    `2026-12-15T16:53Z#d24da113#lane-age-reads-the-lane-clock` while `worker/madrid-live.deployed` on main still
    carried BUILD `2026-12-15T16:07Z#460d21c9#goal-name-and-name-first-seen`. A guard that compares the two files that
    are always written together cannot see a worker that moved without them.

    `/debug` is public, so this comparison needs no token and cannot skip for that reason. It reads the BUILD the
    payload carries and the build the worker reports, and fails with both stamps, which is the number a reader needs
    to know how far apart they are.
    """

    DEBUG = 'https://madrid-live.mostafahassan1582000.workers.dev/debug'

    def committed_build(self):
        with open(WORKER, encoding='utf-8', errors='replace') as fh:
            src = fh.read()
        m = re.search(r"const BUILD='([^']+)'", src)
        self.assertIsNotNone(m, 'the committed payload carries its BUILD')
        return m.group(1)

    def served_build(self):
        import urllib.request
        url = self.DEBUG + '?cb=%d' % (os.getpid() * 7919)
        req = urllib.request.Request(url, headers={'User-Agent': 'MadridTV-personal-app', 'Cache-Control': 'no-cache'})
        with urllib.request.urlopen(req, timeout=20) as fh:
            return json.loads(fh.read().decode('utf-8')).get('build')

    def test_the_committed_file_is_the_bytes_that_were_uploaded(self):
        """The hard comparison, and the one that stops a deploy from a stale file.

        Owner 2026-12-16 19:07 (parent): the file is the source of every deploy, so it has to be the bytes the PUT
        actually sent. meta.json records sha256 and bytes at deploy time from that payload, so this needs no network
        and no comparison against the API's rendering - which is a suffix of the upload and would always look equal.
        """
        import hashlib
        meta = json.load(open(META, encoding='utf-8'))
        payload = open(WORKER, 'rb').read()
        self.assertEqual(meta.get('bytes'), len(payload),
                         'worker/madrid-live.deployed is %d bytes and the record says the upload was %s: the file here '
                         'is not the payload that was deployed' % (len(payload), meta.get('bytes')))
        self.assertEqual(meta.get('sha256'), hashlib.sha256(payload).hexdigest(),
                         'the committed payload is not the bytes that were uploaded')

    def test_the_served_build_is_the_committed_build(self):
        """The served build, with the lag the isolate makes: a warning for 30 minutes after a deploy, then a failure.

        Owner 2026-12-16 19:07 (parent): `build` on /debug describes the isolate that answered, not the deploy - a
        warm isolate kept serving the previous version for 11 minutes today, twice. A guard that goes red for that
        every time is red noise on a working path, and people learn to skip it. Past 30 minutes it is not lag.
        """
        import datetime as _dt
        try:
            served = self.served_build()
        except Exception as e:  # a box with no network is not a green run
            self.skipTest('the worker could not be read: %s' % str(e)[:80])
        self.assertTrue(served, 'the worker reports a build')
        committed = self.committed_build()
        if served == committed:
            return
        meta = json.load(open(META, encoding='utf-8'))
        taken = meta.get('taken_at_utc') or ''
        try:
            age_min = (_dt.datetime.now(_dt.timezone.utc)
                       - _dt.datetime.strptime(taken, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=_dt.timezone.utc)
                       ).total_seconds() / 60.0
        except ValueError:
            age_min = None
        if age_min is not None and age_min < 30:
            self.skipTest('the deploy is %.1f minutes old and the edge still answers with the previous isolate: '
                          'served=%s committed=%s' % (age_min, served, committed))
        self.assertEqual(served, committed,
                         'the worker has been serving a different build for %s minutes after the deploy: '
                         'served=%s committed=%s' % (age_min, served, committed))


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

    def test_the_deployed_worker_takes_the_age_from_a_read_stamp_not_from_the_minute(self):
        # 2026-12-10: the patch that added this field was deployed and moved out of worker/pending/, so the question
        # is asked of the bytes the worker runs. lastSeenAt is the stamp every read sets and the one the row's own
        # stale flag thresholds at 180 s. It is a number of ms, so the row has to carry it as an ISO string: a raw
        # number in an ISO field parses to NaN and the row loses its age without saying so.
        text = self.payload.decode('utf-8', 'replace')
        # lastSeenAt is the stamp every read sets and the one the row's own stale flag thresholds at 180 s. It is a
        # number of ms, so the row has to carry it as an ISO string: a raw number in an ISO field parses to NaN and
        # the row loses its age without saying so.
        self.assertIn('read_at_utc:(m.lastSeenAt?new Date(m.lastSeenAt).toISOString():null)', text)
        self.assertIn('const __t=__r.read_at_utc?Date.parse(__r.read_at_utc):NaN;', text)
        self.assertIn('__r.score_read_age_s=(isNaN(__t)?null:Math.max(0,Math.round((now-__t)/1000)));', text)
        self.assertNotIn('read_at_utc:m.read_at_utc??m.lastSeenAt??null', text)
        self.assertNotIn('score_read_age_s=(__r.minute_at?', text)

    def test_the_deployed_worker_puts_the_field_on_every_row(self):
        text = self.payload.decode('utf-8', 'replace')
        # the loop runs over every row of the served map, not only over the rows that happen to carry a stamp
        self.assertIn("for(const __k of Object.keys(ms)){ const __r=ms[__k]; if(!__r||typeof __r!=='object') continue;",
                      text)
        # the loop is the only place the field is written, so a row with no read behind it gets null, never a missing key
        self.assertEqual(writes_of(text), 1, 'the age must be written in one place, over every row')

    def test_the_pending_patches_apply_together_as_a_stack(self):
        # a deploy applies every pending patch to the payload in order. Each patch applying on its own proves nothing:
        # two patches that touch neighbouring lines compose into a failure nobody sees until the deploy.
        data = pending_worker.payload()
        self.assertIn(b'score_read_age_s', data)
        self.assertIn(b'schedule row dropped after 120 min', data)

    def test_no_pending_patch_removes_any_identifier_the_live_worker_has(self):
        # the top-level name check above is the shape the drift was measured in; a patch can also drop a field from a
        # row it rewrites, which no top-level name would show. Every identifier in the live payload must survive.
        ids = lambda src: set(re.findall(r'[A-Za-z_$][\w$]*', src))
        live = ids(self.payload.decode('utf-8', 'replace'))
        for p in patches():
            after = ids(apply_patch(self.payload, p).decode('utf-8', 'replace'))
            gone = sorted(live - after)
            self.assertEqual(gone, [], '%s removes identifiers the live worker has: %s' % (os.path.basename(p), gone))

    def test_the_pending_directory_holds_patches_only(self):
        if not os.path.isdir(PENDING):
            return
        for f in sorted(os.listdir(PENDING)):
            self.assertTrue(f.endswith('.patch'), '%s is not a patch; pending/ holds patches against the payload' % f)


class TheWriterCounterCountsWritesNotReads(unittest.TestCase):
    """2026-12-13 (parent): a guard that counts writes has to return 0 when nothing writes.

    The counter above said 2 on a payload with one writer because `===` starts with `=`. Fixing the pattern is only
    safe if the fixed pattern is still sensitive: these cases fail if it drifts back to matching a read, and fail
    if it becomes a constant.
    """

    def test_a_payload_with_no_writer_counts_zero(self):
        self.assertEqual(writes_of('const __r={}; __r.score_is_current=1;'), 0)
        self.assertEqual(writes_of(''), 0)

    def test_a_read_is_not_a_write(self):
        read_only = '__r.score_is_current=(__r.score_read_age_s===null?false:__r.score_read_age_s<=180);'
        self.assertEqual(writes_of(read_only), 0)
        self.assertEqual(read_only.count('score_read_age_s='), 1)  # the shape that used to pass as a write

    def test_one_write_and_one_read_counts_one(self):
        one = ('__r.score_read_age_s=(isNaN(__t)?null:1);'
               '__r.score_is_current=(__r.score_read_age_s===null?false:__r.score_read_age_s<=180);')
        self.assertEqual(writes_of(one), 1)

    def test_two_writes_count_two(self):
        two = '__r.score_read_age_s=1; __r.score_read_age_s=2;'
        self.assertEqual(writes_of(two), 2)

    def test_the_live_payload_has_exactly_one_writer(self):
        text = open(WORKER, 'rb').read().decode('utf-8', 'replace')
        self.assertEqual(writes_of(text), 1)


if __name__ == '__main__':
    unittest.main()
